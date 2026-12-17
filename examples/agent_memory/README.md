# Agent memory policy in staging

Fetch PolicyWatcher's opt-in staging endpoint `/staging/agent-memory/signal` to a new directory. It serves a synthetic 30/90-day source pair.

```sh
python3 -m examples.agent_memory.intake \
  --signal /path/to/signal.json \
  --registry /path/to/new-registry.sqlite \
  --out /path/to/ontograph.json
```

The example verifies the source versions and offsets, resolves the exact scope, freezes an OnToGraPh candidate and exports the affected paths. The evidence remains insufficient for activation. The same signal bytes and handoff feed the PALO staging runner. The fixture accepts only the synthetic wording and scope.
