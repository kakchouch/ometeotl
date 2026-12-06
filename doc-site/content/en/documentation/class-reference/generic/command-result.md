---
title: "CommandResult"
---

Source:
- [src/ometeotl_core/generic/authority.py](https://github.com/kakchouch/ometeotl/blob/main/src/ometeotl_core/generic/authority.py)

Local role:
Outcome container returned by [AuthorityCommandHandler](/ometeotl/documentation/class-reference/generic/authority-command-handler/) after processing a [CommandEnvelope](/ometeotl/documentation/class-reference/generic/command-envelope/).

Big-picture role:
Stable contract for accepted/rejected command execution against [World](/ometeotl/documentation/class-reference/model/world/world/).

Inheritance:
- frozen dataclass

Parameters and fields:
- `accepted: bool`
- `reason: str`
- `applied: Optional[JsonMap]`
- `validation: JsonMap`

Methods:
- no custom methods

Example:

```python
result = handler.submit(envelope)

if result.accepted:
    print("Applied:", result.applied)
else:
    print("Rejected:", result.reason)
    # Inspect staged validation summary
    for stage, summary in result.validation.items():
        print(stage, summary)
```

See also:
- [AuditEntry](/ometeotl/documentation/class-reference/generic/audit-entry/)
