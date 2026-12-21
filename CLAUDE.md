# CLAUDE.md — ometeotl

> Two rules shape this file. **A constraint without a reason gets deleted by the next person**, so every rule says what it protects. **A constraint without a check gets violated within three weeks**, so wherever a command can replace a sentence, the command is written down.

---

## Standing instructions

- **No commit, push or PR without an explicit instruction from the developer.**
- **Working language: English** for code, docstrings, tests, commits and the doc-site. `specs_EN.md` is authoritative; `specs_FR.md` is a translation.
- **Run Black after every code addition** (`$PY -m black src tests`). Code must be PEP8-compliant.
- **Propose code first, then stop.** Update the doc-site (`doc-site/content/en/documentation/`) only **after** the developer has validated the code proposal. Documentation written against unvalidated code has to be rewritten.
- **`examples/` is exempt from the DRY policy** unless the prompt says otherwise. Labs are deliberately self-contained so they can be read in isolation.

## Repository state

ometeotl is an abstract, teleologically neutral Python library for representing, generating, validating, serializing and exploiting multi-actor, multi-space, multi-metric systems (simulation, symbolic/generative AI, strategic games).

- **Source of truth: [`specs_EN.md`](specs_EN.md)** for architecture, file organization, business rules, constraints and expected behaviour. If local code and the spec conflict, the spec wins unless the developer says otherwise. If the spec is visibly outdated on a point, say so explicitly instead of enforcing it blindly.
- **Read before writing:** sections P (principles), A (axioms), "Current repository state" and "Current TODO priorities" of the spec.
- **State (Dec 2026):** V1 core is complete and tested (4690 tests on 2026-12-21, generation roundtrip included: PLAN 1.3). The objective transition (Roadmap 2: effects, admissibility, clock and history, `DefaultTransitionTool`, `apply_transition` command) is implemented, with object state writes and write collisions (PLAN 2.5), object creation and component links (2.6), space creation and space relations (2.7): Roadmap 2 is done, the strategy-game toolkit (Roadmap 3) is next. `ometeotl_foundations/spatial` and `networks` are implemented, and so are their adapters, `ometeotl_adapters/spatial_shapely` (PLAN 1.1) and `networks_networkx` (PLAN 1.2); other foundations subpackages and the other adapters are stubs. Branch `example/new_lab` is replacing vestigial graph logic with spatial logic in `examples/foundations_labs/spatial_map_lab/` (WIP).
- **The spec's "Current repository state", "Current source layout" and "TODO priorities" sections must be updated when the implementation diverges.** Otherwise they become false, then ignored.

## Commands

```bash
PY=venv/Scripts/python.exe                 # Windows venv (venv/bin/python elsewhere)
$PY -m pip install -e ".[dev,spatial,networks]"  # editable install + dev tools + Shapely + NetworkX (adapter tests)
$PY -m black src tests                     # format (mandatory after each addition)
$PY -m pytest                              # full suite; addopts already set -q and --import-mode=importlib
python tools/run_pytest.py -x              # same, with a timestamped log in logs/pytest/
bash tools/check.sh                        # THE control command (~15 s)
```

**`bash tools/check.sh` runs at the end of every increment**, not at the end of the work. It runs Black, ruff, pylint (same scope and threshold as CI), a check that the optional extras and `pytest-timeout` are installed (otherwise the adapter tests would be skipped silently, or a hang would never end), pytest and the layer-boundary checks, keeps going after a failure, and exits non-zero if any step fails. An increment ends with this command passing, not with a general impression.

---

## Layered architecture

This is the constraint that drives all others: it decides what each file is allowed to know.

**Dependencies point inward only.** The outer layer knows the inner one; the inner one knows nothing of the outer.

```
┌──────────────────────────────────────────────────────────────────┐
│ examples/, local_lab/   consumers — never imported by src/       │
├──────────────────────────────────────────────────────────────────┤
│ ometeotl_adapters/      one third-party library per subpackage   │ ← only layer that sees shapely,
│   spatial_shapely, networks_networkx, io_pydantic,               │   networkx, pydantic, numpy, simpy
│   stochastic_numpy, temporal_simpy   (the last three: stubs)     │
├──────────────────────────────────────────────────────────────────┤
│ ometeotl_foundations/   pure-Python specializations + PROTOCOLS  │ ← the ports adapters implement
│   spatial/, networks/  (agents, inference, perception, rules,    │
│   stochastic, temporal: stubs)                                   │
├──────────────────────────────────────────────────────────────────┤
│ ometeotl_core/          abstract, neutral, stdlib + PyYAML only  │
│   generic/ validation/ io/ generation/ game/  infrastructure     │
│   model/                                      domain behaviour   │
└──────────────────────────────────────────────────────────────────┘
```

