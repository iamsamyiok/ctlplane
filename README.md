# CTL Plane (ctlplane)

**A machine-first control-plane protocol for local agent harnesses.**

v0.2 · MIT · [SPEC.md](SPEC.md) · [规范（中文）](SPEC.zh-CN.md) · [Conformance suite](conformance/) · [Existing-contracts research](docs/research/existing-contracts.md)

Agent harnesses grew the same bones over and over — a local daemon, a task
queue, status polling, an event stream, cancel, restart recovery — and every
project shaped those bones differently, in ways only humans could read.
ctlplane fixes the contract:

- Submit / poll / cancel a task with a queue position, wall-clock budget and
  sandbox
- JSONL event stream with monotonic `seq` and mandatory secret redaction
- Kill-the-whole-tree cancellation with a ≤2s end-to-end target
- Crash-safe restarts: orphans are finalized (`interrupted: true`), never
  re-run
- Stable CLI exit codes (0/1/2/3/4) and a stdout-is-one-JSON rule
- **(v0.2)** capability negotiation, idempotency keys, task groups, an
  artifacts contract, budgets beyond wall-clock, a stable error-code
  taxonomy, and version negotiation — see [What's new in 0.2](#whats-new-in-02)

Design axiom: *if a human won't read it, the machine must parse it.*

## Where ctlplane sits

ctlplane is the **control-plane face** — how an agent (or script, or GUI)
starts, watches and stops *one local harness process* on the same machine.
It is deliberately adjacent to, not competing with, the two protocols people
usually reach for first:

```mermaid
graph TD
    A["A2A — peer face<br/>agent ↔ agent<br/>(cross-vendor, networked)"]
    C["ctlplane — control-plane face<br/>agent ↔ harness daemon<br/>(loopback only, this project)"]
    M["MCP — tool/resource face<br/>agent ↔ tool/data<br/>(JSON-RPC 2.0, in-process reasoning)"]
    A -->|"an A2A server agent is often a thin<br/>wrapper around a local harness"| C
    C -->|"the harness, in turn, calls tools<br/>and models through MCP"| M
```

- **MCP** = agent ↔ tool (your reasoning loop calling out to a tool server).
- **A2A** = agent ↔ agent, as peers across a network boundary.
- **ctlplane** = agent ↔ *the local process running the agent*, regardless of
  which framework or model it wraps.

A harness that already speaks ctlplane to its own CLI can put a thin A2A
server adapter in front of it without touching its control-plane internals,
and can call out through MCP for tools without ctlplane needing to say
anything about that layer at all. See
[`docs/research/existing-contracts.md`](docs/research/existing-contracts.md)
for the full survey (MCP, A2A, the two unrelated "ACP"s, ANP, FIPA ACL,
framework-internal handoffs, and the JSON-RPC/OpenAPI/AsyncAPI substrates)
and the gap argument in detail.

## Quick start

```bash
# point the conformance suite at your daemon and its discovery document
python conformance/agentctl_conformance.py \
  --base-url http://127.0.0.1:8412 \
  --token-file ~/.freehand/daemon.json

# or run the whole suite fully offline against the bundled mock server
python conformance/mock_server.py &        # listens on :8412
python conformance/agentctl_conformance.py \
  --base-url http://127.0.0.1:8412 --token mock-token-0123456789abcdef

# minimal submit -> poll -> cancel client, no real daemon needed
python examples/minimal_client.py --use-mock
```

## Consistency levels (profiles)

`SPEC.md` §20 names three testable profiles so "is this implementation
conformant" can be answered in degrees:

| Profile    | What it requires                                                                 |
|------------|-------------------------------------------------------------------------------------|
| `core`       | Every v0.1 MUST (heartbeat/auth/404s, submit/poll/events/cancel/budget/list)         |
| `standard`   | `core` + version negotiation + the v0.2 error-code taxonomy + 0.1-shaped submissions still work |
| `full`       | `standard` + every capability-gated v0.2 feature the daemon advertises (idempotency, task groups, artifacts, budgets, SSE, scopes) |

Run `conformance/agentctl_conformance.py --json-report out.json` and compare
the PASS/SKIP/FAIL sets against the table in `SPEC.md` §20 to see which
profile a given implementation currently satisfies.

## Documents

| Doc                                   | What's in it                                                                         |
|----------------------------------------|------------------------------------------------------------------------------------------|
| `SPEC.md`                                | Normative protocol spec (v0.2) — endpoints, task state machine, events, cancel, reconciliation, exit codes, security, v0.2 additive sections |
| `SPEC.zh-CN.md`                           | Chinese translation of the spec's core sections (English is the normative source; see the file's own note) |
| `schemas/`                                | JSON Schema (draft 2020-12) for the core messages                                          |
| `conformance/`                            | Stdlib-only test suite: v0.1 MUST-level checks + v0.2 checks, a mock reference server, SKIP-degrading loop checks, opt-in shutdown test |
| `examples/`                               | Minimal stdlib Python client demoing submit→events→cancel                                   |
| `docs/research/existing-contracts.md`     | Survey of MCP, A2A, both "ACP"s, ANP, FIPA ACL, framework-internal handoffs, and JSON-RPC/OpenAPI/AsyncAPI, with the three-layer gap argument |
| `docs/ROADMAP.md`                         | Candidates for 0.3/1.0 and governance proposals                                             |

