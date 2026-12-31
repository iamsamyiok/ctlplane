# ctlplane examples

`minimal_client.py` is a stdlib-only Python client demonstrating the full
**submit -> poll/events -> cancel** flow defined in `SPEC.md`.

## Run it against the bundled mock server (no real daemon needed)

```bash
cd ctlplane
python examples/minimal_client.py --use-mock
```

This starts `conformance/mock_server.py` in-process, submits a `sleep 6`
task, polls its status and event stream using the `since=` cursor until it
reaches a terminal state, then issues a (now-idempotent) cancel against the
already-terminal task to demonstrate that `DELETE` on a finished task simply
returns its current status rather than erroring.

## Run it against a real ctlplane daemon

```bash
python examples/minimal_client.py \
  --base-url http://127.0.0.1:8412 \
  --token-file ~/.freehand/daemon.json
```

Exit code `0` on success, `1` if the submission never produced a `task_id`,
`4` on a usage error (missing connection info) -- consistent with the
client exit-code contract in `SPEC.md` \u00a711 (this example is illustrative,
not the full reference CLI, so it does not implement every exit code).
