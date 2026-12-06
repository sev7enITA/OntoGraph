# Contributing to OnToGraPh

For a documentation correction, identify the page, the step you followed and the expected result. For a behaviour change, include a small synthetic example and the command or Studio action that reproduces it. Remove real records, customer identifiers, API keys and registry credentials from shared examples.

Read the [code of conduct](CODE_OF_CONDUCT.md) and [governance model](GOVERNANCE.md). Major new functionality requires automated tests in the same change. A bug fix should include a regression test that fails on the previous behavior when it can be reproduced safely.

Follow the configured [Ruff rules and formatting](pyproject.toml) for Python. Use clear names and explicit validation in JavaScript and PHP. Keep existing module and browser contracts, run `node --check` or `php -l` for edited files, and exercise the applicable browser or PHP tests. Document any necessary deviation in the pull request.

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

## Code review

Review the exact PR revision and read the full diff. Check that the change addresses the stated problem, preserves caller behavior and adds a regression test when it fixes a bug or changes a contract. Check release identities, hashes, authorization and data handling where the change crosses those boundaries. Run the relevant commands from the quality guide and inspect the resulting artifacts. For public site changes, exercise the affected locale and entry point.

Record material findings and the revision reviewed in GitHub. Resolve blocking findings and ask the reviewer to approve the revised commit. Record review by a human other than the author before release. For the OpenSSF review evidence, track the number of proposed changes and the number reviewed by another human, including the review URLs and release range.

Use the existing project copyright notice and SPDX identifier in new first-party sources that support comments. Retain upstream notices and the accompanying license files for vendored code. Data formats that do not accept comments and binary assets use their applicable accompanying notices.

## First contribution in five minutes

After [setup](QUICKSTART.md), run `python3 dev.py doctor` and `python3 -m unittest discover -s tests -p test_workbook.py -v`. Pick the [first-contribution task](https://github.com/sev7enITA/OntoGraph/issues/6) or one small documentation correction. Reproduce the original step, change one example and rerun its check. In the PR include the environment, command and observed result. Changes to hashing, transitions or roles also require protocol review.

Main requires signed commits, a pull request and successful checks. Use your own registered signing key for branch commits or GitHub's verified web commit flow. Merge a signed branch through GitHub. The current reviewer and open succession task are listed in the [assessment register](docs/ASSESSMENTS.md).