- **Domain behaviour lives in `ometeotl_core/model/`.** The other core subpackages are generic infrastructure and computation (validation, IO, generation, game projection, runtime/authority, type handling). Do not move domain rules into them, and do not move infrastructure into `model/`.
- **Foundations depend on the core and on the protocols of other foundations, never on an adapter** (F-43). `spatial` and `networks` use `ometeotl_core.model` only; `strategy_games` (Roadmap 3) will also use `ometeotl_core.game` and the `networks` / `spatial` protocols. A wider dependency needs a spec change first.
- **A domain toolkit holds no state of its own** (F-43): it reads views of the `World` and builds `Action`s, and only `TransitionTool` writes. A second copy of the game state next to the world drifts silently (lab12 audit).
- **The protocols are defined by what the inner layer needs, never by what a library can do.** If a protocol starts exposing a Shapely or NetworkX concept, that library dictates the shape of the whole project.
- **Libraries are injected, not imported.** Foundations receive a `SpatialBackend` / `GraphBackend` instance and deserializers are passed to `from_dict`; they never import an adapter.

**Sanctioned exception:** `model/` imports `generation`, `io` and `validation` **lazily, inside function bodies** (`from_context()` on `World`/`Actor`/`Strategy`/`Goal`, `to_llm_view()` on `ModelObject`/`Perception`, and `_coexistence_checks` in `model/admissibility.py`, which reuses `TemporalValidator` / `SpatialValidator` for F-37). These entry points are required by the spec (F-5, generation layer, F-37). Hoisting those imports to module level creates a circular import, since those packages import `model`.

### Contracts

Kept to one page on purpose. Signatures say what is guaranteed, not how.

```
# ometeotl_core/model/interfaces.py
Serializable.to_dict() -> dict                  Serializable.from_dict(data) -> Self
Validatable.validate(context=None) -> Any       LLMExportable.to_llm_view() -> Mapping
ContextualBuildable.from_context(context) -> Self

# ometeotl_foundations/spatial
Geometry: area, centroid, bounds, contains, intersects, touches, distance, to_dict
SpatialIndex: insert(id, bounds), remove(id), query(bounds), query_point(point)
SpatialBackend: make_point, make_point_3d, make_polygon, make_buffer,
                make_bounding_box, make_index -> SpatialIndex

# ometeotl_foundations/networks
Graph: is_directed, node_count, edge_count, nodes, edges, has_node, has_edge,
       neighbors, degree, to_dict
GraphBackend: make_graph(directed), make_from_edges(...), make_from_adjacency(adj)

# ometeotl_core extension points
CoverageRule / NoiseRule (sensor), GenerationRule / RuleRegistry (generation),
PayoffFunction (game),
LLMGenerationAdapter(text_generator=..., response_parser=..., allowed_override_keys=...)

# ometeotl_core/validation/syntactic.py — the only way third-party text is read
parse_serialized_payload(text, format_hint) -> (data, format)   raises ValueError only
check_payload_shape(data)                                       raises ValueError only
```

### One technology = the only files that know it

| Technology | The only files that know it | Stays outside |
|---|---|---|
| PyYAML | `core/io/exporters.py` (dump), `core/validation/syntactic.py` (load) | everything else |
| Parsing third-party text (JSON/YAML) | `core/validation/syntactic.py` (`parse_serialized_payload`), model responses included | everything else, `core/io/importers.py` and `core/generation/llm_integration.py` included |
| Filesystem | `core/io/` (`write_world_*`, `world_from_*`) | model, validation, generation, game, foundations |
| LLM provider | **none** — injected as `text_generator` into `LLMGenerationAdapter` | all of `src/` |
| Shapely / NetworkX / Pydantic / NumPy / SimPy | its own adapter subpackage only (`ometeotl_adapters/spatial_shapely/`, `networks_networkx/`) | core, foundations, the other adapters |
| Web UI, HTTP server | `examples/**/web/`, `examples/**/web_server.py` | all of `src/` |
| Audit artifact writing | `tests/conftest.py`, `tests/ometeotl_core/_artifact_utils.py` | `src/`, individual tests |

