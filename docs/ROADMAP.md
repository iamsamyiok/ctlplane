# Roadmap

Candidates for **ctlplane 0.2** — nothing here is normative yet.

- **Push events (SSE)**: `GET /api/events/{id}/stream` (Server-Sent Events) as an
  alternative to `?since=N` polling. Capability: `events.sse`.
- **Task groups**: submit N tasks under one group id; aggregate status endpoint.
  Capability: `tasks.groups`.
- **Artifacts**: declare expected output files per task so clients can fetch them
  without knowing the sandbox layout. Capability: `artifacts`.
- **Stdin/filesystem constraints**: deny-network or read-only-workdir flags per task.
- **Multi-queue priorities**: `priority` field for ordered queues (still serial).
- **Formal grammar**: publish the event envelope and status object as JSON Schema so
  conformance can validate shapes mechanically.

Non-goals stay non-goals: no token streaming, no public-network mode, no tool layer.
