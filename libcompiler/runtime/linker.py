"""Deferred expression resolution and section memory layout for RAC."""

from typing import List, Tuple
from libcompiler.core import ast_nodes as ast
from libcompiler.core import utils
from libcompiler.core.i18n import t


class LinkerMixin:
    def _defer_expr(self, expr: ast.ASTNode, max_bytes: int = 2) -> None:
        scopes_snap = [dict(s) for s in self.local_scopes] if self.local_scopes else []
        self.ctx.deferred_evals.append((len(self.ctx.result), expr, self.ctx.current_exec_info, max_bytes, scopes_snap))
        self.ctx.result.extend([0] * max_bytes)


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
                note = t("note_label_var0_is_at_52b0", var0=sym_name, var1=hex(abs_addr))
                if self.ctx.backup_address is not None:
                    note = f"{note.rstrip()} | {hex(self.ctx.backup_address + sym_offset)}\n"
                utils.note(note)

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
