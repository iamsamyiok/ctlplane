#!/usr/bin/env python3
"""agentctl conformance suite — CTL Plane v0.1 (stdlib only).

Drives a live control-plane daemon and verifies the MUST-level rules of SPEC.md.
Checks that need a working model backend degrade to SKIP (with a reason) when the
daemon cannot execute tasks.

Usage:
  python agentctl_conformance.py --base-url http://127.0.0.1:8412 \
      [--token TOKEN | --token-file ~/.impl/daemon.json] \
      [--header X-Freehand-Token] [--with-shutdown] [--json-report out.json]

Exit code: 0 = all MUST checks passed (SKIPPED allowed); 1 = at least one MUST failed.
"""
import argparse
import json
import socket
import sys
import time
import urllib.error
import urllib.request

R = {"pass": [], "warn": [], "fail": [], "skip": []}


def rec(name, level, ok, detail=""):
    if ok:
        R["pass"].append(f"{name} {detail}".strip())
        print(f"  PASS {name} {detail}")
    elif level == "SHOULD":
        R["warn"].append(f"{name} (SHOULD unmet) {detail}")
        print(f"  WARN {name} {detail}")
    else:
        R["fail"].append(f"{name} {detail}")
        print(f"  FAIL {name} {detail}")


def skip(name, why):
    R["skip"].append(f"{name}: {why}")
    print(f"  SKIP {name} — {why}")


class Ctl:
    def __init__(self, base, token, header):
        self.base = base.rstrip("/")
        self.token = token
        self.header = header

    def call(self, method, path, body=None, auth=True, timeout=20):
        url = self.base + path
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(url, data=data, method=method)
        if auth and self.token:
            req.add_header(self.header, self.token)
        if data is not None:
            req.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.status, r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode("utf-8", "replace")
        except (urllib.error.URLError, OSError) as e:
            return None, str(e)

    def jcall(self, method, path, body=None, **kw):
        code, text = self.call(method, path, body, **kw)
        try:
            return code, json.loads(text)
        except (ValueError, TypeError):
            return code, {"_raw": text[:400]}


def port_open(p, timeout=1.0):
    s = socket.socket()
    s.settimeout(timeout)
    try:
        s.connect(("127.0.0.1", p))
        return True
    except OSError:
        return False
    finally:
        s.close()


def wait_terminal(c, tid, timeout, states=None):
    deadline = time.time() + timeout
    last = None
    while time.time() < deadline:
        code, st = c.jcall("GET", f"/api/task/{tid}")
        state = st.get("state")
        if state != last:
            last = state
        if st.get("terminal") and (states is None or state in states):
            return st
        time.sleep(1.5)
    return None