### Boundary checks

Implemented as grep rules in the "boundaries" step of [`tools/check.sh`](tools/check.sh), each of which must print nothing. A new boundary gets a new `chk` line there, not here.

| Rule | Protects |
|---|---|
| core never imports foundations/adapters | core stays abstract and dependency-free |
| foundations never import adapters | libraries are injected through backends |
| `src/` never imports `examples/`, `local_lab/`, `tests/` | consumers stay outside the library |
| shapely/networkx/numpy/pydantic/simpy only in adapters | one technology = one place |
| each of them only in its own adapter subpackage | one third-party library per subpackage |
| PyYAML only in `io/exporters`, `validation/syntactic` | serialization format stays in IO |
| `yaml.load*` / `json.loads` only in `validation/syntactic` | every text from outside goes through the guarded parser |
| no module-level outward import in `model/` | only the sanctioned lazy imports exist |
| no LLM provider named in `src/` | generation stays provider-neutral |
| `open(` / `Path(` only in `core/io/` | filesystem access stays in IO |

All ten pass as of 2026-12-06. This is the cheapest check in the project and the only one that stops the layers from collapsing back into a pile.

### What we do not abstract

- **No artificial abstraction for code that is only superficially similar.** Consolidate real duplication of behaviour, not shapes that happen to look alike.
- **No premature generalization** of hard-coded values: generalize only when the intent is clear.
- **`generation/rules.py` stays a backward-compat re-export** of `rule_engine`. New code imports `rule_engine`; do not delete `rules.py` while external imports may exist.

---

## Structural constraints

**The core imposes no purpose (P-1, A-23).** No domain vocabulary (armies, nations, markets…) and no built-in objective in `ometeotl_core`. Concrete meaning belongs in foundations, adapters or examples. A teleological core can't be reused across the target domains (0-3).

**Reality and perception stay separate (P-5, A-9, A-10).** Decisions read `Perception`, never the ontological `World` directly; LLM views keep reality/perception/belief/hypothesis/projection explicitly distinct. Merging them silently breaks the imperfect-information projection (G-4).

**Serialization is canonical and deterministic (F-1).** Stable key and collection ordering; deterministic IDs when a timestamp is supplied (`Sensor.sense`). Exports are diffed and audited, so non-determinism shows up as false regressions.

**Every object is exportable to text for AI systems (P-6).** A new core object implements `to_dict`/`from_dict` and, where relevant, `to_llm_view`.

**Data produced by a third party is hostile by default.** A file, a command payload and a model response all get the same treatment; a 421-byte YAML file was enough to occupy an import for 40 s, and a model response could switch off its own validation.
- **One parser.** JSON/YAML text is read only by `parse_serialized_payload`, which refuses self-referencing structures, nesting beyond `MAX_PAYLOAD_DEPTH`, alias expansion and non-finite numbers (the exports refuse those too). A second parser would not inherit these guards. A content refusal raises `UnsafePayloadError` and must end an `auto` parse: falling back to YAML re-reads `NaN` or `1e400` as strings. Mappings that arrive already parsed go through `check_payload_shape`.
- **`from_dict` raises `TypeError` or `ValueError`, nothing else, and never aliases its payload.** Read fields through the helpers of `model/base.py` (`_require_mapping_payload`, `_nested_mapping_from_data`, `_nested_list_from_data`, `_dict_from_data`, `_required_field`, `_required_string` for ids and names, `_require_matching_id` for id-keyed mappings, `_finite_float` for numbers, `_payload_bool` for flags; nested values are copied by `_deep_plain_copy`, which refuses a value that contains itself or nests deeper than `MAX_PAYLOAD_DEPTH` with `ValueError`), not through a bare `data.get(...)`, `float(...)` or `bool(...)`: `float("1.5")` and `bool("false")` convert what a payload must not smuggle in. A rule checked on import is also checked at construction (key = id, finite numbers via `_require_finite`): otherwise the library produces objects it refuses to re-import. The boundaries (`world_from_*`, `AuthorityCommandHandler.submit`) turn such a failure into a `ValidationException` or a rejected command.
- **A model response refines content; it does not steer the pipeline.** `LLMGenerationAdapter` drops `operation`, `target_id`, `validate`… unless `allowed_override_keys` names them.
- **Validation gates writes.** The generation pipeline registers an object, or writes an update to its target, only once the requested validation has passed.
- **Authority mode needs its token to be switched off**, not only to mutate. It covers the world's registry and both graphs through `TokenGuardedStore` (`model/base.py`): their methods take `authority_token`, their public containers refuse direct edits. A new world-owned store reuses that mixin rather than a second guard. Known gap: rebinding a world attribute (`world.model_registry = …`) is not guarded (see `TICKETS.md`).

