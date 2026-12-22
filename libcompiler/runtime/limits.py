"""Shared runtime safety limits loaded from spec/limits.json."""

import json
import os
from libcompiler.core import utils

_DEFAULTS = {
    "MAX_EXPAND_BYTES": 1000,
    "MAX_OUTPUT_BYTES": 65536,
    "MAX_STEPS": 50000,
    "MAX_CALL_DEPTH": 64,
    "MAX_SHIFT": 64,
    "MAX_EXPONENT": 64,
}

_repo_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_limits_path = os.path.join(_repo_root, "spec", "limits.json")
try:
    with open(_limits_path, "r", encoding="utf-8") as _f:
        _loaded = {**_DEFAULTS, **json.load(_f)}
except Exception:
    _loaded = dict(_DEFAULTS)

MAX_EXPAND_BYTES = int(_loaded["MAX_EXPAND_BYTES"])
MAX_OUTPUT_BYTES = int(_loaded["MAX_OUTPUT_BYTES"])
MAX_STEPS = int(_loaded["MAX_STEPS"])
MAX_CALL_DEPTH = int(_loaded["MAX_CALL_DEPTH"])
MAX_SHIFT = int(_loaded["MAX_SHIFT"])
MAX_EXPONENT = int(_loaded["MAX_EXPONENT"])


class ResourceLimitError(utils.CompilerError):
    """Raised immediately when execution exceeds CPU or memory safety limits."""
