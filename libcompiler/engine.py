"""Execution engine orchestrating Lexer -> Parser -> 2-Pass AST Interpreter."""

import sys
from typing import Any, List, Optional, Tuple
from libcompiler import ast_nodes as ast
from libcompiler import loader
from libcompiler import utils
from libcompiler.context import CompilerContext
from libcompiler.i18n import t
from libcompiler.interpreter import Interpreter
from libcompiler.lexer import Lexer, LexerError
from libcompiler.parser import ParseError, Parser


def _normalize_program_lines(program_lines: List[Any]) -> List[Tuple[int, str]]:
    out: List[Tuple[int, str]] = []
    for idx, item in enumerate(program_lines):
        if isinstance(item, tuple) and len(item) == 2:
            out.append((int(item[0]), str(item[1])))
        else:
            out.append((idx + 1, str(item)))
    return out


def _split_ast_sections(program_ast: ast.Program) -> List[Tuple[Optional[str], List[ast.ASTNode]]]:
    sections: List[Tuple[Optional[str], List[ast.ASTNode]]] = []
    current_name: Optional[str] = None
    current_stmts: List[ast.ASTNode] = []

    for stmt in program_ast.statements:
        if isinstance(stmt, ast.SectionStmt):
            if current_name is not None or current_stmts:
                sections.append((current_name, current_stmts))
            current_name = stmt.name
            current_stmts = [stmt]
        else:
            current_stmts.append(stmt)

    if current_name is not None or current_stmts:
        sections.append((current_name, current_stmts))
    return sections


def _print_section_output(ctx: CompilerContext) -> None:
    sys.stderr.write(utils.get_notes())
    backup_str = (
        f" ({ctx.backup_address:#06x} -> {ctx.backup_address + len(ctx.result):#06x})"
        if ctx.backup_address is not None
        else ""
    )
    length_str = f" ({len(ctx.result)} bytes - {len(ctx.result):#04x} bytes)"
    print(
        t(
            "msg_section_info",
            start=f"{ctx.home:#06x}",
            end=f"{ctx.home + len(ctx.result):#06x}",
            backup=backup_str,
            length=length_str,
        )
    )
    print(" ".join(f"{b:02x}" for b in ctx.result))
    print("======")


def compile_program(
    program_lines: List[Any],
    overflow_initial_sp: int,
    ctx: Optional[CompilerContext] = None,
    input_file: Optional[str] = None,
    loader_compat: Any = None,
) -> Tuple[CompilerContext, List[Tuple[Optional[str], int, List[int]]]]:
    """Lexes, parses, and interprets a RAC program into compiled sections."""
    norm_lines = _normalize_program_lines(program_lines)
    if ctx is None:
        ctx = CompilerContext.from_loader(loader_compat or loader, input_file=input_file, overflow_sp=overflow_initial_sp)
    ctx.source_lines = {ln: raw for ln, raw in norm_lines}
    ctx.overflow_initial_sp = overflow_initial_sp

    try:
        tokens = Lexer(norm_lines).tokenize()
        parser = Parser(
            tokens,
            commands=ctx.commands,
            datalabels=ctx.datalabels,
            source_lines=ctx.source_lines,
        )
        program_ast = parser.parse_program()
    except (LexerError, ParseError) as e:
        utils.report_error(e, ctx.input_file, {"num": e.line, "col": e.col, "raw": e.source_line}, fatal=True)
        raise  # unreachable when fatal=True

    sections = _split_ast_sections(program_ast)
    if not sections:
        return ctx, []

    interp = Interpreter(ctx, loader_compat=loader_compat or loader)

    if len(sections) == 1:
        ctx.is_pass1 = False
        ctx.current_section_name = sections[0][0]
        out_addr, out_bytes = interp.run_section(sections[0][1], overflow_initial_sp)
        utils.check_errors()
        if out_addr is not None and out_bytes is not None:
            _print_section_output(ctx)
            return ctx, [(ctx.current_section_name, out_addr, list(out_bytes))]
        return ctx, []

    # Two-pass compilation for multi-section programs
    saved_notes = utils.get_notes()
    ctx.is_pass1 = True
    for name, stmts in sections:
        ctx.current_section_name = name
        interp.run_section(stmts, overflow_initial_sp)
        utils.get_notes()  # Discard pass 1 notes
    utils.check_errors()
    if saved_notes:
        utils.note(saved_notes)

    ctx.is_pass1 = False
    results: List[Tuple[Optional[str], int, List[int]]] = []
    for name, stmts in sections:
        ctx.current_section_name = name
        if name is not None:
            print(t("msg_section_name", name=name))
        out_addr, out_bytes = interp.run_section(stmts, overflow_initial_sp)
        if out_addr is not None and out_bytes is not None:
            _print_section_output(ctx)
            results.append((name, out_addr, list(out_bytes)))

    utils.check_errors()
    ctx.current_section_name = None
    return ctx, results


def process_program(args: Any, program_lines: List[Any], overflow_initial_sp: int) -> List[Tuple[Optional[str], int, List[int]]]:
    """Backward-compatible entry point called by libcompiler.main."""
    input_file = getattr(args, "input_file", None)
    _, results = compile_program(
        program_lines,
        overflow_initial_sp,
        input_file=input_file,
        loader_compat=loader,
    )
    return results
