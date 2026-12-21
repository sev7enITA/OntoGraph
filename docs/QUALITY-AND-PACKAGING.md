# Development checks and candidate verification

The installed engine requires Python 3.10+ and standard SQLite. CI checks the installed wheel on 3.10 and 3.13. The quality job uses 3.13 with the locked developer group. The WBS integration uses Python 3.12, its own locked group and system LibreOffice.

## Reproduce the checks

From the repository root with uv 0.13.7 and Python 3.13 available:

```sh
uv sync --locked --no-default-groups --group quality --extra rdf --extra mcp --python 3.13
.venv/bin/ruff check ontograph tools tests examples deploy
.venv/bin/ruff format --check ontograph/sql_context.py tools/check_{architecture,install,site_contracts}.py tools/run_quality_suite.py
.venv/bin/mypy
.venv/bin/python tools/check_architecture.py
.venv/bin/python tools/check_source_notices.py
.venv/bin/python tools/check_site_contracts.py
.venv/bin/coverage run -m tools.run_quality_suite
.venv/bin/coverage combine
.venv/bin/coverage report
SOURCE_DATE_EPOCH=$(git log -1 --format=%ct) .venv/bin/python -m build --no-isolation
```

Ruff checks syntax, imports and selected correctness errors across first-party Python. Format checking and type checking start with the listed files and the documented SQL projection. The quality suite installs SQLGlot and the optional RDF and MCP engines, and permits only the two named native skips. OPA and WBS run in their own jobs. PRs exercise the OPA pilot. The registry restricts receipt imports to its approved events and branch.

CI measures line and branch coverage of the engine, then appends CLI validation and the HTML/JSON demo. The [workflow](../.github/workflows/quality.yml) sets a combined floor of 88.20% against the measured Linux baseline of 88.21%, requires at least 90% of statements and 80% of branches across the engine, and requires 90% coverage of changed engine lines. The PR report compares executable engine lines to the merge base. The coverage artifact includes machine-readable files, per-file HTML and the PR diff when applicable. Native integrations have separate jobs. A browser check exercises all five Finance scenarios and the research article reader in English and Simplified Chinese with synthetic data. The hosted login and production configuration are outside this check.

## Install the tested wheel

The build produces a source distribution and builds the wheel from that archive. The wheel contains the CLI, both Studio views, bundled JS/CSS, the synthetic glossary and Studio research fixtures. Additional research and hosted deployment tools are available from the source checkout. From a clean directory containing the wheel:

```sh
python3 -m venv installed
installed/bin/python -m pip install --no-index --no-deps ./ontograph-*.whl
installed/bin/python -m ontograph demo
installed/bin/python -m ontograph studio
```

## Upgrade an installed engine

Record the installed version, verify the replacement release signatures and save local registry and draft backups before upgrading. An existing virtual environment can install the new wheel with `python -m pip install --no-deps --upgrade FILE.whl`. Run `python -m ontograph validate` on a synthetic fixture and try the documented Studio entry points before using the upgraded environment with existing data. Keep the prior wheel and restore only a compatible backup when rolling back. Check the changelog and supported interface notes for format changes.

## Verify a reproducible build

Use a clean checkout of the exact full commit, Python 3.13, uv 0.13.7 and the locked quality group. The build timestamp comes from the source commit. The `reproduce-package` job installs the locked tools on a second Ubuntu 24.04 runner and rebuilds the wheel and source archive. It compares all files byte for byte with `python-candidate` and publishes `reproducible-package-sha256` in the same run.

To verify independently, run the same locked build from your own clean checkout and compare its two SHA-256 digests with that manifest. Record the full commit, runner or OS, Python version, both digests and any differences. Retain the report alongside the candidate's provenance.

## Verify a candidate

The `python-candidate` workflow artifact holds the wheel and source archive. After both offline install jobs and the second-runner rebuild pass on main, GitHub signs provenance for those exact files. Record the full main commit from the run independently. Download the artifact to an empty directory and verify both subjects:

```sh
gh run download "$RUN_ID" -R sev7enITA/OntoGraph -n python-candidate -D candidate
for file in candidate/*; do
  gh attestation verify "$file" -R sev7enITA/OntoGraph \
    --signer-workflow sev7enITA/OntoGraph/.github/workflows/quality.yml \
    --source-ref refs/heads/main --source-digest "$COMMIT"
done
```

The workflow ends after candidate verification. The release owner signs the approved package files and verifies the public downloads using the [release verification procedure](RELEASE-VERIFICATION.md). Existing SourceForge snapshots and research tags have their own history.

## Dependency and security maintenance

Dependabot tracks GitHub Actions, the uv lockfile and the research-room browser dependency weekly. Dependency review evaluates high and critical findings introduced by PRs. CodeQL uses GitHub's default setup for Python, JavaScript/TypeScript and Actions. PHP gets a syntax check and requires separate gateway review. The CI maintainer reviews pinned OPA, runner software and the versions and license files of vendored browser libraries. These inputs have update paths outside the Python lock. Runtime dependencies remain empty.

## Runtime checks before release

The installed-wheel checks exercise the CLI, API and both Studio views under Python development mode on 3.10 and 3.13. Development mode adds runtime checks and diagnostic output. Resource warnings are treated as errors for the check and its CLI subprocesses. Coverage tracing, the browser checks and the hosted PHP tests run before the package is built. Keep the two installed-wheel logs with the attestations for each major release candidate, including candidates that are later withdrawn.

## Release evidence and retention

GitHub retains workflow artifacts for 90 days under the current repository setting. Before distributing a release, the release maintainer retains the wheel and source archive, SHA-256 sums, verification JSON, workflow URL, source SHA and an independently stored copy of the signed attestation. Validate the downloaded bytes at each mirror. Keep the released files and their detached signatures available through both distribution channels.

For a release, the designated signer creates an annotated, signed version tag on the attested main commit. Verify the tag locally (`git verify-tag TAG`) against the published release key before publishing. The version-tag workflow waits for the byte comparison and instrumented offline installs. It verifies the tag signature against the pinned OpenPGP fingerprint, checks the tag name and target commit, and verifies the existing main attestations for the rebuilt files. On rotation, update the published key and the workflow fingerprint together and verify the replacement key with the release owner. Preserve the verification records for earlier releases.

The quality environment also runs weekly. Only trusted main pushes cache locked quality dependencies. PRs exercise fresh installs. To reproduce the editor environment, open this checkout with Dev Containers and use its post-create command. CI exercises that command as the container user when its definition changes. Native WBS and OPA have dedicated workflows.
