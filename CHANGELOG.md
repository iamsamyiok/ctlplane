# Changelog

## 0.1.0 — 2026-12-30

First published draft.

- Spec: endpoints, task state machine, JSONL events with `since` semantics, immediate
  tree-kill cancellation, wall-clock budgets, restart reconciliation, shutdown
  finalization, client exit codes (`0/1/2/3/4`), single-JSON stdout rule, capability
  negotiation, redaction requirements, loopback security model.
- Conformance suite: `P*` plane checks (no model needed), `L*` loop checks (SKIP-degrading),
  opt-in shutdown check.
- English + Chinese normative texts.
- Reference implementation: freehand-rs (Rust).
