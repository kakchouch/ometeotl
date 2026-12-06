---
title: "Adapters"
description: "Class reference for ometeotl_adapters — library-backed implementations of the foundations protocols"
---

Source:
- [src/ometeotl_adapters/](https://github.com/kakchouch/ometeotl/tree/main/src/ometeotl_adapters/)

## Purpose

`ometeotl_adapters/` is the outer layer of the architecture. Each subpackage implements the protocols of one foundations layer with one third-party library, and is the only place in the library that imports it.

```
ometeotl_core          — abstract model
ometeotl_foundations   — pure-Python specializations + protocols (the ports)
ometeotl_adapters      — one library per subpackage (this layer)
```

**Libraries are injected, not imported.** Foundations code receives a backend instance (for example a `SpatialBackend` or a `GraphBackend`) built by the application; it never imports an adapter. The protocols are shaped by what foundations need, not by what a library can do.

## Subpackages

| Subpackage | Library | Extra | Status |
|---|---|---|---|
| [`spatial_shapely`](/ometeotl/documentation/class-reference/adapters/spatial_shapely/) | Shapely ≥ 2.0 | `spatial` | implemented |
| [`networks_networkx`](/ometeotl/documentation/class-reference/adapters/networks_networkx/) | NetworkX ≥ 3.0 | `networks` | implemented |
| `io_pydantic` | Pydantic | — | stub |
| `stochastic_numpy` | NumPy | — | stub |
| `temporal_simpy` | SimPy | — | stub |

## Installation

Adapters are optional extras; the library itself depends on PyYAML only.

```bash
pip install -e ".[spatial]"                 # Shapely adapter
pip install -e ".[networks]"                # NetworkX adapter
pip install -e ".[dev,spatial,networks]"    # development: tools/check.sh fails without the extras
```

`tools/check.sh` checks that Shapely and NetworkX import before running the tests: without it the adapter tests would be skipped and the control command would pass without having run them. A boundary check also refuses a library imported outside its own adapter subpackage.
