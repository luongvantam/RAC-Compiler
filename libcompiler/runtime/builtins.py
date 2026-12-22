"""Builtin address and section metric helpers for the RAC interpreter."""

from typing import Any, Optional
from libcompiler.core import ast_nodes as ast
from libcompiler.core import utils
from libcompiler.core.i18n import t


class BuiltinsMixin:
    def _extract_sec_arg(self, call: ast.CallExpr) -> Optional[str]:
        if not call.args:
            return self.ctx.current_section_name
        a = call.args[0]
        if isinstance(a, ast.Ident):
            return self.ctx.aliases.get(a.name, a.name)
        if isinstance(a, ast.StringLit):
            return self.ctx.aliases.get(a.value, a.value)
        return self.ctx.current_section_name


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

