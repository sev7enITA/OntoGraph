# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Freeze a physical-column projection of NVIDIA's compiled BIRD catalog."""

import argparse
import json
from collections import defaultdict
from pathlib import Path

from ontograph.model import require

from .bird import file_digest, snapshot_path
from .evaluate import table_schema


def freeze(args):
    from psycopg import connect

    catalog = json.loads(args.catalog.read_text(encoding="utf-8"))
    columns = {}
    for db, entry in catalog.items():
        path = snapshot_path(args.db_root, db)
        require(file_digest(path) == entry["db_sha256"], f"Database bytes changed for {db}")
        _, _, names = table_schema(path)
        columns[db] = {name.casefold(): name for name in names}
    descriptions = defaultdict(lambda: defaultdict(set))
    with connect(args.pg) as conn, conn.cursor() as cur:
        cur.execute("SET TRANSACTION READ ONLY")
        cur.execute("""
            SELECT database_name, langchain_metadata->>'table_name',
                   langchain_metadata->>'source_column', langchain_metadata->>'content'
            FROM vdb.semantic_layer WHERE label = 'ColumnAttribute' AND database_name = ANY(%s)
        """, (list(catalog),))
        for db, table, column, content in cur:
            require(db in columns and table and column and content, f"Incomplete NVIDIA column mapping in {db}")
            qualified = columns[db].get(f"{table}.{column}".casefold())
            require(qualified, f"Unknown NVIDIA column in SQLite schema: {db}.{table}.{column}")
            descriptions[db][qualified].add(content.strip())
    require(set(descriptions) == set(catalog), "NVIDIA compiled attributes must cover all catalog databases")
    document = {"catalog_sha256": file_digest(args.catalog), "glossaries": {}}
    for db, patterns in sorted(descriptions.items()):
        document["glossaries"][db] = {"terms": [
            {"term": column, "columns": [column], "definition": "\n".join(sorted(values))}
            for column, values in sorted(patterns.items())
        ]}
        print(f"{db}: {len(patterns)} columns with NVIDIA descriptions")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(document, stream, ensure_ascii=False, indent=2)
        print(file=stream)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("catalog", type=Path)
    parser.add_argument("db_root", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--pg", required=True, help="Read-only catalog DSN")
    freeze(parser.parse_args())


if __name__ == "__main__":
    main()
