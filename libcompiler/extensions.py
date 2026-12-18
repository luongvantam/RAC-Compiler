"""Syntax extension system for RAC Interpreter.

Supports both:
1. Legacy template-based extensions (`---syntax--- / ---logic--- / ---output---`).
2. Modern Python-style Syntax Plugins (`@syntax_rule` / `register_syntax`) operating on
   tokens or AST nodes.
"""

import os
import re
from typing import Any, Callable, Dict, List, Optional, Tuple
from libcompiler.i18n import t
from libcompiler import ast_nodes


class SyntaxRegistry:
    """Registry for user-defined custom syntax rules."""

    def __init__(self) -> None:
        self.rules: List[Dict[str, Any]] = []

    def register(
        self,
        pattern_or_keyword: str,
        handler: Callable[..., Any],
        *,
        priority: int = 0,
        mode: str = "pattern",
    ) -> Callable[..., Any]:
        """Register a custom syntax rule.

        Args:
            pattern_or_keyword: Either a keyword (when mode="parser") or a pattern like
                ``"mov {dst}, {src}"`` (when mode="pattern").
            handler:
                - If mode="pattern": ``handler(interpreter, **captures)`` called at runtime
                  (captures are evaluated/parsed values or raw strings).
                - If mode="parser": ``handler(parser, stmt_tokens)`` returning an ASTNode.
            priority: Higher priority rules are checked first.
            mode: ``"pattern"`` or ``"parser"``.
        """
        entry: Dict[str, Any] = {
            "pattern": pattern_or_keyword,
            "handler": handler,
            "priority": priority,
            "mode": mode,
        }
        if mode == "pattern":
            parts = re.split(r"(\{[a-zA-Z_]\w*\})", pattern_or_keyword.strip())
            regex_parts: List[str] = ["^"]
            fields: List[str] = []
            for p in parts:
                if p.startswith("{") and p.endswith("}"):
                    name = p[1:-1]
                    fields.append(name)
                    regex_parts.append(f"(?P<{name}>.+?)")
                elif p:
                    escaped = re.escape(p)
                    escaped = re.sub(r"(\\\s)+", r"\\s+", escaped)
                    regex_parts.append(escaped)
            regex_parts.append("$")
            entry["fields"] = fields
            entry["compiled"] = re.compile("".join(regex_parts), re.IGNORECASE)
        else:
            entry["keyword"] = pattern_or_keyword.lower()

        self.rules.append(entry)
        self.rules.sort(key=lambda r: (r["priority"], len(r["pattern"])), reverse=True)
        return handler

    def clear(self) -> None:
        self.rules.clear()


default_syntax_registry = SyntaxRegistry()


def register_syntax(
    pattern_or_keyword: str,
    handler: Optional[Callable[..., Any]] = None,
    *,
    priority: int = 0,
    mode: str = "pattern",
    registry: Optional[SyntaxRegistry] = None,
) -> Callable[..., Any]:
    """Register a custom syntax rule directly or as a decorator."""
    reg = registry or default_syntax_registry
    if handler is not None:
        return reg.register(pattern_or_keyword, handler, priority=priority, mode=mode)

    def decorator(fn: Callable[..., Any]) -> Callable[..., Any]:
        return reg.register(pattern_or_keyword, fn, priority=priority, mode=mode)

    return decorator


def syntax_rule(
    pattern_or_keyword: str,
    *,
    priority: int = 0,
    mode: str = "pattern",
    registry: Optional[SyntaxRegistry] = None,
) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """Decorator to register a custom syntax rule."""
    return register_syntax(pattern_or_keyword, priority=priority, mode=mode, registry=registry)


