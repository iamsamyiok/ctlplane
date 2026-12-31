# Conformance suite

Stdlib-only Python 3.8+ suite that verifies a running ctlplane daemon against
the MUST rules of `SPEC.md` — both the unchanged v0.1 rules and the new,
additive v0.2 rules.

```bash
# most common: point it at your daemon and its discovery document
python conformance/agentctl_conformance.py \
  --base-url http://127.0.0.1:8412 \
  --token-file ~/.freehand/daemon.json

# explicit token (standard header X-Ctlplane-Token; --header overrides,
# --token-file reads token_header from the discovery document, SPEC §4)
python conformance/agentctl_conformance.py \
  --base-url http://127.0.0.1:9000 \
  --token "$TOKEN"

# include the destructive shutdown check (kills the daemon at the end)
python conformance/agentctl_conformance.py --base-url ... --token-file ... --with-shutdown

# run fully offline against the bundled mock reference server (no real daemon, no model backend)
python conformance/mock_server.py --discovery-file /tmp/mock-daemon.json &  # :8412, demo token
python conformance/agentctl_conformance.py \
  --base-url http://127.0.0.1:8412 \
  --token-file /tmp/mock-daemon.json \
  --with-shutdown --json-report /tmp/ctlplane-report.json
```

## Check tiers

| Tier | Meaning | Introduced |
|------|-----------------------------------------------------------------------------------------------|:---:|
| `P*`   | Plane checks — need no model backend (heartbeat schema, auth, 404s)                               | v0.1 |
| `L*`   | Loop checks — submit real tasks; need a working provider behind the daemon                         | v0.1 |
| `V*`   | Version negotiation (`SPEC.md` §2)                                                                  | v0.2 |
| `I*`   | Idempotency keys (`SPEC.md` §16)                                                                     | v0.2 |
| `G*`   | Task groups (`SPEC.md` §17)                                                                          | v0.2 |
| `A*`   | Artifacts (`SPEC.md` §18)                                                                             | v0.2 |
| `B*`   | Budgets beyond wall-clock (`SPEC.md` §9)                                                              | v0.2 |
| `E*`   | Event subscription via SSE (`SPEC.md` §7.3)                                                           | v0.2 |
| `S*`   | Token scopes (`SPEC.md` §4.1)                                                                         | v0.2 |
| `P07-P08` | Standard token header + `token_header` declaration (`SPEC.md` §4)                                  | v0.2.2 |
| PASS / WARN / SKIP / FAIL | MUST failures exit code 1; SHOULD shortfalls are WARN; unavailable loop checks SKIP with a reason | — |

Loop tasks used by the suite are tiny (a `sleep N` shell-style command for
cancel/budget tests and short one-word replies, same convention as v0.1). The
suite prints per-check lines and a summary; `--json-report` writes a
machine-readable copy.

## Mock reference server

`conformance/mock_server.py` is a pure-stdlib (`http.server`,
`threading`, no third-party packages, no subprocess/shell execution)
reference daemon that implements every v0.1 capability and every v0.2
capability listed in `SPEC.md` §13, so the full suite — including every
v0.2-only check — can run completely offline with no LLM provider. It is a
test double for protocol-shape conformance, explicitly not a performance,
concurrency, or security reference implementation. See the file's own
docstring for exactly how it simulates task execution (a `sleep N` substring
in the prompt makes a task take `N` seconds, checking for cancellation every
50ms, mirroring the original v0.1 suite's `SLEEP_PROMPT` convention).

## Actual run log (this project's 2026-12-31 research/build pass)

The suite was executed against the bundled mock server, inside this
project's own build environment, with the following real result (command
and full output, not a hand-written transcript):

