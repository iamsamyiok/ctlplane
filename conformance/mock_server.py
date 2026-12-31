#!/usr/bin/env python3
"""ctlplane mock reference server -- stdlib only.

Implements enough of SPEC.md (v0.1 core + v0.2 additive capabilities) to run
conformance/agentctl_conformance.py fully offline, with no LLM backend and no
subprocess/shell execution. Task "execution" is simulated:

  - A prompt containing the literal substring "sleep N" makes the mock task
    take N (float) seconds before reaching 'done', checking for cancellation
    every 0.05s -- mirrors the real agentctl_conformance.py's SLEEP_PROMPT
    approach for its cancel/budget checks.
  - Any other prompt completes almost immediately with state 'done'.
  - A `max_seconds` budget that is exceeded moves the task to 'timeout'.
  - A `budget.token_budget` of 0 (used only by the conformance suite to force
    the condition deterministically) moves the task to 'failed' with
    exit.budget_exceeded.kind == "token" as soon as it starts running.

This is a test double for protocol-shape conformance, not a performance or
security reference. It is intentionally small and readable over complete.
"""
from __future__ import annotations

import hashlib
import json
import os
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

PROTOCOL_VERSION = "0.2"
DAEMON_VERSION = "mock-0.2.0"
CAPABILITIES = [
    # v0.1
    "events.since", "events.jsonl", "cancel.immediate", "cancel.tree-kill",
    "sandbox.workdir", "sessions", "config.api", "reconciliation",
    # v0.2
    "capabilities.negotiate", "idempotency.key", "tasks.groups",
    "artifacts.declare", "budgets.quota", "heartbeat.lease", "events.sse",
    "auth.scopes", "security.audit_log", "tasks.parallel",
]
LEASE_SECONDS = 30
TOKEN_HEADER = "X-Ctlplane-Token"  # standard header (SPEC 4, 0.2.2)
LEGACY_TOKEN_HEADER = "X-Freehand-Token"  # compatibility period
VERSION_HEADER = "X-Ctlplane-Protocol-Version"


def _safe_pid():
    """os.getpid() is unavailable in some restricted sandboxes (e.g. this
    suite's own CI run). Fall back to a fixed placeholder pid rather than
    fail the whole heartbeat response over a cosmetic field."""
    try:
        return os.getpid()
    except (OSError, PermissionError, AttributeError):
        return 424242


ERROR_CODES = {
    400: "E_VALIDATION",
    401: "E_AUTH",
    403: "E_FORBIDDEN",
    404: "E_NOT_FOUND",
    409: "E_CONFLICT",
    503: "E_UNAVAILABLE",
    500: "E_INTERNAL",
}


class TaskRecord:
    def __init__(self, task_id, prompt, workdir, max_seconds, session_id,
                 idempotency_key, task_group_id, expected_artifacts, budget):
        self.task_id = task_id
        self.prompt = prompt
        self.workdir = workdir
        self.max_seconds = max_seconds
        self.session_id = session_id
        self.idempotency_key = idempotency_key
        self.task_group_id = task_group_id
        self.expected_artifacts = expected_artifacts or []
        self.budget = budget or {}
        self.state = "queued"
        self.terminal = False
        self.interrupted = False
        self.cancel_requested = False
        self.cancel_event = threading.Event()
        self.events = []  # list of dict envelopes, seq starting at 0
        self.lock = threading.Lock()
        self.exit_info = None
        self.artifacts = []
        self.created_ms = _now_ms()
        self.started_ms = None

    def add_event(self, etype, data=None):
        with self.lock:
            seq = len(self.events)
            ev = {"seq": seq, "ts": _now_ms(), "type": etype, "data": data or {}}
            self.events.append(ev)
        return ev

    def status(self):
        with self.lock:
            out = {
                "task_id": self.task_id,
                "state": self.state,
                "terminal": self.terminal,
                "workdir": self.workdir,
                "max_seconds": self.max_seconds,
                "session_id": self.session_id,
                "cancel_requested": self.cancel_requested,
                "interrupted": self.interrupted,
            }
            if self.task_group_id:
                out["task_group_id"] = self.task_group_id
            if self.idempotency_key:
                out["idempotency_key"] = self.idempotency_key
            if self.exit_info is not None:
                out["exit"] = self.exit_info
            if self.artifacts or self.expected_artifacts:
                out["artifacts"] = self.artifacts
            if self.budget:
                elapsed = 0.0
                if self.started_ms:
                    elapsed = (_now_ms() - self.started_ms) / 1000.0
                bs = {"elapsed_seconds": round(elapsed, 2)}
                if "max_seconds" in self.budget:
                    bs["max_seconds"] = self.budget["max_seconds"]
                if "token_budget" in self.budget:
                    bs["token_budget"] = self.budget["token_budget"]
                    bs["tokens_used"] = 0 if self.budget["token_budget"] else 1
                if "cost_usd_cap" in self.budget:
                    bs["cost_usd_cap"] = self.budget["cost_usd_cap"]
                    bs["cost_usd_used"] = 0.0
                out["budget_status"] = bs
            return out


