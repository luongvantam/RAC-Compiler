"""Expression parser (Pratt + postfix) and token helpers for RAC."""

from typing import Any, Dict, List, Optional
from libcompiler.core import ast_nodes as ast
from libcompiler.core import utils
from libcompiler.core.lexer import Token

class ParseError(utils.CompilerError):
    """Raised when the parser encounters invalid syntax."""

    def __init__(self, message: str, line: int, col: int, source_line: str = ""):
        super().__init__(message)
        self.line = line
        self.col = col
        self.source_line = source_line


# Operator precedence table for Pratt expression parser
_PRECEDENCE = {
    "|": 1,
    "^": 2,
    "&": 3,
    "==": 4,
    "!=": 4,
    "<": 4,
    "<=": 4,
    ">": 4,
    ">=": 4,
    "<<": 5,
    ">>": 5,
    "+": 6,
    "-": 6,
    "*": 7,
    "/": 7,
    "//": 7,
    "%": 7,
    "**": 9,  # right-associative
}


def tokens_to_canonical_key(tokens: List[Token]) -> str:
    """Builds a canonical lowercase key matching legacy `utils.canonicalize(line).lower()`."""
    if not tokens:
        return ""
    parts: List[str] = []
    prev_end_alnum = False
    for tok in tokens:
        if tok.type == "STRING":
            s = tok.raw if tok.raw else f'"{tok.value}"'
        elif tok.type == "TOKEN_LIT":
            s = (tok.raw if tok.raw else f"'{tok.value}'").lower()
        else:
            s = (tok.raw if tok.raw else str(tok.value)).lower()
        if not s:
            continue
        cur_start_alnum = s[0].isalnum() or s[0] == "_"
        if parts and prev_end_alnum and cur_start_alnum:
            parts.append(" ")
        parts.append(s)
        prev_end_alnum = s[-1].isalnum() or s[-1] == "_"
    return "".join(parts)


def tokens_to_raw_text(tokens: List[Token]) -> str:
    """Reconstructs readable text from a token slice."""
    if not tokens:
        return ""
    parts: List[str] = []
    prev_end_alnum = False
    for tok in tokens:
        s = tok.raw if tok.raw else str(tok.value)
        if not s:
            continue
        cur_start_alnum = s[0].isalnum() or s[0] == "_"
        if parts and prev_end_alnum and cur_start_alnum:
            parts.append(" ")
        elif parts and parts[-1].endswith((",", "=")) and not s.startswith((",", ")", "]", ":")):
            parts.append(" ")
        parts.append(s)
        prev_end_alnum = s[-1].isalnum() or s[-1] == "_"
    return "".join(parts)



