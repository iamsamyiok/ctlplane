# CTL Plane — Machine-First Control Plane Protocol for Local Agent Harnesses

Version 0.2.0 · 2026-12-31 · Status: Draft · Supersedes: 0.1.0 (additive-only)

## 0. Abstract

CTL Plane (ctlplane) is a minimal, machine-first HTTP contract between a local agent
daemon (a long-lived process that executes agent tasks) and its clients (other agents,
scripts, GUIs). It standardizes the plumbing every serious agent harness eventually
needs and every harness today improvises differently: task submission with queue
position, per-task wall-clock budget and sandboxed working directory; status polling
with an explicit terminal-state machine; an append-only, redacted event stream with
monotonic sequence numbers; immediate cancellation that kills the whole process tree;
crash-safe semantics; a stable CLI exit-code contract; and a single-JSON stdout rule.

Design axiom: **if a human won't read it, the machine must parse it.** Human-facing
output (progress bars, prose, ANSI) belongs to UIs; the control plane speaks only in
numbers, enums and JSON.

Non-goals (unchanged from 0.1): CTL Plane does not stream LLM tokens, does not define a
tool-calling layer (that is [MCP](https://modelcontextprotocol.io)'s job — see
[`docs/research/existing-contracts.md`](docs/research/existing-contracts.md) for the
full landscape comparison), and is not a remote/public API — it is strictly a loopback
control surface.

**What changed in 0.2.** Version 0.1 standardized the *loopback control plane* for one
harness talking to its own client. Version 0.2 keeps every 0.1 MUST unchanged (no field
removed, no semantic flipped, no status code repurposed) and adds the surfaces a daemon
needs to be a dependable counterparty to *other agents*, not just its own CLI:
capability negotiation, idempotency, task groups, an artifacts contract, budgets beyond
wall-clock, heartbeat leases, event subscription/resume, a stable error-code taxonomy,
a version-negotiation and deprecation policy, and named conformance profiles
(`core` / `standard` / `full`). Everything new is an additive field, a new optional
endpoint, or a new capability string — see §21 (Extensibility and compatibility audit).

## 1. Terminology

| Term               | Meaning                                                                       |
|---------------------|--------------------------------------------------------------------------------|
| Daemon              | The long-lived process that accepts tasks and runs them (serially by default; see §6.1)               |
| Client              | Any process that drives the daemon (CLI `ctl`, another agent, a web GUI adapter) |
| Task                | One unit of work: a prompt plus optional execution constraints                 |
| Session             | (Optional) a named conversation that tasks may share for multi-turn context    |
| Terminal state      | `done`, `failed`, `cancelled`, `timeout` (unchanged since 0.1 — no new terminal state is added in 0.2; new *information* about why a task ended is carried in additive fields, never by inventing a fifth terminal state) |
| Discovery document  | A small JSON file the daemon writes so clients can find it                     |
| Idempotency key     | *(0.2)* A client-supplied opaque string that de-duplicates a task submission    |
| Task group          | *(0.2)* A client-assigned identifier shared by N independently-submitted tasks  |
| Artifact            | *(0.2)* A named output file a task declares or produces                        |
| Lease               | *(0.2)* A time-boxed claim (on the daemon's liveness, or on a task) that a client is expected to renew by polling |
| Profile             | *(0.2)* A named, testable subset of this spec's MUST rules — `core`, `standard`, or `full` (§20) |

The key words MUST, MUST NOT, SHOULD, SHOULD NOT, MAY are to be interpreted as
described in [RFC 2119](https://www.rfc-editor.org/rfc/rfc2119).

## 2. Conformance and versioning

- The protocol version is a MAJOR.MINOR string (this document: `0.2`).
- MINOR increments are additive only: new optional fields, new endpoints, new event
  types, new capability strings. Clients MUST tolerate unknown fields, endpoints,
  event types and capabilities. **0.2 is a MINOR increment over 0.1**: every 0.1-only
  client and every 0.1-only daemon remains correct when talking to a 0.2 peer that
  simply never advertises or exercises a 0.2-only capability.
- MAJOR increments may break semantics and MUST bump the daemon's advertised version.
- Implementations advertise `"protocol_version": "0.2"` in the heartbeat and discovery
  document, and MAY advertise capabilities (§13).
- **(0.2, additive) Version negotiation.** A client MAY send the header
  `X-Ctlplane-Protocol-Version: <MAJOR.MINOR>` (or the query parameter
  `?protocol_version=<MAJOR.MINOR>`) on any request to state the highest protocol
  version it understands.
  - If the header is absent, the daemon MUST behave exactly as it would for a 0.1
    client (full backward compatibility; conformance check **V01**).
  - If the header names a MAJOR version the daemon does not implement, the daemon
    MUST reply `400 {"error": "...", "code": "E_VERSION_UNSUPPORTED"}` (conformance
    check **V02**).
  - If the header names a MINOR version lower than the daemon's, the daemon SHOULD
    omit 0.2-only fields it would otherwise add, on a best-effort basis (SHOULD,
    not MUST — exact downgrade behavior is implementation-defined; marked **待测 /
    pending** — no offline mock can observe a real daemon's downgrade fidelity).
- **(0.2) Deprecation policy.** A field or endpoint MUST NOT be removed within a MAJOR
  version. A deprecated field MUST continue to be emitted, unchanged, for at least one
  further MINOR release after a replacement is introduced, and the CHANGELOG MUST say
  so explicitly. No field is deprecated as of 0.2.0.

## 3. Transport and discovery

- The daemon MUST listen on `127.0.0.1` (or a Unix socket) only. It MUST NOT bind an
  external interface.
- Requests and responses are HTTP/1.1 with UTF-8 JSON bodies unless stated otherwise.
- The daemon MUST write a discovery document at start and refresh its freshness on
  every heartbeat. The path is implementation-defined (reference implementation:
  `~/.freehand/daemon.json`). REQUIRED keys (unchanged from 0.1):

```json
{
  "pid": 12345,
  "port": 8412,
  "token": "hex-or-random-string",
  "version": "0.6.5",
  "protocol_version": "0.2",
  "started_ms": 1798350387907,
  "last_beat_ms": 1798350990000
}
```

- **(0.2.2, additive)** `"token_header": "X-Ctlplane-Token"` — the HTTP
  header name clients MUST use to present the token (see §4). Daemons
  conforming to 0.2.2 MUST write this key; its value is the header the
  daemon actually accepts. Clients MUST read it when present.
- **(0.2, additive, OPTIONAL)** `"lease_seconds": 30` — see §19.
- **(0.2, additive, OPTIONAL)** `"scopes": ["task.submit", "task.cancel", "events.read"]`
  — see §4.1.
- A client SHOULD treat the discovery document as stale — daemon presumed dead — when
  `now_ms - last_beat_ms` exceeds the implementation's heartbeat period by more than 3×.

## 4. Authentication

- Every API request MUST present the token from the discovery document.
- **(0.2.2)** The standard token header is `X-Ctlplane-Token`. A daemon
  conforming to 0.2.2 MUST accept the token presented in
  `X-Ctlplane-Token` (conformance check **P07**). This fixes a defect in
  0.1/0.2.0/0.2.1, where the header name was implementation-defined and
  undiscoverable, so a conforming client of one implementation could not
  authenticate to another (observed 2027-01-01: a client sending only
  `X-Ctlplane-Token` received `401` from a daemon accepting only
  `X-Freehand-Token`).
- **(0.2.2)** The discovery document MUST declare `"token_header"` naming
  the header the daemon accepts (conformance check **P08**); for a
  0.2.2 daemon this SHOULD be `X-Ctlplane-Token`. A client MUST send the
  token in the declared `token_header` when the discovery document
  provides one.
- **Compatibility period:** a daemon MAY additionally accept its legacy
  implementation-defined header (reference implementation:
  `X-Freehand-Token`) alongside the standard header, and SHOULD do so
  while 0.1/0.2.0/0.2.1 clients remain in use. When the discovery
  document has no `token_header` (pre-0.2.2 daemon), a client SHOULD
  send the token in both `X-Ctlplane-Token` and the known legacy header
  `X-Freehand-Token`, so it can reach pre-0.2.2 daemons.
- Requests without a valid token MUST be answered `401 {"error": "...", "code":
  "E_AUTH"}` (conformance check **P04**; the `code` field is new in 0.2, see §12).
- The token SHOULD be regenerated at every daemon start and SHOULD have ≥ 96 bits of
  entropy.

### 4.1 Token scopes (0.2, additive, OPTIONAL — capability `auth.scopes`)

A daemon MAY support scoped tokens for least-privilege clients:

- If the daemon advertises the `auth.scopes` capability, it MUST accept a token whose
  scope set is a strict subset of `{"task.submit", "task.cancel", "task.read",
  "events.read", "config.read", "config.write", "shutdown"}` and MUST reject (`403
  {"error": "...", "code": "E_FORBIDDEN"}`) any request that needs a scope the
  presented token lacks.
- A daemon that does not advertise `auth.scopes` MUST treat every valid token as
  having every scope (the 0.1 behavior) — this keeps 0.1 clients and 0.1-shaped tokens
  correct with no code change.
- Scope checking is conformance-testable only against a daemon that advertises
  `auth.scopes` (check **S01**, SKIP-degrading otherwise).
- **(0.2 additive revision, 2026-12-31)** Recommended three-tier mapping:
  `read` = {`task.read`, `events.read`}; `submit` = read + {`task.submit`,
  `task.cancel`}; `admin` = the full scope set (incl. `shutdown`). A daemon
  issuing tiered tokens SHOULD regenerate each tier token at every start,
  publish them in the discovery document as `"tokens": {"read": ...,
  "submit": ..., "admin": ...}` (the legacy `"token"` field remains the
  admin/full token for 0.1 clients), and keep the discovery file readable
  only by its owner (e.g. mode `0600`). A `submit`-tier token MAY be
  restricted to cancelling only tasks it submitted itself (ownership by
  token identity); cancelling another client's task then returns
  `403 E_FORBIDDEN`. Check **S01** exercises the read tier when the suite
  is given it (`--read-token`, or `tokens.read` in `--token-file`).

## 5. Endpoints

Core (all REQUIRED unless noted; unchanged rows carried over from 0.1):

| Method | Path                       | Purpose                                   | Since |
|--------|----------------------------|--------------------------------------------|:---:|
| POST   | `/api/task`                  | Submit a task                             | 0.1 |
| GET    | `/api/task/{id}`             | Poll task status                          | 0.1 |
| DELETE | `/api/task/{id}`             | Cancel a task (§8)                        | 0.1 |
| GET    | `/api/tasks`                 | List known tasks                          | 0.1 |
| GET    | `/api/events/{id}?since=N`   | Fetch events with `seq >= N`               | 0.1 |
| GET    | `/api/heartbeat`             | Liveness + metadata                       | 0.1 |
| POST   | `/api/shutdown`              | Graceful shutdown (§10)                   | 0.1 |

Optional (unchanged from 0.1): `config.api` capability → `GET /api/config` (redacted),
`POST /api/config`.

New in 0.2 (all OPTIONAL, gated by the named capability; unknown paths otherwise
remain `404` per the §14 extensibility rule, so omitting any of these from an
implementation is always safe for a 0.2 client to probe for):

| Method | Path                               | Purpose                                             | Capability          |
|--------|-------------------------------------|------------------------------------------------------|----------------------|
| GET    | `/api/task-groups/{group_id}`       | Aggregate status for a task group (§17)              | `tasks.groups`       |
| GET    | `/api/events/{id}/stream`           | Server-Sent Events push alternative to polling (§7.3) | `events.sse`         |

## 6. Task model

### 6.1 Submission

`POST /api/task` body:

| Field              | Type   | Req | Rules                                                                        | Since |
|--------------------|--------|:---:|-------------------------------------------------------------------------------|:---:|
| `prompt`             | string | ✓   | non-empty                                                                    | 0.1 |
| `workdir`            | string | –   | absolute path; MUST exist; server MAY reject otherwise with 400             | 0.1 |
| `max_seconds`        | uint   | –   | wall-clock budget in seconds; 0 = unlimited; default is implementation-defined | 0.1 |
| `session_id`         | string | –   | `[A-Za-z0-9_-]{1,80}`; reuse joins that session's context                    | 0.1 |
| `idempotency_key`    | string | –   | `[A-Za-z0-9_-]{1,200}`; see §16                                               | 0.2 |
| `task_group_id`      | string | –   | `[A-Za-z0-9_-]{1,80}`; see §17                                               | 0.2 |
| `expected_artifacts` | array\<string\> | –   | relative paths the task is expected to produce; see §18                     | 0.2 |
| `budget`             | object | –   | `{"max_seconds": uint, "token_budget": uint, "cost_usd_cap": number}`; see §9 | 0.2 |

All 0.2 fields are additive and OPTIONAL: a submission containing only 0.1 fields MUST
be accepted exactly as a 0.1 daemon would accept it (conformance check **L11**).

Response 200 (0.1 fields unchanged; 0.2 fields echoed only when the corresponding
request field was present):

```json
{"task_id":"t-1a2b-001","state":"queued","queue_pos":1,
 "workdir":"~/.impl/work/t-1a2b-001","max_seconds":1800,"session_id":"chat-x1",
 "task_group_id":"grp-7","idempotency_key":"client-req-42"}
```

- `task_id` MUST be unique per daemon run and stable across restarts of the record
  (the task itself is never re-executed after a restart, §10).
- Validation failures (empty prompt, missing workdir, bad session_id) MUST be 400.
- **Concurrency (0.2 additive revision, 2026-12-31):** the default remains
  serial execution (one running task at a time), exactly as in 0.1. A daemon
  MAY instead run tasks in parallel up to a configured limit; if it does, it
  MUST advertise the `tasks.parallel` capability and MUST report
  `"max_concurrency": <int >= 2>` in `/api/heartbeat` (additive fields
  `"running_count"` and `"current_tasks"` SHOULD accompany it;
  `"current_task"` keeps its 0.1 meaning of one running task or null).
  Clients MUST NOT assume parallelism when the capability is absent.
  `queue_pos` is the task's FIFO ordinal among non-terminal tasks at submit
  time (1 = first in line), not a wait-time estimate; with parallelism,
  tasks whose ordinal is within `max_concurrency` may run concurrently.
  Cancel, budget and per-task event `seq` semantics are unchanged under
  parallelism. Check **C01** verifies two tasks running simultaneously
  when `tasks.parallel` is advertised (SKIP-degrading otherwise).

### 6.2 State machine

Unchanged from 0.1 — no new terminal state is introduced in 0.2 (see §1):

```
            submit
              |
              v
          +--------+   capacity   +---------+  budget/turns/...  +--------+
          | queued | -----------> | running | -------------------> |  done  |
          +--------+              +---------+                     +--------+
              |                        |   ^                       +--------+
              | daemon shutdown        |   +-- LLM/tool turn ----->| failed |
              v                        |       completes w/ err    +--------+
        +-----------+                  |                           +----------+
        | cancelled | <-- DELETE ------+                           |  timeout |
        +-----------+   (any non-terminal)                         +----------+
```

`GET /api/task/{id}` response (REQUIRED fields marked with a check; unchanged 0.1
fields plus additive 0.2 fields):

```json
{"task_id":"t-1a2b-001","state":"running","terminal":false,
 "phase":"llm_call","turn":2,"provider":"ark","workdir":"...",
 "max_seconds":1800,"deadline_ms":1798352187000,"event_age_ms":812,
 "cancel_requested":false,"session_id":"chat-x1",
 "task_group_id":"grp-7","idempotency_key":"client-req-42",
 "artifacts":[],"budget_status":{"max_seconds":1800,"elapsed_seconds":4}}
```

- REQUIRED: `task_id`, `state`, `terminal` (0.1)
- SHOULD: `phase`, `turn`, `provider`, `workdir`, `max_seconds`, `deadline_ms`,
  `event_age_ms`, `cancel_requested`, `exit`, `interrupted`, `error`, `session_id`
  (0.1); `task_group_id`, `idempotency_key`, `artifacts`, `budget_status` (0.2,
  present only when the corresponding request field was set or the daemon supports
  the capability)
- On terminal success, `exit` SHOULD describe the outcome, e.g.
  `{"status":"done","reply_short":"...","turns":2,"calls":1,"attempts":2,"providers":["ark"]}`.
  **(0.2, additive)** `exit` MAY also carry `"budget_exceeded": {"kind": "token" |
  "cost"}` when a non-wall-clock budget (§9) was hit — the terminal `state` stays
  `failed` (never a new enum value), only this informative field is added.
- `interrupted: true` marks a task finalized by reconciliation, never re-executed
  (§10).

### 6.3 Listing

`GET /api/tasks` -> `{"count":N,"tasks":[ ...status objects... ]}`. Ordering is
implementation-defined; clients MUST NOT rely on it. **(0.2, additive, OPTIONAL)**
query parameter `?task_group_id=grp-7` MAY filter the list; daemons that do not
support filtering MUST ignore unknown query parameters and return the full list
(never a 400) so a 0.2 client can safely probe for this on a 0.1 daemon.

## 7. Events

`GET /api/events/{id}?since=N` ->

```json
{"task_id":"t-1a2b-001","state":"running","count":3,
 "events":"{\"seq\":0,\"ts\":1798350393148,\"type\":\"turn_start\",\"data\":{\"turn\":1}}\n..."}
```

- `events` is a newline-delimited JSONL string (streaming-friendly; one JSON object
  per line, no trailing newline required). `count` is the number of lines returned.
- `since` semantics: return events with `seq >= since`; `since=0` returns all.
- Envelope per line: `{"seq": int, "ts": epoch_ms, "type": string, "data": object}`.
- `seq` MUST be monotonically increasing per task starting at 0.
- Clients MUST ignore unknown types.

### 7.1 Core event types

Unchanged from 0.1:

| type          | data (typical keys)                                | Meaning                                                |
|----------------|-----------------------------------------------------|----------------------------------------------------------|
| `turn_start`    | turn                                                 | an agent turn begins                                     |
| `llm_try`       | attempt, provider, rank, timeout_s                   | model call starting                                       |
| `llm_done`      | attempts, cached, in_tok, out_tok, provider, turn    | model call succeeded                                       |
| `llm_error`     | class, provider                                      | call failed; class in retry, retry-exhausted, switch        |
| `route_switch`  | from, to                                             | provider pool failover                                     |
| `route_skip`    | provider                                             | provider skipped (e.g. rate-limited)                       |
| `tool_call`     | call_id, tool, summary                               | tool invocation begins                                     |
| `tools_done`    | count                                                | tool batch finished                                        |
| `tool_abort`    | tool                                                 | tool aborted (cancel/timeout)                               |
| `gate_blocked`  | tool, summary                                        | approval gate refused a dangerous call                      |
| `task_stop`     | reason                                               | cancellation/timeout/budget stop initiated                  |
| `task_end`      | final_state                                          | terminal state entered                                      |

Additional fields MAY appear. `data` keys are informational except where stated.
**(0.2, additive)** new event type `artifact_ready` with `data: {"name": string,
"size": int}` MAY be emitted when a declared artifact (§18) becomes available;
clients MUST ignore it if unrecognized, per the 0.1 "ignore unknown types" rule —
this is why it is safe to add without a version bump.

### 7.2 Redaction

`tool_call.summary` (and `llm_error` text) MUST be redacted: bearer tokens, API-key
shapes and `key=value` secrets MUST be masked, and the summary SHOULD be <= 200
characters.

### 7.3 Event subscription: SSE push (0.2, additive, OPTIONAL -- capability `events.sse`)

`?since=N` polling (§7) remains the REQUIRED baseline in every profile. A daemon MAY
additionally expose `GET /api/events/{id}/stream?since=N` as a
`text/event-stream` (Server-Sent Events) endpoint:

- The daemon MUST set `Content-Type: text/event-stream` and send each buffered event
  with `seq >= since` as one SSE frame: `data: <JSON event envelope>\n\n` (conformance
  check **E01**, SKIP-degrading if `events.sse` is not advertised).
- New events MUST be sent as they occur, in `seq` order, with no re-ordering.
- The daemon MUST close the stream when the task reaches a terminal state, after
  sending a final frame `event: task_end\ndata: {"seq":...}\n\n`.
- A client's disconnect and reconnect at `?since=<last_seq+1>` MUST behave exactly
  like a polling resume (§7.4) -- SSE is a transport optimization, not a new
  consistency model.
- **Note on what this conformance suite can verify offline:** a short-lived mock
  server can open the stream, read the buffered frames, and check ordering and
  content-type (check **E01**). It cannot verify true asynchronous low-latency push
  against a live multi-second task without a real daemon and a real clock budget for
  the test run; that part is marked **待测 / pending** (see conformance/README.md).

### 7.4 Resume semantics (0.2, clarifies existing 0.1 behavior -- no wire change)

The `since=N` cursor *is* the ctlplane reconnection/resume token; this section makes
explicit a semantic that was implicit in 0.1. A client that loses its connection
(polling or SSE) MUST resume by calling `GET /api/events/{id}?since=<last_seq_seen+1>`
(or the SSE equivalent). The daemon's event buffer MUST retain at least every event
for a task that has not yet been pruned/evicted; eviction policy (e.g. after task
completion + N hours) is implementation-defined and SHOULD be documented by the
implementation. Conformance check **L04** (since semantics) already exercises the
core of this; 0.2 adds no new wire behavior here, only a clearer MUST.

## 8. Cancellation

Unchanged from 0.1. `DELETE /api/task/{id}` MUST return promptly (<= 1 s) -- typically
200 with the current status -- and MUST cause the running task to reach `cancelled`.
The daemon MUST kill the entire process tree of the task's shell and tools.
Cancellation MUST be idempotent; cancelling a terminal task returns its status.
End-to-end stop latency SHOULD be <= 2 s even when the LLM call or a shell command is
mid-flight.

## 9. Budget

- `max_seconds` is a wall-clock budget for the whole task; exceeding it MUST move the
  task to `timeout` (unchanged from 0.1).
- `max_seconds: 0` means unlimited. The default budget is implementation-defined and
  SHOULD be documented by the implementation.
- **(0.2, additive, OPTIONAL -- capability `budgets.quota`)** A submission MAY include
  a `budget` object (§6.1) with `token_budget` (total LLM input+output tokens) and/or
  `cost_usd_cap` (estimated spend ceiling). A daemon that advertises `budgets.quota`:
  - MUST track consumption against any cap the client set and MUST stop the task when
    a cap is exceeded, same as a wall-clock timeout: the task moves to its existing
    `failed` terminal state (never a new enum value) with
    `exit.budget_exceeded.kind` set to `"token"` or `"cost"` (§6.2).
  - MUST reflect live consumption in `budget_status` on every poll (§6.2).
  - A daemon that does NOT advertise `budgets.quota` MUST ignore an unrecognized
    `budget.token_budget` / `budget.cost_usd_cap` field rather than reject the
    submission (standard additive-field tolerance) -- conformance check **B01**,
    SKIP-degrading.
  - **Enforcement accuracy** (did the daemon actually stop within some bound of the
    cap) is implementation behavior this spec does not quantify, and the offline mock
    conformance server can only check the *shape* and *presence* of the mechanism
    (field round-trips, `budget_status` present, a crafted tiny cap flips the task to
    `failed`+`budget_exceeded`) -- not real token-counting fidelity against a live
    model. That part is marked **待测 / pending**.

## 10. Restart reconciliation and shutdown

Unchanged from 0.1. On start, the daemon MUST finalize every task left in
queued/running by a previous instance as `failed` with `interrupted: true`, and MUST
NOT re-run it. `POST /api/shutdown` MUST answer 200 first, then: kill running trees,
interrupt the current task, finalize queued tasks (`cancelled`, `interrupted: true`),
delete the discovery document, and exit.

## 11. Client contract (ctl-style CLI)

Unchanged from 0.1. A reference client (the daemon's companion CLI) MUST implement:

| Exit code | Meaning                                   |
|----------:|----------------------------------------------|
| 0 | success                                              |
| 1 | task failed / cancelled / timed out                   |
| 2 | daemon unreachable                                    |
| 3 | wait timed out (task may still be running)             |
| 4 | usage error / unknown task                             |

- stdout MUST be exactly one JSON document on machine-readable subcommands;
  everything human-facing goes to stderr.
- `submit --wait` prints the final state JSON to stdout and the submission receipt to
  stderr.
- No new exit code is defined in 0.2. A future MINOR MAY reserve 5+ for new
  conditions (e.g. a distinct "budget exceeded" exit code distinct from the generic
  `1`); clients MUST already treat any unrecognized non-zero exit defensively (this is
  advisory, since exit codes cannot carry an "unknown, ignore me" signal the way JSON
  fields can -- flagged as a known rough edge in §22 of docs/ROADMAP.md).

## 12. Error model

- Errors are `{"error": "..."}` with: 400 validation, 401 auth, 404 unknown task, 503
  shutting down / unavailable (unchanged from 0.1). Clients MUST treat any non-JSON
  error body as opaque.
- **(0.2, additive)** Every error body SHOULD also include a stable, machine-matchable
  `"code"` string from the table below. This is additive (old clients that only read
  `"error"` and the HTTP status keep working unmodified) and SHOULD-level rather than
  MUST-level in 0.2 specifically so that a 0.1 daemon upgraded only in part (e.g. a
  hand-patched fork) is not instantly non-conformant; it is expected to become MUST in
  a future MAJOR or MINOR once ecosystem coverage is measured.

### 12.1 Stable error code taxonomy (0.2)

| `code`                     | Typical HTTP status | Meaning                                                      |
|-----------------------------|:--------------------:|------------------------------------------------------------------|
| `E_VALIDATION`                | 400                   | Malformed or missing required request field                      |
| `E_AUTH`                       | 401                   | Missing or invalid token                                          |
| `E_FORBIDDEN`                  | 403                   | Valid token, insufficient scope (§4.1)                             |
| `E_NOT_FOUND`                   | 404                   | Unknown task id or unknown path                                    |
| `E_VERSION_UNSUPPORTED`         | 400                   | Client requested an unsupported MAJOR protocol version (§2)        |
| `E_UNSUPPORTED_OPERATION`       | 400                   | Operation needs a capability this daemon does not advertise        |
| `E_CONFLICT`                     | 409                   | e.g. re-using a `task_group_id` in a way the daemon disallows      |
| `E_UNAVAILABLE`                  | 503                   | Daemon is shutting down or otherwise temporarily unavailable        |
| `E_INTERNAL`                     | 500                   | Unexpected daemon-side failure                                      |

This table is additive; §14's extension rule applies here too -- an implementation
MAY emit an `x-<vendor>.`-prefixed code for a condition this table does not cover, and
clients MUST ignore/pass-through a code they do not recognize rather than treat its
absence from this table as an error.

## 13. Capability negotiation

`GET /api/heartbeat` returns:

```json
{"alive":true,"pid":12345,"port":8412,"version":"0.6.5","protocol_version":"0.2",
 "queue_len":0,"current_task":null,
 "reconciled_at_startup":{"queued":0,"running":0},
 "lease_seconds":30,"max_concurrency":3,"running_count":0,
 "capabilities":["events.since","events.jsonl","cancel.immediate","cancel.tree-kill",
                 "sandbox.workdir","sessions","config.api","reconciliation",
                 "capabilities.negotiate","idempotency.key","tasks.groups",
                 "artifacts.declare","budgets.quota","heartbeat.lease",
                 "events.sse","auth.scopes","tasks.parallel"]}
```

- `capabilities` is an open string set. 0.1 defines: `events.since`, `events.jsonl`,
  `cancel.immediate`, `cancel.tree-kill`, `sandbox.workdir`, `sessions`, `config.api`,
  `reconciliation`.
- **(0.2)** adds the following capability strings, each gating exactly one section of
  this document: `capabilities.negotiate` (the daemon's capability list itself is
  complete and versioned -- see §13.1), `idempotency.key` (§16), `tasks.groups` (§17),
  `artifacts.declare` (§18), `budgets.quota` (§9), `heartbeat.lease` (§19),
  `events.sse` (§7.3), `auth.scopes` (§4.1), `security.audit_log` (§15),
  and (additive revision) `tasks.parallel` (§6.1).
- `lease_seconds` is additive and OPTIONAL (§19).
- Clients MUST tolerate unknown capabilities and missing capabilities (unchanged from
  0.1 -- this single rule is what makes every capability-gated 0.2 addition safe to
  roll out incrementally).

### 13.1 `capabilities.negotiate` (0.2)

A daemon that advertises `capabilities.negotiate` asserts that its `capabilities` list
in §13 is *exhaustive* for the current process (i.e. not "some capabilities are
advertised elsewhere too"). Without this flag, a client MUST still treat the list as
informative-only and MAY probe an endpoint directly to find out whether it exists
(getting `404` is a valid, cheap probe thanks to §14 rule 2).

## 14. Extensibility rules

Unchanged from 0.1, plus one 0.2 clarification:

1. Additive JSON fields anywhere: allowed; clients MUST ignore unknowns.
2. New endpoints: SHOULD be under `/api/`; unknown paths MUST be `404`, never `500`.
3. New event types: allowed; extension types SHOULD use the `x-<vendor>.` prefix.
4. Breaking changes: bump MAJOR and the discovery `protocol_version`.
5. **(0.2)** A new capability-gated endpoint or field MUST behave as if absent (404,
   or the field simply never appears) when its capability string is not advertised --
   an implementation MUST NOT advertise a capability it does not fully implement, and
   MUST NOT partially implement a capability without advertising it, since clients
   have no other signal to tell the two apart.

## 15. Security notes (advisory)

Unchanged from 0.1, plus one 0.2 addition:

- Loopback-only binding is the threat model's foundation; nothing here protects a
  network-exposed daemon.
- Web-GUI adapters in front of the control plane SHOULD: gate the page with an
  unguessable URL token, require a token header on API calls, accept same-origin GET
  requests that omit `Origin` (browser fetch semantics), and reject cross-origin
  `Origin`.
- Discovery documents contain the bearer token; implementations SHOULD store them
  under the user's private data home and delete on shutdown.
- **(0.2, advisory, capability `security.audit_log`)** A daemon MAY append one
  append-only, redacted (§7.2 rules apply) JSON line per authenticated API call to a
  local audit log, to support after-the-fact review of what an *agent* (as opposed to
  a human) did through the control plane. This is explicitly advisory (MAY, not
  SHOULD/MUST) in 0.2 because the right retention/rotation/format defaults are not yet
  settled across implementations; see `docs/ROADMAP.md`.

## 16. Idempotency (0.2, OPTIONAL -- capability `idempotency.key`)

- A client MAY submit `idempotency_key` with a task (§6.1).
- A daemon that advertises `idempotency.key` MUST, upon receiving a submission whose
  `idempotency_key` matches a non-expired key from an earlier submission, return the
  **existing** task's current status (same `task_id`, current `state`) with HTTP 200,
  rather than creating a new task (conformance check **I01**).
- The de-duplication window is implementation-defined and SHOULD be documented (e.g.
  "for the lifetime of the daemon process" is an acceptable, simple policy).
- A daemon that does not advertise `idempotency.key` MUST accept the field (as any
  additive field) and MAY silently ignore it, creating a new task every time
  (conformance check **I02**, confirms a 0.1-shaped daemon does not 400 on the new
  field).
- Idempotency keys are scoped per-daemon-process; they are not a cross-daemon or
  cross-restart guarantee (restart reconciliation, §10, already finalizes anything
  in flight).

## 17. Task groups (0.2, OPTIONAL -- capability `tasks.groups`)

- A client MAY tag any number of independently-submitted tasks with the same
  `task_group_id` (§6.1).
- A daemon that advertises `tasks.groups` MUST expose
  `GET /api/task-groups/{group_id}` returning:

```json
{"group_id":"grp-7","count":3,
 "states":{"queued":1,"running":0,"done":2,"failed":0,"cancelled":0,"timeout":0},
 "tasks":["t-1a2b-001","t-1a2b-002","t-1a2b-003"]}
```

  (conformance check **G01**).
- There is no cross-task dependency ordering or DAG semantics in 0.2 -- a group is a
  flat, client-defined label for aggregate status only. Dependency-aware task groups
  (e.g. "task B waits for task A's artifact") are listed as a 0.3+ candidate in
  `docs/ROADMAP.md`, not specified here, to avoid specifying an untested mechanism.
- `GET /api/task-groups/{group_id}` for an unknown or empty group_id MUST return `404
  {"error": "...", "code": "E_NOT_FOUND"}`, consistent with §12.

## 18. Artifacts (0.2, OPTIONAL -- capability `artifacts.declare`)

- A client MAY declare `expected_artifacts` (relative paths) at submission time
  (§6.1), so that other agents driving the daemon do not need prior knowledge of the
  task's sandbox layout to know what to look for.
- A daemon that advertises `artifacts.declare` MUST, on terminal status, populate the
  task's `artifacts` array (§6.2) with one object per artifact that actually exists:

```json
{"name":"out.txt","path":"out.txt","size":482,"sha256":"3f9a...","produced_ms":1798352190000}
```

  -- `name`/`path` MUST echo the declared relative path; `size` and `sha256` describe
  the file as found in the task's `workdir` at terminal-state time (conformance check
  **A01**).
- A declared artifact that does not exist at terminal time MUST simply be omitted from
  the `artifacts` array (not an error) -- the daemon does not know, a priori, whether a
  model-driven task will actually produce every file a client hoped for.
- This is a *declaration and reporting* contract, not a transfer protocol: ctlplane
  does not define how a remote client fetches the artifact bytes (that is loopback-only
  filesystem access, by design -- see §0 non-goals). A future capability may add a byte
  range `GET`, and is listed in `docs/ROADMAP.md`, not specified here.

## 19. Heartbeat lease (0.2, OPTIONAL -- capability `heartbeat.lease`)

- A daemon that advertises `heartbeat.lease` MUST include `"lease_seconds": N` (a
  positive integer) in every `GET /api/heartbeat` response and in the discovery
  document (§3).
- `lease_seconds` is the daemon's own promise about how long a client can treat the
  daemon as alive without polling again -- it formalizes, as a MUST-testable number,
  the SHOULD-level staleness heuristic already in §3 ("more than 3x the heartbeat
  period").
- This is advisory to the *client's* liveness assumption only; it is not a
  distributed-systems lease with fencing tokens, and it does not grant exclusive
  access to anything. A client MUST NOT assume that failing to poll within
  `lease_seconds` causes the daemon to cancel or otherwise act on the client's tasks --
  the daemon has no way to know why a client went quiet, and restart reconciliation
  (§10) already defines the daemon's own crash-safety independent of any client.

## 20. Conformance profiles (0.2)

To make "is this implementation conformant" answerable in degrees rather than
all-or-nothing, this spec names three profiles. A profile is satisfied when every
listed check is `PASS` (a `SKIP` because a capability is legitimately not advertised
does **not** block a profile; a `FAIL` does).

| Profile    | Requires                                                                                       |
|------------|---------------------------------------------------------------------------------------------------|
| `core`       | All 0.1 MUST checks: P01-P06, L01-L06, L10 (heartbeat/auth/404s, submit/poll/events/cancel/budget/list) |
| `standard`   | `core`, plus: V01-V02 (version header), P07-P08 (0.2.2 standard token header + `token_header` declaration, §4), the error-code table §12.1 present when any 0.2 capability is advertised, and L11 (0.1-shaped submission still accepted unmodified) |
| `full`       | `standard`, plus every capability-gated 0.2 check whose capability the daemon advertises: I01/I02, G01, A01, B01, E01, S01, C01 |

A daemon declares no profile for itself in-band in 0.2 (that is left to documentation
and `conformance --json-report`); a future MINOR may add a `"profile"` field to the
heartbeat once there is ecosystem experience with what implementations actually
commit to. See `conformance/README.md` for how the test runner reports which profile a
target currently satisfies.

## 21. Extensibility and compatibility audit (0.2)

This section exists so a reviewer can check the "additive-only, no 0.1 semantic
changed" claim in §0 without re-reading the whole document:

| 0.1 rule                                                      | Changed in 0.2?                                   |
|-----------------------------------------------------------------|-------------------------------------------------------|
| Terminal states `done/failed/cancelled/timeout`                   | No new state added; only new informative fields        |
| `/api/task`, `/api/task/{id}`, `/api/tasks`, `/api/events/{id}`, `/api/heartbeat`, `/api/shutdown` | Unchanged request/response shape; only new optional fields |
| Auth: bearer token via discovery doc                              | Unchanged baseline; scopes are additive and OPTIONAL     |
| Exit codes 0/1/2/3/4                                               | Unchanged; no new code defined                          |
| `{"error": "..."}` error shape                                     | Unchanged; `"code"` is an additive SHOULD-level field    |
| Cancellation <=2s, kill-tree, idempotent                            | Unchanged                                              |
| Restart reconciliation, `interrupted: true`, never re-run           | Unchanged                                              |
| Capability negotiation via open string set                        | Unchanged mechanism; new strings added to the open set  |

No 0.1 conformance check (P01-P06, L01-L06, L08-L10) changes meaning or is removed in
0.2; the extended `conformance/agentctl_conformance.py` runs the full 0.1 suite
unmodified and adds new checks alongside it (see `conformance/README.md`).

## Appendix A -- Example flow

```bash
TOKEN=$(python -c "import json;print(json.load(open('$HOME/.freehand/daemon.json'))['token'])")
H="X-Ctlplane-Token: $TOKEN"
BASE=http://127.0.0.1:8412

curl -s -H "$H" "$BASE/api/heartbeat"
curl -s -X POST -H "$H" -H "Content-Type: application/json" \
  -d '{"prompt":"summarize README.md in 3 bullets","max_seconds":600}' \
  "$BASE/api/task"
# -> {"task_id":"t-9c21-003","state":"queued","queue_pos":1,...}

curl -s -H "$H" "$BASE/api/task/t-9c21-003"           # poll
curl -s -H "$H" "$BASE/api/events/t-9c21-003?since=0" # JSONL events
curl -s -X DELETE -H "$H" "$BASE/api/task/t-9c21-003" # cancel
```

0.2 additions (idempotency + task group; requires `idempotency.key` / `tasks.groups`):

```bash
curl -s -X POST -H "$H" -H "Content-Type: application/json" \
  -d '{"prompt":"step 1 of pipeline","task_group_id":"grp-7","idempotency_key":"pipeline-42-step1"}' \
  "$BASE/api/task"
curl -s -H "$H" "$BASE/api/task-groups/grp-7"
```

## Appendix B -- Conformance suite

`conformance/agentctl_conformance.py` (stdlib-only) executes the MUST-level checks
against a live daemon: everything from 0.1 (heartbeat schema, token rejection,
submit/poll shape, `since` semantics, cancel latency, budget->timeout) plus the new 0.2
checks in §16-§20 (idempotency, task groups, artifacts, budgets, SSE, scopes, version
negotiation). Checks that require a capability the target does not advertise degrade
to `SKIP` with a reason; checks that require a working model backend likewise
SKIP-degrade. A pure-stdlib mock reference server (`conformance/mock_server.py`)
implements every 0.1 and 0.2 capability so the whole suite can run fully offline -- see
`conformance/README.md` for the exact commands and the latest recorded run.

## Appendix C -- Reference implementation

freehand-rs (Rust, single binary) implements ctlplane 0.1 end-to-end: daemon, `ctl`
client, per-task sandboxes, immediate tree-kill cancellation and reconciliation. Its
GUI adapter demonstrates the web advisory in §15. As of this document, freehand-rs has
not yet implemented the 0.2 capabilities in §16-§19; `docs/ROADMAP.md` proposes
freehand-rs and a second, independent harness (`learning-harness`) as the
dual-implementation interoperability check 0.2 needs before any of it is promoted out
of Draft status.

## Appendix D -- 0.2 JSON Schemas

The `schemas/` directory ships machine-checkable JSON Schema (draft 2020-12) documents
for: task submission, task status, the event envelope, the error body, the heartbeat
capabilities document, and the artifact object. They are informative companions to
this normative prose -- where the two disagree, this document is authoritative, and
that disagreement is a bug to file against `schemas/`.

---
License: MIT. This spec is versioned in git; propose changes via pull request.
