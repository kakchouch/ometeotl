---
title: "ValidationContext"
---

Source:
- [src/ometeotl_core/validation/base.py](https://github.com/kakchouch/ometeotl/blob/main/src/ometeotl_core/validation/base.py)

Local role:
Execution context passed to each validator stage.

Big-picture role:
Carries policy mode plus actor/world/metadata payload needed by contextual validators.

Inheritance:
- frozen dataclass

Parameters and fields:
- `stage: str`
- `policy_mode: str`
- `actor_id: str`
- `world_id: str`
- `metadata: JsonMap`

Methods:
- `ValidationContext.for_world(world, *, stage="", policy_mode="lenient", actor_id="", **metadata) -> ValidationContext` — the one builder of a context that checks an object against a world: the world goes under `metadata["world"]` and its id into `world_id`. Further keyword arguments are copied into `metadata`; one set to `None` is left out, as if absent, and `world` itself cannot be overridden. The generation pipeline and the authority handler both build their world-aware contexts here.

What each world-aware validator reads:
- `SpatialValidator`: the world; `target_actor_id` is optional
- `TemporalValidator`: `interaction_time`, without which it checks nothing
- `CompletenessValidator`: `completeness_level` (default minimal)
- `AdmissibilityValidator`: `goal`, `actor` or `perception`; it does not read the world

Example:

```python
from ometeotl_core.validation.base import ValidationContext

ctx = ValidationContext(
    stage="structure",
    policy_mode="strict",
    actor_id="actor-1",
    world_id="world-1",
    metadata={"source": "import", "schema_version": "1.0"},
)
# Passed as-is to each validator stage in the pipeline

world_ctx = ValidationContext.for_world(world, interaction_time=12)
# world_ctx.world_id == world.id; world_ctx.metadata["world"] is world
```