**Backward compatibility is preserved unless explicitly broken.** Public names re-exported from `__init__.py` and the `rules.py` shim are the compatibility surface.

**Audit artifacts are observational only.** When a test exercises serialization, export, export/import roundtrip, LLM view generation, or generation output meant for inspection, it produces artifacts under `local_lab/artifacts/`:
- Never inside tracked folders (`src/`, `tests/`, `doc-site/`). `local_lab/` is git-ignored.
- Thematic subfolders per layer or export surface, e.g. `exports/model/to_dict/`, `exports/model/to_llm_view/`, `exports/game/to_dict/`, `exports/io/world_to_json/`, `exports/io/world_to_yaml/`, `exports/adapters/spatial_shapely/to_dict/`, `generation/`. An adapter surface is registered only if its library imports, so the capture never makes an extra mandatory.
- Deterministic, stable filenames, overwritten on each run. No timestamps, random or accumulating names. A test-id slug longer than `SLUG_LIMIT` is cut and checksummed (`artifact_stem`), in every layer: a long parametrized id otherwise outgrows Windows' 260-character path limit.
- Only the exports a test asks for are recorded: a wrapped call made from code under `tests/`. Calls the library makes itself (a `to_dict` nested in another, an id fingerprint) are skipped; recording them wrote one file per nested object, thousands per suite run. A failed write never reaches the test.
- Artifact writing must never alter domain behaviour, move business logic out of its layer, or become a prerequisite for production code.
- Extend the centralized capture in `tests/conftest.py` + `tests/ometeotl_core/_artifact_utils.py`; no ad hoc file writing in individual tests. A new export surface is registered there.
- A change to an exported structure includes tests proving both correctness and the corresponding artifact output.

---

## Change discipline

### Before proposing a change

Is it aligned with `specs_EN.md`? Does it break the layering? Which tests prove it? What could regress?

- Prefer small, safe, incremental changes over rewrites. Do not move logic to another layer unless required; do not introduce patterns inconsistent with the spec.
- Handle edge cases explicitly (null, empty, retries, concurrency); validate inputs; fail with well-defined errors.
- **Any behaviour change ships with tests** that prove correctness, not just coverage, including the edge cases named in the spec.

### Strict DRY

One authoritative implementation per behaviour. Do not duplicate business logic, validation, error handling, mapping logic, retry protection or policy rules. When logic repeats, consolidate it into the correct shared abstraction in the correct layer, and remove the redundant copies. Two copies drift; the bug gets fixed in one only.

### Repository-wide fix policy

A reported problem is a **class** of problem.
1. Search the codebase for the same or closely related pattern.
2. **List all occurrences before changing anything.**
3. Prefer one pass that normalizes them toward a single spec-compliant solution, but only where logic and risk are genuinely the same. No blind mechanical replacement.
4. Add or update tests for the reported case **and** the other occurrences.

### Roadmaps and tickets

Roadmaps, their tasks and the model and effort assigned to each task live in [`PLAN.md`](PLAN.md). Feedback to fix lives in [`TICKETS.md`](TICKETS.md).

- Work a task with the model and effort `PLAN.md` assigns to it. Two failed attempts mean the task was harder than rated: raise effort one notch before switching model.
- **An increment is not delivered until the control command passes.**

---

## Reviews and the ratchet

### Gemini review comments

Gemini reviews against `.gemini/styleguide.md`, which also treats `specs_EN.md` as source of truth.
- Treat each comment as requiring a **concrete end-state**, not a cosmetic patch: the smallest fix that fully resolves it.
- Never "fix" a comment by violating the architecture. When a comment points at architecture, fix **ownership of the logic**, not the local symptom.
- If a comment conflicts with `specs_EN.md`, explain why and do not apply it.
- Apply the repository-wide fix policy, and add tests proving the issue is resolved.

### When to review

Where a new attack surface appears, not at fixed intervals: first real adapter on a third-party library; first code path that feeds LLM output or imported files into the model; any new filesystem write; before declaring a version done. In Claude Code: `/code-review <level>` and `/security-review`.

