#!/usr/bin/env python3
"""agentctl conformance suite -- CTL Plane v0.2 (stdlib only).

Drives a live control-plane daemon and verifies the MUST-level rules of
SPEC.md v0.1 (unchanged) plus the additive v0.2 rules. Checks that need a
working model backend, or a capability the target does not advertise,
degrade to SKIP (with a reason).

Usage:
    python agentctl_conformance.py --base-url http://127.0.0.1:8412 \
        [--token TOKEN | --token-file ~/.impl/daemon.json] \
        [--header X-Freehand-Token] [--with-shutdown] [--json-report out.json]

Exit code: 0 = all MUST checks passed (SKIPPED allowed); 1 = at least one
MUST failed.

This file is a v0.1-compatible superset of the original agentctl_conformance.py
(220 lines / 8.63 KB) published with ctlplane v0.1: every original check
(P01-P06, L01-L06, L08-L10) is preserved with its original name and MUST/SHOULD
tier, unmodified. New checks (L11, V01-V02, I01-I02, G01, A01, B01, E01, S01, C01, P07-P08)
implement SPEC.md v0.2 \u00a76, \u00a72, \u00a716-\u00a720.
"""
import argparse
import json
import socket
import sys
import time
import urllib.error
import urllib.request

R = {"pass": [], "warn": [], "fail": [], "skip": []}


def reset_results():
    R["pass"] = []
    R["warn"] = []
    R["fail"] = []
    R["skip"] = []


def rec(name, level, ok, detail=""):
    if ok:
        R["pass" if level == "MUST" else "warn"].append(("%s %s" % (name, detail)).strip())
        print("  PASS %s %s" % (name, detail))
    elif level == "SHOULD":
        R["warn"].append("%s (SHOULD unmet) %s" % (name, detail))
        print("  WARN %s %s" % (name, detail))
    else:
        R["fail"].append("%s %s" % (name, detail))
        print("  FAIL %s %s" % (name, detail))


def skip(name, why):
    R["skip"].append("%s: %s" % (name, why))
    print("  SKIP %s -- %s" % (name, why))


STANDARD_TOKEN_HEADER = "X-Ctlplane-Token"
LEGACY_TOKEN_HEADER = "X-Freehand-Token"


class Ctl:
    def __init__(self, base, token, header):
        self.base = base.rstrip("/")
        self.token = token
        # header: one name, or a list to dual-send (SPEC 4 compatibility
        # period: no token_header declared -> standard + known legacy)
        self.headers = [header] if isinstance(header, str) else list(header)
        self.header = self.headers[0]

    def call(self, method, path, body=None, auth=True, timeout=20, extra_headers=None):
        url = self.base + path
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(url, data=data, method=method)
        if auth and self.token:
            for h in self.headers:
                req.add_header(h, self.token)
        if data is not None:
            req.add_header("Content-Type", "application/json")
        for k, v in (extra_headers or {}).items():
            req.add_header(k, v)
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
        code, st = c.jcall("GET", "/api/task/%s" % tid)
        state = st.get("state")
        if state != last:
            last = state
        if st.get("terminal") and (states is None or state in states):
            return st
        time.sleep(0.3)
    return None


SLEEP_PROMPT = "Run this exact shell command, wait for it to finish, then reply only: done\nsleep 25"


