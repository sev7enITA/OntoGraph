# Public Python API

Generated from the Python declarations. The [Zion API examples](releases/1.0.0/SDK.md) explain inputs, results and failure states.

## Scoped SQL context projection

`from ontograph.sql_context import project_sql_context`

```python
project_sql_context(bundle: dict[str, Any], expected_release: str, allowed_columns: Set[str]) -> SqlContext
```

Select concepts mapped wholly to the caller's allowed table.column labels.

The caller supplies a trusted release digest and controls distribution of the
definitions. Verification establishes bundle integrity, independent of activation.

### SqlContext

| Key | Type |
|---|---|
| `release` | `str` |
| `effective_at` | `str` |
| `terms` | `list[GlossaryTerm]` |

### GlossaryTerm

| Key | Type |
|---|---|
| `id` | `str` |
| `term` | `str` |
| `definition` | `str` |
| `aliases` | `list[str]` |
| `columns` | `list[str]` |

## Typed semantic contracts

`ontograph.semantic_contract`

### `Contract`

```python
Contract(release: str, snapshot: str, scope: str, population: tuple[str, ...], grain: Mapping[str, tuple[str, ...]], requires_complete: bool = True)
```

Declared meaning of an answer within one release, snapshot and scope.

### `Witness`

```python
Witness(release: str, snapshot: str, scope: str, source: str, population: tuple[str, ...] | None = None, grain: Mapping[str, tuple[str, ...]] | None = None, complete: bool | None = None)
```

Evidence about one candidate, collected by an adapter from ``source``.

### `Assessment`

```python
Assessment(population: str, grain: str, coverage: str)
```

State of each contract dimension for one candidate.

### `Selection`

```python
Selection(selected: str | None, reason: str, assessments: Mapping[str, Assessment])
```

Candidate kept by the decision, its stable reason and all assessments.

### `evaluate_contract`

```python
evaluate_contract(contract: Contract, witness: Witness | None) -> Assessment
```

Assess one witness against the contract, dimension by dimension.

### `choose_candidate`

```python
choose_candidate(primary: str, candidates: Mapping[str, Witness | None], contract: Contract) -> Selection
```

Keep the primary unless it is contradicted and one alternative is fully verified.

A verified or merely unverified primary is kept. A contradicted primary is
replaced only by the single alternative verified in every dimension. With
no such alternative, or with several that this evidence cannot rank, no
candidate is selected. Mapping order never breaks a tie. The primary must
be a key of ``candidates``; its witness may be ``None``.

## Local candidate evidence and ranking

`ontograph.sql_prediction`

### `PredictionScope`

```python
PredictionScope(namespace: str, release_sha256: str, metadata_sha256: str, authority_sha256: str)
```



### `PredictionStore.__init__`

```python
PredictionStore.__init__(self, path: str | PathLike[str])
```



### `PredictionStore.view`

```python
PredictionStore.view(self, scope: PredictionScope) -> PredictionView
```



### `PredictionStore.observe`

```python
PredictionStore.observe(self, scope: PredictionScope, *, slot: str, signature: str, candidate: str, evidence_id: str, source: str, accepted: bool) -> bool
```

Insert one observation, returning False for exact replay.

### `PredictionStore.approve`

```python
PredictionStore.approve(self, scope: PredictionScope, *, slot: str, signature: str, candidate: str, evidence_id: str) -> bool
```

Authorize an accepted definition or clarification for a slot with no active rule.

### `PredictionStore.revoke`

```python
PredictionStore.revoke(self, scope: PredictionScope, *, slot: str, signature: str, evidence_id: str) -> bool
```

Retract this active approval and its evidence from future views.

### `PredictionView.rank`

```python
PredictionView.rank(self, slot: str, signature: str, candidates: Iterable[str]) -> tuple[str, ...]
```

Order allowed candidates by net evidence, preserving input order on ties.

### `PredictionView.approved`

```python
PredictionView.approved(self, slot: str, signature: str) -> _Approval | None
```

Return the active rule and its evidence ID, if explicitly approved.

The return alias `_Approval` is a pair `(candidate, evidence_id)` of strings. `PredictionScope.digest` is computed by the constructor. Call `store.view(scope)` to obtain a view.

## Lexical evidence helper

The wheel also includes `ontograph.sql_grounding`. `ground_scoped_sql_request` uses a pinned, already authorized `SqlContext` and caller-visible fields. The helper produces lexical references and candidates. See the [integration guide](AGENT-INTEGRATION.md).