class _ExprParser:
    def __init__(self, tokens: List[Token], source_lines: Dict[int, str], commands: Optional[Dict[str, Any]] = None):
        self.tokens = tokens
        self.source_lines = source_lines
        self.commands = commands or {}
        self.pos = 0

    def at_end(self) -> bool:
        return self.pos >= len(self.tokens)

    def peek(self) -> Token:
        return self.tokens[self.pos]

    def advance(self) -> Token:
        tok = self.tokens[self.pos]
        self.pos += 1
        return tok

    def _error(self, msg: str, tok: Optional[Token] = None) -> ParseError:
        t_err = tok or (self.tokens[-1] if self.tokens else Token("EOF", "", 1, 1, ""))
        return ParseError(msg, t_err.line, t_err.col, self.source_lines.get(t_err.line, ""))

    def parse_expr(self, min_prec: int) -> ast.ASTNode:
        left = self._parse_prefix()
        while not self.at_end():
            tok = self.peek()
            if tok.type == "OP" and str(tok.value) in _PRECEDENCE:
                op = str(tok.value)
                prec = _PRECEDENCE[op]
                if prec < min_prec:
                    break
                self.advance()
                next_min = prec if op == "**" else prec + 1
                right = self.parse_expr(next_min)
                left = ast.BinaryOp(line=tok.line, col=tok.col, op=op, left=left, right=right)
            else:
                break
        return left

    def _parse_prefix(self) -> ast.ASTNode:
        if self.at_end():
            raise self._error("Unexpected end of expression")
        tok = self.advance()

        if tok.type in ("NUMBER", "BIN_LIT"):
            return ast.NumberLit(line=tok.line, col=tok.col, value=int(tok.value), raw=tok.raw)

        if tok.type == "HEX_LIT":
            digits = tok.raw[2:]
            return ast.NumberLit(
                line=tok.line,
                col=tok.col,
                value=int(tok.value),
                raw=tok.raw,
                byte_width=(len(digits) + 1) // 2,
            )

        if tok.type == "STRING":
            return ast.StringLit(line=tok.line, col=tok.col, value=str(tok.value))

        if tok.type == "IDENT":
            name = str(tok.value)
            if name.startswith("$") and len(name) > 1:
                call_node: ast.ASTNode = ast.CallExpr(
                    line=tok.line,
                    col=tok.col,
                    func=ast.Ident(line=tok.line, col=tok.col, name="adr"),
                    args=[ast.StringLit(line=tok.line, col=tok.col, value=name[1:].lower())],
                )
                return self._parse_postfix(call_node)
            node: ast.ASTNode = ast.Ident(line=tok.line, col=tok.col, name=name.lower())
            return self._parse_postfix(node)

        if tok.type == "OP" and tok.value in ("+", "-", "~"):
            operand = self.parse_expr(8)
            return ast.UnaryOp(line=tok.line, col=tok.col, op=str(tok.value), operand=operand)

        if tok.type == "LPAREN":
            if not self.at_end() and self.peek().type == "RPAREN":
                raise self._error("Empty parentheses '()' in expression", tok)
            start_pos = self.pos
            try:
                expr = self.parse_expr(0)
                if self.at_end() or self.peek().type != "RPAREN":
                    raise self._error("Unmatched '(' in expression", tok)
                self.advance()
                return self._parse_postfix(expr)
            except ParseError:
                # Fallback: parenthesized gadget command name, e.g. ([er8]+=er2, pop xr8)
                if self.commands:
                    self.pos = start_pos
                    inner: List[Token] = []
                    depth = 1
                    while not self.at_end():
                        t = self.peek()
                        if t.type == "LPAREN":
                            depth += 1
                            inner.append(self.advance())
                        elif t.type == "RPAREN":
                            depth -= 1
                            if depth == 0:
                                self.advance()
                                break
                            inner.append(self.advance())
                        else:
                            inner.append(self.advance())
                    if depth == 0:
                        key = tokens_to_canonical_key(inner)
                        if key in self.commands:
                            node: ast.ASTNode = ast.Ident(line=tok.line, col=tok.col, name=key)
                            return self._parse_postfix(node)
                raise

        if tok.type == "LBRACKET":
            elts: List[ast.ASTNode] = []
            if not self.at_end() and self.peek().type != "RBRACKET":
                while True:
                    elts.append(self.parse_expr(0))
                    if not self.at_end() and self.peek().type in ("COMMA", "SEMI"):
                        self.advance()
                    else:
                        break
            if self.at_end() or self.peek().type != "RBRACKET":
                raise self._error("Unmatched '[' in list literal", tok)
            self.advance()
            return self._parse_postfix(ast.ListLit(line=tok.line, col=tok.col, elements=elts))

        raise self._error(f"Unexpected token {tok.raw or tok.value!r} in expression", tok)

    def _parse_postfix(self, node: ast.ASTNode) -> ast.ASTNode:
        while not self.at_end():
            tok = self.peek()
            if tok.type == "LPAREN":
                self.advance()
                args: List[ast.ASTNode] = []
                raw_args: List[str] = []
                if not self.at_end() and self.peek().type != "RPAREN":
                    while True:
                        arg_start = self.pos
                        args.append(self.parse_expr(0))
                        raw_args.append(tokens_to_raw_text(self.tokens[arg_start : self.pos]))
                        if not self.at_end() and self.peek().type == "COMMA":
                            self.advance()
                            if not self.at_end() and self.peek().type == "RPAREN":
                                break
                        else:
                            break
                if self.at_end() or self.peek().type != "RPAREN":
                    raise self._error("Unmatched '(' in function call", tok)
                self.advance()
                node = ast.CallExpr(line=tok.line, col=tok.col, func=node, args=args, raw_args=raw_args)
            elif tok.type == "DOT":
                self.advance()
                if self.at_end() or self.peek().type != "IDENT":
                    raise self._error("Expected attribute name after '.'", tok)
                attr_tok = self.advance()
                node = ast.AttrExpr(line=tok.line, col=tok.col, obj=node, attr=str(attr_tok.value).lower())
            elif tok.type == "LBRACKET":
                self.advance()
                start_expr: Optional[ast.ASTNode] = None
                if not self.at_end() and self.peek().type == "COLON":
                    start_expr = None
                else:
                    start_expr = self.parse_expr(0)
                if not self.at_end() and self.peek().type == "COLON":
                    self.advance()
                    end_expr: Optional[ast.ASTNode] = None
                    if not self.at_end() and self.peek().type not in ("COLON", "RBRACKET"):
                        end_expr = self.parse_expr(0)
                    step_expr: Optional[ast.ASTNode] = None
                    if not self.at_end() and self.peek().type == "COLON":
                        self.advance()
                        if not self.at_end() and self.peek().type != "RBRACKET":
                            step_expr = self.parse_expr(0)
                    if self.at_end() or self.peek().type != "RBRACKET":
                        raise self._error("Unmatched '[' in slice", tok)
                    self.advance()
                    node = ast.SliceExpr(line=tok.line, col=tok.col, value=node, start=start_expr, end=end_expr, step=step_expr)
                else:
                    if self.at_end() or self.peek().type != "RBRACKET":
                        raise self._error("Unmatched '[' in subscript", tok)
                    self.advance()
                    assert start_expr is not None
                    node = ast.SubscriptExpr(line=tok.line, col=tok.col, value=node, index=start_expr)
            else:
                break
        return node