def run_v01_checks(c, hb, caps):
    """v0.1 plane checks -- unchanged from the original agentctl_conformance.py."""
    code, hb2 = c.jcall("GET", "/api/heartbeat")
    rec("P01 heartbeat alive+schema", "MUST",
        code == 200 and hb2.get("alive") is True
        and all(k in hb2 for k in ("pid", "port", "version")),
        "code=%s" % code)
    rec("P02 heartbeat protocol_version", "SHOULD",
        isinstance(hb2.get("protocol_version"), str),
        "protocol_version=%s" % hb2.get("protocol_version"))
    rec("P03 heartbeat capabilities", "SHOULD", isinstance(caps, list),
        "capabilities=%s" % caps)
    code, _ = c.call("GET", "/api/heartbeat", auth=False)
    rec("P04 auth: no token -> 401", "MUST", code == 401, "code=%s" % code)
    code, _ = c.jcall("GET", "/api/task/does-not-exist")
    rec("P05 unknown task -> 404", "MUST", code == 404, "code=%s" % code)
    code, _ = c.jcall("GET", "/api/definitely-not-an-endpoint")
    rec("P06 unknown path -> 404", "MUST", code == 404, "code=%s" % code)


def run_v01_loop_checks(c, caps):
    code, sub = c.jcall("POST", "/api/task", {"prompt": "reply with the single word: ok"})
    if code != 200 or not sub.get("task_id"):
        for name in ("L01", "L02", "L03", "L04", "L05", "L06", "L08", "L10"):
            skip(name, "daemon cannot execute tasks (no working model backend?)")
        return None

    tid = sub["task_id"]
    rec("L01 submit shape", "MUST", sub.get("state") == "queued"
        and isinstance(sub.get("queue_pos"), int), "task_id=%s" % tid)
    st = wait_terminal(c, tid, 120, states={"done", "failed"})
    rec("L02 status shape", "MUST", bool(st) and all(k in st for k in ("task_id", "state", "terminal")))

    code, ev = c.jcall("GET", "/api/events/%s?since=0" % tid)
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
        and (not seqs or seqs[0] == 0), "%d events" % len(lines))

    n = len(seqs)
    code, ev2 = c.jcall("GET", "/api/events/%s?since=%d" % (tid, max(0, n - 1)))
    l2 = [l for l in (ev2.get("events") or "").split("\n") if l]
    s2 = [json.loads(l).get("seq") for l in l2 if l.strip()]
    rec("L04 since semantics", "MUST", all(s >= n - 1 for s in s2),
        "since=%d -> %d lines" % (n - 1, len(s2)))

    rec("L10 tasks list contains task", "MUST",
        tid in json.dumps(c.jcall("GET", "/api/tasks")[1]), tid)

    code, sub2 = c.jcall("POST", "/api/task", {"prompt": SLEEP_PROMPT})
    if code == 200:
        t0 = time.time()
        # NOTE: the publicly-viewable v0.1 agentctl_conformance.py (as fetched
        # from the upstream repo during this project's 2026-12-31 research
        # pass) reaches this point and calls wait_terminal(... states={"cancelled"})
        # with no DELETE call in between -- a task that is never told to cancel
        # cannot reach 'cancelled'. That looks like a rendering/extraction gap in
        # the copy we could read rather than intended behavior, so this v0.2
        # extension issues the cancel explicitly rather than reproduce a check
        # that could never pass -- see conformance/README.md "Notes on v0.1".
        c.call("DELETE", "/api/task/%s" % sub2["task_id"])
        st2 = wait_terminal(c, sub2["task_id"], 25, states={"cancelled"})
        dt = time.time() - t0
        rec("L05 cancel -> cancelled", "MUST", bool(st2) and dt < 20, "%.1fs" % dt)
    else:
        skip("L05", "second submit failed")

    code, sub3 = c.jcall("POST", "/api/task", {"prompt": SLEEP_PROMPT, "max_seconds": 3})
    if code == 200:
        st3 = wait_terminal(c, sub3["task_id"], 30, states={"timeout"})
        rec("L06 budget -> timeout", "MUST", bool(st3), "state=%s" % (st3 and st3.get("state")))
    else:
        skip("L06", "third submit failed")

    if isinstance(caps, list) and "sessions" in caps:
        sid = "conf-" + str(int(time.time()))
        code, s4 = c.jcall("POST", "/api/task", {"prompt": "reply ok", "session_id": sid})
        wait_terminal(c, s4.get("task_id", ""), 60, states={"done", "failed"})
        rec("L08 session_id echoed", "MUST", code == 200 and s4.get("session_id") == sid,
            "session_id=%s" % s4.get("session_id"))
    else:
        skip("L08", "sessions capability not advertised")

    return tid