### Risk scan

When analysing or modifying code, scan the whole codebase for these classes, not just the modified lines, and **propose concrete fixes**, not only findings. When categories overlap, prioritize the fix that reduces systemic risk.
- **Performance:** O(n²) patterns, repeated recomputation, unbounded growth. (Known: `SpatialMap` and `NetworkMap` queries are O(n) by design; index-backed overrides belong to adapters.)
- **Data isolation:** reality leaking into perception, cross-domain coupling, bypasses of the authority mode in `generic/authority.py`.
- **Memory / resources:** retained references, unbounded caches, unclosed files or handles.
- **Concurrency:** shared mutable state, missing locks (`generic/authority.py` uses `threading`; check its guards on any change).
- **Deprecated APIs:** propose supported replacements without breaking compatibility.
- **Hard-coded behaviour** that should be configurable, without premature abstraction.
- **Undefined behaviour:** unsafe assumptions on input validity, nullability, bounds, init order, partial states, external responses. Prefer explicit validation and well-defined failure modes; keep behaviour deterministic under extreme inputs.

### The ratchet

1. **An enabled lint rule is never disabled.** If it gets in the way, the code changes.
2. **After each review, enable the rule family that would have caught the defects found**, once they are fixed. A review delivers a fix **and** a stricter config.
3. **Findings only go down.** The ceilings live at the top of [`tools/check.sh`](tools/check.sh) (`RUFF_MAX_FINDINGS`, `RUFF_MAX_OTHER`, `BLACK_MAX_FILES`) and the script fails above them. Lower them in the same change as each cleanup. Raising one requires an explicit decision from the developer. Pylint uses CI's `--fail-under=8.5` (score 9.32 on 2026-12-13).

State on 2026-11-14, after the first full review: ruff runs `E`, `F`, `I`, `B`, `PLE`; the only findings left were 79 `E501` (76 since 2026-12-13, 73 since 2026-12-21), and `RUFF_MAX_OTHER=0` keeps every other rule at zero (an unused variable that hid a test asserting nothing had been tolerated under the old single ceiling).

**No automatic mass fix on a security finding.** Style rules, yes (`ruff --fix` on I001/F401); security rules, each case is read.

---

## Data, licences and generated files

- Licence: MIT. Runtime dependency: PyYAML only.
- Not versioned: `local_lab/` (scratch labs + audit artifacts), `logs/` (pytest logs), `doc-site/public/`, `venv/`.
- **Bot-owned files, do not hand-edit:** `leaderboard/LEADERBOARD.md`, `leaderboard/leaderboard-data.json`, `doc-site/content/en/leaderboard/live.md` are committed by the `leaderboard_update` workflow; manual edits cause merge conflicts on `develop`.
- Doc-site: Hugo (`doc-site/`, built by `.github/workflows/hugo.yaml`, Hugo 0.160.0). Class reference pages live in `doc-site/content/en/documentation/class-reference/<layer>/`.

---

## Verified pitfalls

