# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Run the secondary catalog table-recall diagnostic on the frozen BIRD inputs."""

import argparse
import json
import time
from collections import Counter, defaultdict
from pathlib import Path

from ontograph.model import digest, require

from .bird import choose_terms, file_digest, read_jsonl
from .bird_score import paired
from .nvidia_local_embeddings import embed


def reference_tables(sql, candidates):
    from sqlglot import exp, parse_one
    from sqlglot.optimizer.scope import traverse_scope

    canonical = {name.casefold(): name for name in candidates}
    references = set()
    expression = parse_one(sql, dialect="sqlite")
    for scope in traverse_scope(expression):
        for _, source in scope.selected_sources.values():
            if isinstance(source, exp.Table):
                resolved = canonical.get(source.name.casefold())
                if resolved is None:
                    raise ValueError(f"Unknown source table {source.name}")
                references.add(resolved)
    if not references:
        raise ValueError("Reference SQL has no physical table")
    return references


def read_table_vectors(dsn):
    from psycopg import connect

    target_tables = defaultdict(dict)
    with connect(dsn) as conn, conn.cursor() as cur:
        cur.execute("SET TRANSACTION READ ONLY")
        cur.execute("""
            SELECT database_name, langchain_metadata->>'name', embedding::text
            FROM vdb.data_objects_layer WHERE label='Table'
            ORDER BY database_name, langchain_metadata->>'name'
        """)
        for database, name, vector in cur:
            require(name not in target_tables[database], f"Duplicate NVIDIA table {database}.{name}")
            target_tables[database][name] = json.loads(vector)
    return target_tables


def run(args):
    import numpy as np
    from sqlglot.errors import SqlglotError

    catalog = json.loads(args.catalog.read_text(encoding="utf-8"))
    questions = read_jsonl(args.questions)
    require(len(questions) == args.expected_count, "Question count disagrees with the frozen cohort")
    gold = {row["question_id"]: row for row in read_jsonl(args.gold)}
    require(len(gold) == len(questions), "Expected one gold query per question")
    if args.pg:
        target_tables = read_table_vectors(args.pg)
    else:
        target_tables = json.loads(args.vector_snapshot.read_text(encoding="utf-8"))
    require(set(target_tables) == set(catalog), "Catalog coverage mismatch")
    names = {db: sorted(rows) for db, rows in target_tables.items()}
    vectors = {db: np.array([rows[key][:768] for key in names[db]], dtype=float)
               for db, rows in target_tables.items()}
    vectors = {db: items / np.linalg.norm(items, axis=1, keepdims=True) for db, items in vectors.items()}
    args.output.mkdir(parents=True, exist_ok=False)
    if args.pg:
        with (args.output / "table-vectors.json").open("x", encoding="utf-8") as stream:
            json.dump(target_tables, stream, sort_keys=True, separators=(",", ":"))
    rows = []
    excluded = {}
    start = time.monotonic()
    with (args.output / "rows.jsonl").open("x", encoding="utf-8") as log:
        for offset in range(0, len(questions), 16):
            batch = questions[offset:offset+16]
            query_vectors = embed([row["question"] for row in batch], "query")
            for row, query_vector in zip(batch, query_vectors):
                db, qid = row["db_id"], row["question_id"]
                require(gold[qid]["db_id"] == db, "Question and reference database mismatch")
                try:
                    expected = reference_tables(gold[qid]["SQL"], names[db])
                except (ValueError, SqlglotError) as error:
                    excluded[qid] = str(error)
                    continue
                term_rank = choose_terms(catalog[db]["glossary"], row["question"])
                ontology_rank = list(dict.fromkeys([term["columns"][0].split(".", 1)[0] for term in term_rank] + names[db]))
                require(set(ontology_rank) == set(names[db]), "Table scopes differ")
                query = np.array(query_vector, dtype=float)
                similarities = vectors[db] @ (query / np.linalg.norm(query))
                native_rank = [key for key, _ in sorted(zip(names[db], similarities), key=lambda x: (-x[1], x[0]))]
                for arm, rank in (("ontograph", ontology_rank), ("nvidia_catalog", native_rank)):
                    outcome = {"question_id": qid, "db_id": db, "arm": arm, "gold_tables": sorted(expected), "rank": rank,
                               "metrics": {str(k): {"recall": len(expected & set(rank[:k])) / len(expected),
                                                    "all_tables": int(expected <= set(rank[:k]))}
                                           for k in (1, 3, 5)}}
                    rows.append(outcome)
                    print(json.dumps(outcome), file=log, flush=True)
            if offset % 80 == 0:
                print(f"Embedded {offset+len(batch)}/{len(questions)} questions", flush=True)
    counts = defaultdict(dict)
    for arm in ("ontograph", "nvidia_catalog"):
        group = [row for row in rows if row["arm"] == arm]
        for k in ("1", "3", "5"):
            counts[arm][k] = {"n": len(group), "all_tables": sum(row["metrics"][k]["all_tables"] for row in group),
                              "mean_recall": sum(row["metrics"][k]["recall"] for row in group) / len(group)}
    paired_top3 = paired([dict(row, official=row["metrics"]["3"]["all_tables"]) for row in rows],
                         "ontograph", "nvidia_catalog")
    single = [row for row in rows if len(row["gold_tables"]) == 1]
    paired_single_top1 = paired([dict(row, official=row["metrics"]["1"]["all_tables"]) for row in single],
                                "ontograph", "nvidia_catalog") if single else None
    result = {"input_count": len(questions), "excluded": excluded, "table_counts": {key: len(rows) for key, rows in names.items()},
              "scores": counts, "paired_top3": paired_top3, "paired_single_table_top1": paired_single_top1, "seconds": round(time.monotonic()-start, 3),
              "db_table_vectors": sum(map(len, names.values())), "questions_sha256": file_digest(args.questions),
              "gold_sha256": file_digest(args.gold), "catalog_sha256": file_digest(args.catalog),
              "vector_snapshot_sha256": digest(target_tables)}
    (args.output / "report.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for argument in ("catalog", "questions", "gold", "output"):
        parser.add_argument(argument, type=Path)
    vectors = parser.add_mutually_exclusive_group(required=True)
    vectors.add_argument("--pg", help="Loopback catalog DSN")
    vectors.add_argument("--vector-snapshot", type=Path, help="Use the same table embeddings as a prior run")
    parser.add_argument("--expected-count", type=int, default=500)
    run(parser.parse_args())


if __name__ == "__main__":
    main()