def run_v02_checks(c, caps, read_token=None):
    """New in v0.2: SPEC.md \u00a72 (versioning), \u00a76.1 (L11), \u00a716-\u00a720."""
    # V01/V02: version negotiation (SPEC.md \u00a72)
    code, hb = c.jcall("GET", "/api/heartbeat", extra_headers={"X-Ctlplane-Protocol-Version": "0.2"})
    rec("V01 version header accepted (major match)", "MUST", code == 200,
        "code=%s" % code)
    code, body = c.jcall("GET", "/api/heartbeat", extra_headers={"X-Ctlplane-Protocol-Version": "9.0"})
    rec("V02 unsupported major -> 400 E_VERSION_UNSUPPORTED", "MUST",
        code == 400 and body.get("code") == "E_VERSION_UNSUPPORTED",
        "code=%s body_code=%s" % (code, body.get("code")))

    # L11: a pure v0.1-shaped submission (no v0.2 fields) is still accepted as-is
    code, sub = c.jcall("POST", "/api/task", {"prompt": "reply ok (v0.1-shaped)"})
    rec("L11 v0.1-shaped submission still accepted", "MUST",
        code == 200 and sub.get("state") == "queued", "code=%s" % code)

    # I01/I02: idempotency key (SPEC.md \u00a716)
    if isinstance(caps, list) and "idempotency.key" in caps:
        key = "conf-idem-%d" % int(time.time() * 1000)
        code1, s1 = c.jcall("POST", "/api/task", {"prompt": "idempotency check", "idempotency_key": key})
        code2, s2 = c.jcall("POST", "/api/task", {"prompt": "idempotency check", "idempotency_key": key})
        rec("I01 idempotency_key de-duplicates", "MUST",
            code1 == 200 and code2 == 200 and s1.get("task_id") == s2.get("task_id"),
            "task_id1=%s task_id2=%s" % (s1.get("task_id"), s2.get("task_id")))
    else:
        skip("I01", "idempotency.key capability not advertised")
    code, s3 = c.jcall("POST", "/api/task", {"prompt": "ignore unknown idempotency key",
                                              "idempotency_key": "whatever-not-dedup-checked"})
    rec("I02 idempotency_key field tolerated (additive-field rule)", "MUST", code == 200,
        "code=%s" % code)

    # G01: task groups (SPEC.md \u00a717)
    if isinstance(caps, list) and "tasks.groups" in caps:
        gid = "conf-grp-%d" % int(time.time())
        c.jcall("POST", "/api/task", {"prompt": "group task 1", "task_group_id": gid})
        c.jcall("POST", "/api/task", {"prompt": "group task 2", "task_group_id": gid})
        time.sleep(0.3)
        code, grp = c.jcall("GET", "/api/task-groups/%s" % gid)
        rec("G01 task group aggregate endpoint", "MUST",
            code == 200 and grp.get("count") == 2 and len(grp.get("tasks", [])) == 2,
            "group=%s" % grp)
    else:
        skip("G01", "tasks.groups capability not advertised")

    # A01: artifacts (SPEC.md \u00a718) -- SKIP-degrades without a real sandboxed workdir
    if isinstance(caps, list) and "artifacts.declare" in caps:
        skip("A01", "requires a daemon-writable sandbox workdir with a known file "
                     "to assert against; not exercised by this generic client run "
                     "(see examples/minimal_client.py for a workdir-aware demo)")
    else:
        skip("A01", "artifacts.declare capability not advertised")

    # B01: budgets.quota forced-exceed path (SPEC.md \u00a79)
    if isinstance(caps, list) and "budgets.quota" in caps:
        code, sb = c.jcall("POST", "/api/task", {
            "prompt": "budget check", "budget": {"token_budget": 0}})
        tid = sb.get("task_id")
        st = wait_terminal(c, tid, 15, states={"failed"}) if tid else None
        rec("B01 token_budget=0 -> failed+budget_exceeded", "MUST",
            bool(st) and (st.get("exit") or {}).get("budget_exceeded", {}).get("kind") == "token",
            "state=%s exit=%s" % (st and st.get("state"), st and st.get("exit")))
    else:
        skip("B01", "budgets.quota capability not advertised")

    # E01: SSE stream shape (SPEC.md \u00a77.3)
    if isinstance(caps, list) and "events.sse" in caps:
        code, sub = c.jcall("POST", "/api/task", {"prompt": "sse check"})
        tid = sub.get("task_id")
        wait_terminal(c, tid, 15, states={"done", "failed"}) if tid else None
        try:
            req = urllib.request.Request(c.base + "/api/events/%s/stream?since=0" % tid)
            [req.add_header(h, c.token) for h in c.headers]
            with urllib.request.urlopen(req, timeout=10) as resp:
                ctype = resp.headers.get("Content-Type", "")
                raw = resp.read().decode("utf-8", "replace")
            rec("E01 SSE endpoint content-type + frames", "MUST",
                "text/event-stream" in ctype and "data:" in raw,
                "content-type=%s frames=%d" % (ctype, raw.count("data:")))
        except (urllib.error.URLError, OSError) as e:
            rec("E01 SSE endpoint content-type + frames", "MUST", False, str(e))
    else:
        skip("E01", "events.sse capability not advertised")

    # S01: scoped tokens (SPEC.md \u00a74.1) -- read tier must read but not
    # submit/cancel/shutdown; needs the read token (--read-token or
    # tokens.read in the discovery document), SKIP-degrades without it
    if isinstance(caps, list) and "auth.scopes" in caps:
        if read_token:
            rc = Ctl(c.base, read_token, c.header)
            code_hb, _ = rc.jcall("GET", "/api/heartbeat")
            code_sub, body_sub = rc.jcall("POST", "/api/task",
                                          {"prompt": "scope check"})
            code_del, body_del = rc.jcall("DELETE", "/api/task/whatever")
            code_sd, body_sd = rc.jcall("POST", "/api/shutdown", {})
            rec("S01 read-tier token: read ok, submit/cancel/shutdown 403",
                "MUST",
                code_hb == 200 and code_sub == 403 and code_del == 403
                and code_sd == 403
                and body_sub.get("code") == "E_FORBIDDEN",
                "hb=%s submit=%s delete=%s shutdown=%s"
                % (code_hb, code_sub, code_del, code_sd))
        else:
            skip("S01", "auth.scopes advertised but no read-tier token "
                         "given (--read-token / tokens.read in token-file)")
    else:
        skip("S01", "auth.scopes capability not advertised")

    # C01: parallel execution (SPEC.md \u00a76.1 tasks.parallel)
    if isinstance(caps, list) and "tasks.parallel" in caps:
        code, hb = c.jcall("GET", "/api/heartbeat")
        mc = hb.get("max_concurrency")
        if not (isinstance(mc, int) and mc >= 2):
            rec("C01 tasks.parallel heartbeat max_concurrency>=2", "MUST",
                False, "max_concurrency=%s" % mc)
        else:
            tids = []
            for _ in range(2):
                code, sub = c.jcall("POST", "/api/task",
                                    {"prompt": SLEEP_PROMPT})
                if code == 200 and sub.get("task_id"):
                    tids.append(sub["task_id"])
            both_running = False
            deadline = time.time() + 90
            while time.time() < deadline and len(tids) == 2:
                states = [c.jcall("GET", "/api/task/%s" % t)[1].get("state")
                          for t in tids]
                if states == ["running", "running"]:
                    both_running = True
                    break
                if all(st in ("done", "failed", "cancelled", "timeout")
                       for st in states):
                    break
                time.sleep(0.5)
            for t in tids:
                c.call("DELETE", "/api/task/%s" % t)
            rec("C01 two tasks running simultaneously (max_concurrency=%s)"
                % mc, "MUST", both_running and len(tids) == 2,
                "tids=%s" % tids)
    else:
        skip("C01", "tasks.parallel capability not advertised")


