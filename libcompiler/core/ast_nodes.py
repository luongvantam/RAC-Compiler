"""Abstract Syntax Tree (AST) node definitions for RAC Interpreter."""

from dataclasses import dataclass, field
from typing import Any, List, Optional, Tuple


@dataclass
class ASTNode:
    line: int = 0
    col: int = 0


# === Expressions ===

@dataclass
class NumberLit(ASTNode):
    value: int = 0
    raw: str = ""
    byte_width: Optional[int] = None  # Explicit width for 0x... or 0b... literals


@dataclass
class StringLit(ASTNode):
    value: str = ""


@dataclass
class Ident(ASTNode):
    name: str = ""


@dataclass
class BinaryOp(ASTNode):
    op: str = ""
    left: ASTNode = field(default_factory=ASTNode)
    right: ASTNode = field(default_factory=ASTNode)


@dataclass
class UnaryOp(ASTNode):
    op: str = ""
    operand: ASTNode = field(default_factory=ASTNode)


@dataclass
class CallExpr(ASTNode):
    func: ASTNode = field(default_factory=ASTNode)
    args: List[ASTNode] = field(default_factory=list)
    # Optional raw text or special flags for legacy adr(lbl, +off, base)
    raw_args: Optional[List[str]] = None


@dataclass
class AttrExpr(ASTNode):
    obj: ASTNode = field(default_factory=ASTNode)
    attr: str = ""


@dataclass
class SubscriptExpr(ASTNode):
    value: ASTNode = field(default_factory=ASTNode)
    index: ASTNode = field(default_factory=ASTNode)


@dataclass
class SliceExpr(ASTNode):
    value: ASTNode = field(default_factory=ASTNode)
    start: Optional[ASTNode] = None
    end: Optional[ASTNode] = None
    step: Optional[ASTNode] = None


@dataclass
class ListLit(ASTNode):
    elements: List[ASTNode] = field(default_factory=list)


# === Statements ===

@dataclass
class Program(ASTNode):
    statements: List[ASTNode] = field(default_factory=list)


@dataclass
class SectionStmt(ASTNode):
    name: str = ""
    org_expr: Optional[ASTNode] = None
    backup_expr: Optional[ASTNode] = None
    alias: Optional[str] = None


@dataclass
class BuildStmt(ASTNode):
    raw_text: str = ""


@dataclass
class OrgStmt(ASTNode):
    expr: ASTNode = field(default_factory=ASTNode)


@dataclass
class BackupStmt(ASTNode):
    expr: ASTNode = field(default_factory=ASTNode)


@dataclass
class LabelStmt(ASTNode):
    name: str = ""
    at_expr: Optional[ASTNode] = None


@dataclass
class VarAssignStmt(ASTNode):
    name: str = ""
    value_expr: Optional[ASTNode] = None
    raw_value: str = ""  # Preserved for legacy gadget/hex/list variable expansions
    is_list_block: bool = False
    list_stmts: List[ASTNode] = field(default_factory=list)
    explicit_var: bool = False


@dataclass
class RegAssignStmt(ASTNode):
    reg: str = ""
    items: List[ASTNode] = field(default_factory=list)


@dataclass
class HexStmt(ASTNode):
    data_bytes: List[int] = field(default_factory=list)


@dataclass
class StringStmt(ASTNode):
    raw_text: str = ""
    parts: List[Any] = field(default_factory=list)  # List of str or ASTNode expressions


@dataclass
class TokenLiteralStmt(ASTNode):
    content: str = ""


@dataclass
class CallStmt(ASTNode):
    target: str = ""
    is_hex_addr: bool = False
    addr_val: int = 0


@dataclass
class GadgetStmt(ASTNode):
    name: str = ""


@dataclass
class DataLabelStmt(ASTNode):
    name: str = ""


@dataclass
class GotoStmt(ASTNode):
    reg: str = "er14"
    label: str = ""


@dataclass
class DefGadgetStmt(ASTNode):
    cmd: str = ""
    tags: List[str] = field(default_factory=list)
    addr: int = 0


@dataclass
class MacroDefStmt(ASTNode):
    pattern: str = ""
    body_lines: List[str] = field(default_factory=list)


@dataclass
class AliasStmt(ASTNode):
    target: str = ""
    alias: str = ""


@dataclass
class FuncDefStmt(ASTNode):
    name: str = ""
    params: List[Tuple[str, Optional[str]]] = field(default_factory=list)
    body: List[ASTNode] = field(default_factory=list)
    return_expr: Optional[ASTNode] = None


@dataclass
class FuncCallStmt(ASTNode):
    name: str = ""
    args: List[ASTNode] = field(default_factory=list)
    raw_args: List[str] = field(default_factory=list)


@dataclass
class RepeatStmt(ASTNode):
    count_expr: ASTNode = field(default_factory=ASTNode)
    body: List[ASTNode] = field(default_factory=list)


@dataclass
class FillStmt(ASTNode):
    count_expr: ASTNode = field(default_factory=ASTNode)
    value_expr: Optional[ASTNode] = None


@dataclass
class AlignStmt(ASTNode):
    size_expr: ASTNode = field(default_factory=ASTNode)
    value_expr: Optional[ASTNode] = None


@dataclass
class PadStmt(ASTNode):
    target_expr: ASTNode = field(default_factory=ASTNode)
    value_expr: Optional[ASTNode] = None
    is_abs: bool = False


@dataclass
class ListStmt(ASTNode):
    items: List[ASTNode] = field(default_factory=list)


@dataclass
class PythonBlockStmt(ASTNode):
    code: str = ""


@dataclass
class AdrOfStmt(ASTNode):
    label: str = ""
    offset_expr: Optional[ASTNode] = None
    base_expr: Optional[ASTNode] = None


@dataclass
class AdrArithStmt(ASTNode):
    expr: ASTNode = field(default_factory=ASTNode)


@dataclass
class StrStmt(ASTNode):
    var_name: Optional[str] = None
    text: Optional[str] = None


@dataclass
class ExprStmt(ASTNode):
    expr: ASTNode = field(default_factory=ASTNode)
    legacy_eval: bool = False  # True if written with explicit eval(...) or calc(...)
    raw_expr_str: str = ""


@dataclass
class CustomSyntaxStmt(ASTNode):
    handler: Any = None
    payload: Any = None


@dataclass
class UsingStmt(ASTNode):
    mode: Optional[str] = None
    alias: Optional[str] = None
    target: Optional[str] = None
