# Roadmap

## Candidates already shipped in 0.2

(For reference — see `CHANGELOG.md` and `SPEC.md` for the normative text.)
Capability negotiation versioning, idempotency keys, task groups, artifacts
declaration, budgets beyond wall-clock, heartbeat lease, SSE event push,
token scopes, a stable error-code taxonomy, version negotiation, and named
conformance profiles.

## Candidates for 0.3 — nothing here is normative yet

- **Dependency-aware task groups.** 0.2's `task_group_id` (SPEC.md §17) is a
  flat label for aggregate status only. A 0.3 candidate is a DAG-shaped
  group where task B can declare "starts after task A reaches `done` and
  artifact X exists." This needs real multi-implementation experience with
  flat groups first — see "Governance" below.
- **Artifact byte transfer.** 0.2's artifacts contract (SPEC.md §18) is
  declare-and-report only; it does not define how a remote client fetches
  the bytes. A byte-range `GET /api/task/{id}/artifacts/{name}` endpoint is
  the likely 0.3 shape, gated behind a new `artifacts.fetch` capability.
- **A real `"profile"` field in the heartbeat.** 0.2 defines `core` /
  `standard` / `full` (SPEC.md §20) as a conformance-suite-side
  classification only. Once there is real ecosystem experience with what
  implementations actually commit to, 0.3 could let a daemon self-declare
  its profile in `/api/heartbeat`.
- **A dedicated "budget exceeded" exit code.** 0.2 keeps exit code `1`
  (generic failure) for a budget-exceeded task (SPEC.md §11) because adding
  a new exit code cannot be done additively the way a JSON field can — a
  script that does `if exit_code == 1: retry()` would silently mis-handle a
  new code `5` meaning something different. 0.3 should decide this
  deliberately, possibly alongside a MAJOR version bump if it can't be made
  safe as a MINOR.
- **Formal grammar for the event envelope and status object as JSON Schema
  so conformance can validate shapes mechanically.** Partially addressed in
  0.2 (`schemas/`); 0.3 should extend schema coverage to the heartbeat/
  discovery document in full and consider publishing the schemas as an
  AsyncAPI document for the event stream specifically, since AsyncAPI's
  message-centric model fits streaming semantics better than request/
  response-shaped OpenAPI (see `docs/research/existing-contracts.md` §3.10).
- **Audit log format.** 0.2's `security.audit_log` capability (SPEC.md §15)
  is deliberately advisory with no fixed format. 0.3 should propose one
  once at least two independent implementations have tried something and
  the common parts are visible.

## Candidates for 1.0

- **Stabilize the MUST/SHOULD boundary that moved provisionally in 0.2.**
  The `"code"` field in error bodies (SPEC.md §12) is SHOULD in 0.2
  specifically to avoid breaking a partially-upgraded 0.1 daemon; 1.0 is the
  natural point to promote it to MUST once ecosystem coverage is measured
  (not merely assumed).
- **A documented, lossless mapping to an A2A extension, if the A2A
  ecosystem converges on one for local-harness lifecycle.** See
  `docs/research/existing-contracts.md` §6 for why this is treated as a risk
  to actively watch, not a one-off decision made now. ctlplane's task state
  machine and capability list are kept small and mostly orthogonal to A2A's
  richer `Task` object specifically so this mapping stays simple either
  direction, should it become necessary.
- **Drop "Draft" status**, contingent on the interoperability milestone
  below, not on a calendar date.

## Governance and ecosystem proposals

- **RFC process.** For 0.1 and 0.2, changes have been proposed and reviewed
  as pull requests against this repository, per the note at the bottom of
  `SPEC.md`. As soon as a second independent implementation exists (see
  below), a lightweight RFC process (a numbered proposal doc in
  `docs/rfcs/`, open for comment before merge) should replace ad hoc PRs for
  anything touching a MUST rule — additive SHOULD/MAY clarifications can
  stay as regular PRs.
- **Reference implementations and the interoperability milestone.** v0.1 was
  stabilized against exactly one production implementation, freehand-rs.
  That is a single-implementation spec by construction, which is a known
  risk for any "contract" claim: a spec that only one codebase has ever
  implemented has not actually been tested for ambiguity. Before any 0.2
  section is promoted out of Draft, or any 0.3 work begins in earnest, this
  project should get freehand-rs and a second, independently-written
  harness (working name: **`learning-harness`**, not yet started) to both
  implement the full `standard` profile (SPEC.md §20) and run each other's
  conformance suite against the other's daemon. Divergent interpretations
  found that way are exactly the kind of ambiguity an RFC process (above)
  should then resolve in the spec text, not in either implementation's
  private judgment call.
- **Ecosystem promotion.** Once the dual-implementation interop check above
  passes, the next step is documenting ctlplane as a candidate "harness
  layer" companion to A2A server implementations (see
  `docs/research/existing-contracts.md` §5) — concretely, a short adapter
  guide showing how an A2A server agent's `SendMessage`/`GetTask`/
  `CancelTask` handlers can be implemented as thin wrappers over a ctlplane
  daemon's `/api/task`, `/api/task/{id}`, and `DELETE /api/task/{id}`. No
  specific adoption numbers are claimed or promised here; this is a
  documentation and tooling proposal, not a marketing claim.

## Non-goals (unchanged, restated for 0.2 readers)

No token streaming, no public-network mode, no tool-calling layer (that is
MCP's job), and no cross-process agent-to-agent peer semantics (that is
A2A's job, per `docs/research/existing-contracts.md`). ctlplane stays a
loopback control-plane contract between one harness and its own clients.
