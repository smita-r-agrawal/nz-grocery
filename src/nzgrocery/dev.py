"""Helpers for working in notebooks."""
from __future__ import annotations

import importlib
import sys


def reload_code(package: str = "nzgrocery") -> int:
    """Reload every module of the package after editing .py files (no session restart needed).

    Deepest modules are reloaded first, so parents pick up their children's new code.
    Afterwards, re-run any notebook cell that imported names from the package.
    Returns the number of modules reloaded.
    """
    names = [m for m in list(sys.modules) if m == package or m.startswith(package + ".")]
    names.sort(key=lambda m: m.count("."), reverse=True)
    for name in names:
        module = sys.modules.get(name)
        if module is not None:
            importlib.reload(module)
    return len(names)