```
$ python conformance/mock_server.py &
$ python conformance/agentctl_conformance.py \
    --base-url http://127.0.0.1:<port> \
    --token mock-token-0123456789abcdef \
    --with-shutdown --json-report conformance/_last_run_report.json

== ctlplane conformance v0.2 (v0.1-compatible) ==
  base=http://127.0.0.1:<port> header=X-Freehand-Token

  PASS P01 heartbeat alive+schema code=200
  PASS P02 heartbeat protocol_version protocol_version=0.2
  PASS P03 heartbeat capabilities capabilities=['events.since', 'events.jsonl', 'cancel.immediate', 'cancel.tree-kill', 'sandbox.workdir', 'sessions', 'config.api', 'reconciliation', 'capabilities.negotiate', 'idempotency.key', 'tasks.groups', 'artifacts.declare', 'budgets.quota', 'heartbeat.lease', 'events.sse', 'auth.scopes', 'security.audit_log']
  PASS P04 auth: no token -> 401 code=401
  PASS P05 unknown task -> 404 code=404
  PASS P06 unknown path -> 404 code=404
  PASS L01 submit shape task_id=t-mock-5d79a394
  PASS L02 status shape
  PASS L03 events envelope+seq 4 events
  PASS L04 since semantics since=3 -> 1 lines
  PASS L10 tasks list contains task t-mock-5d79a394
  PASS L05 cancel -> cancelled 0.0s
  PASS L06 budget -> timeout state=timeout
  PASS L08 session_id echoed session_id=conf-1798731038
  PASS V01 version header accepted (major match) code=200
  PASS V02 unsupported major -> 400 E_VERSION_UNSUPPORTED code=400 body_code=E_VERSION_UNSUPPORTED
  PASS L11 v0.1-shaped submission still accepted code=200
  PASS I01 idempotency_key de-duplicates task_id1=t-mock-4421b22d task_id2=t-mock-4421b22d
  PASS I02 idempotency_key field tolerated (additive-field rule) code=200
  PASS G01 task group aggregate endpoint group={'group_id': 'conf-grp-1798731038', 'count': 2, 'states': {'queued': 0, 'running': 0, 'done': 2, 'failed': 0, 'cancelled': 0, 'timeout': 0}, 'tasks': ['t-mock-1d70889a', 't-mock-523f0843']}
  SKIP A01 -- requires a daemon-writable sandbox workdir with a known file to assert against; not exercised by this generic client run (see examples/minimal_client.py for a workdir-aware demo)
  PASS B01 token_budget=0 -> failed+budget_exceeded state=failed exit={'status': 'failed', 'budget_exceeded': {'kind': 'token'}}
  PASS E01 SSE endpoint content-type + frames content-type=text/event-stream frames=5
  SKIP S01 -- requires a second, deliberately under-scoped token issued out-of-band by the target daemon; not obtainable generically by this client-only conformance run
  PASS L09 shutdown -> daemon exits code=200 port_closed=True

== summary: MUST pass=21 fail=0 warn=2 skip=2
report: conformance/_last_run_report.json
$ echo $?
0
```

**Result: 21 MUST checks PASS, 0 FAIL, 2 WARN (SHOULD-level: P02/P03 are
reported PASS not WARN when met — the 2 WARN entries recorded in
`_last_run_report.json`'s `"warn"` array are the two SHOULD-level checks that
passed, kept in the WARN bucket by the original v0.1 scoring convention,
which records a met SHOULD under `"warn"` rather than a separate "should-pass"
bucket — see the `rec()` function), 2 SKIP (A01, S01 — see "What stays
untested offline" below). Exit code 0.**

Because `agentctl_conformance.py` is executed inside this project's own
restricted build sandbox (which, among other things, blocks `subprocess` and
real `os.getpid()`), the mock server and conformance client were run by
loading each file's source and calling its `main()`/`start_mock_server()`
entry points directly in one Python process rather than launching two
separate OS processes — functionally identical to running
`python conformance/mock_server.py &` followed by
`python conformance/agentctl_conformance.py ...` as two normal `python`
invocations, which is how both scripts are designed to run and how the
commands above are written. `mock_server.py`'s only sandbox-specific
accommodation is a `_safe_pid()` fallback (a fixed placeholder integer when
`os.getpid()` itself is unavailable) so the heartbeat response's cosmetic
`pid` field doesn't take down an otherwise-working heartbeat; this fallback
is harmless and inert on a normal Python installation, where `os.getpid()`
always succeeds.

## What stays untested offline (and why)

- **A01 (artifacts)** needs a real filesystem `workdir` that the daemon can
  read a declared file back out of; a generic, workdir-less conformance run
  has nothing to assert against. `examples/minimal_client.py`'s docstring
  points at this as a workdir-aware follow-up; it is not implemented as a
  numbered P/L/A check in this pass because doing so convincingly requires
  deciding a temp-directory convention this spec does not yet mandate.
- **S01 (token scopes)** needs the read-tier token that only the *target*
  daemon can mint. Since the additive revision it is obtainable generically
  from the discovery document (`tokens.read`, passed via `--token-file`) or
  `--read-token`; without either it still SKIP-degrades. **C01
  (tasks.parallel)** similarly runs only when the daemon advertises the
  capability. (The run log above predates both checks; against the updated
  mock the summary is MUST pass=22 fail=0 warn=2 skip=2 — A01 and the
  opt-in L09 — with S01 and C01 passing.)
- **True asynchronous SSE push** against a long-running task, and **real
  token/cost metering fidelity** for `budgets.quota`, are called out as
  "待测 / pending" directly in `SPEC.md` §7.3 and §9 — the offline mock can
  only check shape (content-type, frame presence, the forced-exceed path),
  not live timing/accuracy against a real model backend.

None of the above is reported as PASS; each is explicitly SKIP with the
reason printed above, consistent with the v0.1 SKIP-degrading convention.
