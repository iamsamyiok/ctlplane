# Changelog

## 0.2.2 — 2027-01-01

- Token header standardized (SPEC §3/§4): `X-Ctlplane-Token` is now the
  standard header every 0.2.2 daemon MUST accept; the discovery document
  MUST declare `"token_header"` naming the accepted header, and clients
  MUST send the token in the declared header. Legacy implementation-defined
  headers (e.g. `X-Freehand-Token`) remain accepted during a compatibility
  period; clients facing a pre-0.2.2 discovery document (no
  `token_header`) SHOULD send both the standard and the known legacy
  header. Fixes the cross-implementation 401 observed in dual-agent
  interop testing (learning-harness client vs freehand-rs v0.6.5 daemon).
- Conformance: new P07 (standard header accepted) and P08
  (`token_header` declaration consistent with actual acceptance; SKIP
  when no discovery document is given). Mock reference server accepts
  both headers and writes a discovery document with `token_header`
  (`--discovery-file`).

## 0.2.1 — 2027-01-01

- Parallel execution as opt-in capability `tasks.parallel` (SPEC §6.1):
  serial remains the default; a parallel daemon advertises the capability
  and reports `max_concurrency`/`running_count`/`current_tasks` in the
  heartbeat. `queue_pos` clarified as FIFO ordinal, not a wait estimate.
- Three-tier token mapping for `auth.scopes` (SPEC §4.1): read / submit
  (cancel own tasks only) / admin; discovery document gains
  `tokens:{read,submit,admin}` (legacy `token` = admin), file mode 0600.
- Conformance: S01 now exercises the read tier when given `--read-token`
  or `tokens.read` in the token-file (previously always SKIP); new C01
  verifies two tasks running simultaneously under `tasks.parallel`.
  Mock reference server implements both (max_concurrency=3, tier tokens).

## 0.2.0 — 2026-12-31

Additive-only minor release. Every 0.1.0 MUST rule, endpoint shape, terminal
state, exit code and error shape is unchanged; see `SPEC.md` §21 for the
line-by-line compatibility audit. Nothing in this release requires a 0.1
client or a 0.1 daemon to change anything.

- Spec: capability negotiation versioning (`capabilities.negotiate`),
  idempotency keys (`idempotency.key`), task groups
  (`tasks.groups` + `GET /api/task-groups/{group_id}`), artifacts contract
  (`artifacts.declare`), budgets beyond wall-clock
  (`budgets.quota` — token/cost caps), heartbeat lease (`heartbeat.lease`),
  event subscription via Server-Sent Events (`events.sse` +
  `GET /api/events/{id}/stream`), explicit resume semantics for the existing
  `since=` cursor, token scopes (`auth.scopes`), a stable 9-code error
  taxonomy with an additive `code` field, version negotiation via the
  `X-Ctlplane-Protocol-Version` header/query param with a deprecation
  policy, an advisory append-only audit log (`security.audit_log`), and
  three named conformance profiles (`core` / `standard` / `full`).
- Schemas: added `schemas/` with JSON Schema (draft 2020-12) documents for
  task submission, task status, the event envelope, the error body, the
  heartbeat/capabilities document, and the artifact object.
- Conformance: extended `conformance/agentctl_conformance.py` with v0.2
  checks (V01–V02, L11, I01–I02, G01, A01, B01, E01, S01) alongside every
  original v0.1 check (P01–P06, L01–L06, L08–L10), unmodified. Added
  `conformance/mock_server.py`, a stdlib-only reference server implementing
  every v0.1 and v0.2 capability so the full suite runs offline with no
  model backend. See `conformance/README.md` for the actual run log.
- Examples: added `examples/minimal_client.py`, a stdlib-only submit→
  events→cancel client runnable against the mock server or a real daemon.
- Docs: added `docs/research/existing-contracts.md` surveying MCP, A2A, the
  two unrelated "ACP" projects, ANP, FIPA ACL, framework-internal handoffs
  (OpenAI Agents SDK, LangGraph, CrewAI), and the JSON-RPC/OpenAPI/AsyncAPI
  substrates, with ctlplane's three-layer positioning argument. Updated
  `docs/ROADMAP.md` with a 0.3/1.0 path and governance proposals. Rewrote
  `README.md` with the three-layer diagram and profile table. Synced
  `SPEC.zh-CN.md` (0.1 chapters 3-15 retained verbatim, 0.2 chapters added;
  English remains the normative source).

## 0.1.0 — 2026-12-30

First published draft.

- Spec: endpoints, task state machine, JSONL events with `since` semantics,
  immediate tree-kill cancellation, wall-clock budgets, restart
  reconciliation, shutdown finalization, client exit codes (0/1/2/3/4),
  single-JSON stdout rule, capability negotiation, redaction requirements,
  loopback security model.
- Conformance suite: P* plane checks (no model needed), L* loop checks
  (SKIP-degrading), opt-in shutdown check.
- English + Chinese normative texts.
- Reference implementation: freehand-rs (Rust).
