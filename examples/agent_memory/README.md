# Agent memory policy in staging

Fetch PolicyWatcher's opt-in staging endpoint `/staging/agent-memory/signal` to a new directory. It serves a synthetic 30/90-day source pair.

```sh
python3 -m examples.agent_memory.intake < /path/to/signal.json > /path/to/ontograph.json
```

The example uses a temporary SQLite registry. It verifies the source versions and offsets, resolves the exact scope, freezes an OnToGraPh candidate and exports the affected paths. The evidence remains insufficient for activation. The same signal bytes and handoff feed the PALO staging runner. The fixture accepts only the synthetic wording and scope.
