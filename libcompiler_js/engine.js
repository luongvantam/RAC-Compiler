/**
 * Execution engine orchestrating Lexer -> Parser -> 2-Pass AST Interpreter (JS).
 */

import * as ast from './ast_nodes.js';
import * as loader from './loader.js';
import * as utils from './utils.js';
import { CompilerContext } from './context.js';
import { Interpreter } from './interpreter.js';
import { Lexer, LexerError } from './lexer.js';
import { ParseError, Parser } from './parser.js';

function normalizeProgramLines(programLines) {
    return programLines.map((item, idx) => {
        if (Array.isArray(item) && item.length === 2) {
            return [Number(item[0]), String(item[1])];
        }
        return [idx + 1, String(item)];
    });
}

function splitAstSections(programAst) {
    const sections = [];
    let currentName = null;
    let currentStmts = [];

    for (const stmt of programAst.statements) {
        if (stmt instanceof ast.SectionStmt) {
            if (currentName !== null || currentStmts.length > 0) {
                sections.push([currentName, currentStmts]);
            }
            currentName = stmt.name;
            currentStmts = [stmt];
        } else {
            currentStmts.push(stmt);
        }
    }
    if (currentName !== null || currentStmts.length > 0) {
        sections.push([currentName, currentStmts]);
    }
    return sections;
}

function formatSectionOutput(ctx) {
    const notes = utils.get_notes();
    const start = "0x" + ctx.home.toString(16).padStart(4, "0");
    const end = "0x" + (ctx.home + ctx.result.length).toString(16).padStart(4, "0");
    const backup = ctx.backup_address !== null
        ? ` (0x${ctx.backup_address.toString(16).padStart(4, "0")} -> 0x${(ctx.backup_address + ctx.result.length).toString(16).padStart(4, "0")})`
        : "";
    const lengthStr = ` (${ctx.result.length} bytes - 0x${ctx.result.length.toString(16).padStart(2, "0")} bytes)`;
    const sectionInfo = `=== ${start} -> ${end}${backup}${lengthStr} ===`;

    const resultHex = ctx.result.map(b => b.toString(16).padStart(2, "0"));
    const resultLines = [];
    for (let i = 0; i < resultHex.length; i += 16) {
        resultLines.push(resultHex.slice(i, i + 16).join(" "));
    }
    const fullOutput = `${sectionInfo}\n${resultLines.join("\n")}\n======\n`;
    return { notes, fullOutput };
}

export function compileProgram(programLines, overflowInitialSp, { ctx = null, inputFile = null, loaderCompat = loader, syntaxRegistry = null } = {}) {
    const normLines = normalizeProgramLines(programLines);
    const context = ctx || CompilerContext.fromLoader(loaderCompat, inputFile, overflowInitialSp);
    context.sourceLines = new Map(normLines);
    context.overflowInitialSp = overflowInitialSp;

    let programAst;
    try {
        const tokens = new Lexer(normLines).tokenize();
        const parser = new Parser(tokens, {
            commands: context.commands,
            datalabels: context.datalabels,
            sourceLines: context.sourceLines,
            syntaxRegistry,
        });
        programAst = parser.parseProgram();
    } catch (e) {
        if (e instanceof LexerError || e instanceof ParseError) {
            utils.report_error(e, context.inputFile, { num: e.line, col: e.col, raw: e.source_line }, true);
        }
        throw e;
    }

    const sections = splitAstSections(programAst);
    if (!sections.length) {
        return { ctx: context, results: [], notifications: [], output: "" };
    }

    // Apply `@build { line.gadgets = ... }` once if present
    if (!context.gadgetsOffsetApplied) {
        for (const stmt of programAst.statements) {
            if (stmt instanceof ast.BuildStmt && stmt.rawText) {
                const lines = stmt.rawText.replace(/\n/g, ";").split(";");
                for (let part of lines) {
                    part = utils.del_inline_comment(part).trim();
                    if (!part || !part.includes("=")) continue;
                    const eq = part.indexOf("=");
                    const k = part.slice(0, eq).trim();
                    const vStr = part.slice(eq + 1).trim();
                    if (k === "line.gadgets") {
                        const offset = vStr.toLowerCase().startsWith("0x") ? parseInt(vStr, 16) : parseInt(vStr, 10);
                        if (!isNaN(offset)) {
                            for (const cmd of Object.keys(context.commands)) {
                                const [adr, tags] = context.commands[cmd];
                                context.commands[cmd] = [adr + offset, tags];
                            }
                            context.gadgetsOffsetApplied = true;
                        }
                    }
                }
            }
        }
    }

    const interp = new Interpreter(context, loaderCompat);
    let allNotes = "";
    let mainOutput = "";

    if (sections.length === 1) {
        context.is_pass1 = false;
        context.current_section_name = sections[0][0];
        const [outAddr, outBytes] = interp.runSection(sections[0][1], overflowInitialSp);
        utils.check_errors();
        if (outAddr !== null && outBytes !== null) {
            const { notes, fullOutput } = formatSectionOutput(context);
            if (notes) allNotes += notes;
            mainOutput += fullOutput;
        }
        return {
            ctx: context,
            results: outAddr !== null ? [[context.current_section_name, outAddr, [...outBytes]]] : [],
            notifications: allNotes.split("\n").filter(l => l.trim() !== ""),
            output: mainOutput.trim(),
        };
    }

    const savedNotes = utils.get_notes();
    context.is_pass1 = true;
    for (const [name, stmts] of sections) {
        context.current_section_name = name;
        interp.runSection(stmts, overflowInitialSp);
        utils.get_notes();
    }
    utils.check_errors();
    if (savedNotes) utils.note(savedNotes);

    context.is_pass1 = false;
    const results = [];
    for (const [name, stmts] of sections) {
        context.current_section_name = name;
        if (name !== null) {
            mainOutput += `\n=== section @${name} ===\n`;
        }
        const [outAddr, outBytes] = interp.runSection(stmts, overflowInitialSp);
        if (outAddr !== null && outBytes !== null) {
            const { notes, fullOutput } = formatSectionOutput(context);
            if (notes) allNotes += notes;
            mainOutput += fullOutput;
            results.push([name, outAddr, [...outBytes]]);
        }
    }

    utils.check_errors();
    context.current_section_name = null;

    return {
        ctx: context,
        results,
        notifications: allNotes.split("\n").filter(l => l.trim() !== ""),
        output: mainOutput.trim(),
    };
}

export function process_program(program_lines, overflow_initial_sp) {
    const { results, notifications, output } = compileProgram(program_lines, overflow_initial_sp, { loaderCompat: loader });
    return { results, notifications, output };
}
