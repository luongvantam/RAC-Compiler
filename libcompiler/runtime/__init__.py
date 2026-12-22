"""2-Pass Tree-Walking AST Interpreter package for RAC."""

from .limits import (
    MAX_CALL_DEPTH,
    MAX_EXPAND_BYTES,
    MAX_EXPONENT,
    MAX_OUTPUT_BYTES,
    MAX_SHIFT,
    MAX_STEPS,
    ResourceLimitError,
)
from .builtins import BuiltinsMixin
from .expressions import ExpressionsMixin, _BIN_OPS, _UNARY_OPS
from .linker import LinkerMixin
from .statements import StatementsMixin


class Interpreter(StatementsMixin, ExpressionsMixin, BuiltinsMixin, LinkerMixin):
    """Executes RAC AST nodes against a CompilerContext."""


__all__ = [
    "Interpreter",
    "ResourceLimitError",
    "MAX_EXPAND_BYTES",
    "MAX_OUTPUT_BYTES",
    "MAX_STEPS",
    "MAX_CALL_DEPTH",
    "MAX_SHIFT",
    "MAX_EXPONENT",
]