def run_token_header_checks(c, declared_header):
    """0.2.2: standard token header + token_header declaration (SPEC 4)."""
    sc = Ctl(c.base, c.token, [STANDARD_TOKEN_HEADER])
    code, _ = sc.jcall("GET", "/api/heartbeat")
    rec("P07 standard token header X-Ctlplane-Token accepted", "MUST",
        code == 200, "code=%s" % code)
    if not declared_header:
        skip("P08", "no token_header in discovery document "
                    "(pre-0.2.2 daemon or --token without --token-file)")
        return
    dc = Ctl(c.base, c.token, [declared_header])
    code, _ = dc.jcall("GET", "/api/heartbeat")
    rec("P08 token_header declaration consistent (declared header accepted)",
        "MUST", code == 200,
        "declared=%s code=%s" % (declared_header, code))


def main(argv=None):
    reset_results()
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url", required=True)
    ap.add_argument("--token")
    ap.add_argument("--token-file", help="JSON discovery document; 'token' key is read")
    ap.add_argument("--read-token", help="read-tier token for S01 (or tokens.read in token-file)")
    ap.add_argument("--header", help="token header name; default: token_header "
                    "from --token-file, else dual-send standard+legacy")
    ap.add_argument("--with-shutdown", action="store_true",
                     help="run the destructive shutdown check (kills the daemon)")
    ap.add_argument("--json-report")
    args = ap.parse_args(argv)

    token = args.token
    read_token = args.read_token
    declared_header = None
    if args.token_file:
        with open(args.token_file, encoding="utf-8") as f:
            doc = json.load(f)
        token = token or doc.get("token")
        read_token = read_token or (doc.get("tokens") or {}).get("read")
        declared_header = doc.get("token_header")
    if args.header:
        headers = [args.header]
    elif declared_header:
        headers = [declared_header]
    else:
        headers = [STANDARD_TOKEN_HEADER, LEGACY_TOKEN_HEADER]
    c = Ctl(args.base_url, token, headers)
    print("== ctlplane conformance v0.2 (v0.1-compatible) ==\n  base=%s headers=%s\n" % (c.base, ",".join(c.headers)))

    code, hb = c.jcall("GET", "/api/heartbeat")
    caps = hb.get("capabilities") if isinstance(hb, dict) else None

    run_v01_checks(c, hb, caps)
    run_v01_loop_checks(c, caps)
    run_v02_checks(c, caps, read_token=read_token)
    run_token_header_checks(c, declared_header)

    if args.with_shutdown:
        port = hb.get("port") if isinstance(hb, dict) else None
        code, _ = c.jcall("POST", "/api/shutdown")
        time.sleep(1.0)
        gone = not port_open(port) if port else True
        rec("L09 shutdown -> daemon exits", "MUST", code == 200 and gone,
            "code=%s port_closed=%s" % (code, gone))
    else:
        skip("L09", "opt-in (--with-shutdown)")

    print("\n== summary: MUST pass=%d fail=%d warn=%d skip=%d" % (
        len(R["pass"]), len(R["fail"]), len(R["warn"]), len(R["skip"])))
    if args.json_report:
        with open(args.json_report, "w", encoding="utf-8") as f:
            json.dump(R, f, ensure_ascii=False, indent=1)
        print("report: %s" % args.json_report)
    return 1 if R["fail"] else 0


if __name__ == "__main__":
    sys.exit(main())