## What's new in 0.2

Every 0.1 MUST is unchanged — 0.2 is additive-only (new optional fields, new
optional endpoints, new capability strings; no terminal state, exit code, or
error shape was removed or repurposed). New in 0.2, each gated by a
capability string so a daemon that doesn't implement it is unaffected:

- **Capability negotiation** is itself versioned (`capabilities.negotiate`)
- **Idempotency keys** (`idempotency.key`) — safe retry of a submission
- **Task groups** (`tasks.groups`) — aggregate status across related tasks
- **Artifacts** (`artifacts.declare`) — declare and report output files
- **Budgets beyond wall-clock** (`budgets.quota`) — token/cost caps
- **Heartbeat lease** (`heartbeat.lease`) — an explicit liveness promise
- **Event subscription via SSE** (`events.sse`) — push alternative to polling
- **Token scopes** (`auth.scopes`) — least-privilege tokens
- **Stable error-code taxonomy** — 9 `E_*` codes, additive `code` field
- **Version negotiation** — `X-Ctlplane-Protocol-Version` header/param
- **Conformance profiles** — `core` / `standard` / `full`

See `SPEC.md` §21 for a line-by-line audit of what did *not* change.

## Versioning

MAJOR.MINOR, additive-only minors (RFC 2119 vocabulary). Implementations
declare `protocol_version` in `/api/heartbeat` and in their discovery
document.

## Status

Draft, v0.2.0 — v0.1 was stabilized against one production implementation
(freehand-rs ≥ 0.6.6) and its 33-check control-plane verification. v0.2's new
sections are specified but, as of this document, not yet implemented by
freehand-rs; `docs/ROADMAP.md` proposes a second, independent implementation
before anything in v0.2 is promoted out of Draft. Breaking changes will not
happen silently inside 0.x minors.

## Who is this for

- Harness authors who want their daemon drivable by other agents and
  scripts, not just humans
- Agent-framework authors who want one client that works across harnesses
- GUI authors who need a boring, testable control surface under a pretty
  face
- Anyone building an A2A server agent who needs a documented contract for
  what's happening *underneath* the A2A-facing surface

## Reference implementation

freehand-rs — a minimal Rust coding-agent harness — implements ctlplane 0.1
end-to-end (daemon + ctl client + conformance). Verify any implementation in
one command:

```bash
python conformance/agentctl_conformance.py \
  --base-url http://127.0.0.1:8412 \
  --token-file ~/.freehand/daemon.json
```

## License

MIT — see [LICENSE](LICENSE).