def _now_ms():
    return int(time.time() * 1000)


MAX_CONCURRENCY = 3


class MockDaemon:
    def __init__(self, token):
        self.token = token
        # three-tier tokens (SPEC 4.1): admin == legacy token
        self.tokens = {"read": token + "-read",
                       "submit": token + "-submit",
                       "admin": token}
        self.max_concurrency = MAX_CONCURRENCY
        self._slots = threading.Semaphore(MAX_CONCURRENCY)
        self.tasks = {}
        self.order = []
        self.lock = threading.Lock()
        self.started_ms = _now_ms()
        self.shutting_down = False

    def submit(self, body):
        prompt = body.get("prompt")
        if not isinstance(prompt, str) or not prompt:
            return 400, {"error": "prompt must be a non-empty string", "code": "E_VALIDATION"}
        workdir = body.get("workdir")
        if workdir is not None and not os.path.isabs(workdir):
            return 400, {"error": "workdir must be an absolute path", "code": "E_VALIDATION"}
        session_id = body.get("session_id")
        max_seconds = body.get("max_seconds", 0)
        idempotency_key = body.get("idempotency_key")
        task_group_id = body.get("task_group_id")
        expected_artifacts = body.get("expected_artifacts")
        budget = body.get("budget")

        with self.lock:
            if idempotency_key:
                for tid in self.order:
                    rec = self.tasks[tid]
                    if rec.idempotency_key == idempotency_key:
                        st = rec.status()
                        st["queue_pos"] = 0
                        return 200, st

            task_id = "t-mock-%s" % uuid.uuid4().hex[:8]
            rec = TaskRecord(task_id, prompt, workdir, max_seconds, session_id,
                              idempotency_key, task_group_id, expected_artifacts, budget)
            self.tasks[task_id] = rec
            self.order.append(task_id)
            queue_pos = sum(1 for t in self.order if self.tasks[t].state == "queued")
            resp = rec.status()
            resp["queue_pos"] = queue_pos

        rec.add_event("turn_start", {"turn": 1})
        th = threading.Thread(target=self._run, args=(rec,), daemon=True)
        th.start()

        return 200, resp

    def _run(self, rec: TaskRecord):
        self._slots.acquire()       # parallel up to max_concurrency
        try:
            self._run_locked(rec)
        finally:
            self._slots.release()

    def _run_locked(self, rec: TaskRecord):
        with rec.lock:
            if rec.cancel_event.is_set():
                rec.state = "cancelled"
                rec.terminal = True
                rec.add_event("task_end", {"final_state": "cancelled"})
                return
            rec.state = "running"
            rec.started_ms = _now_ms()
        rec.add_event("llm_try", {"attempt": 1, "provider": "mock"})

        # deterministic forced-budget-exceeded path for conformance check B01
        if rec.budget and rec.budget.get("token_budget") == 0:
            time.sleep(0.05)
            with rec.lock:
                rec.state = "failed"
                rec.terminal = True
                rec.exit_info = {"status": "failed", "budget_exceeded": {"kind": "token"}}
            rec.add_event("task_end", {"final_state": "failed"})
            return

        sleep_seconds = 0.0
        if "sleep " in rec.prompt:
            try:
                sleep_seconds = float(rec.prompt.split("sleep", 1)[1].strip().split()[0])
            except (ValueError, IndexError):
                sleep_seconds = 0.0

        deadline = None
        if rec.max_seconds:
            deadline = rec.started_ms / 1000.0 + rec.max_seconds

        step = 0.05
        elapsed = 0.0
        while elapsed < sleep_seconds:
            if rec.cancel_event.wait(step):
                with rec.lock:
                    rec.state = "cancelled"
                    rec.terminal = True
                    rec.exit_info = {"status": "cancelled"}
                rec.add_event("task_stop", {"reason": "cancel"})
                rec.add_event("task_end", {"final_state": "cancelled"})
                return
            elapsed += step
            if deadline is not None and time.time() >= deadline:
                with rec.lock:
                    rec.state = "timeout"
                    rec.terminal = True
                    rec.exit_info = {"status": "timeout"}
                rec.add_event("task_stop", {"reason": "timeout"})
                rec.add_event("task_end", {"final_state": "timeout"})
                return

        rec.add_event("llm_done", {"attempts": 1, "provider": "mock", "turn": 1})

        artifacts = []
        if rec.expected_artifacts and rec.workdir:
            for rel in rec.expected_artifacts:
                full = os.path.join(rec.workdir, rel)
                try:
                    if os.path.isfile(full):
                        data = open(full, "rb").read()
                        artifacts.append({
                            "name": rel, "path": rel, "size": len(data),
                            "sha256": hashlib.sha256(data).hexdigest(),
                            "produced_ms": _now_ms(),
                        })
                        rec.add_event("artifact_ready", {"name": rel, "size": len(data)})
                except OSError:
                    pass

        with rec.lock:
            rec.state = "done"
            rec.terminal = True
            rec.artifacts = artifacts
            rec.exit_info = {
                "status": "done", "reply_short": "ok", "turns": 1,
                "calls": 0, "attempts": 1, "providers": ["mock"],
            }
        rec.add_event("task_end", {"final_state": "done"})

    def get(self, task_id):
        return self.tasks.get(task_id)

    def cancel(self, task_id):
        rec = self.tasks.get(task_id)
        if rec is None:
            return None
        if rec.terminal:
            return rec.status()
        with rec.lock:
            rec.cancel_requested = True
        rec.cancel_event.set()
        deadline = time.time() + 2.0
        while time.time() < deadline:
            if rec.terminal:
                break
            time.sleep(0.02)
        return rec.status()

    def list_tasks(self, task_group_id=None):
        out = []
        for tid in self.order:
            rec = self.tasks[tid]
            if task_group_id and rec.task_group_id != task_group_id:
                continue
            out.append(rec.status())
        return out

    def task_group(self, group_id):
        states = {"queued": 0, "running": 0, "done": 0, "failed": 0,
                  "cancelled": 0, "timeout": 0}
        ids = []
        for tid in self.order:
            rec = self.tasks[tid]
            if rec.task_group_id == group_id:
                ids.append(tid)
                states[rec.state] = states.get(rec.state, 0) + 1
        if not ids:
            return None
        return {"group_id": group_id, "count": len(ids), "states": states, "tasks": ids}

    def heartbeat(self):
        return {
            "alive": True,
            "pid": _safe_pid(),
            "port": None,  # filled by handler
            "version": DAEMON_VERSION,
            "protocol_version": PROTOCOL_VERSION,
            "queue_len": sum(1 for t in self.order if self.tasks[t].state == "queued"),
            "current_task": next((t for t in self.order if self.tasks[t].state == "running"), None),
            "reconciled_at_startup": {"queued": 0, "running": 0},
            "lease_seconds": LEASE_SECONDS,
            "max_concurrency": self.max_concurrency,
            "running_count": sum(1 for t in self.order
                                 if self.tasks[t].state == "running"),
            "current_tasks": [t for t in self.order
                              if self.tasks[t].state == "running"],
            "capabilities": list(CAPABILITIES),
        }