def _matching_rparen_at_end(tokens: List[Token], lparen_idx: int) -> bool:
    depth = 0
    for i in range(lparen_idx, len(tokens)):
        if tokens[i].type == "LPAREN":
            depth += 1
        elif tokens[i].type == "RPAREN":
            depth -= 1
            if depth == 0:
                return i == len(tokens) - 1
    return False


def _split_top_level(tokens: List[Token], sep_type: str) -> List[List[Token]]:
    groups: List[List[Token]] = []
    cur: List[Token] = []
    paren = 0
    bracket = 0
    brace = 0
    for tok in tokens:
        if tok.type == "LPAREN":
            paren += 1
        elif tok.type == "RPAREN" and paren > 0:
            paren -= 1
        elif tok.type == "LBRACKET":
            bracket += 1
        elif tok.type == "RBRACKET" and bracket > 0:
            bracket -= 1
        elif tok.type == "LBRACE":
            brace += 1
        elif tok.type == "RBRACE" and brace > 0:
            brace -= 1
        elif tok.type == sep_type and paren == 0 and bracket == 0 and brace == 0:
            groups.append(cur)
            cur = []
            continue
        cur.append(tok)
    groups.append(cur)
    return groups


def _find_top_level_op(tokens: List[Token], op_val: str) -> int:
    paren = 0
    bracket = 0
    brace = 0
    for i, tok in enumerate(tokens):
        if tok.type == "LPAREN":
            paren += 1
        elif tok.type == "RPAREN" and paren > 0:
            paren -= 1
        elif tok.type == "LBRACKET":
            bracket += 1
        elif tok.type == "RBRACKET" and bracket > 0:
            bracket -= 1
        elif tok.type == "LBRACE":
            brace += 1
        elif tok.type == "RBRACE" and brace > 0:
            brace -= 1
        elif tok.type == "OP" and tok.value == op_val and paren == 0 and bracket == 0 and brace == 0:
            return i
    return -1


def _find_ident(tokens: List[Token], name: str) -> int:
    low = name.lower()
    for i, tok in enumerate(tokens):
        if tok.type == "IDENT" and str(tok.value).lower() == low:
            return i
    return -1
