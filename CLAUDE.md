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
- **State (Nov 2026):** V1 core is complete and tested (757 tests). `ometeotl_foundations/spatial` and `networks` are implemented; other foundations subpackages and all of `ometeotl_adapters` are stubs. Branch `example/new_lab` is replacing vestigial graph logic with spatial logic in `examples/foundations_labs/spatial_map_lab/` (WIP).
- **The spec's "Current repository state", "Current source layout" and "TODO priorities" sections must be updated when the implementation diverges.** Otherwise they become false, then ignored. Known drift: the spec's layout shows `examples/` flat and omits `ometeotl_adapters/`; actual labs live under `examples/core_only_labs/` and `examples/foundations_labs/`.

## Commands

```bash
PY=venv/Scripts/python.exe                 # Windows venv (venv/bin/python elsewhere)
$PY -m pip install -e ".[dev]"             # editable install + pytest, ruff, mypy, black, pylint
$PY -m black src tests                     # format (mandatory after each addition)
$PY -m pytest                              # full suite; addopts already set -q and --import-mode=importlib
python tools/run_pytest.py -x              # same, with a timestamped log in logs/pytest/
bash tools/check.sh                        # THE control command (~15 s)
```

**`bash tools/check.sh` runs at the end of every increment**, not at the end of the work. It runs Black, ruff, pylint (same scope and threshold as CI), pytest and the layer-boundary checks, keeps going after a failure, and exits non-zero if any step fails. An increment ends with this command passing, not with a general impression.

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
│   stochastic_numpy, temporal_simpy            (all stubs today)  │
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
- **Foundations depend on `ometeotl_core.model` only** (observed today; keep it that way unless the spec says otherwise).
- **The protocols are defined by what the inner layer needs, never by what a library can do.** If a protocol starts exposing a Shapely or NetworkX concept, that library dictates the shape of the whole project.
- **Libraries are injected, not imported.** Foundations receive a `SpatialBackend` / `GraphBackend` instance and deserializers are passed to `from_dict`; they never import an adapter.

**Sanctioned exception:** `model/` imports `generation`, `io` and `validation` **lazily, inside function bodies** (`from_context()` on `World`/`Actor`/`Strategy`/`Goal`, `to_llm_view()` on `ModelObject`/`Perception`). These entry points are required by the spec (F-5, generation layer). Hoisting those imports to module level creates a circular import, since those packages import `model`.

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
PayoffFunction (game), LLMGenerationAdapter(text_generator=..., response_parser=...)
```

### One technology = the only files that know it

| Technology | The only files that know it | Stays outside |
|---|---|---|
| PyYAML | `core/io/exporters.py`, `core/io/importers.py`, `core/validation/syntactic.py` | everything else |
| Filesystem | `core/io/` (`write_world_*`, `world_from_*`) | model, validation, generation, game, foundations |
| LLM provider | **none** — injected as `text_generator` into `LLMGenerationAdapter` | all of `src/` |
| Shapely / NetworkX / Pydantic / NumPy / SimPy | `ometeotl_adapters/<subpackage>/` | core, foundations |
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
| PyYAML only in `io/exporters`, `io/importers`, `validation/syntactic` | serialization format stays in IO |
| no module-level outward import in `model/` | only the sanctioned lazy imports exist |
| no LLM provider named in `src/` | generation stays provider-neutral |
| `open(` / `Path(` only in `core/io/` | filesystem access stays in IO |

All eight pass as of 2026-11-14. This is the cheapest check in the project and the only one that stops the layers from collapsing back into a pile.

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

**Data produced by a third party is hostile by default.** LLM responses go through `response_parser` and validation, imported files through `world_from_json/yaml` + `ValidationPipeline`. Never trust their structure without validating.

**Backward compatibility is preserved unless explicitly broken.** Public names re-exported from `__init__.py` and the `rules.py` shim are the compatibility surface.

**Audit artifacts are observational only.** When a test exercises serialization, export, export/import roundtrip, LLM view generation, or generation output meant for inspection, it produces artifacts under `local_lab/artifacts/`:
- Never inside tracked folders (`src/`, `tests/`, `doc-site/`). `local_lab/` is git-ignored.
- Thematic subfolders per layer or export surface, e.g. `exports/model/to_dict/`, `exports/model/to_llm_view/`, `exports/io/world_to_json/`, `exports/io/world_to_yaml/`, `generation/`.
- Deterministic, stable filenames, overwritten on each run. No timestamps, random or accumulating names.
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

### Roadmap increments

From the spec's "Current TODO priorities". Difficulty measures irreversible decisions, the cost of a *silent* error and how hard it is to verify, not code volume.

| # | Increment | Difficulty | Model | Effort |
|---|---|---|---|---|
| 1 | `adapters/spatial_shapely` — Shapely `SpatialBackend` + `SpatialIndex` | ●●●○○ (DE-9IM edge semantics must match `BoundingBox`) | `claude-sonnet-5-5` | `xhigh` |
| 2 | `adapters/networks_networkx` — NetworkX `Graph` + `GraphBackend` | ●●○○○ | `claude-sonnet-5-5` | `high` |
| 3 | Full generation roundtrip integration test (context → pipeline → IO → `to_llm_view` → parse → validate) | ●●●○○ | `claude-sonnet-5-5` | `xhigh` |
| 4 | Solver-facing game structures beyond ranking/best-response | ●●●●○ (shapes the public game API) | `claude-opus-5-5` | `xhigh` |
| 5 | Additional end-to-end example worlds | ●○○○○ | `claude-haiku-5-5` / `claude-sonnet-5-5` | `medium` |

Two failed attempts mean the increment was harder than rated: raise effort one notch before switching model. **An increment is not delivered until the control command passes.**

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
3. **Findings only go down.** The ceilings live at the top of [`tools/check.sh`](tools/check.sh) (`RUFF_MAX_FINDINGS`, `BLACK_MAX_FILES`) and the script fails above them. Lower them in the same change as each cleanup. Raising one requires an explicit decision from the developer. Pylint uses CI's `--fail-under=8.5` (score 9.04 on 2026-11-14).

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
- **`tests/adapters/` and `tests/foundations/` are empty, untracked directories.** Real foundations tests live in `tests/ometeotl_foundations/`; put adapter tests in a matching `tests/ometeotl_adapters/`.
- **Hoisting the lazy imports in `model/`** (`from_context`, `to_llm_view`) to module level causes a circular import. Leave them function-local.