def make_handler(daemon: MockDaemon, port_holder):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt, *args):
            pass  # silence stdlib's default stderr access log

        def _send_json(self, code, obj):
            body = json.dumps(obj).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _send_error(self, code, message):
            self._send_json(code, {"error": message, "code": ERROR_CODES.get(code, "E_INTERNAL")})

        def _tier(self):
            presented = (self.headers.get(TOKEN_HEADER)
                         or self.headers.get(LEGACY_TOKEN_HEADER))
            for name, value in daemon.tokens.items():
                if presented == value:
                    return name
            return None

        def _auth_ok(self):
            return self._tier() is not None

        def _forbidden(self):
            self._send_error(403, "token tier lacks required scope")

        def _check_version_header(self):
            v = self.headers.get(VERSION_HEADER)
            if v is None:
                qs = parse_qs(urlparse(self.path).query)
                v = (qs.get("protocol_version") or [None])[0]
            if v is None:
                return True
            try:
                major = int(v.split(".")[0])
            except (ValueError, IndexError):
                return True
            return major == 0  # mock only implements major version 0

        def _read_body(self):
            length = int(self.headers.get("Content-Length", "0") or "0")
            if length == 0:
                return {}
            raw = self.rfile.read(length)
            try:
                return json.loads(raw.decode("utf-8"))
            except ValueError:
                return None

        def do_GET(self):
            parsed = urlparse(self.path)
            path = parsed.path
            qs = parse_qs(parsed.query)

            if not self._check_version_header():
                self._send_json(400, {"error": "unsupported protocol major version", "code": "E_VERSION_UNSUPPORTED"})
                return

            if not self._auth_ok():
                self._send_error(401, "missing or invalid token")
                return

            if path == "/api/heartbeat":
                hb = daemon.heartbeat()
                hb["port"] = port_holder[0]
                self._send_json(200, hb)
                return

            if path == "/api/tasks":
                group = (qs.get("task_group_id") or [None])[0]
                tasks = daemon.list_tasks(group)
                self._send_json(200, {"count": len(tasks), "tasks": tasks})
                return

            if path.startswith("/api/task-groups/"):
                gid = path[len("/api/task-groups/"):]
                grp = daemon.task_group(gid)
                if grp is None:
                    self._send_error(404, "unknown or empty task group")
                    return
                self._send_json(200, grp)
                return

            if path.startswith("/api/events/") and path.endswith("/stream"):
                task_id = path[len("/api/events/"):-len("/stream")]
                rec = daemon.get(task_id)
                if rec is None:
                    self._send_error(404, "unknown task")
                    return
                since = int((qs.get("since") or ["0"])[0])
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()
                with rec.lock:
                    pending = [e for e in rec.events if e["seq"] >= since]
                for ev in pending:
                    frame = ("data: %s\n\n" % json.dumps(ev)).encode("utf-8")
                    self.wfile.write(frame)
                self.wfile.write(
                    ("event: task_end\ndata: %s\n\n" % json.dumps({"seq": len(rec.events)})).encode("utf-8")
                )
                return

            if path.startswith("/api/events/"):
                task_id = path[len("/api/events/"):]
                rec = daemon.get(task_id)
                if rec is None:
                    self._send_error(404, "unknown task")
                    return
                since = int((qs.get("since") or ["0"])[0])
                with rec.lock:
                    lines = [json.dumps(e) for e in rec.events if e["seq"] >= since]
                self._send_json(200, {
                    "task_id": task_id, "state": rec.state,
                    "count": len(lines), "events": "\n".join(lines),
                })
                return

            if path.startswith("/api/task/"):
                task_id = path[len("/api/task/"):]
                rec = daemon.get(task_id)
                if rec is None:
                    self._send_error(404, "unknown task")
                    return
                self._send_json(200, rec.status())
                return

            self._send_error(404, "unknown path")

        def do_POST(self):
            parsed = urlparse(self.path)
            path = parsed.path

            if path == "/api/shutdown":
                if not self._auth_ok():
                    self._send_error(401, "missing or invalid token")
                    return
                if self._tier() != "admin":
                    self._forbidden()
                    return
                self._send_json(200, {"ok": True})
                daemon.shutting_down = True
                srv = self.server

                def _stop():
                    srv.shutdown()
                    srv.server_close()
                threading.Thread(target=_stop, daemon=True).start()
                return

            if not self._check_version_header():
                self._send_json(400, {"error": "unsupported protocol major version", "code": "E_VERSION_UNSUPPORTED"})
                return

            if not self._auth_ok():
                self._send_error(401, "missing or invalid token")
                return

            if path == "/api/task":
                if self._tier() == "read":
                    self._forbidden()
                    return
                body = self._read_body()
                if body is None:
                    self._send_error(400, "invalid JSON body")
                    return
                code, resp = daemon.submit(body)
                self._send_json(code, resp)
                return

            self._send_error(404, "unknown path")

        def do_DELETE(self):
            parsed = urlparse(self.path)
            path = parsed.path
            if not self._auth_ok():
                self._send_error(401, "missing or invalid token")
                return
            if path.startswith("/api/task/"):
                if self._tier() == "read":
                    self._forbidden()
                    return
                task_id = path[len("/api/task/"):]
                st = daemon.cancel(task_id)
                if st is None:
                    self._send_error(404, "unknown task")
                    return
                self._send_json(200, st)
                return
            self._send_error(404, "unknown path")

    return Handler