def match_custom_syntax(
    stmt_text: str,
    stmt_tokens: List[Any],
    parser: Any,
    registry: Optional[SyntaxRegistry] = None,
) -> Optional[ast_nodes.ASTNode]:
    """Try matching registered syntax plugins against a statement."""
    reg = registry or default_syntax_registry
    if not reg.rules:
        return None

    first_tok = stmt_tokens[0] if stmt_tokens else None
    first_ident = str(first_tok.value).lower() if first_tok and first_tok.type == "IDENT" else ""

    for rule in reg.rules:
        if rule["mode"] == "parser":
            if first_ident == rule["keyword"]:
                node = rule["handler"](parser, stmt_tokens)
                if node is not None:
                    return node
        else:
            m = rule["compiled"].match(stmt_text.strip())
            if m:
                captures = {k: v.strip() for k, v in m.groupdict().items()}
                return ast_nodes.CustomSyntaxStmt(
                    line=first_tok.line if first_tok else 0,
                    col=first_tok.col if first_tok else 0,
                    handler=rule["handler"],
                    payload=captures,
                )
    return None


# === Legacy `---syntax---` Extension Loader & Expander ===

def load_extensions(path: str) -> List[Dict[str, Any]]:
    if not os.path.exists(path):
        print(t("warn_no_extension", path=path))
        return []
    with open(path, "r", encoding="utf-8") as f:
        matches = re.findall(
            r"---syntax---\s*(.*?)\s*(?:---logic---\s*(.*?)\s*)?---output---\s*(.*?)\s*---(?:\n|$)",
            f.read(),
            re.DOTALL,
        )
    return sorted(
        [
            {
                "syntax": s.strip(),
                "logic": l.strip(),
                "output": [ln.strip() for ln in o.strip().splitlines() if ln.strip()],
                "compiled_pattern": re.compile(
                    re.escape(s.strip()).replace(r"\{", "(?P<").replace(r"\}", ">.+?)")
                ),
            }
            for s, l, o in matches
        ],
        key=lambda x: len(x["syntax"]),
        reverse=True,
    )


def expand_extensions_in_program(
    program_lines: List[str],
    extensions: List[Dict[str, Any]],
    safe_mode: bool = False,
) -> List[Tuple[int, str]]:
    expanded: List[Tuple[int, str]] = []
    for idx, raw_line in enumerate(program_lines):
        line = raw_line.strip()
        if not line:
            continue
        matched_full = False
        indent = raw_line[: len(raw_line) - len(raw_line.lstrip())]

        for ext in extensions:
            compiled = ext["compiled_pattern"]

            match = compiled.fullmatch(line)
            is_inline = False
            if not match:
                match = compiled.search(raw_line)
                is_inline = True

            if match:
                env: Dict[str, Any] = {}
                original_env: Dict[str, str] = {}
                for k, v in match.groupdict().items():
                    original_env[k] = v
                    try:
                        env[k] = int(v, 0)
                    except ValueError:
                        env[k] = v

                if ext.get("logic") and not safe_mode:
                    try:
                        exec(ext["logic"], {}, env)
                    except Exception as e:
                        from libcompiler import utils

                        utils.report_error(f"Extension logic error in '{ext['syntax']}': {e}")

                outputs: List[str] = []
                for out in ext["output"]:
                    for k, v in env.items():
                        v_str = str(v)
                        if type(v) is int and k in original_env:
                            orig = str(original_env[k]).strip()
                            if orig.lower().startswith("0x"):
                                pad = max(1, len(orig) - 2)
                                v_str = f"0x{v:0{pad}x}" if orig.startswith("0x") else f"0X{v:0{pad}X}"
                            elif orig.lower().startswith("0b"):
                                pad = max(1, len(orig) - 2)
                                v_str = f"0b{v:0{pad}b}" if orig.startswith("0b") else f"0B{v:0{pad}B}"
                        out = out.replace(f"{{{k}}}", v_str)
                    outputs.append(out)

                if is_inline and len(outputs) == 1:
                    raw_line = raw_line[: match.start()] + outputs[0] + raw_line[match.end() :]
                    line = raw_line.strip()
                else:
                    expanded.extend([(idx + 1, indent + o) for o in outputs])
                    matched_full = True
                    break
        if not matched_full:
            expanded.append((idx + 1, raw_line))
    return expanded