- **Ruff and Black must share one line length (88).** With ruff at 80 and Black at 88 there were 671 E501 that Black could never fix. Both are now pinned at 88 in `pyproject.toml`; change them together or not at all.
- **Pylint crashes silently on a Windows console** (exit 1, no score line, no traceback) unless `PYTHONIOENCODING=utf-8` is set. `tools/check.sh` sets it; set it yourself when running pylint by hand.
- **`pytest -q` hides the summary line.** `addopts` already contains `-q`; passing it again prints no pass/fail count.
- **Every test has a 30 s limit** (`timeout = 30` in `pyproject.toml`, through `pytest-timeout`). Without it, an infinite loop hangs the run instead of failing: a mutation run once ran 2.5 h and grew to 25 GB. A test that is legitimately slow raises its own limit with `@pytest.mark.timeout(n)`; do not raise the global one.
- **An index over a store's public list must observe the list, not compare its length.** A same-length edit (`memberships[0] = …`) went unseen and a query answered from a stale index. `SpaceObjectGraph` and `SpaceRelationGraph` name the list in `_OBSERVED_CONTAINERS`: it stays a `GuardedJsonList` even without a world, and every edit calls `_container_edited()`. A query must not reorder the public list either (a rebuild sorts a copy). Every copy of a store (`copy.copy` included) observes a list of its own: a list shared by two stores reports an edit to one index only.
- **`tests/adapters/` and `tests/foundations/` are empty, untracked directories.** Real tests live in `tests/ometeotl_foundations/` and `tests/ometeotl_adapters/<subpackage>/`; an adapter's `conftest.py` skips collection when its library is missing.
- **Shapely's `contains` is not `BoundingBox.contains`.** `BoundingBox.contains` is closed-set (a segment or point on the edge is contained), which is DE-9IM `covers`; `ShapelyGeometry.contains` uses `covers`. A zero-extent box must be a `LineString` / `Point`: `shapely.box(0, 0, 4, 0)` is an invalid flat polygon and gets `touches` / `covers` wrong. The parity matrix in `tests/ometeotl_adapters/spatial_shapely/test_parity.py` pins both.
- **NetworkX's `degree` is not `AdjacencyGraph.degree`.** NetworkX counts an undirected self-loop twice and raises on an unknown node; the protocol counts distinct neighbours and answers `0`. `NetworkXGraph` uses `len(G.adj[n])`. Likewise `single_source_bellman_ford(G, s, t)` answers `s == t` with `0` before looking for a negative cycle, so the adapter runs it without a target. `tests/ometeotl_adapters/networks_networkx/test_parity.py` and `test_algorithms.py` pin both.
- **GEOS overflows long before `float` does.** A polygon centroid is `nan` from about 1e103 and predicates go wrong near 1e110, so the adapter refuses any ordinate beyond `MAX_ABS_ORDINATE = 1e75` (`spatial_shapely/_support.py`). New adapter entry points must go through `ordinate_float`, not `float()`.
- **A schema change bumps `SUPPORTED_SCHEMA_VERSION` and keeps the old version in `READABLE_SCHEMA_VERSIONS`** (`model/base.py`); the new fields need defaults, so an old file reads as the new version. Objects migrate at construction in `ModelObject.__post_init__`: a `ModelObject` subclass that defines `__post_init__` must call `super().__post_init__()`, or it keeps an old version next to new fields (Action, Goal and Strategy skipped it until PLAN 2.3).
- **Hoisting the lazy imports in `model/`** (`from_context`, `to_llm_view`, `admissibility._coexistence_checks`) to module level causes a circular import. Leave them function-local.
- **A deep copy must not follow the mutation guard.** The guard is a bound method of the owning `World`, and `copy.deepcopy` copies a bound method's owner. `Sensor.sense()` therefore copied the whole world once per space (7 s for 400 spaces) and left a hidden copy of reality inside every perceived space. `ModelObject.__deepcopy__` detaches the copy; a subclass that overrides `__deepcopy__` must call `super().__deepcopy__(memo)`. `TokenGuardedStore.__deepcopy__` applies the same rule to the registry and the two graphs. Pickling follows it too (`__getstate__` drops the guard, `World.__setstate__` rebinds it), and a world in authority mode refuses to be pickled, since the pickle would carry its token.
- **A guarded store writes its own containers through `dict` / `list` methods** (`dict.__setitem__(self.spaces, …)`, `list.insert(self.relations, …)`) once its token check has passed. Calling `self.relations.insert(...)` there goes through the container guard, which carries no token, and raises in authority mode. Do not replace this with an "unlocked" flag: another thread could write during the window.
- **`isinstance(x, typing.Mapping)` is several times slower than `collections.abc.Mapping`.** In code that runs once per payload node, import `Mapping` from `collections.abc` and test exact types first. The first version of `check_payload_shape` tripled the JSON import time this way.
- **`tools/check.sh` lints the tree as it will be committed:** untracked `.py` files are included, deleted-but-unstaged ones are skipped. A deleted file still listed by `git ls-files` made pylint score 0.00.
- **No other top-level package may live in `src/`.** An empty `src/examples/` shadowed the real `examples/` everywhere except at the repository root, because the editable install puts `src/` on the import path.
- **An example web server must resolve a requested path and check it stays inside `STATIC_DIR`** (`_resolve_static_file`). `STATIC_DIR / user_path` alone serves `/../engine.py` and `/C:/Windows/win.ini`. Covered by `tests/example_labs/`.
- **A lab server must not send `Access-Control-Allow-Origin: *`, and its UI must call relative paths** (`const API = ""`). Dropping the header alone does not stop another site: a `text/plain` POST still runs, only its response is hidden. Each server refuses a foreign `Origin` or a non-loopback `Host` (`_is_trusted_request`). Covered by `tests/example_labs/`.
