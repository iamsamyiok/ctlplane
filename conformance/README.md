# Conformance suite

Stdlib-only Python 3.8+ client that verifies a running ctlplane daemon against the
**MUST** rules of [SPEC.md](../SPEC.md).

```bash
# most common: point it at your daemon and its discovery document
python conformance/agentctl_conformance.py \
  --base-url http://127.0.0.1:8412 \
  --token-file ~/.freehand/daemon.json

# explicit token + custom header name
python conformance/agentctl_conformance.py \
  --base-url http://127.0.0.1:9000 \
  --token "$TOKEN" --header X-My-Token

# include the destructive shutdown check (kills the daemon at the end)
python conformance/agentctl_conformance.py --base-url ... --token-file ... --with-shutdown
```

## Check tiers

| Tier | Meaning |
|---|---|
| `P*` | **Plane checks** — need no model backend (heartbeat schema, auth, 404s) |
| `L*` | **Loop checks** — submit real tasks; need a working provider behind the daemon |
| PASS / WARN / SKIP / FAIL | MUST failures exit code 1; SHOULD shortfalls are WARN; unavailable loop checks SKIP with a reason |

Loop tasks used by the suite are tiny (a `sleep 25` shell command for cancel/budget tests
and two one-word replies). The suite prints per-check lines and a summary; `--json-report`
writes a machine-readable copy.
