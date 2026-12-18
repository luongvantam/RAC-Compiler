/**
 * Syntax extension system for RAC Interpreter (JS).
 *
 * Supports both:
 * 1. Legacy template-based extensions (`---syntax--- / ---output---`).
 * 2. Modern JS Syntax Plugins (`registerSyntax`) operating on tokens or AST nodes.
 */

import { CustomSyntaxStmt } from './ast_nodes.js';

export class SyntaxRegistry {
    constructor() {
        this.rules = [];
    }

    register(patternOrKeyword, handler, { priority = 0, mode = "pattern" } = {}) {
        const entry = {
            pattern: patternOrKeyword,
            handler,
            priority,
            mode,
        };
        if (mode === "pattern") {
            const parts = patternOrKeyword.trim().split(/(\{[a-zA-Z_]\w*\})/);
            const regexParts = ["^"];
            const fields = [];
            for (const p of parts) {
                if (p.startsWith("{") && p.endsWith("}")) {
                    const name = p.slice(1, -1);
                    fields.push(name);
                    regexParts.push(`(?<${name}>.+?)`);
                } else if (p) {
                    let escaped = p.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
                    escaped = escaped.replace(/\s+/g, "\\s+");
                    regexParts.push(escaped);
                }
            }
            regexParts.push("$");
            entry.fields = fields;
            entry.compiled = new RegExp(regexParts.join(""), "i");
        } else {
            entry.keyword = patternOrKeyword.toLowerCase();
        }
        this.rules.push(entry);
        this.rules.sort((a, b) => (b.priority - a.priority) || (b.pattern.length - a.pattern.length));
        return handler;
    }

    clear() {
        this.rules = [];
    }
}

export const defaultSyntaxRegistry = new SyntaxRegistry();

export function registerSyntax(patternOrKeyword, handler, options = {}) {
    const reg = options.registry || defaultSyntaxRegistry;
    return reg.register(patternOrKeyword, handler, options);
}

export function matchCustomSyntax(stmtText, stmtTokens, parser, registry = null) {
    const reg = registry || defaultSyntaxRegistry;
    if (!reg.rules.length) return null;

    const firstTok = stmtTokens.length ? stmtTokens[0] : null;
    const firstIdent = firstTok && firstTok.type === "IDENT" ? String(firstTok.value).toLowerCase() : "";

    for (const rule of reg.rules) {
        if (rule.mode === "parser") {
            if (firstIdent === rule.keyword) {
                const node = rule.handler(parser, stmtTokens);
                if (node) return node;
            }
        } else {
            const m = rule.compiled.exec(stmtText.trim());
            if (m) {
                const captures = {};
                if (m.groups) {
                    for (const [k, v] of Object.entries(m.groups)) {
                        captures[k] = v.trim();
                    }
                }
                return new CustomSyntaxStmt(
                    firstTok ? firstTok.line : 0,
                    firstTok ? firstTok.col : 0,
                    rule.handler,
                    captures
                );
            }
        }
    }
    return null;
}

// === Legacy `---syntax---` Extension Loader & Expander ===

function parse_extensions(extensions_content) {
    if (!extensions_content) {
        return [];
    }

    let matches = [];
    let regex = /---syntax---\s*([\s\S]*?)\s*---output---\s*([\s\S]*?)\s*---(?:\n|$)/g;
    let match;

    while ((match = regex.exec(extensions_content)) !== null) {
        let syntax = match[1].trim();
        let output = match[2].trim().split('\n').map(ln => ln.trim()).filter(ln => ln);

        let compiled_pattern_str = syntax
            .replace(/[-\/\\^$*+?.()|[\]{}]/g, '\\$&')
            .replace(/\\\{/g, '(?<')
            .replace(/\\\}/g, '>.+?)');

        matches.push({
            syntax: syntax,
            output: output,
            compiled_pattern: new RegExp(`^${compiled_pattern_str}$`),
            search_pattern: new RegExp(compiled_pattern_str)
        });
    }

    return matches.sort((a, b) => b.syntax.length - a.syntax.length);
}

function expand_extensions_in_program(program_lines, extensions) {
    let expanded = [];
    for (let idx = 0; idx < program_lines.length; idx++) {
        let raw_line = program_lines[idx];
        let line = raw_line.trim();
        if (!line) continue;

        let matched_full = false;
        let indent = raw_line.substring(0, raw_line.length - raw_line.trimStart().length);

        for (let ext of extensions) {
            let compiled = ext.compiled_pattern;
            let match = compiled.exec(line);
            let is_inline = false;

            if (!match) {
                let searchMatch = ext.search_pattern.exec(raw_line);
                if (searchMatch) {
                    match = searchMatch;
                    is_inline = true;
                }
            }

            if (match) {
                let env = {};
                let original_env = {};
                if (match.groups) {
                    for (let [k, v] of Object.entries(match.groups)) {
                        original_env[k] = v;
                        if (v.toLowerCase().startsWith('0x')) {
                            let num = parseInt(v, 16);
                            env[k] = !isNaN(num) ? num : v;
                        } else if (v.toLowerCase().startsWith('0b')) {
                            let num = parseInt(v.substring(2), 2);
                            env[k] = !isNaN(num) ? num : v;
                        } else {
                            let num = Number(v);
                            env[k] = !isNaN(num) ? num : v;
                        }
                    }
                }

                let outputs = [];
                for (let out of ext.output) {
                    let processed_out = out;
                    for (let [k, v] of Object.entries(env)) {
                        let str_v;
                        if (typeof v === 'number' && typeof original_env[k] === 'string') {
                            let orig = original_env[k].toLowerCase();
                            if (orig.startsWith('0x')) {
                                let padding = original_env[k].length - 2;
                                str_v = "0x" + v.toString(16).padStart(padding, '0');
                            } else if (orig.startsWith('0b')) {
                                let padding = original_env[k].length - 2;
                                str_v = "0b" + v.toString(2).padStart(padding, '0');
                            } else {
                                str_v = String(v);
                            }
                        } else {
                            str_v = String(v);
                        }
                        processed_out = processed_out.replace(new RegExp(`\\{${k}\\}`, 'g'), str_v);
                    }
                    outputs.push(processed_out);
                }

                if (is_inline && outputs.length === 1) {
                    raw_line = raw_line.substring(0, match.index) + outputs[0] + raw_line.substring(match.index + match[0].length);
                    line = raw_line.trim();
                } else {
                    for (let o of outputs) {
                        expanded.push([idx + 1, indent + o]);
                    }
                    matched_full = true;
                    break;
                }
            }
        }
        if (!matched_full) {
            expanded.push([idx + 1, raw_line]);
        }
    }
    return expanded;
}

export { parse_extensions, expand_extensions_in_program };
