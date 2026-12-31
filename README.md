# ctlplane

**A machine-first control-plane protocol for local agent harnesses.**
Machine-first control-plane protocol for local Agent Harnesses.
v0.1 · MIT · [SPEC](SPEC.md) · [Specification (Chinese)](SPEC.zh-CN.md) · [Conformance suite](conformance/README.md)

Agent harnesses grew the same bones over and over — a local daemon, a task queue, status
polling, an event stream, cancel, restart recovery — and every project shaped those bones
differently, in ways only humans could read. **ctlplane** fixes the contract:

- **Submit / poll / cancel** a task with a queue position, wall-clock budget and sandbox
- **JSONL event stream** with monotonic `seq` and mandatory secret redaction
- **Kill-the-whole-tree cancellation** with a ≤2 s end-to-end target
- **Crash-safe restarts**: orphans are finalized (`interrupted: true`), never re-run
- **Stable CLI exit codes** (`0/1/2/3/4`) and a *stdout-is-one-JSON* rule

Design axiom: **if a human won't read it, the machine must parse it.**

## Who is this for

- Harness authors who want their daemon drivable by *other agents and scripts*, not just humans
- Agent-framework authors who want one client that works across harnesses
- GUI authors who need a boring, testable control surface under a pretty face

## Reference implementation

[freehand-rs](https://github.com/iamsamyiok/freehand-rs) — a minimal Rust coding-agent
harness — implements ctlplane 0.1 end-to-end (daemon + `ctl` client + conformance).

Verify any implementation in one command:

```bash
python conformance/agentctl_conformance.py \
  --base-url http://127.0.0.1:8412 \
  --token-file ~/.freehand/daemon.json
```

## Documents

| Doc | What's in it |
|---|---|
| [SPEC.md](SPEC.md) | Normative protocol spec (v0.1) — endpoints, task state machine, events, cancel, reconciliation, exit codes, security |
| [SPEC.zh-CN.md](SPEC.zh-CN.md) | Chinese version of the specification |
| [conformance/](conformance/README.md) | Stdlib-only test suite: MUST-level checks, SKIP-degrading loop checks, opt-in shutdown test |
| [docs/ROADMAP.md](docs/ROADMAP.md) | Candidates for 0.2 (SSE push, task groups, artifacts) |

## Versioning

`MAJOR.MINOR`, additive-only minors (RFC 2119 vocabulary). Implementations declare
`protocol_version` in `/api/heartbeat` and in their discovery document.

## Status

Draft, v0.1.0 — stabilized against one production implementation (freehand-rs ≥ 0.6.6)
and its 33-check control-plane verification. Breaking changes will not happen silently
inside 0.x minors.

**Conformance record (2026-12-30):** freehand-rs main branch passes the suite
**14/14 MUST** (cancel DELETE answered in 0.30 s, terminal `cancelled` in 0.5 s;
budget → `timeout`; `since` semantics; capability negotiation).

## License

MIT — see [LICENSE](LICENSE).
