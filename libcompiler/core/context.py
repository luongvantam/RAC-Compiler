"""Compilation context encapsulating interpreter state."""

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple


def sizeof_register(reg_name: str) -> int:
    return {
        "r": 2,
        "e": 2,
        "x": 4,
        "q": 8,
        "l": 4,
    }[reg_name[0].lower()]


@dataclass
class CompilerContext:
    """Encapsulates all state for a single RAC compilation run."""

    # Model / machine configuration
    commands: Dict[str, Tuple[int, Tuple[str, ...]]] = field(default_factory=dict)
    datalabels: Dict[str, int] = field(default_factory=dict)
    disasm: Dict[int, str] = field(default_factory=dict)
    char_to_hex: Dict[str, str] = field(default_factory=dict)
    token_to_hex: Dict[str, str] = field(default_factory=dict)
    sorted_tokens: List[str] = field(default_factory=list)

    # Compilation options & source
    input_file: Optional[str] = None
    source_lines: Dict[int, str] = field(default_factory=dict)
    safe_mode: bool = False
    build_config: Dict[str, Any] = field(default_factory=dict)
    gadgets_offset_applied: bool = False
    overflow_initial_sp: int = 0

    # Cross-section state
    global_labels: Dict[str, int] = field(default_factory=dict)
    section_addresses: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    label_sections: Dict[str, Optional[str]] = field(default_factory=dict)
    aliases: Dict[str, str] = field(default_factory=dict)
    vars_dict: Dict[str, Any] = field(default_factory=dict)
    defined_functions: Dict[str, Any] = field(default_factory=dict)
    dynamic_macros: List[Dict[str, Any]] = field(default_factory=list)
    is_pass1: bool = False
    current_section_name: Optional[str] = None
    number_base: str = "dec"

    # Per-section state
    result: List[int] = field(default_factory=list)
    labels: Dict[str, int] = field(default_factory=dict)
    home: Optional[int] = None
    backup_address: Optional[int] = None
    sizeof_cmds: List[Any] = field(default_factory=list)
    deferred_evals: List[Any] = field(default_factory=list)
    subscript_deps: List[Any] = field(default_factory=list)
    pr_org_cmds: List[Any] = field(default_factory=list)
    pr_backup_cmds: List[Any] = field(default_factory=list)
    dist_cmds: List[Any] = field(default_factory=list)

    # Runtime execution info for diagnostics
    current_exec_info: Dict[str, Any] = field(default_factory=dict)
    current_pos: int = 0

    def reset_section_state(self) -> None:
        self.result = []
        self.labels = {}
        self.home = None
        self.backup_address = None
        self.sizeof_cmds = []
        self.deferred_evals = []
        self.subscript_deps = []
        self.pr_org_cmds = []
        self.pr_backup_cmds = []
        self.dist_cmds = []
        self.defined_functions = {}
        self.dynamic_macros = []

    @classmethod
    def from_loader(cls, loader_mod: Any, input_file: Optional[str] = None, overflow_sp: int = 0) -> "CompilerContext":
        t2h = dict(getattr(loader_mod, "token_to_hex", {}))
        return cls(
            commands=dict(getattr(loader_mod, "commands", {})),
            datalabels=dict(getattr(loader_mod, "datalabels", {})),
            disasm=dict(getattr(loader_mod, "disasm", {})),
            char_to_hex=dict(getattr(loader_mod, "char_to_hex", {})),
            token_to_hex=t2h,
            sorted_tokens=sorted(t2h.keys(), key=len, reverse=True),
            input_file=input_file,
            safe_mode=bool(getattr(loader_mod, "safe_mode", False)),
            build_config=dict(getattr(loader_mod, "build_config", {})),
            gadgets_offset_applied=bool(getattr(loader_mod, "gadgets_offset_applied", False)),
            overflow_initial_sp=overflow_sp,
            vars_dict=dict(getattr(loader_mod, "vars_dict", {})),
        )

    def sync_to_loader(self, loader_mod: Any) -> None:
        loader_mod.commands = self.commands
        loader_mod.datalabels = self.datalabels
        loader_mod.result = self.result
        loader_mod.labels = self.labels
        loader_mod.global_labels = self.global_labels
        loader_mod.section_addresses = self.section_addresses
        loader_mod.label_sections = self.label_sections
        loader_mod.vars_dict = self.vars_dict
        loader_mod.home = self.home
        loader_mod.backup_address = self.backup_address
        loader_mod.current_section_name = self.current_section_name
        loader_mod.is_pass1 = self.is_pass1
        loader_mod.current_exec_info = self.current_exec_info
        loader_mod.current_pos = self.current_pos

    def sync_from_loader(self, loader_mod: Any) -> None:
        self.commands = loader_mod.commands
        self.datalabels = loader_mod.datalabels
        self.result = loader_mod.result
        self.labels = loader_mod.labels
        self.global_labels = loader_mod.global_labels
        self.section_addresses = loader_mod.section_addresses
        self.label_sections = loader_mod.label_sections
        self.vars_dict = loader_mod.vars_dict
        self.home = loader_mod.home
        self.backup_address = loader_mod.backup_address
        self.current_section_name = loader_mod.current_section_name
        self.is_pass1 = loader_mod.is_pass1
