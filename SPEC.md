# CTL Plane — Machine-First Control Plane Protocol for Local Agent Harnesses

Version 0.1.0 · 2026-12-30 · Status: Draft

## 0. Abstract

CTL Plane (`ctlplane`) is a minimal, machine-first HTTP contract between a **local agent
daemon** (a long-lived process that executes agent tasks) and its **clients** (other agents,
scripts, GUIs). It standardizes the plumbing every serious agent harness eventually needs and
every harness today improvises differently:

- task submission with queue position, per-task wall-clock budget and sandboxed working directory
- status polling with an explicit terminal-state machine
- an append-only, redacted event stream with monotonic sequence numbers
- immediate cancellation that kills the whole process tree
- crash-safe semantics: orphaned tasks are finalized on restart, never silently re-run
- a stable CLI exit-code contract and a single-JSON stdout rule

**Design axiom:** *if a human won't read it, the machine must parse it.* Human-facing output
(progress bars, prose, ANSI) belongs to UIs; the control plane speaks only in numbers,
enums and JSON.

**Non-goals:** CTL Plane does not stream LLM tokens, does not define a tool-calling layer
(that is [MCP](https://modelcontextprotocol.io)'s job), and is not a remote/public API —
it is strictly a loopback control surface.

## 1. Terminology

| Term | Meaning |
|---|---|
| **Daemon** | The long-lived process that accepts tasks and runs them serially |
| **Client** | Any process that drives the daemon (CLI `ctl`, another agent, a web GUI adapter) |
| **Task** | One unit of work: a prompt plus optional execution constraints |
| **Session** | (Optional) a named conversation that tasks may share for multi-turn context |
| **Terminal state** | `done`, `failed`, `cancelled`, `timeout` |
| **Discovery document** | A small JSON file the daemon writes so clients can find it |

The key words **MUST**, **MUST NOT**, **SHOULD**, **SHOULD NOT**, **MAY** are to be
interpreted as described in [RFC 2119](https://www.rfc-editor.org/rfc/rfc2119).

## 2. Conformance and versioning

- The protocol version is a `MAJOR.MINOR` string (this document: `0.1`).
- `MINOR` increments are **additive only**: new optional fields, new endpoints, new event
  types. Clients MUST tolerate unknown fields, endpoints and event types.
- `MAJOR` increments may break semantics and MUST bump the daemon's advertised version.
- Implementations advertise `"protocol_version": "0.1"` in the heartbeat and discovery
  document, and MAY advertise capabilities (§13).

## 3. Transport and discovery

- The daemon **MUST** listen on `127.0.0.1` (or a Unix socket) only. It **MUST NOT** bind
  an external interface.
- Requests and responses are HTTP/1.1 with UTF-8 JSON bodies unless stated otherwise.
- The daemon **MUST** write a **discovery document** at start and refresh its freshness on
  every heartbeat. The path is implementation-defined (reference implementation:
  `~/.freehand/daemon.json`). REQUIRED keys:

```json
{
  "pid": 12345,
  "port": 8412,
  "token": "hex-or-random-string",
  "version": "0.6.5",
  "protocol_version": "0.1",
  "started_ms": 1798350387907,
  "last_beat_ms": 1798350990000
}
```

- A client **SHOULD** treat the discovery document as stale — daemon presumed dead — when
  `now_ms - last_beat_ms` exceeds the implementation's heartbeat period by more than 3×.

## 4. Authentication

- Every API request **MUST** present the `token` from the discovery document.
- The header name is implementation-defined (reference implementation: `X-Freehand-Token`).
- Requests without a valid token **MUST** be answered `401 {"error": "..."}`.
- The token **SHOULD** be regenerated at every daemon start and **SHOULD** have ≥ 96 bits
  of entropy.

## 5. Endpoints

Core (all REQUIRED unless noted):

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/api/task` | Submit a task |
| `GET` | `/api/task/{id}` | Poll task status |
| `DELETE` | `/api/task/{id}` | Cancel a task (§9) |
| `GET` | `/api/tasks` | List known tasks |
| `GET` | `/api/events/{id}?since=N` | Fetch events with `seq >= N` |
| `GET` | `/api/heartbeat` | Liveness + metadata |
| `POST` | `/api/shutdown` | Graceful shutdown (§10) |

Optional (`config.api` capability): `GET /api/config` (redacted), `POST /api/config`.

## 6. Task model

### 6.1 Submission

`POST /api/task` body:

| Field | Type | Req | Rules |
|---|---|---|---|
| `prompt` | string | ✓ | non-empty |
| `workdir` | string | – | absolute path; MUST exist; server MAY reject otherwise with `400` |
| `max_seconds` | uint | – | wall-clock budget in seconds; `0` = unlimited; default is implementation-defined |
| `session_id` | string | – | `[A-Za-z0-9_-]{1,80}`; reuse joins that session's context |

Response `200`:

```json
{"task_id":"t-1a2b-001","state":"queued","queue_pos":1,
 "workdir":"~/.impl/work/t-1a2b-001","max_seconds":1800,"session_id":"chat-x1"}
```

- `task_id` MUST be unique per daemon run and stable across restarts of the *record* (the
  task itself is never re-executed after a restart, §10).
- Validation failures (empty prompt, missing workdir, bad `session_id`) **MUST** be `400`.
- Tasks run **serially** (one `running` task at a time) in v0.1.

### 6.2 State machine

```
            submit
              │
              ▼
          ┌───────┐   capacity   ┌─────────┐  budget/turns/…  ┌────────┐
          │ queued │ ──────────► │ running │ ───────────────► │  done  │
          └───────┘              └─────────┘                  └────────┘
              │                        │   ▲                    ┌────────┐
              │ daemon shutdown        │   └── LLM/tool turn ──►│ failed │
              ▼                        │       completes w/ err └────────┘
        ┌──────────┐                   │                        ┌──────────┐
        │ cancelled│ ◄── DELETE ───────┘                        │  timeout │
        └──────────┘   (any non-terminal)                        └──────────┘
```

`GET /api/task/{id}` response (REQUIRED fields marked ✓):

```json
{"task_id":"t-1a2b-001","state":"running","terminal":false,
 "phase":"llm_call","turn":2,"provider":"ark","workdir":"…",
 "max_seconds":1800,"deadline_ms":1798352187000,"event_age_ms":812,
 "cancel_requested":false,"session_id":"chat-x1"}
```

- ✓ `task_id`, `state`, `terminal`
- SHOULD: `phase`, `turn`, `provider`, `workdir`, `max_seconds`, `deadline_ms`,
  `event_age_ms`, `cancel_requested`, `exit`, `interrupted`, `error`, `session_id`
- On terminal success, `exit` SHOULD describe the outcome, e.g.
  `{"status":"done","reply_short":"…","turns":2,"calls":1,"attempts":2,"providers":["ark"]}`.
- `interrupted: true` marks a task finalized by reconciliation, never re-executed (§10).

### 6.3 Listing

`GET /api/tasks` → `{"count":N,"tasks":[ …status objects… ]}`. Ordering is
implementation-defined; clients MUST NOT rely on it.

## 7. Events

`GET /api/events/{id}?since=N` →

```json
{"task_id":"t-1a2b-001","state":"running","count":3,
 "events":"{\"seq\":0,\"ts\":1798350393148,\"type\":\"turn_start\",\"data\":{\"turn\":1}}\n…"}
```

- `events` is a **newline-delimited JSONL string** (streaming-friendly; one JSON object
  per line, no trailing newline required). `count` is the number of lines returned.
- `since` semantics: return events with `seq >= since`; `since=0` returns all.
- Envelope per line: `{"seq": int, "ts": epoch_ms, "type": string, "data": object}`.
- `seq` **MUST** be monotonically increasing per task starting at `0`.
- Clients MUST ignore unknown `type`s.

### 7.1 Core event types

| `type` | `data` (typical keys) | Meaning |
|---|---|---|
| `turn_start` | `turn` | an agent turn begins |
| `llm_try` | `attempt`, `provider`, `rank`, `timeout_s` | model call starting |
| `llm_done` | `attempts`, `cached`, `in_tok`, `out_tok`, `provider`, `turn` | model call succeeded |
| `llm_error` | `class`, `provider` | call failed; `class` ∈ `retry`, `retry-exhausted`, `switch` |
| `route_switch` | `from`, `to` | provider pool failover |
| `route_skip` | `provider` | provider skipped (e.g. rate-limited) |
| `tool_call` | `call_id`, `tool`, `summary` | tool invocation begins |
| `tools_done` | `count` | tool batch finished |
| `tool_abort` | `tool` | tool aborted (cancel/timeout) |
| `gate_blocked` | `tool`, `summary` | approval gate refused a dangerous call |
| `task_stop` | `reason` | cancellation/timeout/budget stop initiated |
| `task_end` | `final_state` | terminal state entered |

Additional fields MAY appear. `data` keys are informational except where stated.

### 7.2 Redaction

`tool_call.summary` (and `llm_error` text) **MUST** be redacted: bearer tokens, API-key
shapes and `key=value` secrets MUST be masked, and the summary **SHOULD** be ≤ 200
characters.

## 8. Cancellation

- `DELETE /api/task/{id}` **MUST** return promptly (≤ 1 s) — typically `200` with the
  current status — and **MUST** cause the running task to reach `cancelled`.
- The daemon **MUST** kill the entire process tree of the task's shell and tools.
- Cancellation **MUST** be idempotent; cancelling a terminal task returns its status.
- End-to-end stop latency **SHOULD** be ≤ 2 s even when the LLM call or a shell command
  is mid-flight.

## 9. Budget

- `max_seconds` is a wall-clock budget for the whole task; exceeding it **MUST** move the
  task to `timeout`.
- `max_seconds: 0` means unlimited. The default budget is implementation-defined and
  **SHOULD** be documented by the implementation.

## 10. Restart reconciliation and shutdown

- On start, the daemon **MUST** finalize every task left in `queued`/`running` by a
  previous instance as `failed` with `interrupted: true`, and **MUST NOT** re-run it.
- `POST /api/shutdown` **MUST** answer `200` first, then: kill running trees, interrupt
  the current task, finalize queued tasks (`cancelled`, `interrupted: true`), delete the
  discovery document, and exit.

## 11. Client contract (ctl-style CLI)

A reference client (the daemon's companion CLI) **MUST** implement:

| Exit code | Meaning |
|---|---|
| `0` | success |
| `1` | task failed / cancelled / timed out |
| `2` | daemon unreachable |
| `3` | wait timed out (task may still be running) |
| `4` | usage error / unknown task |

- **stdout MUST be exactly one JSON document** on machine-readable subcommands;
  everything human-facing goes to stderr.
- `submit --wait` prints the final state JSON to stdout and the submission receipt to stderr.

## 12. Error model

Errors are `{"error": "…"}` with: `400` validation · `401` auth · `404` unknown task ·
`503` shutting down / unavailable. Clients MUST treat any non-JSON error body as opaque.

## 13. Capability negotiation

`GET /api/heartbeat` returns:

```json
{"alive":true,"pid":12345,"port":8412,"version":"0.6.5","protocol_version":"0.1",
 "queue_len":0,"current_task":null,
 "reconciled_at_startup":{"queued":0,"running":0},
 "capabilities":["events.since","events.jsonl","cancel.immediate","cancel.tree-kill",
                 "sandbox.workdir","sessions","config.api","reconciliation"]}
```

- `capabilities` is an open string set. v0.1 defines:
  `events.since`, `events.jsonl`, `cancel.immediate`, `cancel.tree-kill`,
  `sandbox.workdir`, `sessions`, `config.api`, `reconciliation`.
- Clients **MUST** tolerate unknown capabilities and missing `capabilities`.

## 14. Extensibility rules

1. Additive JSON fields anywhere: allowed; clients MUST ignore unknowns.
2. New endpoints: SHOULD be under `/api/`; unknown paths MUST be `404`, never 500.
3. New event types: allowed; extension types SHOULD use the `x-<vendor>.` prefix.
4. Breaking changes: bump MAJOR and the discovery `protocol_version`.

## 15. Security notes (advisory)

- Loopback-only binding is the threat model's foundation; nothing here protects a
  network-exposed daemon.
- Web-GUI adapters in front of the control plane SHOULD: gate the page with an
  unguessable URL token, require a token header on API calls, accept same-origin `GET`
  requests that omit `Origin` (browser fetch semantics), and reject cross-origin `Origin`.
- Discovery documents contain the bearer token; implementations SHOULD store them under
  the user's private data home and delete on shutdown.

## Appendix A — Example flow

```bash
TOKEN=$(python -c "import json;print(json.load(open('$HOME/.freehand/daemon.json'))['token'])")
H="X-Freehand-Token: $TOKEN"
BASE=http://127.0.0.1:8412

curl -s -H "$H" "$BASE/api/heartbeat"
curl -s -X POST -H "$H" -H "Content-Type: application/json" \
  -d '{"prompt":"summarize README.md in 3 bullets","max_seconds":600}' \
  "$BASE/api/task"
# → {"task_id":"t-9c21-003","state":"queued","queue_pos":1,…}

curl -s -H "$H" "$BASE/api/task/t-9c21-003"           # poll
curl -s -H "$H" "$BASE/api/events/t-9c21-003?since=0" # JSONL events
curl -s -X DELETE -H "$H" "$BASE/api/task/t-9c21-003" # cancel
```

## Appendix B — Conformance suite

`conformance/agentctl_conformance.py` (stdlib-only) executes the MUST-level checks
against a live daemon: heartbeat schema, token rejection, submit/poll shape, `since`
semantics, cancel latency, budget→`timeout`, and (opt-in) shutdown finalization.
Checks that require a working model backend degrade to `SKIP` with a reason.
See `conformance/README.md`.

## Appendix C — Reference implementation

[freehand-rs](https://github.com/iamsamyiok/freehand-rs) (Rust, single binary) implements
ctlplane 0.1 end-to-end: daemon, ctl client, per-task sandboxes, immediate tree-kill
cancellation and reconciliation. Its GUI adapter demonstrates the web advisory in §15.

---

*License: MIT. This spec is versioned in git; propose changes via pull request.*
