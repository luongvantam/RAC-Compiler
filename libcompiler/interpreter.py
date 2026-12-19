"""2-Pass Tree-Walking AST Interpreter for RAC."""

import difflib
import operator
import re
import textwrap
from typing import Any, Callable, Dict, List, Optional, Set, Tuple
from libcompiler import ast_nodes as ast
from libcompiler import utils
from libcompiler.context import CompilerContext, sizeof_register
from libcompiler.i18n import t
from libcompiler.lexer import Lexer, Token
from libcompiler.parser import Parser


_BIN_OPS: Dict[str, Callable[[Any, Any], Any]] = {
    "+": operator.add,
    "-": operator.sub,
    "*": operator.mul,
    "/": operator.truediv,
    "//": operator.floordiv,
    "%": operator.mod,
    "**": operator.pow,
    "<<": operator.lshift,
    ">>": operator.rshift,
    "&": operator.and_,
    "|": operator.or_,
    "^": operator.xor,
    "==": lambda a, b: int(a == b),
    "!=": lambda a, b: int(a != b),
    "<": lambda a, b: int(a < b),
    "<=": lambda a, b: int(a <= b),
    ">": lambda a, b: int(a > b),
    ">=": lambda a, b: int(a >= b),
}

_UNARY_OPS: Dict[str, Callable[[Any], Any]] = {
    "+": operator.pos,
    "-": operator.neg,
    "~": operator.invert,
}


MAX_EXPAND_BYTES = 1000
MAX_OUTPUT_BYTES = 65536
MAX_STEPS = 50000
MAX_CALL_DEPTH = 64
MAX_SHIFT = 64
MAX_EXPONENT = 64


class ResourceLimitError(utils.CompilerError):
    """Raised immediately when execution exceeds CPU or memory safety limits."""