def discovery_document(daemon, port):
    """Discovery document (SPEC 3) incl. token_header (0.2.2, SPEC 4)."""
    now_ms = int(time.time() * 1000)
    return {
        "pid": _safe_pid(), "port": port, "token": daemon.tokens["admin"],
        "tokens": dict(daemon.tokens), "token_header": TOKEN_HEADER,
        "version": DAEMON_VERSION, "protocol_version": PROTOCOL_VERSION,
        "started_ms": now_ms, "last_beat_ms": now_ms,
        "lease_seconds": LEASE_SECONDS, "capabilities": list(CAPABILITIES),
    }


def start_mock_server(token="mock-token-0123456789abcdef", host="127.0.0.1",
                      port=0, discovery_file=None):
    """Starts the mock server in a background thread. Returns (httpd, thread, base_url, token)."""
    daemon = MockDaemon(token)
    port_holder = [None]
    handler_cls = make_handler(daemon, port_holder)
    httpd = ThreadingHTTPServer((host, port), handler_cls)
    port_holder[0] = httpd.server_address[1]
    th = threading.Thread(target=httpd.serve_forever, daemon=True)
    th.start()
    if discovery_file:
        with open(discovery_file, "w", encoding="utf-8") as f:
            json.dump(discovery_document(daemon, port_holder[0]), f)
        try:
            os.chmod(discovery_file, 0o600)
        except OSError:
            pass
    base_url = "http://%s:%d" % (host, port_holder[0])
    return httpd, th, base_url, token


if __name__ == "__main__":
    import sys as _sys
    import argparse as _ap
    _args = _ap.ArgumentParser()
    _args.add_argument("--port", type=int, default=8412)
    _args.add_argument("--discovery-file")
    _a = _args.parse_args()
    _httpd, _th, _base, _tok = start_mock_server(
        port=_a.port, discovery_file=_a.discovery_file)
    print("ctlplane mock server listening on %s (token=%s)" % (_base, _tok))
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        _httpd.shutdown()
