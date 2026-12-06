"""Collection guard: the Shapely adapter tests need the optional ``spatial`` extra.

Without Shapely the adapter cannot be imported, so its tests are not collected
(``pip install -e ".[dev,spatial]"`` installs it; CI does).
"""

import importlib.util

collect_ignore_glob = [] if importlib.util.find_spec("shapely") else ["test_*.py"]
