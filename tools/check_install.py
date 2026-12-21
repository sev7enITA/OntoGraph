# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Run with the isolated interpreter containing the installed wheel."""

import json
from importlib.metadata import distribution
from pathlib import Path
import subprocess
import sys
import tempfile
from urllib.request import urlopen

from ontograph import __version__
from ontograph.sql_context import project_sql_context
from ontograph.studio import ASSETS


def main():
    package = distribution("ontograph")
    assert package.version == __version__
    extras = set(package.metadata.get_all("Provides-Extra") or [])
    assert extras == {"rdf", "mcp"}
    for requirement in package.requires or []:
        _, separator, marker = requirement.partition(";")
        assert separator and marker.strip() in {f"extra == '{name}'" for name in extras}, requirement
    assert Path(package.locate_file("ontograph")).resolve().is_relative_to(Path(sys.prefix).resolve())
    with tempfile.TemporaryDirectory() as work:
        cli = [sys.executable, "-I", "-X", "dev", "-W", "error::ResourceWarning", "-m", "ontograph"]
        subprocess.run(cli + ["demo", "--report", "demo.json", "--html", "demo.html"], cwd=work, check=True)
        for name in ("demo.json", "demo.html"):
            assert (Path(work) / name).stat().st_size > 0
        report = json.loads(subprocess.check_output(cli + ["verification-priority"], cwd=work))
        assert report["prioritized"]["mismatches"] == 2
        assert report["criticality_only"]["mismatches"] == 0
        with subprocess.Popen(
            cli + ["studio", "--port", "0"], cwd=work, text=True, stdout=subprocess.PIPE
        ) as studio:
            try:
                url = studio.stdout.readline().strip().split()[-1]
                assert url.startswith("http://127.0.0.1:")
                for route in sorted(set(ASSETS) | {"/", "/api/bootstrap"}):
                    with urlopen(url + route, timeout=10) as response:
                        assert response.status == 200 and response.read(), route
                with urlopen(url + "/examples/studio-orders.release.json", timeout=10) as response:
                    bundle = json.load(response)
                terms = project_sql_context(
                    bundle, bundle["release"], {"returns.received_units", "returns.status"}
                )
                assert [term["term"] for term in terms["terms"]] == ["Returned units"]
            finally:
                studio.terminate()
                studio.wait(timeout=10)
    print(f"Installed {package.version}, checked both Studio views and {len(ASSETS)} asset routes")


if __name__ == "__main__":
    main()
