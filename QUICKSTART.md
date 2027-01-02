# Run OnToGraPh from a checkout

[Zion 1.0.0 overview](README.md) · [Italiano](docs/README.it.md) · [简体中文](docs/QUICKSTART.zh-Hans.md)

For the signed stable engine, see the [Zion install guide](docs/releases/1.0.0/README.md#install-and-upgrade). After verifying and installing the wheel, [run the contract and ranking examples](docs/releases/1.0.0/SDK.md) from outside the checkout to exercise the installed package.

You need Git and Python 3.10 or later with the standard sqlite3 module. Open a terminal. On Windows, use `py -3` wherever the examples use `python3`.

```sh
git clone https://github.com/sev7enITA/OntoGraph.git
cd OntoGraph
python3 dev.py doctor
python3 dev.py demo
python3 dev.py studio --port 0
```

Doctor prints your Python and SQLite versions and checks the Studio resources. The demo prints synthetic governance outcomes for two consumers. Studio prints a loopback URL with the port selected by your operating system. Open it for the Process Modeler, then open `/governance` on the same origin for Semantic Studio. Stop the server with Ctrl+C. The base commands work offline after cloning.

| Goal | Next step |
|---|---|
| Run tests or change code | `python3 dev.py test`. For development tools, install uv 0.13.7, then run `python3 dev.py setup` and `python3 dev.py lint`. [First contribution](CONTRIBUTING.md#first-contribution-in-five-minutes) |
| Use a glossary in an application | [Executable integration](docs/AGENT-INTEGRATION.md) and [Python API](docs/API.md) |
| Change a format or a review transition | [Protocol](docs/PROTOCOL.md) and [component contracts](docs/ARCHITECTURE.md) |

## Troubleshooting

| Symptom | Check and recovery |
|---|---|
| Python is missing, too old, or cannot import ontograph | Run `python3 --version` and switch to the cloned repository root. Select a supported interpreter, then rerun doctor. |
| sqlite3 is unavailable | Run `python3 -c "import sqlite3; print(sqlite3.sqlite_version)"`. Install a Python build that includes SQLite and rerun doctor with that executable. |
| A database is locked or read-only | Close the other writer, check permissions on the database **and its directory**, and retry. For a demo, choose a fresh writable directory. Keep the existing database and its journal together. |
| The Studio port is busy | Restart with `python3 dev.py studio --port 0` and open the URL printed by that process. |
| Studio assets are missing | Run doctor from a complete checkout or reinstall the attested wheel in a clean virtual environment. [Installation checks](docs/QUALITY-AND-PACKAGING.md) |
| Native tests are skipped | The OPA and WBS jobs install their own prerequisites. The SQL parser comes with the locked quality group. [Test profiles](docs/QUALITY-AND-PACKAGING.md) |
