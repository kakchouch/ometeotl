"""Collection guard: the NetworkX adapter tests need the optional ``networks`` extra.

Without NetworkX the adapter cannot be imported, so its tests are not collected
(``pip install -e ".[dev,networks]"`` installs it; CI does).
"""

import importlib.util

collect_ignore_glob = [] if importlib.util.find_spec("networkx") else ["test_*.py"]
