#!/usr/bin/env python3
"""Minimal ctlplane client example (Python stdlib only).

Demonstrates the full submit -> poll/events -> cancel flow against any
ctlplane daemon, including the bundled mock server
(conformance/mock_server.py). No third-party dependencies.

Usage against the mock server:

    python examples/minimal_client.py --use-mock

Usage against a real daemon:

    python examples/minimal_client.py --base-url http://127.0.0.1:8412 \
        --token-file ~/.freehand/daemon.json
"""
import argparse
import json
import sys
import time
import urllib.error
import urllib.request


def call(base, token, header, method, path, body=None, timeout=20):
    url = base.rstrip("/") + path
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    if token:
        for h in ([header] if isinstance(header, str) else header):
            req.add_header(h, token)
    if data is not None:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read().decode("utf-8"))
        except ValueError:
            return e.code, {}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url")
    ap.add_argument("--token")
    ap.add_argument("--token-file")
    ap.add_argument("--header", help="default: token_header from --token-file, "
                    "else dual-send standard+legacy (SPEC 4)")
    ap.add_argument("--use-mock", action="store_true",
                     help="start the bundled mock server in-process instead of "
                          "connecting to --base-url")
    ap.add_argument("--prompt", default="sleep 6")
    args = ap.parse_args(argv)

    mock_httpd = None
    if args.use_mock:
        sys.path.insert(0, __file__.rsplit("/", 1)[0] + "/../conformance") if False else None
        # Avoid sys.path tricks: import by relative file read + exec is done by the
        # test harness; for a normal `python examples/minimal_client.py --use-mock`
        # invocation from the repo root, a plain relative import works fine:
        import importlib
        sys.path.insert(0, "conformance")
        mock = importlib.import_module("mock_server")
        mock_httpd, _th, base_url, token = mock.start_mock_server()
        header = mock.TOKEN_HEADER
        print("[using in-process mock server at %s]" % base_url)
    else:
        base_url = args.base_url
        header = args.header
        token = args.token
        if args.token_file:
            with open(args.token_file, encoding="utf-8") as f:
                doc = json.load(f)
            token = token or doc.get("token")
            header = header or doc.get("token_header")
            if not base_url and doc.get("port"):
                base_url = "http://127.0.0.1:%d" % doc["port"]
        if not header:
            header = ["X-Ctlplane-Token", "X-Freehand-Token"]
        if not base_url or not token:
            print("need --base-url and --token/--token-file, or --use-mock", file=sys.stderr)
            return 4

    try:
        print("1) heartbeat")
        code, hb = call(base_url, token, header, "GET", "/api/heartbeat")
        print("   ->", code, hb.get("protocol_version"), hb.get("capabilities"))

        print("2) submit")
        code, sub = call(base_url, token, header, "POST", "/api/task",
                          {"prompt": args.prompt, "max_seconds": 30})
        print("   ->", code, sub)
        task_id = sub.get("task_id")
        if not task_id:
            return 1

        print("3) poll + events (since cursor)")
        since = 0
        terminal = False
        deadline = time.time() + 15
        while time.time() < deadline and not terminal:
            code, st = call(base_url, token, header, "GET", "/api/task/%s" % task_id)
            terminal = bool(st.get("terminal"))
            code, ev = call(base_url, token, header, "GET",
                             "/api/events/%s?since=%d" % (task_id, since))
            lines = [l for l in (ev.get("events") or "").split("\n") if l]
            for l in lines:
                obj = json.loads(l)
                print("   event seq=%s type=%s" % (obj.get("seq"), obj.get("type")))
                since = max(since, obj.get("seq", 0) + 1)
            if terminal:
                print("   terminal state:", st.get("state"))
                break
            time.sleep(0.5)

        print("4) cancel (idempotent even if already terminal)")
        code, cancel_st = call(base_url, token, header, "DELETE", "/api/task/%s" % task_id)
        print("   ->", code, cancel_st.get("state"))
        return 0
    finally:
        if mock_httpd is not None:
            mock_httpd.shutdown()


if __name__ == "__main__":
    sys.exit(main())
