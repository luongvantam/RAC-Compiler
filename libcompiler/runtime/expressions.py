"""AST expression evaluator and byte-width rules for the RAC interpreter."""

import operator
from typing import Any, Callable, Dict, Optional
from libcompiler.core import ast_nodes as ast
from libcompiler.core import utils
from libcompiler.core.i18n import t
from libcompiler.core.lexer import Lexer
from libcompiler.parser import Parser
from .limits import MAX_EXPONENT, MAX_SHIFT, ResourceLimitError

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




class ExpressionsMixin:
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
            est = self.eval_expr(expr, pass1_estimate=True)
            if isinstance(est, (list, str)):
                return len(est)
        except Exception:
            pass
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

