# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Build a bounded final SQL request from the question and paid BIRD observations."""

import ast
import json
import re

DDL_START = re.compile(r'^\s*"?CREATE"?\s+TABLE\s', re.I | re.M)
DDL_END = re.compile(r'^\s*\)\s*;', re.M)


def compact_schema(schema):
    """Keep table definitions and representative nested keys from the returned examples."""
    tables = []
    for part in DDL_START.split(schema)[1:]:
        end = DDL_END.search(part)
        if end is None:
            continue
        ddl = 'CREATE TABLE ' + ' '.join(part[:end.end()].split())
        paths = {}
        for match in re.finditer(r'\{[^\n]{1,6000}\}', part[end.end():]):
            try:
                sample = ast.literal_eval(match.group(0))
            except (ValueError, SyntaxError, RecursionError):
                continue
            def walk(obj, prefix=""):
                if not isinstance(obj, dict) or len(paths) >= 24:
                    return
                for name, value in obj.items():
                    key = f"{prefix}.{name}" if prefix else str(name)
                    if isinstance(value, dict):
                        walk(value, key)
                    elif len(paths) < 24:
                        paths[key] = None
            walk(sample)
        tables.append(ddl + ('\nSample JSON paths: ' + ', '.join(paths) if paths else ''))
    return '\n'.join(tables) if tables else schema


def concise_observations(question, events, full_paid_schema=None):
    """Use only outputs the agent actually received, with earlier duplicates removed."""
    seen = {}; answers = []; schema = ""
    for e in events:
        tool = e.get('tool')
        value = e.get('result')
        if not isinstance(value, str):
            continue
        if tool == 'submit_sql':
            raise ValueError('This recovery is for a phase without a submission.')
        if tool == 'get_schema':
            # The stock logger truncates. Accept a full copy only if its prefix exactly matches the logged response.
            prefix = value.removesuffix('...<truncated>')
            verified = full_paid_schema and full_paid_schema.startswith(prefix)
            schema = compact_schema(full_paid_schema if verified else value)
        elif tool == 'ask_user':
            answers.append([e.get('args', {}).get('question', ''), value])
        elif tool in ('get_knowledge_definition','get_column_meaning','get_all_column_meanings','execute_sql','get_all_knowledge_definitions'):
            args = e.get('args') or {}
            key = (tool, json.dumps(args, sort_keys=True))
            seen.pop(key, None)
            seen[key] = [tool, args, value]
    # Give clarification and specific definitions priority over exploratory results.
    definitions = [v for v in seen.values() if v[0] in ('get_knowledge_definition','get_column_meaning')]
    probes = [v for v in seen.values() if v[0]=='execute_sql']
    general = [v for v in seen.values() if v[0].startswith('get_all_')]
    def bounded(items, limit):
        chosen=[];left=limit
        for tool, args, val in reversed(items):
            line = f'{tool} {json.dumps(args,ensure_ascii=False)[:650]}\n{val[:1800]}'
            if len(line)<=left:
                chosen.append(line);left-=len(line)+1
        return '\n'.join(reversed(chosen))
    return '\n\n'.join(x for x in [
        'Request\n'+question, 'User clarifications\n'+json.dumps(answers,ensure_ascii=False)[:3500] if answers else '',
        'Observed schema\n'+schema[:14500] if schema else '',
        bounded(definitions,6500),bounded(probes,3800),bounded(general,2200),
    ] if x)


FINAL_ACTION = (
    "Produce the single read-only PostgreSQL query to submit now. You have one submission left. "
    "Use only the request and previously obtained observations. Use exact physical identifiers and JSON paths. "
    "Compute the requested business formula at the requested grain. Return only the requested columns, "
    "and implement the requested output order and ties. Return one JSON object with a sql string."
)
