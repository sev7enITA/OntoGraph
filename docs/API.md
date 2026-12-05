# Public Python API

Generated from the supported SQL projection. See the [integration guide](AGENT-INTEGRATION.md) for executable examples.

`from ontograph.sql_context import project_sql_context`

```python
def project_sql_context(bundle: dict[str, Any], expected_release: str, allowed_columns: Set[str]) -> SqlContext
```

Select concepts mapped wholly to the caller's allowed table.column labels.

The caller supplies a trusted release digest and controls distribution of the
definitions. Verification establishes bundle integrity, independent of activation.

## SqlContext

| Key | Type |
|---|---|
| `release` | `str` |
| `effective_at` | `str` |
| `terms` | `list[GlossaryTerm]` |

## GlossaryTerm

| Key | Type |
|---|---|
| `id` | `str` |
| `term` | `str` |
| `definition` | `str` |
| `aliases` | `list[str]` |
| `columns` | `list[str]` |
