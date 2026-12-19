"""Recursive-descent + Pratt parser for RAC Interpreter."""

import re
from typing import Any, Dict, List, Optional, Tuple
from libcompiler import ast_nodes as ast
from libcompiler import utils
from libcompiler.extensions import SyntaxRegistry, default_syntax_registry, match_custom_syntax
from libcompiler.lexer import Token


class ParseError(utils.CompilerError):
    """Raised when the parser encounters invalid syntax."""

    def __init__(self, message: str, line: int, col: int, source_line: str = ""):
        super().__init__(message)
        self.line = line
        self.col = col
        self.source_line = source_line


_REG_RE = re.compile(r"^(?:ea|lr|(?:r|er|xr|qr)\d+)\b", re.IGNORECASE)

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


class Parser:
    """Parses a Token stream into an AST Program."""

    def __init__(
        self,
        tokens: List[Token],
        commands: Optional[Dict[str, Any]] = None,
        datalabels: Optional[Dict[str, int]] = None,
        source_lines: Optional[Dict[int, str]] = None,
        syntax_registry: Optional[SyntaxRegistry] = None,
    ):
        self.tokens = tokens
        self.commands = dict(commands or {})
        self.datalabels = dict(datalabels or {})
        self.source_lines = source_lines or {}
        self.syntax_registry = syntax_registry or default_syntax_registry
        self.number_base = "dec"
        self.pos = 0

    def _peek(self, offset: int = 0) -> Token:
        idx = self.pos + offset
        if idx < len(self.tokens):
            return self.tokens[idx]
        return self.tokens[-1]

    def _advance(self) -> Token:
        tok = self._peek()
        if self.pos < len(self.tokens) - 1:
            self.pos += 1
        return tok

    def _skip_newlines_and_semis(self) -> None:
        while self._peek().type in ("NEWLINE", "SEMI"):
            self._advance()

    def _error(self, msg: str, tok: Optional[Token] = None) -> ParseError:
        t_err = tok or self._peek()
        return ParseError(
            msg,
            t_err.line,
            t_err.col,
            self.source_lines.get(t_err.line, ""),
        )

    def parse_program(self) -> ast.Program:
        stmts: List[ast.ASTNode] = []
        while self._peek().type != "EOF":
            self._skip_newlines_and_semis()
            if self._peek().type == "EOF":
                break
            stmt = self._parse_next_statement()
            if stmt is not None:
                stmts.append(stmt)
        return ast.Program(line=1, col=1, statements=stmts)

    def _collect_statement_tokens(self) -> List[Token]:
        """Collects tokens for one logical statement up to NEWLINE, SEMI, or unmatched RBRACE/RBRACKET."""
        stmt: List[Token] = []
        paren = 0
        bracket = 0
        brace = 0
        while True:
            tok = self._peek()
            if tok.type == "EOF":
                break
            if paren == 0 and brace == 0 and bracket == 0:
                if tok.type in ("NEWLINE", "SEMI"):
                    self._advance()
                    break
                if tok.type == "RBRACE":
                    # End of enclosing block
                    break
            if tok.type == "LPAREN":
                paren += 1
            elif tok.type == "RPAREN" and paren > 0:
                paren -= 1
            elif tok.type == "LBRACKET":
                bracket += 1
            elif tok.type == "RBRACKET":
                if bracket > 0:
                    bracket -= 1
                elif paren == 0 and brace == 0:
                    break
            elif tok.type == "LBRACE":
                # Check if block statement header like `func f() {` or `repeat N {` or `def ... => {`
                if brace == 0 and paren == 0 and bracket == 0 and self._is_block_header(stmt):
                    stmt.append(self._advance())
                    break
                brace += 1
            elif tok.type == "RBRACE" and brace > 0:
                brace -= 1

            stmt.append(self._advance())
        return stmt

    def _is_block_header(self, prefix: List[Token]) -> bool:
        if not prefix:
            return False
        first = prefix[0]
        if first.type == "IDENT":
            kw = str(first.value).lower()
            if kw in ("func", "repeat", "loop"):
                return True
            if kw == "def" and any(t.type == "ARROW" for t in prefix):
                return True
        if len(prefix) >= 2 and prefix[-1].type == "OP" and prefix[-1].value == "=":
            return False
        return False

    def _parse_block_body(self, inline_first: bool = False) -> List[ast.ASTNode]:
        """Parses statements inside `{ ... }` after `{` has been consumed."""
        body: List[ast.ASTNode] = []
        while self._peek().type != "EOF":
            self._skip_newlines_and_semis()
            if self._peek().type == "RBRACE":
                self._advance()
                return body
            stmt = self._parse_next_statement()
            if stmt is not None:
                body.append(stmt)
        raise self._error("Unterminated '{' block (expected '}')")

    def _parse_next_statement(self) -> Optional[ast.ASTNode]:
        tok = self._peek()
        if tok.type == "PYTHON_BLOCK":
            self._advance()
            return ast.PythonBlockStmt(line=tok.line, col=tok.col, code=str(tok.value))
        if tok.type == "BUILD_BLOCK":
            self._advance()
            return ast.BuildStmt(line=tok.line, col=tok.col, raw_text=str(tok.value))

        # Multi-line or standalone `[ ... ]` list statement (not `[er2] = r0` or `[er8]+=er2,pop xr8`)
        if tok.type == "LBRACKET":
            line_toks = self._peek_line_tokens()
            ckey = tokens_to_canonical_key(line_toks)
            if ckey not in self.commands and ckey not in self.datalabels:
                if self._is_bracket_list_start(line_toks):
                    return self._parse_bracket_list_stmt()

        stmt_tokens = self._collect_statement_tokens()
        if not stmt_tokens:
            return None

        # If statement ended with `{` for func / repeat / loop / def-macro
        if stmt_tokens[-1].type == "LBRACE":
            return self._parse_block_statement(stmt_tokens)

        node = self.parse_statement_tokens(stmt_tokens)
        if isinstance(node, ast.DefGadgetStmt):
            self.commands[node.cmd] = (node.addr, tuple(node.tags))
        return node

    def _is_bracket_list_start(self, line_toks: List[Token]) -> bool:
        depth = 0
        for i, t in enumerate(line_toks):
            if t.type == "LBRACKET":
                depth += 1
            elif t.type == "RBRACKET":
                depth -= 1
                if depth == 0:
                    # Only treat as bracket list if nothing follows `]` on the same statement
                    return i == len(line_toks) - 1
        # Unclosed `[` on this line -> multi-line list block
        return True

    def _peek_line_tokens(self) -> List[Token]:
        out: List[Token] = []
        i = self.pos
        while i < len(self.tokens):
            t = self.tokens[i]
            if t.type in ("NEWLINE", "SEMI", "EOF"):
                break
            out.append(t)
            i += 1
        return out

    def _parse_bracket_list_stmt(self) -> ast.ListStmt:
        start_tok = self._advance()  # consume '['
        items: List[ast.ASTNode] = []
        while self._peek().type != "EOF":
            self._skip_newlines_and_semis()
            if self._peek().type == "RBRACKET":
                self._advance()
                return ast.ListStmt(line=start_tok.line, col=start_tok.col, items=items)
            stmt = self._parse_next_statement()
            if stmt is not None:
                items.append(stmt)
        raise self._error("Unterminated '[' list (expected ']')", start_tok)

    def _parse_block_statement(self, header_tokens: List[Token]) -> ast.ASTNode:
        first = header_tokens[0]
        kw = str(first.value).lower()
        body = self._parse_block_body()

        if kw == "func":
            return self._build_func_def(header_tokens[:-1], body, first)
        if kw in ("repeat", "loop"):
            expr_toks = header_tokens[1:-1]
            if not expr_toks:
                raise self._error(f"Missing repeat count after '{kw}'", first)
            count_expr = self.parse_expression_tokens(expr_toks)
            return ast.RepeatStmt(line=first.line, col=first.col, count_expr=count_expr, body=body)
        if kw == "def":
            arrow_idx = next(i for i, t in enumerate(header_tokens) if t.type == "ARROW")
            pat_toks = header_tokens[1:arrow_idx]
            pat = tokens_to_raw_text(pat_toks)
            # Store raw source lines for macro expansion
            body_lines = [self.source_lines.get(s.line, "").strip() for s in body if s.line]
            return ast.MacroDefStmt(line=first.line, col=first.col, pattern=pat, body_lines=body_lines)

        raise self._error(f"Unexpected block statement '{kw}'", first)

    def _build_func_def(
        self, header: List[Token], body: List[ast.ASTNode], start_tok: Token
    ) -> ast.FuncDefStmt:
        # func name(param1, param2 = default)
        if len(header) < 4 or header[1].type != "IDENT" or header[2].type != "LPAREN" or header[-1].type != "RPAREN":
            raise self._error("Invalid function definition syntax; expected `func name(args) { ... }`", start_tok)
        name = str(header[1].value).lower()
        param_toks = header[3:-1]
        params: List[Tuple[str, Optional[str]]] = []
        if param_toks:
            for group in _split_top_level(param_toks, "COMMA"):
                eq_idx = _find_top_level_op(group, "=")
                if eq_idx != -1:
                    pname = tokens_to_raw_text(group[:eq_idx]).strip().lower()
                    pdefault = tokens_to_raw_text(group[eq_idx + 1 :]).strip()
                    params.append((pname, pdefault))
                else:
                    pname = tokens_to_raw_text(group).strip().lower()
                    if pname:
                        params.append((pname, None))

        # Check for single-return expression function
        return_expr: Optional[ast.ASTNode] = None
        clean_body: List[ast.ASTNode] = []
        for stmt in body:
            if isinstance(stmt, _ReturnMarkerStmt):
                if return_expr is not None:
                    raise self._error(f"Multiple return statements in function '{name}'", start_tok)
                return_expr = stmt.expr
            else:
                clean_body.append(stmt)

        if return_expr is not None and clean_body:
            raise self._error(f"Function '{name}' with return cannot contain other statements", start_tok)

        return ast.FuncDefStmt(
            line=start_tok.line,
            col=start_tok.col,
            name=name,
            params=params,
            body=clean_body,
            return_expr=return_expr,
        )

    def parse_statement_tokens(self, tokens: List[Token]) -> ast.ASTNode:
        if not tokens:
            return ast.Program()
        first = tokens[0]
        raw_stmt = tokens_to_raw_text(tokens)

        # 1. High-priority custom syntax plugins (> 0)
        if self.syntax_registry and self.syntax_registry.rules:
            high_rules = [r for r in self.syntax_registry.rules if r["priority"] > 0]
            if high_rules:
                tmp_reg = SyntaxRegistry()
                tmp_reg.rules = high_rules
                matched = match_custom_syntax(raw_stmt, tokens, self, tmp_reg)
                if matched is not None:
                    return matched

        # 2. Check exact gadget / datalabel match BEFORE assignment/expr parsing
        # (handles gadgets like `er2=0,er4=0,rt`, `r0=[er0]`, `[er8]+=er2,pop xr8`)
        ckey = tokens_to_canonical_key(tokens)
        if ckey in self.datalabels:
            return ast.DataLabelStmt(line=first.line, col=first.col, name=ckey)
        if ckey in self.commands:
            return ast.GadgetStmt(line=first.line, col=first.col, name=ckey)

        # 3. Remaining custom syntax plugins (priority <= 0)
        if self.syntax_registry and self.syntax_registry.rules:
            matched = match_custom_syntax(raw_stmt, tokens, self, self.syntax_registry)
            if matched is not None:
                return matched

        # 4. Directives: @section / @set / @build
        if first.type == "AT":
            return self._parse_at_directive(tokens)

        # 5. Single string or token literal
        if len(tokens) == 1 and first.type == "STRING":
            return self._make_string_stmt(first)
        if len(tokens) == 1 and first.type == "TOKEN_LIT":
            return ast.TokenLiteralStmt(line=first.line, col=first.col, content=str(first.value))

        # 6. Alias: `<target> as <alias>` (not starting with string, and no top-level `=` assignment)
        if (
            len(tokens) >= 3
            and tokens[-2].type == "IDENT"
            and str(tokens[-2].value).lower() == "as"
            and tokens[-1].type == "IDENT"
            and first.type not in ("STRING", "TOKEN_LIT")
            and _find_top_level_op(tokens[:-2], "=") == -1
        ):
            target = tokens_to_raw_text(tokens[:-2]).strip()
            alias = str(tokens[-1].value).lower()
            return ast.AliasStmt(line=first.line, col=first.col, target=target, alias=alias)

        # 7. Label `name:`
        if len(tokens) == 2 and first.type == "IDENT" and tokens[1].type == "COLON":
            return ast.LabelStmt(line=first.line, col=first.col, name=str(first.value).lower())

        # 8. Keyword statements
        if first.type == "IDENT":
            kw = str(first.value).lower()

            if kw == "return":
                expr = self.parse_expression_tokens(tokens[1:]) if len(tokens) > 1 else ast.NumberLit(0)
                return _ReturnMarkerStmt(line=first.line, col=first.col, expr=expr)

            if kw == "org":
                if len(tokens) < 2:
                    raise self._error("Expected address after 'org'", first)
                return ast.OrgStmt(line=first.line, col=first.col, expr=self.parse_expression_tokens(tokens[1:]))

            if kw == "backup":
                if len(tokens) < 2:
                    raise self._error("Expected address after 'backup'", first)
                return ast.BackupStmt(line=first.line, col=first.col, expr=self.parse_expression_tokens(tokens[1:]))

            if kw == "hex" and (len(tokens) == 1 or tokens[1].type not in ("OP", "COLON")):
                return self._parse_hex_stmt(tokens)

            if kw == "bin" and (len(tokens) == 1 or tokens[1].type not in ("OP",)):
                return self._parse_bin_stmt(tokens)

            if kw == "call":
                return self._parse_call_stmt(tokens)

            if kw in ("goto", "goto_er14", "goto_er6"):
                if len(tokens) < 2:
                    raise self._error(f"Invalid {kw} syntax; expected label name", first)
                reg = "er6" if kw == "goto_er6" else "er14"
                lbl = tokens_to_raw_text(tokens[1:]).strip().lower()
                return ast.GotoStmt(line=first.line, col=first.col, reg=reg, label=lbl)

            if kw == "def":
                return self._parse_def_stmt(tokens)

            if kw == "lbl":
                return self._parse_lbl_stmt(tokens)

            if kw == "str":
                return self._parse_str_stmt(tokens)

            if kw == "adr_of":
                return self._parse_adr_of_stmt(tokens)

            if kw == "adr_arith":
                return self._parse_adr_arith_stmt(tokens)

            if kw == "fill" and len(tokens) >= 3 and tokens[1].type == "LPAREN" and tokens[-1].type == "RPAREN":
                args = _split_top_level(tokens[2:-1], "COMMA")
                if not args or len(args) > 2:
                    raise self._error("fill() expects 1 or 2 arguments", first)
                c_expr = self.parse_expression_tokens(args[0])
                v_expr = self.parse_expression_tokens(args[1]) if len(args) > 1 else None
                return ast.FillStmt(line=first.line, col=first.col, count_expr=c_expr, value_expr=v_expr)

            if kw == "align" and len(tokens) >= 3 and tokens[1].type == "LPAREN" and tokens[-1].type == "RPAREN":
                args = _split_top_level(tokens[2:-1], "COMMA")
                if not args or len(args) > 2:
                    raise self._error("align() expects 1 or 2 arguments", first)
                s_expr = self.parse_expression_tokens(args[0])
                v_expr = self.parse_expression_tokens(args[1]) if len(args) > 1 else None
                return ast.AlignStmt(line=first.line, col=first.col, size_expr=s_expr, value_expr=v_expr)

            if kw in ("pad", "pad_abs") and len(tokens) >= 3 and tokens[1].type == "LPAREN" and tokens[-1].type == "RPAREN":
                args = _split_top_level(tokens[2:-1], "COMMA")
                if not args or len(args) > 2:
                    raise self._error(f"{kw}() expects 1 or 2 arguments", first)
                t_expr = self.parse_expression_tokens(args[0])
                v_expr = self.parse_expression_tokens(args[1]) if len(args) > 1 else None
                return ast.PadStmt(line=first.line, col=first.col, target_expr=t_expr, value_expr=v_expr, is_abs=(kw == "pad_abs"))

        # 9. Assignment: `<lhs> = <rhs>`
        eq_idx = _find_top_level_op(tokens, "=")
        if eq_idx != -1:
            return self._parse_assignment(tokens[:eq_idx], tokens[eq_idx + 1 :], first)

        # 10. Single-line bracketed list `[ ... ]`
        if first.type == "LBRACKET" and tokens[-1].type == "RBRACKET":
            inner_stmts = [self.parse_statement_tokens(grp) for grp in _split_top_level(tokens[1:-1], "SEMI") if grp]
            return ast.ListStmt(line=first.line, col=first.col, items=inner_stmts)

        # 11. Pure hex literal `0x...`
        if len(tokens) == 1 and first.type == "HEX_LIT":
            val = int(first.value)
            hex_digits = first.raw[2:]
            n_bytes = (len(hex_digits) + 1) // 2
            data = [(val >> (8 * i)) & 0xFF for i in range(n_bytes)]
            return ast.HexStmt(line=first.line, col=first.col, data_bytes=data)

        # 12. Bare number sequence (`@using hex`: `00 d4 05 00` / `1e, 00`; `@using dec`: `10 20 30`)
        seq_stmt = self._try_parse_number_sequence(tokens)
        if seq_stmt is not None:
            return seq_stmt

        # 13. Legacy `eval(...)` or `calc(...)` (only when outer parens match the entire call)
        if (
            first.type == "IDENT"
            and str(first.value).lower() in ("eval", "calc")
            and len(tokens) >= 3
            and tokens[1].type == "LPAREN"
            and tokens[-1].type == "RPAREN"
            and _matching_rparen_at_end(tokens, 1)
        ):
            inner_toks = tokens[2:-1]
            expr = self.parse_expression_tokens(inner_toks)
            return ast.ExprStmt(
                line=first.line,
                col=first.col,
                expr=expr,
                legacy_eval=True,
                raw_expr_str=tokens_to_raw_text(inner_toks),
            )

        # 13. Standalone expression (new Python-like capability: `1 + 2`, `adr(ac) + 0xe`, `my_func(1)`, etc.)
        expr = self.parse_expression_tokens(tokens)
        return ast.ExprStmt(
            line=first.line,
            col=first.col,
            expr=expr,
            legacy_eval=False,
            raw_expr_str=raw_stmt,
        )

    def _parse_at_directive(self, tokens: List[Token]) -> ast.ASTNode:
        first = tokens[0]
        # @section.<name> [at <org>] [backup <bkup>] [as <alias>] or @set.<name> ...
        if len(tokens) >= 4 and tokens[1].type == "IDENT" and str(tokens[1].value).lower() in ("section", "set") and tokens[2].type == "DOT":
            sec_name = str(tokens[3].value)
            rest = tokens[4:]
            alias: Optional[str] = None
            if len(rest) >= 2 and rest[-2].type == "IDENT" and str(rest[-2].value).lower() == "as" and rest[-1].type == "IDENT":
                alias = str(rest[-1].value).lower()
                rest = rest[:-2]

            org_expr: Optional[ast.ASTNode] = None
            backup_expr: Optional[ast.ASTNode] = None
            at_idx = _find_ident(rest, "at")
            bk_idx = _find_ident(rest, "backup")
            if at_idx != -1:
                org_toks = rest[at_idx + 1 : bk_idx] if bk_idx != -1 else rest[at_idx + 1 :]
                if org_toks:
                    org_expr = self.parse_expression_tokens(org_toks)
            if bk_idx != -1:
                bk_toks = rest[bk_idx + 1 :]
                if bk_toks:
                    backup_expr = self.parse_expression_tokens(bk_toks)

            return ast.SectionStmt(
                line=first.line,
                col=first.col,
                name=sec_name,
                org_expr=org_expr,
                backup_expr=backup_expr,
                alias=alias,
            )

        if len(tokens) >= 2 and tokens[1].type == "IDENT" and str(tokens[1].value).lower() == "using":
            return self._parse_using_directive(tokens)

        if len(tokens) >= 2 and tokens[1].type == "IDENT" and str(tokens[1].value).lower() == "build":
            return ast.BuildStmt(line=first.line, col=first.col, raw_text=tokens_to_raw_text(tokens))

        raise self._error(f"Unknown directive '{tokens_to_raw_text(tokens)}'", first)

    def _parse_using_directive(self, tokens: List[Token]) -> ast.UsingStmt:
        first = tokens[0]
        rest = tokens[2:]
        if not rest:
            return ast.UsingStmt(line=first.line, col=first.col)
        eq_idx = _find_top_level_op(rest, "=")
        if eq_idx != -1:
            lhs = tokens_to_raw_text(rest[:eq_idx]).strip()
            rhs = tokens_to_raw_text(rest[eq_idx + 1 :]).strip()
            lhs_is_id = bool(re.match(r"^[a-zA-Z_]\w*$", lhs))
            rhs_is_id = bool(re.match(r"^[a-zA-Z_]\w*$", rhs))
            if rhs_is_id and not lhs_is_id:
                alias, target = rhs.lower(), lhs
            elif lhs_is_id and not rhs_is_id:
                alias, target = lhs.lower(), rhs
            elif lhs_is_id and rhs_is_id:
                rhs_low = rhs.lower()
                lhs_low = lhs.lower()
                if (_REG_RE.match(rhs_low) or rhs_low in self.commands or rhs_low in self.datalabels) and not (
                    _REG_RE.match(lhs_low) or lhs_low in self.commands or lhs_low in self.datalabels
                ):
                    alias, target = lhs_low, rhs
                else:
                    alias, target = rhs_low, lhs
            else:
                alias, target = rhs.lower(), lhs
            return ast.UsingStmt(line=first.line, col=first.col, alias=alias, target=target)

        mode = tokens_to_raw_text(rest).strip().lower()
        if mode == "hex":
            self.number_base = "hex"
            return ast.UsingStmt(line=first.line, col=first.col, mode="hex")
        if mode in ("dec", "decimal"):
            self.number_base = "dec"
            return ast.UsingStmt(line=first.line, col=first.col, mode="dec")
        raise self._error(f"Unknown @using mode '{mode}'", rest[0])

    def _parse_bin_stmt(self, tokens: List[Token]) -> ast.HexStmt:
        first = tokens[0]
        rest = tokens[1:]
        if rest and rest[0].type == "COLON":
            rest = rest[1:]
        if not rest:
            raise self._error("Expected binary data after 'bin'", first)
        out_bytes: List[int] = []
        for tok in rest:
            if tok.type == "COMMA":
                continue
            s = (tok.raw if tok.raw else str(tok.value)).strip()
            if s.lower().startswith("0b"):
                s = s[2:]
            s = s.replace("_", "")
            if not s or not all(c in "01" for c in s):
                raise self._error(f"Invalid binary literal {tok.raw or tok.value!r}", tok)
            val = int(s, 2)
            n_bytes = max(1, (len(s) + 7) // 8)
            out_bytes.extend(val.to_bytes(n_bytes, "big"))
        return ast.HexStmt(line=first.line, col=first.col, data_bytes=out_bytes)

    def _try_parse_number_sequence(self, tokens: List[Token]) -> Optional[ast.HexStmt]:
        if not tokens:
            return None
        items = [t for t in tokens if t.type != "COMMA"]
        if not items:
            return None
        first = tokens[0]

        if self.number_base == "dec":
            if len(items) < 2 and tokens[-1].type != "COMMA":
                return None
            if not all(t.type == "NUMBER" for t in items):
                return None
            out_bytes: List[int] = []
            for t in items:
                val = int(t.value)
                if val <= 255:
                    out_bytes.append(val)
                else:
                    n_bytes = (val.bit_length() + 7) // 8
                    out_bytes.extend(val.to_bytes(n_bytes, "little"))
            return ast.HexStmt(line=first.line, col=first.col, data_bytes=out_bytes)

        # number_base == "hex"
        raw_toks: List[str] = []
        for t in items:
            if t.type not in ("NUMBER", "HEX_WORD", "IDENT"):
                return None
            s = (t.raw if t.raw else str(t.value)).strip()
            if not s or not all(c in "0123456789abcdefABCDEF" for c in s):
                return None
            raw_toks.append(s)

        if len(raw_toks) == 1:
            tok_s = raw_toks[0]
            if not (len(tok_s) <= 2 or any(c.isdigit() for c in tok_s)):
                return None

        hex_parts = [("0" + s if len(s) % 2 else s) for s in raw_toks]
        return ast.HexStmt(line=first.line, col=first.col, data_bytes=list(bytes.fromhex("".join(hex_parts))))

    def _make_string_stmt(self, tok: Token) -> ast.StringStmt:
        text = str(tok.value)
        parts: List[Any] = []
        last_idx = 0
        i = 0
        while i < len(text):
            if text[i] == "{":
                if i > last_idx:
                    parts.append(text[last_idx:i])
                depth = 1
                j = i + 1
                while j < len(text) and depth > 0:
                    if text[j] == "{":
                        depth += 1
                    elif text[j] == "}":
                        depth -= 1
                    j += 1
                if depth != 0:
                    raise self._error("Unmatched '{' in string interpolation", tok)
                expr_str = text[i + 1 : j - 1].strip()
                if expr_str:
                    # Parse interpolated expression with Lexer + Pratt parser!
                    from libcompiler.lexer import Lexer

                    sub_toks = [
                        t for t in Lexer([(tok.line, expr_str)]).tokenize()
                        if t.type not in ("NEWLINE", "EOF")
                    ]
                    if sub_toks:
                        # Handle legacy eval(...) inside {eval(...)} transparently
                        if (
                            sub_toks[0].type == "IDENT"
                            and str(sub_toks[0].value).lower() in ("eval", "calc")
                            and len(sub_toks) >= 3
                            and sub_toks[1].type == "LPAREN"
                            and sub_toks[-1].type == "RPAREN"
                        ):
                            expr_node = self.parse_expression_tokens(sub_toks[2:-1])
                        else:
                            expr_node = self.parse_expression_tokens(sub_toks)
                        parts.append(expr_node)
                last_idx = j
                i = j
            else:
                i += 1
        if last_idx < len(text):
            parts.append(text[last_idx:])
        return ast.StringStmt(line=tok.line, col=tok.col, raw_text=text, parts=parts)

    def _parse_hex_stmt(self, tokens: List[Token]) -> ast.HexStmt:
        first = tokens[0]
        hex_chunks: List[str] = []
        for tok in tokens[1:]:
            s = (tok.raw if tok.raw else str(tok.value)).strip()
            if s.lower().startswith("0x"):
                s = s[2:]
            if not s or not all(c in "0123456789abcdefABCDEF" for c in s):
                raise self._error(f"Invalid hex data token {s!r}", tok)
            hex_chunks.append(s)
        joined = "".join(hex_chunks)
        if len(joined) % 2 != 0:
            raise self._error(f"Odd number of hex digits in 'hex {joined}'", first)
        return ast.HexStmt(line=first.line, col=first.col, data_bytes=list(bytes.fromhex(joined)))

    def _parse_call_stmt(self, tokens: List[Token]) -> ast.CallStmt:
        first = tokens[0]
        if len(tokens) < 2:
            raise self._error("Expected address or gadget name after 'call'", first)
        rest = tokens[1:]
        # Single hex address token (e.g., `call 086C4`, `call 17502`, `call 0x0bfe6`)
        if len(rest) == 1 and rest[0].type in ("HEX_LIT", "NUMBER", "HEX_WORD"):
            raw = rest[0].raw if rest[0].raw else str(rest[0].value)
            if raw.lower().startswith("0x"):
                return ast.CallStmt(line=first.line, col=first.col, target=raw.lower(), is_hex_addr=True, addr_val=int(raw, 16))
            if all(c in "0123456789abcdefABCDEF" for c in raw):
                return ast.CallStmt(line=first.line, col=first.col, target=raw.lower(), is_hex_addr=True, addr_val=int(raw, 16))

        target = tokens_to_canonical_key(rest)
        if len(rest) == 1 and all(c in "0123456789abcdefABCDEF" for c in target) and target not in self.commands:
            return ast.CallStmt(line=first.line, col=first.col, target=target, is_hex_addr=True, addr_val=int(target, 16))
        return ast.CallStmt(line=first.line, col=first.col, target=target, is_hex_addr=False)

    def _parse_def_stmt(self, tokens: List[Token]) -> ast.ASTNode:
        first = tokens[0]
        arrow_idx = next((i for i, t in enumerate(tokens) if t.type == "ARROW"), -1)
        if arrow_idx != -1:
            pat = tokens_to_raw_text(tokens[1:arrow_idx]).strip()
            body_line = tokens_to_raw_text(tokens[arrow_idx + 1 :]).strip()
            return ast.MacroDefStmt(
                line=first.line,
                col=first.col,
                pattern=pat,
                body_lines=[body_line] if body_line else [],
            )

        colon_idx = next((i for i, t in enumerate(tokens) if t.type == "COLON"), -1)
        if colon_idx == -1:
            raise self._error("Invalid 'def' syntax; expected `def <gadget>: <addr>` or `def <pattern> => <output>`", first)

        cmd_toks = tokens[1:colon_idx]
        addr_toks = tokens[colon_idx + 1 :]
        tags: List[str] = []
        idx = 0
        while idx < len(cmd_toks) and cmd_toks[idx].type == "LBRACE":
            end = idx + 1
            while end < len(cmd_toks) and cmd_toks[end].type != "RBRACE":
                end += 1
            if end >= len(cmd_toks):
                raise self._error("Unmatched '{' in inline def tag", cmd_toks[idx])
            tags.append(tokens_to_canonical_key(cmd_toks[idx + 1 : end]))
            idx = end + 1

        cmd = tokens_to_canonical_key(cmd_toks[idx:])
        addr_str = tokens_to_raw_text(addr_toks).strip()
        try:
            addr = int(addr_str, 16)
        except ValueError:
            raise self._error(f"Invalid hex address {addr_str!r} in 'def'", addr_toks[0] if addr_toks else first)
        return ast.DefGadgetStmt(line=first.line, col=first.col, cmd=cmd, tags=tags, addr=addr)

    def _parse_lbl_stmt(self, tokens: List[Token]) -> ast.LabelStmt:
        first = tokens[0]
        rest = tokens[1:]
        if not rest:
            raise self._error("Expected label name after 'lbl'", first)
        at_idx = _find_ident(rest, "at")
        if at_idx != -1:
            name = tokens_to_raw_text(rest[:at_idx]).strip().lower()
            if not rest[at_idx + 1 :]:
                raise self._error("Expected address after 'at'", rest[at_idx])
            at_expr = self.parse_expression_tokens(rest[at_idx + 1 :])
            return ast.LabelStmt(line=first.line, col=first.col, name=name, at_expr=at_expr)
        name = tokens_to_raw_text(rest).strip().lower()
        return ast.LabelStmt(line=first.line, col=first.col, name=name)

    def _parse_str_stmt(self, tokens: List[Token]) -> ast.StrStmt:
        first = tokens[0]
        if len(tokens) == 2 and tokens[1].type == "STRING":
            return ast.StrStmt(line=first.line, col=first.col, text=str(tokens[1].value))
        if len(tokens) == 3 and tokens[1].type == "IDENT" and tokens[2].type == "STRING":
            return ast.StrStmt(
                line=first.line,
                col=first.col,
                var_name=str(tokens[1].value).lower(),
                text=str(tokens[2].value),
            )
        if len(tokens) == 2 and tokens[1].type == "IDENT":
            return ast.StrStmt(line=first.line, col=first.col, var_name=str(tokens[1].value).lower())
        raise self._error("Invalid 'str' syntax", first)

    def _parse_adr_of_stmt(self, tokens: List[Token]) -> ast.AdrOfStmt:
        first = tokens[0]
        idx = 1
        brackets: List[List[Token]] = []
        while idx < len(tokens) and tokens[idx].type == "LBRACKET" and len(brackets) < 2:
            depth = 1
            j = idx + 1
            while j < len(tokens) and depth > 0:
                if tokens[j].type == "LBRACKET":
                    depth += 1
                elif tokens[j].type == "RBRACKET":
                    depth -= 1
                j += 1
            if depth != 0:
                raise self._error("Unmatched '[' in adr_of", tokens[idx])
            brackets.append(tokens[idx + 1 : j - 1])
            idx = j

        if idx != len(tokens) - 1 or tokens[idx].type != "IDENT":
            raise self._error("Invalid adr_of syntax; expected label name", first)
        lbl = str(tokens[idx].value).lower()
        offset_expr = self.parse_expression_tokens(brackets[0]) if len(brackets) >= 1 and brackets[0] else None
        base_expr = self.parse_expression_tokens(brackets[1]) if len(brackets) >= 2 and brackets[1] else None
        return ast.AdrOfStmt(line=first.line, col=first.col, label=lbl, offset_expr=offset_expr, base_expr=base_expr)

    def _parse_adr_arith_stmt(self, tokens: List[Token]) -> ast.AdrArithStmt:
        first = tokens[0]
        # Convert `adr_arith [off1] lbl1 + adr_arith [off2] lbl2` into a BinaryOp AST
        idx = 1
        terms: List[ast.ASTNode] = []
        ops: List[str] = []
        while idx < len(tokens):
            tok = tokens[idx]
            if tok.type == "IDENT" and str(tok.value).lower() in ("adr_arith", "adr_of", "adr"):
                idx += 1
                continue
            off_expr: Optional[ast.ASTNode] = None
            if idx < len(tokens) and tokens[idx].type == "LBRACKET":
                depth = 1
                j = idx + 1
                while j < len(tokens) and depth > 0:
                    if tokens[j].type == "LBRACKET":
                        depth += 1
                    elif tokens[j].type == "RBRACKET":
                        depth -= 1
                    j += 1
                if depth != 0:
                    raise self._error("Unmatched '[' in adr_arith", tokens[idx])
                if tokens[idx + 1 : j - 1]:
                    off_expr = self.parse_expression_tokens(tokens[idx + 1 : j - 1])
                idx = j
            if idx >= len(tokens) or tokens[idx].type != "IDENT":
                raise self._error("Expected label name in adr_arith", tok)
            lbl_name = str(tokens[idx].value).lower()
            idx += 1
            term: ast.ASTNode = ast.CallExpr(
                line=tok.line,
                col=tok.col,
                func=ast.Ident(line=tok.line, col=tok.col, name="adr"),
                args=[ast.StringLit(line=tok.line, col=tok.col, value=lbl_name)],
            )
            if off_expr is not None:
                term = ast.BinaryOp(line=tok.line, col=tok.col, op="+", left=term, right=off_expr)
            terms.append(term)
            if idx < len(tokens):
                if tokens[idx].type == "OP" and tokens[idx].value in ("+", "-"):
                    ops.append(str(tokens[idx].value))
                    idx += 1
                else:
                    raise self._error("Expected '+' or '-' in adr_arith", tokens[idx])

        if not terms or len(ops) != len(terms) - 1:
            raise self._error("Invalid adr_arith syntax", first)
        expr = terms[0]
        for op, right in zip(ops, terms[1:]):
            expr = ast.BinaryOp(line=first.line, col=first.col, op=op, left=expr, right=right)
        return ast.AdrArithStmt(line=first.line, col=first.col, expr=expr)

    def _parse_assignment(self, lhs_tokens: List[Token], rhs_tokens: List[Token], start_tok: Token) -> ast.ASTNode:
        if not lhs_tokens or not rhs_tokens:
            raise self._error("Invalid assignment syntax", start_tok)

        lhs_first = lhs_tokens[0]
        explicit_var = lhs_first.type == "IDENT" and str(lhs_first.value).lower() == "var"
        explicit_reg = lhs_first.type == "IDENT" and str(lhs_first.value).lower() == "reg"
        explicit_lbl = lhs_first.type == "IDENT" and str(lhs_first.value).lower() == "lbl"

        if explicit_lbl:
            lbl_stmt = self._parse_lbl_stmt(lhs_tokens)
            rhs_stmt = self.parse_statement_tokens(rhs_tokens)
            return ast.ListStmt(line=start_tok.line, col=start_tok.col, items=[lbl_stmt, rhs_stmt])

        target_toks = lhs_tokens[1:] if (explicit_var or explicit_reg) else lhs_tokens
        if not target_toks:
            raise self._error("Missing target name on left-hand side of '='", start_tok)
        target_name = tokens_to_canonical_key(target_toks)

        is_reg = explicit_reg or bool(_REG_RE.match(target_name))
        if is_reg:
            item_groups = _split_top_level(rhs_tokens, "COMMA")
            items = [self.parse_statement_tokens(grp) for grp in item_groups if grp]
            return ast.RegAssignStmt(line=start_tok.line, col=start_tok.col, reg=target_name, items=items)

        # Variable assignment: `var a = ...` or `a = ...`
        raw_rhs = tokens_to_raw_text(rhs_tokens).strip()
        if rhs_tokens[0].type == "LBRACKET" and rhs_tokens[-1].type == "RBRACKET":
            inner_groups = _split_top_level(rhs_tokens[1:-1], "SEMI")
            list_stmts = [self.parse_statement_tokens(grp) for grp in inner_groups if grp]
            return ast.VarAssignStmt(
                line=start_tok.line,
                col=start_tok.col,
                name=target_name,
                raw_value=raw_rhs[1:-1].strip(),
                is_list_block=True,
                list_stmts=list_stmts,
                explicit_var=explicit_var,
            )

        # Try parsing RHS as an expression if it isn't `hex ...` or a gadget
        rhs_ckey = tokens_to_canonical_key(rhs_tokens)
        val_expr: Optional[ast.ASTNode] = None
        if rhs_ckey not in self.commands and not (
            rhs_tokens[0].type == "IDENT" and str(rhs_tokens[0].value).lower() == "hex"
        ):
            try:
                val_expr = self.parse_expression_tokens(rhs_tokens)
            except ParseError:
                val_expr = None

        return ast.VarAssignStmt(
            line=start_tok.line,
            col=start_tok.col,
            name=target_name,
            value_expr=val_expr,
            raw_value=raw_rhs,
            explicit_var=explicit_var,
        )

    # === Pratt Expression Parser ===

    def parse_expression_tokens(self, tokens: List[Token]) -> ast.ASTNode:
        if not tokens:
            raise self._error("Expected expression")
        sub = _ExprParser(tokens, self.source_lines)
        node = sub.parse_expr(0)
        if not sub.at_end():
            bad = sub.peek()
            raise ParseError(
                f"Unexpected token {bad.raw or bad.value!r} in expression",
                bad.line,
                bad.col,
                self.source_lines.get(bad.line, ""),
            )
        return node


class _ExprParser:
    def __init__(self, tokens: List[Token], source_lines: Dict[int, str]):
        self.tokens = tokens
        self.source_lines = source_lines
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
            expr = self.parse_expr(0)
            if self.at_end() or self.peek().type != "RPAREN":
                raise self._error("Unmatched '(' in expression", tok)
            self.advance()
            return self._parse_postfix(expr)

        if tok.type == "LBRACKET":
            elts: List[ast.ASTNode] = []
            if not self.at_end() and self.peek().type != "RBRACKET":
                while True:
                    elts.append(self.parse_expr(0))
                    if not self.at_end() and self.peek().type == "COMMA":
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


class _ReturnMarkerStmt(ast.ASTNode):
    def __init__(self, line: int, col: int, expr: ast.ASTNode):
        super().__init__(line=line, col=col)
        self.expr = expr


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