class Interpreter:
    """Executes RAC AST nodes against a CompilerContext."""

    def __init__(self, ctx: CompilerContext, loader_compat: Any = None):
        self.ctx = ctx
        self.loader_compat = loader_compat
        self.known_section_labels: Set[str] = set()
        self.local_scopes: List[Dict[str, Any]] = []
        self._steps = 0
        self._depth = 0

    def _set_exec_info(self, node: ast.ASTNode, ctx_label: str = "") -> None:
        ln = getattr(node, "line", 0) or 0
        col = getattr(node, "col", 0) or 0
        raw = self.ctx.source_lines.get(ln, "")
        self.ctx.current_exec_info = {
            "line": raw.strip(),
            "raw": raw if raw else None,
            "num": ln if ln else "?",
            "col": col,
            "ctx": ctx_label,
        }
        if self.loader_compat is not None:
            self.loader_compat.current_exec_info = self.ctx.current_exec_info

    def _collect_section_labels(self, stmts: List[ast.ASTNode]) -> Set[str]:
        found: Set[str] = set()
        for s in stmts:
            if isinstance(s, ast.LabelStmt):
                found.add(s.name)
            elif isinstance(s, ast.RepeatStmt):
                found |= self._collect_section_labels(s.body)
            elif isinstance(s, ast.ListStmt):
                found |= self._collect_section_labels(s.items)
        return found

    def run_section(self, stmts: List[ast.ASTNode], overflow_initial_sp: int) -> Tuple[Optional[int], Optional[List[int]]]:
        self.ctx.reset_section_state()
        self.known_section_labels = self._collect_section_labels(stmts)
        self._steps = 0
        self._depth = 0
        if self.loader_compat is not None:
            self.ctx.sync_to_loader(self.loader_compat)

        for stmt in stmts:
            self._set_exec_info(stmt)
            try:
                self.exec_stmt(stmt)
            except ResourceLimitError as e:
                utils.report_error(e, self.ctx.input_file, self.ctx.current_exec_info, fatal=True)
            except Exception as e:
                utils.report_error(e, self.ctx.input_file, self.ctx.current_exec_info, fatal=False)

        try:
            home_deps = self._resolve_deferred_evals()
            self._finish_math()
            self._configure_memory_layout(overflow_initial_sp, [], home_deps)
        except Exception as e:
            utils.report_error(e, self.ctx.input_file, self.ctx.current_exec_info, fatal=True)

        if self.ctx.is_pass1 or (self.ctx.home == self.ctx.home + len(self.ctx.result) and self.ctx.current_section_name is None):
            return None, None

        return self.ctx.home, self.ctx.result

    def _check_limits(self) -> None:
        self._steps += 1
        if self._steps > MAX_STEPS:
            raise ResourceLimitError(f"Execution exceeded maximum step limit ({MAX_STEPS})")
        if len(self.ctx.result) > MAX_OUTPUT_BYTES:
            raise ResourceLimitError(f"Output exceeded maximum size limit ({MAX_OUTPUT_BYTES} bytes)")

    def _enter_depth(self) -> None:
        self._depth += 1
        if self._depth > MAX_CALL_DEPTH:
            raise ResourceLimitError(f"Maximum recursion/expansion depth exceeded ({MAX_CALL_DEPTH})")

    def exec_stmt(self, node: ast.ASTNode) -> None:
        self._check_limits()
        if isinstance(node, ast.BuildStmt):
            return
        if isinstance(node, ast.SectionStmt):
            self.ctx.current_section_name = node.name
            if node.alias:
                self.ctx.aliases[node.alias] = node.name
            if node.org_expr is not None:
                self.exec_stmt(ast.OrgStmt(line=node.line, col=node.col, expr=node.org_expr))
            if node.backup_expr is not None:
                self.exec_stmt(ast.BackupStmt(line=node.line, col=node.col, expr=node.backup_expr))
            return
        if isinstance(node, ast.OrgStmt):
            val = int(self.eval_expr(node.expr))
            new_home = val - len(self.ctx.result)
            if self.ctx.home is not None and self.ctx.home != new_home:
                raise utils.CompilerError(t("err_inconsistent_value_of_home_174f"))
            self.ctx.home = new_home
            return
        if isinstance(node, ast.BackupStmt):
            self.ctx.backup_address = int(self.eval_expr(node.expr))
            return
        if isinstance(node, ast.LabelStmt):
            self._exec_label(node)
            return
        if isinstance(node, ast.HexStmt):
            self.ctx.result.extend(node.data_bytes)
            return
        if isinstance(node, ast.StringStmt):
            self._exec_string_stmt(node)
            return
        if isinstance(node, ast.TokenLiteralStmt):
            self._exec_token_literal(node)
            return
        if isinstance(node, ast.StrStmt):
            self._exec_str_stmt(node)
            return
        if isinstance(node, ast.DataLabelStmt):
            self._emit_int_hex(self.ctx.datalabels[node.name])
            return
        if isinstance(node, ast.GadgetStmt):
            self._call_gadget(node.name)
            return
        if isinstance(node, ast.CallStmt):
            self._exec_call_stmt(node)
            return
        if isinstance(node, ast.GotoStmt):
            self._exec_goto_stmt(node)
            return
        if isinstance(node, ast.DefGadgetStmt):
            self._exec_def_gadget(node)
            return
        if isinstance(node, ast.MacroDefStmt):
            self._exec_macro_def(node)
            return
        if isinstance(node, ast.AliasStmt):
            self.ctx.aliases[node.alias] = node.target
            return
        if isinstance(node, ast.FuncDefStmt):
            self.ctx.defined_functions[node.name] = node
            return
        if isinstance(node, ast.RepeatStmt):
            self._exec_repeat(node)
            return
        if isinstance(node, ast.FillStmt):
            self._exec_fill(node)
            return
        if isinstance(node, ast.AlignStmt):
            self._exec_align(node)
            return
        if isinstance(node, ast.PadStmt):
            self._exec_pad(node)
            return
        if isinstance(node, ast.ListStmt):
            for item in node.items:
                self._set_exec_info(item)
                self.exec_stmt(item)
            return
        if isinstance(node, ast.PythonBlockStmt):
            self._exec_python_block(node)
            return
        if isinstance(node, ast.VarAssignStmt):
            self._exec_var_assign(node)
            return
        if isinstance(node, ast.RegAssignStmt):
            self._exec_reg_assign(node)
            return
        if isinstance(node, ast.AdrOfStmt):
            self._exec_adr_of(node)
            return
        if isinstance(node, ast.AdrArithStmt):
            self._exec_expr_stmt(ast.ExprStmt(line=node.line, col=node.col, expr=node.expr, legacy_eval=True))
            return
        if isinstance(node, ast.CustomSyntaxStmt):
            node.handler(self, **node.payload)
            return
        if isinstance(node, ast.UsingStmt):
            if node.mode is not None:
                self.ctx.number_base = node.mode
            if node.alias and node.target:
                self.ctx.aliases[node.alias] = node.target
            return
        if isinstance(node, ast.ExprStmt):
            self._exec_expr_stmt(node)
            return
        raise utils.CompilerError(f"Unsupported AST statement: {type(node).__name__}")

    # === Statement Handlers ===

    def _exec_label(self, node: ast.LabelStmt) -> None:
        if node.at_expr is not None:
            address = int(self.eval_expr(node.at_expr))
            if node.name in self.ctx.labels:
                raise utils.CompilerError(t("err_duplicate_label", label=node.name))
            self.ctx.global_labels[node.name] = address
            if self.ctx.is_pass1:
                self.ctx.label_sections[node.name] = self.ctx.current_section_name
            else:
                utils.note(t("note_label_var0_is_at_1994", var0=node.name, var1=hex(address)))
            return
        if node.name in self.ctx.labels:
            raise utils.CompilerError(t("err_duplicate_label", label=node.name))
        self.ctx.labels[node.name] = len(self.ctx.result)

    def _append_chars(self, content: str) -> None:
        for c in re.sub(r"\s", "~", content):
            hx = self.ctx.char_to_hex.get(c)
            if hx is None:
                raise utils.CompilerError(t("err_char_var0_not_found_282c", var0=c))
            if len(hx) == 2:
                self.ctx.result.append(int(hx, 16))
            else:
                self.ctx.result.extend([int(hx[:2], 16), int(hx[2:], 16)])

    def _exec_string_stmt(self, node: ast.StringStmt) -> None:
        for part in node.parts:
            if isinstance(part, str):
                self._append_chars(part)
            else:
                self._exec_expr_stmt(
                    ast.ExprStmt(line=part.line, col=part.col, expr=part, legacy_eval=True)
                )

    def _exec_token_literal(self, node: ast.TokenLiteralStmt) -> None:
        content = node.content.replace(" ", "").lower()
        i = 0
        while i < len(content):
            matched = False
            for tok in self.ctx.sorted_tokens:
                if content.startswith(tok.lower(), i):
                    hx = self.ctx.token_to_hex[tok]
                    if len(hx) == 2:
                        self.ctx.result.append(int(hx, 16))
                    else:
                        self.ctx.result.extend([int(hx[:2], 16), int(hx[2:], 16)])
                    i += len(tok)
                    matched = True
                    break
            if not matched:
                hx = self.ctx.token_to_hex.get(content[i])
                if not hx:
                    raise utils.CompilerError(t("err_unknown_token_var0_7e6d", var0=content[i]))
                if len(hx) == 2:
                    self.ctx.result.append(int(hx, 16))
                else:
                    self.ctx.result.extend([int(hx[:2], 16), int(hx[2:], 16)])
                i += 1

    def _exec_str_stmt(self, node: ast.StrStmt) -> None:
        if node.var_name is not None and node.text is not None:
            self.ctx.vars_dict[node.var_name] = node.text
            return
        val = node.text if node.text is not None else str(self._lookup_var(node.var_name or "", ""))
        self._append_chars(val)

    def _emit_int_hex(self, val: int, min_bytes: int = 1) -> None:
        if val < 0:
            n_bytes = 1
            while val < -(1 << (n_bytes * 8 - 1)):
                n_bytes += 1
        else:
            n_bytes = 1
            while val >= (1 << (n_bytes * 8)):
                n_bytes += 1
        n_bytes = max(min_bytes, n_bytes)
        mask = (1 << (n_bytes * 8)) - 1
        v = val & mask
        for _ in range(n_bytes):
            self.ctx.result.append(v & 0xFF)
            v >>= 8

    def _emit_fixed_addr32(self, adr: int) -> None:
        offset = 0
        if not self.ctx.gadgets_offset_applied:
            try:
                irange = (
                    self.ctx.datalabels["input_range"]
                    if "input_range" in self.ctx.datalabels
                    else self.ctx.datalabels["input_area"]
                )
                offset = 0x30300000 if self.ctx.home and irange <= self.ctx.home < irange + 0xC8 else 0
            except Exception:
                offset = 0x30300000
        val = adr + offset
        for i in range(4):
            self.ctx.result.append((val >> (8 * i)) & 0xFF)

    def _call_gadget(self, cmd: str) -> None:
        cmd_key = self.ctx.aliases.get(cmd, cmd).lower()
        if cmd_key not in self.ctx.commands:
            matches = difflib.get_close_matches(cmd_key, self.ctx.commands.keys(), n=1, cutoff=0.6)
            if matches:
                raise utils.CompilerError(t("err_call_target_not_found_a0d1", var0=cmd_key, var1=matches[0]))
            raise utils.CompilerError(t("err_call_target_not_found_1ae5", var0=cmd_key))
        adr, tags = self.ctx.commands[cmd_key]
        for tag in tags:
            if tag.startswith("warning") and not self.ctx.is_pass1:
                utils.note(tag + "\n")
        self._emit_fixed_addr32(adr)

    def _exec_call_stmt(self, node: ast.CallStmt) -> None:
        if node.is_hex_addr:
            self._emit_fixed_addr32(node.addr_val)
        else:
            self._call_gadget(node.target)

    def _exec_goto_stmt(self, node: ast.GotoStmt) -> None:
        reg = node.reg
        lbl = node.label
        # Emit `reg = adr(lbl) - 2; call sp=reg,pop ...`
        adr_minus_2 = ast.BinaryOp(
            line=node.line,
            col=node.col,
            op="-",
            left=ast.CallExpr(
                line=node.line,
                col=node.col,
                func=ast.Ident(line=node.line, col=node.col, name="adr"),
                args=[ast.StringLit(line=node.line, col=node.col, value=lbl)],
            ),
            right=ast.NumberLit(line=node.line, col=node.col, value=2),
        )
        self._exec_reg_assign(
            ast.RegAssignStmt(
                line=node.line,
                col=node.col,
                reg=reg,
                items=[ast.ExprStmt(line=node.line, col=node.col, expr=adr_minus_2, legacy_eval=True)],
            )
        )
        pop_reg = "er8" if reg == "er6" else reg
        self._call_gadget(f"sp={reg},pop {pop_reg}")

    def _exec_def_gadget(self, node: ast.DefGadgetStmt) -> None:
        if any(node.cmd.startswith(p) for p in ("0x", "call", "goto")):
            raise utils.CompilerError(t("err_command_starts_with_disallowed_5347", var0="inline def"))
        if node.cmd.endswith(":") or ";" in node.cmd:
            raise utils.CompilerError(t("err_invalid_command_syntax_var0_34ec", var0="inline def"))
        if node.cmd in self.ctx.commands:
            if self.ctx.commands[node.cmd] == (node.addr, tuple(node.tags)):
                return
            raise utils.CompilerError(t("err_command_var0_appears_twice_6c42", var0=node.cmd, var1="inline def"))
        self.ctx.commands[node.cmd] = (node.addr, tuple(node.tags))
        if not self.ctx.is_pass1:
            utils.note(t("note_gadget_var0_is_var1_3172", var0=node.cmd, var1=hex(node.addr)[2:]))

    def _exec_macro_def(self, node: ast.MacroDefStmt) -> None:
        pat = node.pattern
        canonical_pat = utils.canonicalize(pat)
        converted_pat = (
            re.escape(canonical_pat)
            .replace(r"\<", "(?P<")
            .replace("<", "(?P<")
            .replace(r"\>", ">.+?)")
            .replace(">", ">.+?)")
        )
        keyword = pat.split("<", 1)[0].strip()
        m_kw = re.match(r"^([a-zA-Z_]\w*)", keyword)
        macro_keyword = utils.canonicalize(m_kw.group(1) if m_kw else keyword.rstrip("(").strip()).lower()
        self.ctx.dynamic_macros.append(
            {
                "pattern": pat,
                "keyword": macro_keyword,
                "compiled_pattern": re.compile(converted_pat, re.IGNORECASE),
                "output": node.body_lines,
            }
        )
        self.ctx.dynamic_macros.sort(key=lambda x: len(x["pattern"]), reverse=True)

    def _exec_repeat(self, node: ast.RepeatStmt) -> None:
        try:
            count = int(self.eval_expr(node.count_expr))
        except Exception as e:
            raise utils.CompilerError(t("err_error_eval_repeat_count_3159", var0=node.count_expr, var1=e))
        if count < 0 or count > MAX_EXPAND_BYTES:
            raise utils.CompilerError(t("err_repeat_items_too_large_1234", var0=count, var1=MAX_EXPAND_BYTES))
        initial_len = len(self.ctx.result)
        for _ in range(count):
            self._check_limits()
            for s in node.body:
                self._set_exec_info(s)
                self.exec_stmt(s)
            if len(self.ctx.result) - initial_len > MAX_EXPAND_BYTES:
                raise utils.CompilerError(
                    t("err_repeat_items_too_large_1234", var0=len(self.ctx.result) - initial_len, var1=MAX_EXPAND_BYTES)
                )

    def _do_fill(self, count: int, value: int) -> None:
        if count < 0:
            if self.ctx.is_pass1:
                count = 0
            else:
                raise utils.CompilerError(t("err_padding_count_cannot_be_daab", var0=count))
        if count == 0:
            return
        h = f"{value:x}"
        if len(h) % 2:
            h = "0" + h
        val = int(h, 16)
        byte_seq = []
        for _ in range(len(h) // 2):
            byte_seq.append(val & 0xFF)
            val >>= 8
        total_bytes = len(byte_seq) * count
        if total_bytes > MAX_EXPAND_BYTES:
            raise utils.CompilerError(t("err_repeat_items_too_large_1234", var0=total_bytes, var1=MAX_EXPAND_BYTES))
        self.ctx.result.extend(byte_seq * count)

    def _exec_fill(self, node: ast.FillStmt) -> None:
        count = int(self.eval_expr(node.count_expr, allow_pass1_zero=True))
        value = int(self.eval_expr(node.value_expr, allow_pass1_zero=True)) if node.value_expr is not None else 0
        self._do_fill(count, value)

    def _exec_align(self, node: ast.AlignStmt) -> None:
        size = int(self.eval_expr(node.size_expr, allow_pass1_zero=True))
        value = int(self.eval_expr(node.value_expr, allow_pass1_zero=True)) if node.value_expr is not None else 0
        if size <= 0:
            raise utils.CompilerError(t("err_align_size_must_be_da9e", var0=size))
        current_addr = (self.ctx.home or 0) + len(self.ctx.result)
        rem = current_addr % size
        count = (size - rem) % size
        self._do_fill(count, value)

    def _exec_pad(self, node: ast.PadStmt) -> None:
        target = int(self.eval_expr(node.target_expr, allow_pass1_zero=True))
        value = int(self.eval_expr(node.value_expr, allow_pass1_zero=True)) if node.value_expr is not None else 0
        if node.is_abs:
            if self.ctx.home is None:
                raise utils.CompilerError(t("err_padabs_requires_section_origin_1660"))
            count = target - (self.ctx.home + len(self.ctx.result))
        else:
            count = target - len(self.ctx.result)
        self._do_fill(count, value)

    def _exec_python_block(self, node: ast.PythonBlockStmt) -> None:
        if self.ctx.safe_mode:
            if not self.ctx.is_pass1:
                utils.note(t("note_warn_block_python_ignored_ea17"))
            return

        code_str = textwrap.dedent(node.code)
        if self.loader_compat is not None:
            self.ctx.sync_to_loader(self.loader_compat)
        env: Dict[str, Any] = {"loader": self.loader_compat, "ctx": self.ctx, "utils": utils}
        for k, v in self.ctx.vars_dict.items():
            if isinstance(v, str):
                try:
                    env[k] = int(v, 0)
                except ValueError:
                    env[k] = v
            else:
                env[k] = v

        try:
            exec(code_str, env)
            if self.loader_compat is not None:
                self.ctx.sync_from_loader(self.loader_compat)
            for k, v in env.items():
                if k not in ("loader", "ctx", "utils", "__builtins__"):
                    if isinstance(v, str):
                        if len(v) >= 2 and (
                            (v.startswith('"') and v.endswith('"')) or (v.startswith("'") and v.endswith("'"))
                        ):
                            self.ctx.vars_dict[k] = v
                        else:
                            self.ctx.vars_dict[k] = f'"{v}"'
                    elif isinstance(v, int):
                        self.ctx.vars_dict[k] = v
                    else:
                        self.ctx.vars_dict[k] = v
        except Exception as e:
            raise utils.CompilerError(t("err_error_executing_python_block_970c", var0=e))

    def _exec_var_assign(self, node: ast.VarAssignStmt) -> None:
        # Check if name is an alias to a register (e.g. `er0 as x; x = 0x1234`)
        alias_target = self.ctx.aliases.get(node.name)
        if alias_target and re.match(r"^(?:ea|lr|(?:r|er|xr|qr)\d+)$", alias_target, re.IGNORECASE):
            rhs_items = node.list_stmts if node.is_list_block else (
                [ast.ExprStmt(line=node.line, col=node.col, expr=node.value_expr)]
                if node.value_expr is not None
                else self._parse_inline_stmts(node.raw_value, node.line)
            )
            self._exec_reg_assign(
                ast.RegAssignStmt(line=node.line, col=node.col, reg=alias_target.lower(), items=rhs_items)
            )
            return

        if node.is_list_block:
            self.ctx.vars_dict[node.name] = node.list_stmts
            if not self.ctx.is_pass1:
                utils.note(t("note_variable_var0_set_to_08b0", var0=node.name, var1=node.raw_value))
            return

        # New Python-style evaluation: if `value_expr` exists and does not depend on addresses or undefined idents,
        # evaluate directly so `a = 1 + 2` stores `3` without needing eval().
        if node.value_expr is not None:
            if not self._depends_on_addresses(node.value_expr):
                try:
                    val = self.eval_expr(node.value_expr)
                    self.ctx.vars_dict[node.name] = val
                    if not self.ctx.is_pass1:
                        utils.note(t("note_variable_var0_set_to_08b0", var0=node.name, var1=val))
                    return
                except Exception:
                    # Fallback for legacy `var a = True` where `True` is checked when `a` is referenced
                    pass
            else:
                # Address-dependent expression assigned to variable (e.g. `p = adr(foo) + 2`)
                self.ctx.vars_dict[node.name] = node.value_expr
                if not self.ctx.is_pass1:
                    utils.note(t("note_variable_var0_set_to_08b0", var0=node.name, var1=node.raw_value))
                return

        self.ctx.vars_dict[node.name] = node.raw_value
        if not self.ctx.is_pass1:
            utils.note(t("note_variable_var0_set_to_08b0", var0=node.name, var1=node.raw_value))

    def _exec_reg_assign(self, node: ast.RegAssignStmt) -> None:
        reg = self.ctx.aliases.get(node.reg, node.reg).lower()
        self._call_gadget(f"pop {reg}")
        l1 = len(self.ctx.result)
        reg_size = sizeof_register(reg)
        is_short_r = bool(re.match(r"^r\d+\b", reg))
        target_bytes = 1 if is_short_r else reg_size
        is_single_expr = (
            len(node.items) == 1
            and isinstance(node.items[0], ast.ExprStmt)
            and not isinstance(node.items[0].expr, ast.NumberLit)
        )
        for item in node.items:
            if is_single_expr and isinstance(item, ast.ExprStmt):
                self._exec_expr_stmt(item, target_reg_bytes=target_bytes)
            else:
                self.exec_stmt(item)
        written = len(self.ctx.result) - l1
        valid = (written in (1, 2)) if is_short_r else (written == reg_size)
        if not valid:
            raw_line = self.ctx.source_lines.get(node.line, f"{reg} = ...")
            raise utils.CompilerError(t("err_line_var0_sourcedest_target_b481", var0=raw_line.strip()))

    def _exec_adr_of(self, node: ast.AdrOfStmt) -> None:
        lbl_arg = ast.StringLit(line=node.line, col=node.col, value=node.label)
        args: List[ast.ASTNode] = [lbl_arg]
        if node.offset_expr is not None or node.base_expr is not None:
            args.append(node.offset_expr or ast.NumberLit(0))
        if node.base_expr is not None:
            args.append(node.base_expr)
        call = ast.CallExpr(
            line=node.line,
            col=node.col,
            func=ast.Ident(line=node.line, col=node.col, name="adr"),
            args=args,
        )
        if len(args) == 1:
            self._defer_expr(call, max_bytes=2)
        else:
            self._defer_expr(call, max_bytes=self._estimate_expr_bytes(call))

    # === Expression Statement & Deferred Evaluation ===

    def _exec_expr_stmt(self, node: ast.ExprStmt, target_reg_bytes: Optional[int] = None) -> None:
        expr = node.expr

        # 0. Check if expression matches a dynamic macro before unwrapping
        if node.raw_expr_str and self._try_run_macro(node.raw_expr_str, node.line):
            return

        # Unwrap top-level legacy `eval(...)` / `calc(...)` so eval(X) behaves identically to X
        while (
            isinstance(expr, ast.CallExpr)
            and isinstance(expr.func, ast.Ident)
            and expr.func.name in ("eval", "calc")
            and len(expr.args) == 1
        ):
            expr = expr.args[0]

        # 1. Check user-defined function call (block-body or expression)
        if isinstance(expr, ast.CallExpr) and isinstance(expr.func, ast.Ident):
            fname = expr.func.name
            if fname in self.ctx.defined_functions:
                self._invoke_user_func(fname, expr.args, expr.raw_args or [], node.line, target_reg_bytes=target_reg_bytes)
                return

        # 2. Check standalone variable expansion, commands, or datalabels
        if isinstance(expr, ast.Ident):
            if expr.name == "pr_length":
                self.ctx.sizeof_cmds.append((len(self.ctx.result), self.ctx.current_section_name, self.ctx.current_exec_info))
                self.ctx.result.extend((0, 0))
                return
            if expr.name in self.ctx.aliases:
                target = self.ctx.aliases[expr.name]
                self._exec_inline_source(target, node.line)
                return
            if expr.name in self.ctx.commands:
                self._call_gadget(expr.name)
                return
            if self._has_var(expr.name):
                val = self._lookup_var(expr.name)
                self._emit_var_value(val, node.line, target_reg_bytes=target_reg_bytes)
                return
            if expr.name in self.ctx.datalabels:
                self._emit_int_hex(self.ctx.datalabels[expr.name])
                return

        # 3. Check `dist.<sec>` standalone
        if isinstance(expr, ast.AttrExpr) and isinstance(expr.obj, ast.Ident) and expr.obj.name == "dist":
            sec_key = self.ctx.aliases.get(expr.attr, expr.attr)
            self.ctx.dist_cmds.append((len(self.ctx.result), sec_key, self.ctx.current_exec_info))
            self.ctx.result.extend((0, 0))
            return

        # 4. Check standalone `sizeof(...)`, `pr_org(...)`, `pr_backup(...)`
        if isinstance(expr, ast.CallExpr) and isinstance(expr.func, ast.Ident):
            fn = expr.func.name
            if fn == "sizeof":
                sec = self._extract_sec_arg(expr)
                self.ctx.sizeof_cmds.append((len(self.ctx.result), sec, self.ctx.current_exec_info))
                self.ctx.result.extend((0, 0))
                return
            if fn == "pr_org":
                sec = self._extract_sec_arg(expr)
                self.ctx.pr_org_cmds.append((len(self.ctx.result), sec, self.ctx.current_exec_info))
                self.ctx.result.extend((0, 0))
                return
            if fn == "pr_backup":
                sec = self._extract_sec_arg(expr)
                self.ctx.pr_backup_cmds.append((len(self.ctx.result), sec, self.ctx.current_exec_info))
                self.ctx.result.extend((0, 0))
                return
            if fn == "adr" and len(expr.args) == 1:
                self._defer_expr(expr, max_bytes=2)
                return

        # 4b. Check standalone `user_func(...)[idx]` or `user_func(...)[start:end]` where func has no `return`
        if (
            isinstance(expr, (ast.SubscriptExpr, ast.SliceExpr))
            and isinstance(expr.value, ast.CallExpr)
            and isinstance(expr.value.func, ast.Ident)
            and expr.value.func.name in self.ctx.defined_functions
            and self.ctx.defined_functions[expr.value.func.name].return_expr is None
        ):
            if isinstance(expr, ast.SliceExpr):
                self._exec_slice_func_stmt(expr, target_reg_bytes=target_reg_bytes)
            else:
                self._exec_subscript_func_stmt(expr, target_reg_bytes=target_reg_bytes)
            return

        # 5. Check standalone `<expr>[idx]` depending on addresses (e.g. `adr(...)[idx]`, `eval(...)[idx]`, `(...)[idx]`, `func(...)[idx]`)
        if isinstance(expr, ast.SubscriptExpr) and (
            self._depends_on_addresses(expr)
            or (
                isinstance(expr.value, ast.CallExpr)
                and isinstance(expr.value.func, ast.Ident)
                and expr.value.func.name == "adr"
            )
        ):
            max_bytes = target_reg_bytes if target_reg_bytes is not None else 1
            self._defer_expr(expr, max_bytes=max_bytes)
            return

        # 5b. Check standalone `<expr>[start:end]` depending on addresses
        if isinstance(expr, ast.SliceExpr) and self._depends_on_addresses(expr):
            max_bytes = target_reg_bytes if target_reg_bytes is not None else self._estimate_slice_bytes(expr)
            self._defer_expr(expr, max_bytes=max_bytes)
            return

        # 6. Check if expression depends on addresses/labels/deferred sections
        if self._depends_on_addresses(expr):
            max_bytes = target_reg_bytes if target_reg_bytes is not None else self._estimate_expr_bytes(expr)
            self._defer_expr(expr, max_bytes=max_bytes)
            return

        # 9. Check if standalone var[idx] or var[start:end] where var holds string, semicolon items, or list block
        if isinstance(expr, (ast.SubscriptExpr, ast.SliceExpr)) and isinstance(expr.value, ast.Ident) and self._has_var(expr.value.name):
            raw_val = self._lookup_var(expr.value.name)
            if isinstance(raw_val, list) and raw_val and all(isinstance(x, ast.ASTNode) for x in raw_val):
                if isinstance(expr, ast.SliceExpr):
                    s = int(self.eval_expr(expr.start)) if expr.start is not None else None
                    e = int(self.eval_expr(expr.end)) if expr.end is not None else None
                    st = int(self.eval_expr(expr.step)) if expr.step is not None else None
                    for item_stmt in raw_val[slice(s, e, st)]:
                        self.exec_stmt(item_stmt)
                    return
                idx = int(self.eval_expr(expr.index))
                if -len(raw_val) <= idx < len(raw_val):
                    self.exec_stmt(raw_val[idx])
                    return
                raise utils.CompilerError(
                    f"Index {idx} out of range for list '{expr.value.name}' (length {len(raw_val)})"
                )
            if isinstance(raw_val, str):
                if isinstance(expr, ast.SliceExpr):
                    s = int(self.eval_expr(expr.start)) if expr.start is not None else None
                    e = int(self.eval_expr(expr.end)) if expr.end is not None else None
                    st = int(self.eval_expr(expr.step)) if expr.step is not None else None
                    sl = slice(s, e, st)
                    if ";" in raw_val:
                        items = [x.strip() for x in raw_val.split(";") if x.strip()]
                        for item in items[sl]:
                            self._exec_inline_source(item, node.line)
                        return
                    if raw_val.startswith('"') and raw_val.endswith('"'):
                        inner = raw_val[1:-1]
                        for ch in inner[sl]:
                            self._append_chars(ch)
                        return
                    try:
                        int(raw_val, 0)
                    except ValueError:
                        for ch in raw_val[sl]:
                            self._append_chars(ch)
                        return
                else:
                    idx = int(self.eval_expr(expr.index))
                    if ";" in raw_val:
                        items = [x.strip() for x in raw_val.split(";") if x.strip()]
                        if 0 <= idx < len(items):
                            self._exec_inline_source(items[idx], node.line)
                        return
                    if raw_val.startswith('"') and raw_val.endswith('"'):
                        inner = raw_val[1:-1]
                        if 0 <= idx < len(inner):
                            self._append_chars(inner[idx])
                        return
                    try:
                        int(raw_val, 0)
                    except ValueError:
                        if 0 <= idx < len(raw_val):
                            self._append_chars(raw_val[idx])
                            return
                        raise utils.CompilerError(
                            f"Index {idx} out of range for string '{expr.value.name}' (length {len(raw_val)})"
                        )

        # 10. Validate unknown standalone identifier (like `check_error.rsc` where `var a = True; a`)
        if isinstance(expr, ast.Ident) and not self._has_var(expr.name) and expr.name not in self.ctx.labels and expr.name not in self.ctx.global_labels:
            self._raise_unrecognized(expr.name)

        # 11. Evaluate immediately via AST!
        val = self.eval_expr(expr)
        if isinstance(val, list):
            for item in val:
                if isinstance(item, int):
                    self._emit_int_hex(item, min_bytes=1)
                elif isinstance(item, str):
                    self._append_chars(item)
                else:
                    raise utils.CompilerError(t("err_unsupported_eval_type_var0_4f9c", var0=type(item)))
        elif isinstance(val, int):
            min_b = target_reg_bytes
            if min_b is None:
                inner = expr
                while (
                    isinstance(inner, ast.CallExpr)
                    and isinstance(inner.func, ast.Ident)
                    and inner.func.name in ("eval", "calc")
                    and len(inner.args) == 1
                ):
                    inner = inner.args[0]
                if isinstance(inner, ast.BinaryOp) and inner.op in ("+", "-"):
                    op_w = self._expr_byte_width(inner)
                    min_b = op_w if op_w is not None else 1
                else:
                    min_b = 1
            self._emit_int_hex(val, min_bytes=min_b)
        elif isinstance(val, str):
            self._append_chars(val)
        else:
            raise utils.CompilerError(t("err_unsupported_eval_type_var0_4f9c", var0=type(val)))

    def _emit_var_value(self, val: Any, line_num: int, target_reg_bytes: Optional[int] = None) -> None:
        if isinstance(val, ast.ASTNode):
            self._exec_expr_stmt(ast.ExprStmt(line=line_num, col=1, expr=val), target_reg_bytes=target_reg_bytes)
            return
        if isinstance(val, list):
            for stmt in val:
                self._set_exec_info(stmt)
                self.exec_stmt(stmt)
            return
        if isinstance(val, int):
            self._emit_int_hex(val, min_bytes=target_reg_bytes or 1)
            return
        if isinstance(val, str):
            # Legacy string value stored in vars_dict: e.g. `"hex 11 22"`, `'"abc"'`, `"True"`
            self._exec_inline_source(val, line_num)
            return
        raise utils.CompilerError(t("err_unsupported_eval_type_var0_4f9c", var0=type(val)))

    def _parse_inline_stmts(self, text: str, line_num: int) -> List[ast.ASTNode]:
        toks = Lexer([(line_num, text)]).tokenize()
        p = Parser(toks, commands=self.ctx.commands, datalabels=self.ctx.datalabels, source_lines={line_num: text})
        prog = p.parse_program()
        return prog.statements

    def _exec_inline_source(self, text: str, line_num: int) -> None:
        self._enter_depth()
        try:
            for stmt in self._parse_inline_stmts(text, line_num):
                self.exec_stmt(stmt)
        finally:
            self._depth -= 1

    def _exec_slice_func_stmt(self, expr: ast.SliceExpr, target_reg_bytes: Optional[int] = None) -> None:
        call: ast.CallExpr = expr.value  # type: ignore[assignment]
        fname = call.func.name  # type: ignore[attr-defined]
        s = int(self.eval_expr(expr.start)) if expr.start is not None else None
        e = int(self.eval_expr(expr.end)) if expr.end is not None else None
        st = int(self.eval_expr(expr.step)) if expr.step is not None else None
        start_len = len(self.ctx.result)
        def_start = len(self.ctx.deferred_evals)
        self._invoke_user_func(fname, call.args, call.raw_args, call.line, target_reg_bytes=None)
        captured_bytes = self.ctx.result[start_len:]
        captured_deferred = self.ctx.deferred_evals[def_start:]
        del self.ctx.result[start_len:]
        del self.ctx.deferred_evals[def_start:]
        indices = list(range(*slice(s, e, st).indices(len(captured_bytes))))
        for idx in indices:
            target = start_len + idx
            matched = False
            for entry in captured_deferred:
                if len(entry) == 5:
                    d_pos, d_expr, d_exec_info, d_max_bytes, d_scopes = entry
                else:
                    d_pos, d_expr, d_exec_info, d_max_bytes = entry
                    d_scopes = []
                if d_pos <= target < d_pos + d_max_bytes:
                    byte_off = target - d_pos
                    out_expr: ast.ASTNode = d_expr
                    if d_max_bytes > 1 or byte_off != 0:
                        out_expr = ast.SubscriptExpr(
                            line=expr.line,
                            col=expr.col,
                            value=d_expr,
                            index=ast.NumberLit(line=expr.line, col=expr.col, value=byte_off, raw=str(byte_off)),
                        )
                    saved_exec = self.ctx.current_exec_info
                    self.ctx.current_exec_info = d_exec_info
                    self.ctx.deferred_evals.append((len(self.ctx.result), out_expr, d_exec_info, 1, d_scopes))
                    self.ctx.result.append(0)
                    self.ctx.current_exec_info = saved_exec
                    matched = True
                    break
            if not matched:
                self._emit_int_hex(captured_bytes[idx], min_bytes=1)

    def _exec_subscript_func_stmt(self, expr: ast.SubscriptExpr, target_reg_bytes: Optional[int] = None) -> None:
        call: ast.CallExpr = expr.value  # type: ignore[assignment]
        fname = call.func.name  # type: ignore[attr-defined]
        idx = int(self.eval_expr(expr.index))
        start_len = len(self.ctx.result)
        def_start = len(self.ctx.deferred_evals)
        self._invoke_user_func(fname, call.args, call.raw_args, call.line, target_reg_bytes=None)
        captured_bytes = self.ctx.result[start_len:]
        captured_deferred = self.ctx.deferred_evals[def_start:]
        del self.ctx.result[start_len:]
        del self.ctx.deferred_evals[def_start:]
        if idx < 0 or idx >= len(captured_bytes):
            raise utils.CompilerError(
                f"Index {idx} out of range for output of '{fname}' (length {len(captured_bytes)})"
            )
        target = start_len + idx
        for entry in captured_deferred:
            if len(entry) == 5:
                d_pos, d_expr, d_exec_info, d_max_bytes, d_scopes = entry
            else:
                d_pos, d_expr, d_exec_info, d_max_bytes = entry
                d_scopes = []
            if d_pos <= target < d_pos + d_max_bytes:
                byte_off = target - d_pos
                out_expr: ast.ASTNode = d_expr
                if d_max_bytes > 1 or byte_off != 0:
                    out_expr = ast.SubscriptExpr(
                        line=expr.line,
                        col=expr.col,
                        value=d_expr,
                        index=ast.NumberLit(line=expr.line, col=expr.col, value=byte_off, raw=str(byte_off)),
                    )
                emit_bytes = target_reg_bytes if target_reg_bytes is not None else 1
                saved_exec = self.ctx.current_exec_info
                self.ctx.current_exec_info = d_exec_info
                self.ctx.deferred_evals.append((len(self.ctx.result), out_expr, d_exec_info, emit_bytes, d_scopes))
                self.ctx.result.extend([0] * emit_bytes)
                self.ctx.current_exec_info = saved_exec
                return
        self._emit_int_hex(captured_bytes[idx], min_bytes=target_reg_bytes or 1)

    def _invoke_user_func(
        self,
        fname: str,
        arg_nodes: List[ast.ASTNode],
        raw_args: List[str],
        line_num: int,
        target_reg_bytes: Optional[int] = None,
    ) -> None:
        self._enter_depth()
        try:
            fdef: ast.FuncDefStmt = self.ctx.defined_functions[fname]
            params = fdef.params
            required = sum(1 for _, d in params if d is None)
            if len(arg_nodes) > len(params) or len(arg_nodes) < required:
                raise utils.CompilerError(t("err_args_mismatch_var0_7637", var0=fname))

            bound_nodes: List[ast.ASTNode] = list(arg_nodes)
            for _, default_str in params[len(bound_nodes) :]:
                assert default_str is not None
                sub_toks = [t for t in Lexer([(line_num, default_str)]).tokenize() if t.type not in ("NEWLINE", "EOF")]
                p = Parser(sub_toks, commands=self.ctx.commands, datalabels=self.ctx.datalabels)
                bound_nodes.append(p.parse_expression_tokens(sub_toks))

            scope: Dict[str, Any] = {}
            for (pname, _), anode in zip(params, bound_nodes):
                if pname:
                    if not self._depends_on_addresses(anode):
                        try:
                            scope[pname] = self.eval_expr(anode)
                        except ResourceLimitError:
                            raise
                        except Exception:
                            scope[pname] = anode
                    else:
                        scope[pname] = anode

            self.local_scopes.append(scope)
            try:
                if fdef.return_expr is not None:
                    self._exec_expr_stmt(
                        ast.ExprStmt(line=line_num, col=1, expr=fdef.return_expr),
                        target_reg_bytes=target_reg_bytes,
                    )
                else:
                    for stmt in fdef.body:
                        self._set_exec_info(stmt, ctx_label=f"inside '{fname}'")
                        self.exec_stmt(stmt)
            finally:
                self.local_scopes.pop()
        finally:
            self._depth -= 1

    def _try_run_macro(self, raw_stmt: str, line_num: int) -> bool:
        if not self.ctx.dynamic_macros:
            return False
        canonical = utils.canonicalize(raw_stmt)
        for macro in self.ctx.dynamic_macros:
            if macro["keyword"] not in canonical.lower():
                continue
            m = macro["compiled_pattern"].search(canonical)
            if m:
                self._enter_depth()
                try:
                    env = m.groupdict()
                    out_lines: List[str] = []
                    for out in macro["output"]:
                        tmp = out
                        for k, v in env.items():
                            tmp = tmp.replace(f"<{k}>", str(v))
                        out_lines.append(tmp)
                    if len(out_lines) == 1:
                        replaced = canonical[: m.start()] + out_lines[0] + canonical[m.end() :]
                        self._exec_inline_source(replaced, line_num)
                    else:
                        for ol in out_lines:
                            self._exec_inline_source(ol, line_num)
                    return True
                finally:
                    self._depth -= 1
        return False

    def _raise_unrecognized(self, name: str) -> None:
        utils.check_keyword(name)
        valid = list(utils._SUGGESTION_KEYWORDS)
        valid.extend(self.ctx.commands.keys())
        valid.extend(self.ctx.datalabels.keys())
        valid.extend(self.ctx.vars_dict.keys())
        matches = difflib.get_close_matches(name, valid, n=1, cutoff=0.7)
        if matches:
            raise utils.CompilerError(t("err_unrecognized_cmd", cmd=name, suggestion=matches[0]))
        raise utils.CompilerError(t("err_unrecognized_cmd_no_sugg", cmd=name) if "err_unrecognized_cmd_no_sugg" in dir(t) else f"Unrecognized command or undefined identifier: '{name}'")

    # === AST Expression Evaluator ===

    def _has_var(self, name: str) -> bool:
        for scope in reversed(self.local_scopes):
            if name in scope:
                return True
        return name in self.ctx.vars_dict

    def _lookup_var(self, name: str, default: Any = None) -> Any:
        for scope in reversed(self.local_scopes):
            if name in scope:
                return scope[name]
        return self.ctx.vars_dict.get(name, default)

    def _extract_sec_arg(self, call: ast.CallExpr) -> Optional[str]:
        if not call.args:
            return self.ctx.current_section_name
        a = call.args[0]
        if isinstance(a, ast.Ident):
            return self.ctx.aliases.get(a.name, a.name)
        if isinstance(a, ast.StringLit):
            return self.ctx.aliases.get(a.value, a.value)
        return self.ctx.current_section_name

    def _depends_on_addresses(self, node: ast.ASTNode) -> bool:
        if isinstance(node, ast.Ident):
            if node.name in ("pr_length", "$"):
                return True
            if node.name in self.ctx.labels or node.name in self.ctx.global_labels or node.name in self.known_section_labels:
                return True
            if self._has_var(node.name):
                val = self._lookup_var(node.name)
                if isinstance(val, ast.ASTNode):
                    return self._depends_on_addresses(val)
            return False
        if isinstance(node, ast.CallExpr):
            if isinstance(node.func, ast.Ident) and node.func.name in (
                "adr",
                "sizeof",
                "dist",
                "homeof",
                "pr_org",
                "pr_backup",
            ):
                return True
            if isinstance(node.func, ast.Ident) and node.func.name in self.ctx.defined_functions:
                fdef = self.ctx.defined_functions[node.func.name]
                if fdef.return_expr and self._depends_on_addresses(fdef.return_expr):
                    return True
            return self._depends_on_addresses(node.func) or any(self._depends_on_addresses(a) for a in node.args)
        if isinstance(node, ast.AttrExpr):
            if isinstance(node.obj, ast.Ident) and node.obj.name == "dist":
                return True
            return self._depends_on_addresses(node.obj)
        if isinstance(node, ast.BinaryOp):
            return self._depends_on_addresses(node.left) or self._depends_on_addresses(node.right)
        if isinstance(node, ast.UnaryOp):
            return self._depends_on_addresses(node.operand)
        if isinstance(node, ast.SubscriptExpr):
            return self._depends_on_addresses(node.value) or self._depends_on_addresses(node.index)
        if isinstance(node, ast.SliceExpr):
            return (
                self._depends_on_addresses(node.value)
                or (node.start is not None and self._depends_on_addresses(node.start))
                or (node.end is not None and self._depends_on_addresses(node.end))
                or (node.step is not None and self._depends_on_addresses(node.step))
            )
        if isinstance(node, ast.ListLit):
            return any(self._depends_on_addresses(e) for e in node.elements)
        return False

    def _estimate_slice_bytes(self, expr: ast.SliceExpr) -> int:
        try:
            s = int(self.eval_expr(expr.start)) if expr.start is not None else 0
            e = int(self.eval_expr(expr.end)) if expr.end is not None else None
            st = int(self.eval_expr(expr.step)) if expr.step is not None else 1
            if e is not None and st != 0:
                if (st > 0 and s >= 0 and e >= 0) or (st < 0 and s >= 0 and e >= 0):
                    return len(range(s, e, st))
                return max(0, len(range(*slice(s, e, st).indices(max(e, s) + 1))))
        except Exception:
            pass
        return self._estimate_expr_bytes(expr.value)

    def _min_bytes_for_int(self, val: int) -> int:
        if val < 0:
            n_bytes = 1
            while val < -(1 << (n_bytes * 8 - 1)):
                n_bytes += 1
            return n_bytes
        n_bytes = 1
        while val >= (1 << (n_bytes * 8)):
            n_bytes += 1
        return n_bytes

    def _expr_byte_width(self, node: ast.ASTNode) -> Optional[int]:
        if isinstance(node, ast.NumberLit):
            if node.byte_width is not None:
                return node.byte_width
            return self._min_bytes_for_int(node.value)
        if isinstance(node, ast.UnaryOp):
            return self._expr_byte_width(node.operand)
        if isinstance(node, ast.BinaryOp):
            lw = self._expr_byte_width(node.left)
            rw = self._expr_byte_width(node.right)
            if lw is not None and rw is not None:
                if node.op == "+":
                    return max(lw, rw)
                if node.op == "-":
                    return min(lw, rw)
                return max(lw, rw)
            return lw if lw is not None else rw
        if isinstance(node, ast.CallExpr) and isinstance(node.func, ast.Ident):
            fn = node.func.name
            if fn in ("eval", "calc") and len(node.args) == 1:
                return self._expr_byte_width(node.args[0])
            if fn in ("adr", "sizeof", "dist", "homeof", "pr_org", "pr_backup"):
                return 2
            return None
        if isinstance(node, ast.SubscriptExpr):
            return 1
        if isinstance(node, ast.Ident):
            if self._has_var(node.name):
                v = self._lookup_var(node.name)
                if isinstance(v, ast.ASTNode):
                    return self._expr_byte_width(v)
                if isinstance(v, int):
                    return self._min_bytes_for_int(v)
            if node.name in self.ctx.labels or node.name in self.ctx.global_labels or node.name == "$":
                return 2
        return None

    def _estimate_expr_bytes(self, expr: ast.ASTNode) -> int:
        op_w = self._expr_byte_width(expr) if isinstance(expr, ast.BinaryOp) and expr.op in ("+", "-") else None
        try:
            val_est = self.eval_expr(expr, pass1_estimate=True)
            if isinstance(val_est, int):
                n_bytes = self._min_bytes_for_int(val_est)
                if op_w is not None:
                    return max(op_w, n_bytes)
                return max(2, n_bytes)
        except Exception:
            pass
        if op_w is not None:
            return op_w
        # Fallback: inspect hex literals inside AST
        max_w = self._max_hex_lit_bytes(expr)
        return max(2, max_w)

    def _max_hex_lit_bytes(self, node: ast.ASTNode) -> int:
        if isinstance(node, ast.NumberLit) and node.byte_width:
            return node.byte_width
        if isinstance(node, ast.BinaryOp):
            return max(self._max_hex_lit_bytes(node.left), self._max_hex_lit_bytes(node.right))
        if isinstance(node, ast.UnaryOp):
            return self._max_hex_lit_bytes(node.operand)
        if isinstance(node, ast.CallExpr):
            return max([0] + [self._max_hex_lit_bytes(a) for a in node.args])
        return 2

    def _defer_expr(self, expr: ast.ASTNode, max_bytes: int = 2) -> None:
        scopes_snap = [dict(s) for s in self.local_scopes] if self.local_scopes else []
        self.ctx.deferred_evals.append((len(self.ctx.result), expr, self.ctx.current_exec_info, max_bytes, scopes_snap))
        self.ctx.result.extend([0] * max_bytes)

    def eval_expr(
        self,
        node: ast.ASTNode,
        *,
        home_shift: int = 0,
        pass1_estimate: bool = False,
        allow_pass1_zero: bool = False,
    ) -> Any:
        if isinstance(node, ast.NumberLit):
            return node.value
        if isinstance(node, ast.StringLit):
            return node.value
        if isinstance(node, ast.ListLit):
            return [
                self.eval_expr(e, home_shift=home_shift, pass1_estimate=pass1_estimate, allow_pass1_zero=allow_pass1_zero)
                for e in node.elements
            ]
        if isinstance(node, ast.UnaryOp):
            val = self.eval_expr(node.operand, home_shift=home_shift, pass1_estimate=pass1_estimate, allow_pass1_zero=allow_pass1_zero)
            res = _UNARY_OPS[node.op](val)
            return utils.AdrInt(res) if isinstance(val, utils.AdrInt) else res
        if isinstance(node, ast.BinaryOp):
            left = self.eval_expr(node.left, home_shift=home_shift, pass1_estimate=pass1_estimate, allow_pass1_zero=allow_pass1_zero)
            right = self.eval_expr(node.right, home_shift=home_shift, pass1_estimate=pass1_estimate, allow_pass1_zero=allow_pass1_zero)
            if node.op == "**" and right > MAX_EXPONENT:
                raise ResourceLimitError(t("err_exponent_too_large_memory_9c48"))
            if node.op == "<<" and (right < 0 or right > MAX_SHIFT):
                raise ResourceLimitError(f"Shift count out of safe range (0..{MAX_SHIFT}): {right}")
            if node.op == ">>" and right < 0:
                raise utils.CompilerError(f"Negative shift count: {right}")
            res = _BIN_OPS[node.op](left, right)
            if isinstance(left, utils.AdrInt) or isinstance(right, utils.AdrInt):
                if isinstance(res, int) and not isinstance(res, bool):
                    return utils.AdrInt(res)
            return res
        if isinstance(node, ast.SubscriptExpr):
            val = self.eval_expr(node.value, home_shift=home_shift, pass1_estimate=pass1_estimate, allow_pass1_zero=allow_pass1_zero)
            idx = self.eval_expr(node.index, home_shift=home_shift, pass1_estimate=pass1_estimate, allow_pass1_zero=allow_pass1_zero)
            if isinstance(val, int) and not isinstance(val, utils.AdrInt):
                val = utils.AdrInt(val)
            return val[idx]
        if isinstance(node, ast.SliceExpr):
            val = self.eval_expr(node.value, home_shift=home_shift, pass1_estimate=pass1_estimate, allow_pass1_zero=allow_pass1_zero)
            s = int(self.eval_expr(node.start, home_shift=home_shift, pass1_estimate=pass1_estimate, allow_pass1_zero=allow_pass1_zero)) if node.start is not None else None
            e = int(self.eval_expr(node.end, home_shift=home_shift, pass1_estimate=pass1_estimate, allow_pass1_zero=allow_pass1_zero)) if node.end is not None else None
            st = int(self.eval_expr(node.step, home_shift=home_shift, pass1_estimate=pass1_estimate, allow_pass1_zero=allow_pass1_zero)) if node.step is not None else None
            if isinstance(val, (list, str)):
                return val[s:e:st]
            if isinstance(val, int):
                step = 1 if st is None else st
                if step == 0:
                    raise utils.CompilerError("Slice step cannot be zero")
                if e is not None and s is not None and s >= 0 and e >= 0:
                    return [(val >> (i * 8)) & 0xFF for i in range(s, e, step)]
                n_bytes = max(2 if isinstance(val, utils.AdrInt) else 1, (val.bit_length() + 7) // 8)
                all_bytes = [(val >> (i * 8)) & 0xFF for i in range(n_bytes)]
                return all_bytes[s:e:st]
            return val[s:e:st]
        if isinstance(node, ast.AttrExpr):
            if isinstance(node.obj, ast.Ident) and node.obj.name == "dist":
                sec_name = self.ctx.aliases.get(node.attr, node.attr)
                return self._builtin_dist(sec_name, pass1_estimate=pass1_estimate)
            obj = self.eval_expr(node.obj, home_shift=home_shift, pass1_estimate=pass1_estimate, allow_pass1_zero=allow_pass1_zero)
            raise utils.CompilerError(t("err_unsupported_attribute_access_var0_c87f", var0=node.attr))
        if isinstance(node, ast.Ident):
            name = node.name
            if name == "pr_length":
                return len(self.ctx.result)
            if name == "$":
                return self._builtin_adr("$", 0, home_shift=home_shift, pass1_estimate=pass1_estimate)
            if self._has_var(name):
                v = self._lookup_var(name)
                if isinstance(v, ast.ASTNode):
                    self._enter_depth()
                    try:
                        return self.eval_expr(v, home_shift=home_shift, pass1_estimate=pass1_estimate, allow_pass1_zero=allow_pass1_zero)
                    finally:
                        self._depth -= 1
                if isinstance(v, list):
                    return int.from_bytes(bytes(v), "little")
                if isinstance(v, str):
                    try:
                        return int(v, 0)
                    except ValueError:
                        sub_toks = [tk for tk in Lexer([(node.line, v)]).tokenize() if tk.type not in ("NEWLINE", "EOF")]
                        if sub_toks:
                            p = Parser(sub_toks, commands=self.ctx.commands, datalabels=self.ctx.datalabels)
                            self._enter_depth()
                            try:
                                return self.eval_expr(
                                    p.parse_expression_tokens(sub_toks),
                                    home_shift=home_shift,
                                    pass1_estimate=pass1_estimate,
                                    allow_pass1_zero=allow_pass1_zero,
                                )
                            finally:
                                self._depth -= 1
                        return v
                return v
            if name in self.ctx.datalabels:
                return self.ctx.datalabels[name]
            if name in self.ctx.labels:
                return self._builtin_adr(name, 0, home_shift=home_shift, pass1_estimate=pass1_estimate)
            if name in self.ctx.global_labels:
                return self._builtin_adr(name, 0, home_shift=home_shift, pass1_estimate=pass1_estimate)
            if (self.ctx.is_pass1 or pass1_estimate or allow_pass1_zero) and name in self.known_section_labels:
                return utils.AdrInt(0)
            raise utils.CompilerError(f"Undefined identifier '{name}'")
        if isinstance(node, ast.CallExpr):
            return self._eval_call(node, home_shift=home_shift, pass1_estimate=pass1_estimate, allow_pass1_zero=allow_pass1_zero)

        raise utils.CompilerError(t("err_unsupported_syntax_var0_ce11", var0=type(node).__name__))

    def _eval_call(
        self,
        node: ast.CallExpr,
        *,
        home_shift: int = 0,
        pass1_estimate: bool = False,
        allow_pass1_zero: bool = False,
    ) -> Any:
        if not isinstance(node.func, ast.Ident):
            raise utils.CompilerError(t("err_not_callable_var0_9525", var0=node.func))
        fname = node.func.name

        if fname in ("eval", "calc"):
            if len(node.args) != 1:
                raise utils.CompilerError(f"{fname}() expects 1 argument")
            res = self.eval_expr(node.args[0], home_shift=home_shift, pass1_estimate=pass1_estimate, allow_pass1_zero=allow_pass1_zero)
            return res[0] if isinstance(res, list) else res

        if fname == "adr":
            if not node.args or len(node.args) > 3:
                raise utils.CompilerError(t("err_invalid_adr_syntax_var0_b779", var0="adr(...)"))
            arg0 = node.args[0]
            if isinstance(arg0, ast.Ident):
                if arg0.name != "$" and self._has_var(arg0.name):
                    lbl_val = self.eval_expr(arg0, home_shift=home_shift, pass1_estimate=pass1_estimate)
                else:
                    lbl_val = arg0.name
            elif isinstance(arg0, ast.StringLit):
                lbl_val = arg0.value
            else:
                lbl_val = self.eval_expr(arg0, home_shift=home_shift, pass1_estimate=pass1_estimate)

            offset = int(self.eval_expr(node.args[1], home_shift=home_shift, pass1_estimate=pass1_estimate)) if len(node.args) >= 2 else 0
            val = self._builtin_adr(lbl_val, offset, home_shift=home_shift, pass1_estimate=pass1_estimate)
            if len(node.args) == 3:
                base_val = int(self.eval_expr(node.args[2], home_shift=home_shift, pass1_estimate=pass1_estimate))
                home_val = self._builtin_homeof(lbl_val, home_shift=home_shift, pass1_estimate=pass1_estimate)
                val = utils.AdrInt(int(val) + base_val - home_val)
            return val

        if fname == "sizeof":
            sec = self._extract_sec_arg(node) or ""
            return self._builtin_sizeof(sec, pass1_estimate=pass1_estimate)

        if fname == "dist":
            sec = self._extract_sec_arg(node) or ""
            return self._builtin_dist(sec, pass1_estimate=pass1_estimate)

        if fname == "homeof":
            if not node.args:
                raise utils.CompilerError("homeof() expects 1 argument")
            a0 = node.args[0]
            lbl = a0.name if isinstance(a0, ast.Ident) else a0.value if isinstance(a0, ast.StringLit) else str(self.eval_expr(a0))
            return self._builtin_homeof(lbl, home_shift=home_shift, pass1_estimate=pass1_estimate)

        if fname == "pr_org":
            sec = self._extract_sec_arg(node) or ""
            return self._builtin_pr_org(sec, home_shift=home_shift, pass1_estimate=pass1_estimate)

        if fname == "pr_backup":
            sec = self._extract_sec_arg(node) or ""
            return self._builtin_pr_backup(sec, pass1_estimate=pass1_estimate)

        if fname in self.ctx.defined_functions:
            fdef: ast.FuncDefStmt = self.ctx.defined_functions[fname]
            if fdef.return_expr is None:
                raise utils.CompilerError(t("err_func_var0_cannot_be_6345", var0=fname))
            params = fdef.params
            required = sum(1 for _, d in params if d is None)
            if len(node.args) > len(params) or len(node.args) < required:
                raise utils.CompilerError(t("err_args_mismatch_in_var0_f197", var0=fname))
            bound = [self.eval_expr(a, home_shift=home_shift, pass1_estimate=pass1_estimate) for a in node.args]
            for _, default_str in params[len(bound) :]:
                assert default_str is not None
                sub_toks = [tk for tk in Lexer([(node.line, default_str)]).tokenize() if tk.type not in ("NEWLINE", "EOF")]
                p = Parser(sub_toks, commands=self.ctx.commands, datalabels=self.ctx.datalabels)
                bound.append(self.eval_expr(p.parse_expression_tokens(sub_toks), home_shift=home_shift, pass1_estimate=pass1_estimate))
            scope = {pname: val for (pname, _), val in zip(params, bound) if pname}
            self._enter_depth()
            self.local_scopes.append(scope)
            try:
                return self.eval_expr(fdef.return_expr, home_shift=home_shift, pass1_estimate=pass1_estimate)
            finally:
                self.local_scopes.pop()
                self._depth -= 1

        raise utils.CompilerError(t("err_not_callable_var0_9525", var0=fname))

    # === Builtin Address / Section Helpers ===

    def _builtin_adr(
        self, label: Any, offset: int = 0, *, home_shift: int = 0, pass1_estimate: bool = False
    ) -> utils.AdrInt:
        if isinstance(label, int):
            return utils.AdrInt(label + offset)
        if not isinstance(label, str):
            raise utils.CompilerError(t("err_label_must_be_str_c4b7", var0=type(label)))
        if label == "$":
            val = self.ctx.current_pos + (self.ctx.home or 0) + offset + home_shift
            return utils.AdrInt(val)
        if label in self.ctx.labels:
            val = (self.ctx.home or 0) + self.ctx.labels[label] + offset + home_shift
            return utils.AdrInt(val)
        if label in self.ctx.global_labels:
            val = self.ctx.global_labels[label] + offset + home_shift
            return utils.AdrInt(val)
        if pass1_estimate:
            base = self.ctx.home if self.ctx.home is not None else 0xE000
            return utils.AdrInt(base + len(self.ctx.result) + offset)
        if self.ctx.is_pass1:
            return utils.AdrInt(0)
        raise utils.CompilerError(t("err_label_not_found_var0_d66a", var0=label))

    def _builtin_sizeof(self, sec_name: str = "", *, pass1_estimate: bool = False) -> int:
        if not sec_name or sec_name == self.ctx.current_section_name:
            return len(self.ctx.result)
        if sec_name in self.ctx.section_addresses:
            return self.ctx.section_addresses[sec_name].get("length", 0)
        if self.ctx.is_pass1 or pass1_estimate:
            return 0
        raise utils.CompilerError(t("err_section_var0_not_found_3248", var0=sec_name))

    def _builtin_dist(self, sec_name: str, *, pass1_estimate: bool = False) -> int:
        sec = self.ctx.section_addresses.get(sec_name, {})
        org, backup = sec.get("org"), sec.get("backup")
        if sec_name == self.ctx.current_section_name:
            org, backup = self.ctx.home, self.ctx.backup_address
        if org is not None and backup is not None:
            return abs(backup - org) & 0xFFFF
        if self.ctx.is_pass1 or pass1_estimate:
            return 0
        raise utils.CompilerError(t("err_section_var0_dist_information_52b8", var0=sec_name))

    def _builtin_homeof(self, label: Any, *, home_shift: int = 0, pass1_estimate: bool = False) -> int:
        if isinstance(label, int):
            label = str(label)
        if label in self.ctx.labels:
            return (self.ctx.home or 0) + home_shift
        if label in self.ctx.global_labels:
            sec = self.ctx.label_sections.get(label)
            if sec and sec in self.ctx.section_addresses:
                return self.ctx.section_addresses[sec].get("org", 0) + home_shift
            return home_shift
        if self.ctx.is_pass1 or pass1_estimate:
            return 0
        raise utils.CompilerError(t("err_home_of_label_var0_b8a4", var0=label))

    def _builtin_pr_org(self, sec_name: str = "", *, home_shift: int = 0, pass1_estimate: bool = False) -> int:
        sec = self.ctx.section_addresses.get(sec_name, {})
        org = sec.get("org")
        is_cur = not sec_name or sec_name == self.ctx.current_section_name
        if is_cur:
            org = self.ctx.home
        if org is not None:
            return (org & 0xFFFF) + (home_shift if is_cur else 0)
        if is_cur and home_shift:
            return home_shift
        if self.ctx.is_pass1 or pass1_estimate:
            return 0
        raise utils.CompilerError(t("err_section_var0_org_information_44b9", var0=sec_name))

    def _builtin_pr_backup(self, sec_name: str = "", *, pass1_estimate: bool = False) -> int:
        sec = self.ctx.section_addresses.get(sec_name, {})
        backup = sec.get("backup")
        if not sec_name or sec_name == self.ctx.current_section_name:
            backup = self.ctx.backup_address
        if backup is not None:
            return backup & 0xFFFF
        if self.ctx.is_pass1 or pass1_estimate:
            return 0
        raise utils.CompilerError(t("err_section_var0_backup_information_e61e", var0=sec_name))

    # === Pass 2 Resolution & Memory Layout ===

    def _has_subscript(self, node: ast.ASTNode) -> bool:
        if isinstance(node, (ast.SubscriptExpr, ast.SliceExpr)):
            return True
        if isinstance(node, ast.BinaryOp):
            return self._has_subscript(node.left) or self._has_subscript(node.right)
        if isinstance(node, ast.UnaryOp):
            return self._has_subscript(node.operand)
        if isinstance(node, ast.CallExpr):
            return any(self._has_subscript(a) for a in node.args)
        return False

    def _resolve_deferred_evals(self) -> List[Tuple[int, int, int, int]]:
        home_deps: List[Tuple[int, int, int, int]] = []
        temp_deferred = list(self.ctx.deferred_evals)
        self.ctx.deferred_evals.clear()
        self.ctx.subscript_deps = []

        for entry in temp_deferred:
            if len(entry) == 5:
                pos, expr, exec_info, max_bytes, scopes_snap = entry
            else:
                pos, expr, exec_info, max_bytes = entry
                scopes_snap = []
            self.ctx.current_pos = pos
            self.ctx.current_exec_info = exec_info
            saved_scopes = self.local_scopes
            self.local_scopes = list(scopes_snap) if scopes_snap else []
            try:
                val = self.eval_expr(expr)
                if self._has_subscript(expr):
                    mult = 0
                    if self.ctx.home is None:
                        self.ctx.subscript_deps.append((pos, expr, exec_info, max_bytes, scopes_snap))
                elif self.ctx.home is not None:
                    mult = 0
                else:
                    val_1m = self.eval_expr(expr, home_shift=1_000_000)
                    mult = (val_1m - val) // 1_000_000
            except Exception as e:
                raise utils.CompilerError(t("err_deferred_eval_error_in_66c8", var0=expr, var1=e))
            finally:
                self.local_scopes = saved_scopes

            if isinstance(val, list):
                if mult == 0:
                    for i in range(min(max_bytes, len(val))):
                        self.ctx.result[pos + i] = int(val[i]) & 0xFF
                continue

            if not isinstance(val, int):
                raise utils.CompilerError(t("err_eval_var0_not_integer_aece", var0=expr))

            if mult == 0:
                val &= (1 << (max_bytes * 8)) - 1
                if not self.ctx.is_pass1 and any(self.ctx.result[pos : pos + max_bytes]):
                    print(t("warn_eval_abs_overwrite", pos=f"{pos:04X}"))
                for i in range(max_bytes):
                    self.ctx.result[pos + i] = (val >> (8 * i)) & 0xFF
            else:
                home_deps.append((pos, int(val), mult, max_bytes))
        return home_deps

    def _finish_math(self) -> None:
        for pos, sec, exec_info in self.ctx.sizeof_cmds:
            self.ctx.current_exec_info = exec_info
            val = self._builtin_sizeof(sec or "")
            if not self.ctx.is_pass1 and any(self.ctx.result[pos : pos + 2]):
                print(t("warn_sizeof_overwrite", pos=f"{pos:04X}"))
            self.ctx.result[pos], self.ctx.result[pos + 1] = val & 0xFF, val >> 8

        for pos, sec, exec_info in self.ctx.pr_org_cmds:
            self.ctx.current_exec_info = exec_info
            val = self._builtin_pr_org(sec or "")
            if not self.ctx.is_pass1 and any(self.ctx.result[pos : pos + 2]):
                print(t("warn_pr_org_overwrite", pos=f"{pos:04X}"))
            self.ctx.result[pos], self.ctx.result[pos + 1] = val & 0xFF, (val >> 8) & 0xFF

        for pos, sec, exec_info in self.ctx.pr_backup_cmds:
            self.ctx.current_exec_info = exec_info
            val = self._builtin_pr_backup(sec or "")
            if not self.ctx.is_pass1 and any(self.ctx.result[pos : pos + 2]):
                print(t("warn_pr_backup_overwrite", pos=f"{pos:04X}"))
            self.ctx.result[pos], self.ctx.result[pos + 1] = val & 0xFF, (val >> 8) & 0xFF

        self.ctx.sizeof_cmds.clear()
        self.ctx.pr_org_cmds.clear()
        self.ctx.pr_backup_cmds.clear()

    def _configure_memory_layout(
        self,
        base_sp: int,
        addr_resolution_list: List[Tuple[int, int]],
        dependencies: List[Tuple[int, int, int, int]],
    ) -> None:
        if self.ctx.home is None:
            self.ctx.home = base_sp - self.ctx.labels.get("home", 0)
            is_final_pass = not self.ctx.is_pass1
            if is_final_pass and self.ctx.current_section_name is None:
                max_size = 0x8E00 - self.ctx.home
                current_size = len(self.ctx.result)
                if current_size > max_size:
                    utils.note(t("note_warn_total_length_after_36ac", var0=current_size, var1=max_size))

        if self.ctx.subscript_deps:
            for entry in self.ctx.subscript_deps:
                if len(entry) == 5:
                    pos, expr, exec_info, max_bytes, scopes_snap = entry
                else:
                    pos, expr, exec_info, max_bytes = entry
                    scopes_snap = []
                self.ctx.current_pos = pos
                self.ctx.current_exec_info = exec_info
                saved_scopes = self.local_scopes
                self.local_scopes = list(scopes_snap) if scopes_snap else []
                try:
                    val = self.eval_expr(expr)
                    if isinstance(val, list):
                        for i in range(min(max_bytes, len(val))):
                            self.ctx.result[pos + i] = int(val[i]) & 0xFF
                    else:
                        val = int(val)
                        val &= (1 << (max_bytes * 8)) - 1
                        for i in range(max_bytes):
                            self.ctx.result[pos + i] = (val >> (8 * i)) & 0xFF
                except Exception:
                    pass
                finally:
                    self.local_scopes = saved_scopes
            self.ctx.subscript_deps.clear()

        is_final_pass = not self.ctx.is_pass1
        all_memory_requests: List[Any] = list(addr_resolution_list) + list(dependencies)
        for req in all_memory_requests:
            if len(req) == 4:
                index, off, mult, max_bytes = req
                target = off + mult * self.ctx.home
            elif len(req) == 3:
                index, off, mult = req
                target = off + mult * self.ctx.home
                max_bytes = 2
            else:
                index, off = req
                target = self.ctx.home + off
                max_bytes = 2

            if is_final_pass and any(self.ctx.result[index : index + max_bytes]):
                utils.note(t("note_warn_memory_overwrite_at_983d", var0=hex(index), var1=hex(target)))

            for i in range(max_bytes):
                self.ctx.result[index + i] = (target >> (8 * i)) & 0xFF

        for sym_name, sym_offset in self.ctx.labels.items():
            abs_addr = self.ctx.home + sym_offset
            self.ctx.global_labels[sym_name] = abs_addr
            self.ctx.label_sections[sym_name] = self.ctx.current_section_name
            if is_final_pass:
                utils.note(t("note_label_var0_is_at_52b0", var0=sym_name, var1=hex(abs_addr)))

        active_section = self.ctx.current_section_name
        if active_section:
            self.ctx.section_addresses[active_section] = {
                "org": self.ctx.home,
                "backup": self.ctx.backup_address,
                "length": len(self.ctx.result),
            }

        for index, sec_key, exec_ctx in self.ctx.dist_cmds:
            self.ctx.current_exec_info = exec_ctx
            sec_data = self.ctx.section_addresses.get(sec_key)
            if not sec_data or sec_data.get("backup") is None:
                if not is_final_pass:
                    continue
                raise utils.CompilerError(t("err_missing_section_reference_var0_1a0f", var0=sec_key))
            delta = abs(sec_data["backup"] - sec_data["org"]) & 0xFFFF
            if is_final_pass and any(self.ctx.result[index : index + 2]):
                print(t("warn_delta_clash", pos=f"{index:04X}"))
            self.ctx.result[index] = delta & 0xFF
            self.ctx.result[index + 1] = delta >> 8
