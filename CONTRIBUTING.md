# Contributing to OnToGraPh

For a documentation correction, identify the page, the step you followed and the expected result. For a behaviour change, include a small synthetic example and the command or Studio action that reproduces it. Remove real records, customer identifiers, API keys and registry credentials from shared examples.

## Run the reference checks

From the checkout root, with Python 3.10 or later:

```sh
python3 -m ontograph validate examples/aurora-21.json
python3 -m unittest discover -s tests -v
```

For Studio changes, run `python3 -m ontograph studio` and check both the Process Modeler and Semantic Studio. For glossary changes, run the [two-scope example](docs/AGENT-INTEGRATION.md#run-the-projection) to exercise inclusion and exclusion. For changes to release arguments, hashes, roles or transitions, update the [protocol](docs/PROTOCOL.md).

In a pull request, describe the observable change, the checks you ran, and any known limits. If reporting a benchmark result, identify the agent, simulator, task split, scoring procedure and any development reuse. Attach per-question outcomes where redistribution is permitted.

## Maintainer checks

Use the [quality and packaging guide](docs/QUALITY-AND-PACKAGING.md) to reproduce the SQL-enabled suite, check the installed distribution and verify candidate provenance. Changes to package imports, public APIs or bilingual examples follow the [architecture and content contracts](docs/ARCHITECTURE.md).
