---
title: "compare_frames"
---

Source:
- [src/ometeotl_core/game/utility.py](https://github.com/kakchouch/ometeotl/blob/main/src/ometeotl_core/game/utility.py)

Local role:
The single comparison of the game layer: tells whether one utility frame of a player is better than, worse than or as good as another.

Big-picture role:
Utilities are derived from heterogeneous metrics through an interpretive framework (G-6); they are not quantities that can be added across criteria. The game layer therefore only ever asks "which is better?", never "by how much?" (F-41). Every solution concept built on a payoff matrix relies on this one function, so scalar and lexicographic multi-criteria utilities are analysed alike.

Signature:
- `compare_frames(a: UtilityFrame, b: UtilityFrame) -> int`
  - returns `1` if `a` is preferred, `-1` if `b` is preferred, `0` if they are equally good

Behavior:
- Each frame is reduced to its comparison vector, the same one every ranking uses: `metadata["comparison_values"]` when present (a list, or a single value), otherwise `value` (a list, or a scalar).
- The vectors are compared lexicographically, higher being better: the first criterion that differs decides. On frames it accepts, the result always agrees with the order of `preference_sort_key` used by `StrategyRanker` and `BestResponseCalculator`.
- Comparison values are read strictly: a string, a bool, `None`, a nested list, NaN, an infinity or a number too large for a float is refused instead of converted.

Comparability (raises `ValueError`):
- an argument is not a `UtilityFrame`, its `metadata` is not a mapping, or its `criteria_labels` is not a list or a tuple;
- the two frames have different `framework_id`s (two interpretive frameworks share no preference order);
- both frames name their criteria and the `criteria_labels` differ (comparing `profit` with `risk` would rank silently);
- the comparison vectors have different lengths;
- a comparison value is not a finite real number.

`ValueError` is the only exception it raises.

Example:

```python
from ometeotl_core.game import compare_frames
from ometeotl_core.model.utility import UtilityFrame

narrow = UtilityFrame(value=[3.0, 1.0], framework_id="fw", criteria_labels=["gain", "reach"])
wide = UtilityFrame(value=[3.0, 4.0], framework_id="fw", criteria_labels=["gain", "reach"])

compare_frames(wide, narrow)   # 1: gain ties, the second criterion decides
compare_frames(narrow, narrow) # 0
```

See also:
- [StrategyRanker](/ometeotl/documentation/class-reference/game/utility/strategy-ranker/)
- [BestResponseCalculator](/ometeotl/documentation/class-reference/game/best-response/best-response-calculator/)
- [NormalFormAnalyzer](/ometeotl/documentation/class-reference/game/analysis/normal-form-analyzer/)
