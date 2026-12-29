# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Serve the Qwen GPU research configuration through BIRD's standard ADK HTTP API."""

import argparse
from pathlib import Path
from .bird_grounded_server import build_service
from .bird_interact import load_catalog


def main():
    import httpx
    import uvicorn
    from shared.config import settings

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("catalog", type=Path)
    parser.add_argument("--gateway", default="http://127.0.0.1:18453")
    parser.add_argument(
        "--output-precision-retry",
        action="store_true",
        help="After a first result mismatch, spend one available inspection on numeric output types.",
    )
    args = parser.parse_args()

    async def infer(system, prompt):
        async with httpx.AsyncClient(trust_env=False, timeout=780) as client:
            response = await client.post(
                args.gateway.rstrip("/") + "/complete",
                json={
                    "role": "actor",
                    "max_tokens": 1100,
                    "messages": [
                        {"role": "system", "content": system},
                        {"role": "user", "content": prompt},
                    ],
                },
            )
            response.raise_for_status()
            return response.json()["text"]

    if args.output_precision_retry:
        parser.error("SEG does not permit diagnostic SQL probes")
    app = build_service(load_catalog(args.catalog), infer)
    uvicorn.run(app, host="127.0.0.1", port=settings.system_agent_port)


if __name__ == "__main__":
    main()