SLEEP_PROMPT = "Run this exact shell command, wait for it to finish, then reply only: done\nsleep 25"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url", required=True)
    ap.add_argument("--token")
    ap.add_argument("--token-file", help="JSON discovery document; 'token' key is read")
    ap.add_argument("--header", default="X-Freehand-Token")
    ap.add_argument("--with-shutdown", action="store_true",
                    help="run the destructive shutdown check (kills the daemon)")
    ap.add_argument("--json-report")
    args = ap.parse_args()

    token = args.token
    if not token and args.token_file:
        with open(args.token_file, encoding="utf-8") as f:
            token = json.load(f).get("token")
    c = Ctl(args.base_url, token, args.header)

    print(f"== ctlplane conformance v0.1 ==\n  base={c.base} header={c.header}\n")

    # ---- plane checks (no model needed) ----
    code, hb = c.jcall("GET", "/api/heartbeat")
    rec("P01 heartbeat alive+schema", "MUST", code == 200 and hb.get("alive") is True
        and all(k in hb for k in ("pid", "port", "version")),
        f"code={code}")
    rec("P02 heartbeat protocol_version", "SHOULD", isinstance(hb.get("protocol_version"), str),
        f"protocol_version={hb.get('protocol_version')}")
    caps = hb.get("capabilities")
    rec("P03 heartbeat capabilities", "SHOULD", isinstance(caps, list),
        f"capabilities={caps}")
    code, _ = c.call("GET", "/api/heartbeat", auth=False)
    rec("P04 auth: no token → 401", "MUST", code == 401, f"code={code}")
    code, _ = c.jcall("GET", "/api/task/does-not-exist")
    rec("P05 unknown task → 404", "MUST", code == 404, f"code={code}")
    code, _ = c.jcall("GET", "/api/definitely-not-an-endpoint")
    rec("P06 unknown path → 404", "MUST", code == 404, f"code={code}")

    # ---- loop checks (need a working model backend) ----
    code, sub = c.jcall("POST", "/api/task", {"prompt": "reply with the single word: ok"})
    if code != 200 or not sub.get("task_id"):
        for name in ("L01", "L02", "L03", "L04", "L05", "L06", "L08", "L10"):
            skip(name, "daemon cannot execute tasks (no working model backend?)")
    else:
        tid = sub["task_id"]
        rec("L01 submit shape", "MUST", sub.get("state") == "queued"
            and isinstance(sub.get("queue_pos"), int), f"task_id={tid}")
        st = wait_terminal(c, tid, 120, states={"done", "failed"})
        rec("L02 status shape", "MUST", bool(st) and all(k in st for k in ("task_id", "state", "terminal")))
        code, ev = c.jcall("GET", f"/api/events/{tid}?since=0")
        lines = [l for l in (ev.get("events") or "").split("\n") if l]
        seqs, env_ok = [], True
        for l in lines:
            try:
                e = json.loads(l)
                seqs.append(e.get("seq"))
                if not all(k in e for k in ("seq", "ts", "type")):
                    env_ok = False
            except ValueError:
                env_ok = False
        rec("L03 events envelope+seq", "MUST", env_ok and seqs == sorted(seqs)
            and (not seqs or seqs[0] == 0), f"{len(lines)} events")
        n = len(seqs)
        code, ev2 = c.jcall("GET", f"/api/events/{tid}?since={max(0, n - 1)}")
        l2 = [l for l in (ev2.get("events") or "").split("\n") if l]
        s2 = [json.loads(l).get("seq") for l in l2 if l.strip()]
        rec("L04 since semantics", "MUST", all(s >= n - 1 for s in s2),
            f"since={n-1} → {len(s2)} lines")
        rec("L10 tasks list contains task", "MUST",
            tid in json.dumps(c.jcall("GET", "/api/tasks")[1]), f"{tid}")

        # cancel (SPEC §8: DELETE /api/task/{id} must answer ≤1s and reach `cancelled` ≤10s)
        code, sub2 = c.jcall("POST", "/api/task", {"prompt": SLEEP_PROMPT})
        if code == 200:
            tid2 = sub2["task_id"]
            t0 = time.time()
            # 等 daemon 认领(running/queued 均可取消)
            while time.time() - t0 < 30:
                _, st_now = c.jcall("GET", f"/api/task/{tid2}")
                if st_now.get("state") in ("running", "queued"):
                    break
                time.sleep(1)
            code_d, resp_d = c.jcall("DELETE", f"/api/task/{tid2}")
            dt_call = time.time() - t0
            st2 = wait_terminal(c, tid2, 12, states={"cancelled"})
            dt_total = time.time() - t0
            rec("L05 cancel → cancelled", "MUST", code_d == 200 and bool(st2)
                and dt_call <= 1.0 and dt_total <= 12.0,
                f"delete={dt_call:.2f}s total={dt_total:.1f}s code={code_d}")
        else:
            skip("L05", "second submit failed")

        # budget → timeout
        code, sub3 = c.jcall("POST", "/api/task", {"prompt": SLEEP_PROMPT, "max_seconds": 3})
        if code == 200:
            st3 = wait_terminal(c, sub3["task_id"], 30, states={"timeout"})
            rec("L06 budget → timeout", "MUST", bool(st3), f"state={st3 and st3.get('state')}")
        else:
            skip("L06", "third submit failed")

        # sessions capability
        if isinstance(caps, list) and "sessions" in caps:
            sid = "conf-" + str(int(time.time()))
            code, s4 = c.jcall("POST", "/api/task", {"prompt": "reply ok", "session_id": sid})
            wait_terminal(c, s4.get("task_id", ""), 60, states={"done", "failed"})
            rec("L08 session_id echoed", "MUST", code == 200 and s4.get("session_id") == sid,
                f"session_id={s4.get('session_id')}")
        else:
            skip("L08", "sessions capability not advertised")

    # ---- destructive shutdown (opt-in) ----
    if args.with_shutdown:
        port = hb.get("port")
        code, _ = c.jcall("POST", "/api/shutdown")
        time.sleep(3)
        gone = not port_open(port) if port else True
        rec("L09 shutdown → daemon exits", "MUST", code == 200 and gone,
            f"code={code} port_closed={gone}")
    else:
        skip("L09", "opt-in (--with-shutdown)")

    print(f"\n== summary: MUST pass={len([x for x in R['pass']])} "
          f"fail={len(R['fail'])} warn={len(R['warn'])} skip={len(R['skip'])}")
    if args.json_report:
        with open(args.json_report, "w", encoding="utf-8") as f:
            json.dump(R, f, ensure_ascii=False, indent=1)
        print(f"report: {args.json_report}")
    sys.exit(1 if R["fail"] else 0)


if __name__ == "__main__":
    main()
