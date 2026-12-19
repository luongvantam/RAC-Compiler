/**
 * Recursive-descent + Pratt parser for RAC Interpreter (JS).
 */

import * as ast from './ast_nodes.js';
import { CompilerError } from './utils.js';
import { Lexer } from './lexer.js';
import { SyntaxRegistry, defaultSyntaxRegistry, matchCustomSyntax } from './extensions.js';

export class ParseError extends CompilerError {
    constructor(message, line, col, sourceLine = "") {
        super(message);
        this.name = "ParseError";
        this.line = line;
        this.col = col;
        this.source_line = sourceLine;
    }
}

const REG_RE = /^(?:ea|lr|(?:r|er|xr|qr)\d+)\b/i;

const PRECEDENCE = {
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
    "**": 9,
};

function isAlnumUnderscore(ch) {
    return (ch >= 'a' && ch <= 'z') || (ch >= 'A' && ch <= 'Z') || (ch >= '0' && ch <= '9') || ch === '_';
}

export function tokensToCanonicalKey(tokens) {
    if (!tokens || tokens.length === 0) return "";
    const parts = [];
    let prevEndAlnum = false;
    for (const tok of tokens) {
        let s;
        if (tok.type === "STRING") {
            s = tok.raw || `"${tok.value}"`;
        } else if (tok.type === "TOKEN_LIT") {
            s = (tok.raw || `'${tok.value}'`).toLowerCase();
        } else {
            s = (tok.raw || String(tok.value)).toLowerCase();
        }
        if (!s) continue;
        const curStartAlnum = isAlnumUnderscore(s[0]);
        if (parts.length > 0 && prevEndAlnum && curStartAlnum) {
            parts.push(" ");
        }
        parts.push(s);
        prevEndAlnum = isAlnumUnderscore(s[s.length - 1]);
    }
    return parts.join("");
}

export function tokensToRawText(tokens) {
    if (!tokens || tokens.length === 0) return "";
    const parts = [];
    let prevEndAlnum = false;
    for (const tok of tokens) {
        const s = tok.raw || String(tok.value);
        if (!s) continue;
        const curStartAlnum = isAlnumUnderscore(s[0]);
        if (parts.length > 0 && prevEndAlnum && curStartAlnum) {
            parts.push(" ");
        } else if (
            parts.length > 0 &&
            (parts[parts.length - 1].endsWith(",") || parts[parts.length - 1].endsWith("=")) &&
            ![",", ")", "]", ":"].includes(s[0])
        ) {
            parts.push(" ");
        }
        parts.push(s);
        prevEndAlnum = isAlnumUnderscore(s[s.length - 1]);
    }
    return parts.join("");
}

class ReturnMarkerStmt extends ast.ASTNode {
    constructor(line, col, expr) {
        super(line, col);
        this.expr = expr;
    }
}

export class Parser {
    constructor(tokens, { commands = {}, datalabels = {}, sourceLines = new Map(), syntaxRegistry = null } = {}) {
        this.tokens = tokens;
        this.commands = { ...commands };
        this.datalabels = { ...datalabels };
        this.sourceLines = sourceLines;
        this.syntaxRegistry = syntaxRegistry || defaultSyntaxRegistry;
        this.numberBase = "dec";
        this.pos = 0;
    }

    _peek(offset = 0) {
        const idx = this.pos + offset;
        if (idx < this.tokens.length) return this.tokens[idx];
        return this.tokens[this.tokens.length - 1];
    }

    _advance() {
        const tok = this._peek();
        if (this.pos < this.tokens.length - 1) this.pos++;
        return tok;
    }

    _skipNewlinesAndSemis() {
        while (this._peek().type === "NEWLINE" || this._peek().type === "SEMI") {
            this._advance();
        }
    }

    _error(msg, tok = null) {
        const tErr = tok || this._peek();
        return new ParseError(msg, tErr.line, tErr.col, this.sourceLines.get(tErr.line) || "");
    }

    parseProgram() {
        const stmts = [];
        while (this._peek().type !== "EOF") {
            this._skipNewlinesAndSemis();
            if (this._peek().type === "EOF") break;
            const stmt = this._parseNextStatement();
            if (stmt !== null) stmts.push(stmt);
        }
        return new ast.Program(1, 1, stmts);
    }

    _collectStatementTokens() {
        const stmt = [];
        let paren = 0;
        let bracket = 0;
        let brace = 0;
        while (true) {
            const tok = this._peek();
            if (tok.type === "EOF") break;
            if (paren === 0 && brace === 0 && bracket === 0) {
                if (tok.type === "NEWLINE" || tok.type === "SEMI") {
                    this._advance();
                    break;
                }
                if (tok.type === "RBRACE") break;
            }
            if (tok.type === "LPAREN") paren++;
            else if (tok.type === "RPAREN" && paren > 0) paren--;
            else if (tok.type === "LBRACKET") bracket++;
            else if (tok.type === "RBRACKET") {
                if (bracket > 0) bracket--;
                else if (paren === 0 && brace === 0) break;
            } else if (tok.type === "LBRACE") {
                if (brace === 0 && paren === 0 && bracket === 0 && this._isBlockHeader(stmt)) {
                    stmt.push(this._advance());
                    break;
                }
                brace++;
            } else if (tok.type === "RBRACE" && brace > 0) {
                brace--;
            }
            stmt.push(this._advance());
        }
        return stmt;
    }

    _isBlockHeader(prefix) {
        if (!prefix.length) return false;
        const first = prefix[0];
        if (first.type === "IDENT") {
            const kw = String(first.value).toLowerCase();
            if (kw === "func" || kw === "repeat" || kw === "loop") return true;
            if (kw === "def" && prefix.some(t => t.type === "ARROW")) return true;
        }
        return false;
    }

    _parseBlockBody() {
        const body = [];
        while (this._peek().type !== "EOF") {
            this._skipNewlinesAndSemis();
            if (this._peek().type === "RBRACE") {
                this._advance();
                return body;
            }
            const stmt = this._parseNextStatement();
            if (stmt !== null) body.push(stmt);
        }
        throw this._error("Unterminated '{' block (expected '}')");
    }

    _peekLineTokens() {
        const out = [];
        let i = this.pos;
        while (i < this.tokens.length) {
            const t = this.tokens[i];
            if (t.type === "NEWLINE" || t.type === "SEMI" || t.type === "EOF") break;
            out.push(t);
            i++;
        }
        return out;
    }

    _isBracketListStart(lineToks) {
        let depth = 0;
        for (let i = 0; i < lineToks.length; i++) {
            if (lineToks[i].type === "LBRACKET") depth++;
            else if (lineToks[i].type === "RBRACKET") {
                depth--;
                if (depth === 0) return i === lineToks.length - 1;
            }
        }
        return true;
    }

    _parseBracketListStmt() {
        const startTok = this._advance();
        const items = [];
        while (this._peek().type !== "EOF") {
            this._skipNewlinesAndSemis();
            if (this._peek().type === "RBRACKET") {
                this._advance();
                return new ast.ListStmt(startTok.line, startTok.col, items);
            }
            const stmt = this._parseNextStatement();
            if (stmt !== null) items.push(stmt);
        }
        throw this._error("Unterminated '[' list (expected ']')", startTok);
    }

    _parseNextStatement() {
        const tok = this._peek();
        if (tok.type === "PYTHON_BLOCK") {
            this._advance();
            return new ast.PythonBlockStmt(tok.line, tok.col, String(tok.value));
        }
        if (tok.type === "BUILD_BLOCK") {
            this._advance();
            return new ast.BuildStmt(tok.line, tok.col, String(tok.value));
        }

        if (tok.type === "LBRACKET") {
            const lineToks = this._peekLineTokens();
            const ckey = tokensToCanonicalKey(lineToks);
            if (!(ckey in this.commands) && !(ckey in this.datalabels)) {
                if (this._isBracketListStart(lineToks)) {
                    return this._parseBracketListStmt();
                }
            }
        }

        const stmtTokens = this._collectStatementTokens();
        if (!stmtTokens.length) return null;

        if (stmtTokens[stmtTokens.length - 1].type === "LBRACE") {
            return this._parseBlockStatement(stmtTokens);
        }

        const node = this.parseStatementTokens(stmtTokens);
        if (node instanceof ast.DefGadgetStmt) {
            this.commands[node.cmd] = [node.addr, node.tags];
        }
        return node;
    }

    _parseBlockStatement(headerTokens) {
        const first = headerTokens[0];
        const kw = String(first.value).toLowerCase();
        const body = this._parseBlockBody();

        if (kw === "func") {
            return this._buildFuncDef(headerTokens.slice(0, -1), body, first);
        }
        if (kw === "repeat" || kw === "loop") {
            const exprToks = headerTokens.slice(1, -1);
            if (!exprToks.length) throw this._error(`Missing repeat count after '${kw}'`, first);
            const countExpr = this.parseExpressionTokens(exprToks);
            return new ast.RepeatStmt(first.line, first.col, countExpr, body);
        }
        if (kw === "def") {
            const arrowIdx = headerTokens.findIndex(t => t.type === "ARROW");
            const pat = tokensToRawText(headerTokens.slice(1, arrowIdx));
            const bodyLines = body.filter(s => s.line).map(s => (this.sourceLines.get(s.line) || "").trim());
            return new ast.MacroDefStmt(first.line, first.col, pat, bodyLines);
        }
        throw this._error(`Unexpected block statement '${kw}'`, first);
    }

    _buildFuncDef(header, body, startTok) {
        if (
            header.length < 4 ||
            header[1].type !== "IDENT" ||
            header[2].type !== "LPAREN" ||
            header[header.length - 1].type !== "RPAREN"
        ) {
            throw this._error("Invalid function definition syntax; expected `func name(args) { ... }`", startTok);
        }
        const name = String(header[1].value).toLowerCase();
        const paramToks = header.slice(3, -1);
        const params = [];
        if (paramToks.length) {
            for (const group of splitTopLevel(paramToks, "COMMA")) {
                const eqIdx = findTopLevelOp(group, "=");
                if (eqIdx !== -1) {
                    const pname = tokensToRawText(group.slice(0, eqIdx)).trim().toLowerCase();
                    const pdefault = tokensToRawText(group.slice(eqIdx + 1)).trim();
                    params.push([pname, pdefault]);
                } else {
                    const pname = tokensToRawText(group).trim().toLowerCase();
                    if (pname) params.push([pname, null]);
                }
            }
        }

        let returnExpr = null;
        const cleanBody = [];
        for (const stmt of body) {
            if (stmt instanceof ReturnMarkerStmt) {
                if (returnExpr !== null) {
                    throw this._error(`Multiple return statements in function '${name}'`, startTok);
                }
                returnExpr = stmt.expr;
            } else {
                cleanBody.push(stmt);
            }
        }
        if (returnExpr !== null && cleanBody.length > 0) {
            throw this._error(`Function '${name}' with return cannot contain other statements`, startTok);
        }
        return new ast.FuncDefStmt(startTok.line, startTok.col, name, params, cleanBody, returnExpr);
    }

    parseStatementTokens(tokens) {
        if (!tokens.length) return new ast.Program();
        const first = tokens[0];
        const rawStmt = tokensToRawText(tokens);

        // 1. High-priority custom syntax plugins (> 0)
        if (this.syntaxRegistry && this.syntaxRegistry.rules.length) {
            const highRules = this.syntaxRegistry.rules.filter(r => r.priority > 0);
            if (highRules.length) {
                const tmpReg = new SyntaxRegistry();
                tmpReg.rules = highRules;
                const matched = matchCustomSyntax(rawStmt, tokens, this, tmpReg);
                if (matched) return matched;
            }
        }

        // 2. Exact gadget or datalabel match BEFORE assignment/expr parsing
        const ckey = tokensToCanonicalKey(tokens);
        if (ckey in this.datalabels) {
            return new ast.DataLabelStmt(first.line, first.col, ckey);
        }
        if (ckey in this.commands) {
            return new ast.GadgetStmt(first.line, first.col, ckey);
        }

        // 3. Remaining custom syntax plugins
        if (this.syntaxRegistry && this.syntaxRegistry.rules.length) {
            const matched = matchCustomSyntax(rawStmt, tokens, this, this.syntaxRegistry);
            if (matched) return matched;
        }

        // 4. Directives: @section / @set / @build
        if (first.type === "AT") {
            return this._parseAtDirective(tokens);
        }

        // 5. Single string or token literal
        if (tokens.length === 1 && first.type === "STRING") {
            return this._makeStringStmt(first);
        }
        if (tokens.length === 1 && first.type === "TOKEN_LIT") {
            return new ast.TokenLiteralStmt(first.line, first.col, String(first.value));
        }

        // 6. Alias: `<target> as <alias>` (not starting with string, and no top-level `=` assignment)
        if (
            tokens.length >= 3 &&
            tokens[tokens.length - 2].type === "IDENT" &&
            String(tokens[tokens.length - 2].value).toLowerCase() === "as" &&
            tokens[tokens.length - 1].type === "IDENT" &&
            first.type !== "STRING" &&
            first.type !== "TOKEN_LIT" &&
            findTopLevelOp(tokens.slice(0, -2), "=") === -1
        ) {
            const target = tokensToRawText(tokens.slice(0, -2)).trim();
            const alias = String(tokens[tokens.length - 1].value).toLowerCase();
            return new ast.AliasStmt(first.line, first.col, target, alias);
        }

        // 7. Label `name:`
        if (tokens.length === 2 && first.type === "IDENT" && tokens[1].type === "COLON") {
            return new ast.LabelStmt(first.line, first.col, String(first.value).toLowerCase());
        }

        // 8. Keyword statements
        if (first.type === "IDENT") {
            const kw = String(first.value).toLowerCase();

            if (kw === "return") {
                const expr = tokens.length > 1 ? this.parseExpressionTokens(tokens.slice(1)) : new ast.NumberLit(first.line, first.col, 0);
                return new ReturnMarkerStmt(first.line, first.col, expr);
            }
            if (kw === "org") {
                if (tokens.length < 2) throw this._error("Expected address after 'org'", first);
                return new ast.OrgStmt(first.line, first.col, this.parseExpressionTokens(tokens.slice(1)));
            }
            if (kw === "backup") {
                if (tokens.length < 2) throw this._error("Expected address after 'backup'", first);
                return new ast.BackupStmt(first.line, first.col, this.parseExpressionTokens(tokens.slice(1)));
            }
            if (kw === "hex" && (tokens.length === 1 || (tokens[1].type !== "OP" && tokens[1].type !== "COLON"))) {
                return this._parseHexStmt(tokens);
            }
            if (kw === "bin" && (tokens.length === 1 || tokens[1].type !== "OP")) {
                return this._parseBinStmt(tokens);
            }
            if (kw === "call") {
                return this._parseCallStmt(tokens);
            }
            if (kw === "goto" || kw === "goto_er14" || kw === "goto_er6") {
                if (tokens.length < 2) throw this._error(`Invalid ${kw} syntax; expected label name`, first);
                const reg = kw === "goto_er6" ? "er6" : "er14";
                const lbl = tokensToRawText(tokens.slice(1)).trim().toLowerCase();
                return new ast.GotoStmt(first.line, first.col, reg, lbl);
            }
            if (kw === "def") return this._parseDefStmt(tokens);
            if (kw === "lbl") return this._parseLblStmt(tokens);
            if (kw === "str") return this._parseStrStmt(tokens);
            if (kw === "adr_of") return this._parseAdrOfStmt(tokens);
            if (kw === "adr_arith") return this._parseAdrArithStmt(tokens);

            if (kw === "fill" && tokens.length >= 3 && tokens[1].type === "LPAREN" && tokens[tokens.length - 1].type === "RPAREN") {
                const args = splitTopLevel(tokens.slice(2, -1), "COMMA");
                if (!args.length || args.length > 2) throw this._error("fill() expects 1 or 2 arguments", first);
                const cExpr = this.parseExpressionTokens(args[0]);
                const vExpr = args.length > 1 ? this.parseExpressionTokens(args[1]) : null;
                return new ast.FillStmt(first.line, first.col, cExpr, vExpr);
            }
            if (kw === "align" && tokens.length >= 3 && tokens[1].type === "LPAREN" && tokens[tokens.length - 1].type === "RPAREN") {
                const args = splitTopLevel(tokens.slice(2, -1), "COMMA");
                if (!args.length || args.length > 2) throw this._error("align() expects 1 or 2 arguments", first);
                const sExpr = this.parseExpressionTokens(args[0]);
                const vExpr = args.length > 1 ? this.parseExpressionTokens(args[1]) : null;
                return new ast.AlignStmt(first.line, first.col, sExpr, vExpr);
            }
            if ((kw === "pad" || kw === "pad_abs") && tokens.length >= 3 && tokens[1].type === "LPAREN" && tokens[tokens.length - 1].type === "RPAREN") {
                const args = splitTopLevel(tokens.slice(2, -1), "COMMA");
                if (!args.length || args.length > 2) throw this._error(`${kw}() expects 1 or 2 arguments`, first);
                const tExpr = this.parseExpressionTokens(args[0]);
                const vExpr = args.length > 1 ? this.parseExpressionTokens(args[1]) : null;
                return new ast.PadStmt(first.line, first.col, tExpr, vExpr, kw === "pad_abs");
            }
        }

        // 9. Assignment `<lhs> = <rhs>`
        const eqIdx = findTopLevelOp(tokens, "=");
        if (eqIdx !== -1) {
            return this._parseAssignment(tokens.slice(0, eqIdx), tokens.slice(eqIdx + 1), first);
        }

        // 10. Single-line bracketed list `[ ... ]`
        if (first.type === "LBRACKET" && tokens[tokens.length - 1].type === "RBRACKET") {
            const innerStmts = splitTopLevel(tokens.slice(1, -1), "SEMI")
                .filter(g => g.length > 0)
                .map(g => this.parseStatementTokens(g));
            return new ast.ListStmt(first.line, first.col, innerStmts);
        }

        // 11. Pure hex literal `0x...`
        if (tokens.length === 1 && first.type === "HEX_LIT") {
            let val = BigInt(first.raw);
            const hexDigits = first.raw.slice(2);
            const nBytes = Math.ceil(hexDigits.length / 2);
            const data = [];
            for (let i = 0; i < nBytes; i++) {
                data.push(Number(val & 0xFFn));
                val >>= 8n;
            }
            return new ast.HexStmt(first.line, first.col, data);
        }

        // 12. Bare number sequence
        const seqStmt = this._tryParseNumberSequence(tokens);
        if (seqStmt !== null) return seqStmt;

        // 13. Legacy `eval(...)` or `calc(...)` (only when outer parens match the entire call)
        if (
            first.type === "IDENT" &&
            (String(first.value).toLowerCase() === "eval" || String(first.value).toLowerCase() === "calc") &&
            tokens.length >= 3 &&
            tokens[1].type === "LPAREN" &&
            tokens[tokens.length - 1].type === "RPAREN" &&
            matchingRparenAtEnd(tokens, 1)
        ) {
            const innerToks = tokens.slice(2, -1);
            const expr = this.parseExpressionTokens(innerToks);
            return new ast.ExprStmt(first.line, first.col, expr, true, tokensToRawText(innerToks));
        }

        // 13. Standalone expression
        const expr = this.parseExpressionTokens(tokens);
        return new ast.ExprStmt(first.line, first.col, expr, false, rawStmt);
    }

    _parseAtDirective(tokens) {
        const first = tokens[0];
        if (
            tokens.length >= 4 &&
            tokens[1].type === "IDENT" &&
            (String(tokens[1].value).toLowerCase() === "section" || String(tokens[1].value).toLowerCase() === "set") &&
            tokens[2].type === "DOT"
        ) {
            const secName = String(tokens[3].value);
            let rest = tokens.slice(4);
            let alias = null;
            if (
                rest.length >= 2 &&
                rest[rest.length - 2].type === "IDENT" &&
                String(rest[rest.length - 2].value).toLowerCase() === "as" &&
                rest[rest.length - 1].type === "IDENT"
            ) {
                alias = String(rest[rest.length - 1].value).toLowerCase();
                rest = rest.slice(0, -2);
            }
            let orgExpr = null;
            let backupExpr = null;
            const atIdx = findIdent(rest, "at");
            const bkIdx = findIdent(rest, "backup");
            if (atIdx !== -1) {
                const orgToks = bkIdx !== -1 ? rest.slice(atIdx + 1, bkIdx) : rest.slice(atIdx + 1);
                if (orgToks.length) orgExpr = this.parseExpressionTokens(orgToks);
            }
            if (bkIdx !== -1) {
                const bkToks = rest.slice(bkIdx + 1);
                if (bkToks.length) backupExpr = this.parseExpressionTokens(bkToks);
            }
            return new ast.SectionStmt(first.line, first.col, secName, orgExpr, backupExpr, alias);
        }
        if (tokens.length >= 2 && tokens[1].type === "IDENT" && String(tokens[1].value).toLowerCase() === "using") {
            return this._parseUsingDirective(tokens);
        }
        if (tokens.length >= 2 && tokens[1].type === "IDENT" && String(tokens[1].value).toLowerCase() === "build") {
            return new ast.BuildStmt(first.line, first.col, tokensToRawText(tokens));
        }
        throw this._error(`Unknown directive '${tokensToRawText(tokens)}'`, first);
    }

    _parseUsingDirective(tokens) {
        const first = tokens[0];
        const rest = tokens.slice(2);
        if (!rest.length) return new ast.UsingStmt(first.line, first.col);
        const eqIdx = findTopLevelOp(rest, "=");
        if (eqIdx !== -1) {
            const lhs = tokensToRawText(rest.slice(0, eqIdx)).trim();
            const rhs = tokensToRawText(rest.slice(eqIdx + 1)).trim();
            const lhsIsId = /^[a-zA-Z_]\w*$/.test(lhs);
            const rhsIsId = /^[a-zA-Z_]\w*$/.test(rhs);
            let alias, target;
            if (rhsIsId && !lhsIsId) {
                alias = rhs.toLowerCase(); target = lhs;
            } else if (lhsIsId && !rhsIsId) {
                alias = lhs.toLowerCase(); target = rhs;
            } else if (lhsIsId && rhsIsId) {
                const rhsLow = rhs.toLowerCase(), lhsLow = lhs.toLowerCase();
                if ((REG_RE.test(rhsLow) || rhsLow in this.commands || rhsLow in this.datalabels) &&
                    !(REG_RE.test(lhsLow) || lhsLow in this.commands || lhsLow in this.datalabels)) {
                    alias = lhsLow; target = rhs;
                } else {
                    alias = rhsLow; target = lhs;
                }
            } else {
                alias = rhs.toLowerCase(); target = lhs;
            }
            return new ast.UsingStmt(first.line, first.col, { alias, target });
        }
        const mode = tokensToRawText(rest).trim().toLowerCase();
        if (mode === "hex") {
            this.numberBase = "hex";
            return new ast.UsingStmt(first.line, first.col, { mode: "hex" });
        }
        if (mode === "dec" || mode === "decimal") {
            this.numberBase = "dec";
            return new ast.UsingStmt(first.line, first.col, { mode: "dec" });
        }
        throw this._error(`Unknown @using mode '${mode}'`, rest[0]);
    }

    _parseBinStmt(tokens) {
        const first = tokens[0];
        let rest = tokens.slice(1);
        if (rest.length && rest[0].type === "COLON") rest = rest.slice(1);
        if (!rest.length) throw this._error("Expected binary data after 'bin'", first);
        const outBytes = [];
        for (const tok of rest) {
            if (tok.type === "COMMA") continue;
            let s = (tok.raw || String(tok.value)).trim();
            if (s.toLowerCase().startsWith("0b")) s = s.slice(2);
            s = s.replace(/_/g, "");
            if (!s || !/^[01]+$/.test(s)) {
                throw this._error(`Invalid binary literal ${JSON.stringify(tok.raw || tok.value)}`, tok);
            }
            let val = BigInt("0b" + s);
            const nBytes = Math.max(1, Math.ceil(s.length / 8));
            const chunk = [];
            for (let i = 0; i < nBytes; i++) {
                chunk.unshift(Number(val & 0xFFn));
                val >>= 8n;
            }
            outBytes.push(...chunk);
        }
        return new ast.HexStmt(first.line, first.col, outBytes);
    }

    _tryParseNumberSequence(tokens) {
        if (!tokens.length) return null;
        const items = tokens.filter(t => t.type !== "COMMA");
        if (!items.length) return null;
        const first = tokens[0];

        if (this.numberBase === "dec") {
            if (items.length < 2 && tokens[tokens.length - 1].type !== "COMMA") return null;
            if (!items.every(t => t.type === "NUMBER")) return null;
            const outBytes = [];
            for (const t of items) {
                let val = BigInt(Math.trunc(t.value));
                if (val <= 255n) {
                    outBytes.push(Number(val));
                } else {
                    while (val > 0n) {
                        outBytes.push(Number(val & 0xFFn));
                        val >>= 8n;
                    }
                }
            }
            return new ast.HexStmt(first.line, first.col, outBytes);
        }

        // numberBase === "hex"
        const rawToks = [];
        for (const t of items) {
            if (t.type !== "NUMBER" && t.type !== "HEX_WORD" && t.type !== "IDENT") return null;
            const s = (t.raw || String(t.value)).trim();
            if (!s || !/^[0-9a-fA-F]+$/.test(s)) return null;
            rawToks.push(s);
        }
        if (rawToks.length === 1) {
            const s = rawToks[0];
            if (!(s.length <= 2 || /\d/.test(s))) return null;
        }
        const joined = rawToks.map(s => (s.length % 2 ? "0" + s : s)).join("");
        const data = [];
        for (let i = 0; i < joined.length; i += 2) {
            data.push(parseInt(joined.slice(i, i + 2), 16));
        }
        return new ast.HexStmt(first.line, first.col, data);
    }

    _makeStringStmt(tok) {
        const text = String(tok.value);
        const parts = [];
        let lastIdx = 0;
        let i = 0;
        while (i < text.length) {
            if (text[i] === '{') {
                if (i > lastIdx) parts.push(text.slice(lastIdx, i));
                let depth = 1;
                let j = i + 1;
                while (j < text.length && depth > 0) {
                    if (text[j] === '{') depth++;
                    else if (text[j] === '}') depth--;
                    j++;
                }
                if (depth !== 0) throw this._error("Unmatched '{' in string interpolation", tok);
                const exprStr = text.slice(i + 1, j - 1).trim();
                if (exprStr) {
                    const subToks = new Lexer([[tok.line, exprStr]])
                        .tokenize()
                        .filter(t => t.type !== "NEWLINE" && t.type !== "EOF");
                    if (subToks.length) {
                        let exprNode;
                        if (
                            subToks[0].type === "IDENT" &&
                            (String(subToks[0].value).toLowerCase() === "eval" || String(subToks[0].value).toLowerCase() === "calc") &&
                            subToks.length >= 3 &&
                            subToks[1].type === "LPAREN" &&
                            subToks[subToks.length - 1].type === "RPAREN"
                        ) {
                            exprNode = this.parseExpressionTokens(subToks.slice(2, -1));
                        } else {
                            exprNode = this.parseExpressionTokens(subToks);
                        }
                        parts.push(exprNode);
                    }
                }
                lastIdx = j;
                i = j;
            } else {
                i++;
            }
        }
        if (lastIdx < text.length) parts.push(text.slice(lastIdx));
        return new ast.StringStmt(tok.line, tok.col, text, parts);
    }

    _parseHexStmt(tokens) {
        const first = tokens[0];
        const hexChunks = [];
        for (const tok of tokens.slice(1)) {
            let s = (tok.raw || String(tok.value)).trim();
            if (s.toLowerCase().startsWith("0x")) s = s.slice(2);
            if (!s || !/^[0-9a-fA-F]+$/.test(s)) {
                throw this._error(`Invalid hex data token ${JSON.stringify(s)}`, tok);
            }
            hexChunks.push(s);
        }
        const joined = hexChunks.join("");
        if (joined.length % 2 !== 0) {
            throw this._error(`Odd number of hex digits in 'hex ${joined}'`, first);
        }
        const data = [];
        for (let i = 0; i < joined.length; i += 2) {
            data.push(parseInt(joined.slice(i, i + 2), 16));
        }
        return new ast.HexStmt(first.line, first.col, data);
    }

    _parseCallStmt(tokens) {
        const first = tokens[0];
        if (tokens.length < 2) throw this._error("Expected address or gadget name after 'call'", first);
        const rest = tokens.slice(1);
        if (rest.length === 1 && (rest[0].type === "HEX_LIT" || rest[0].type === "NUMBER" || rest[0].type === "HEX_WORD")) {
            const raw = rest[0].raw || String(rest[0].value);
            if (raw.toLowerCase().startsWith("0x") || /^[0-9a-fA-F]+$/.test(raw)) {
                return new ast.CallStmt(first.line, first.col, raw.toLowerCase(), true, parseInt(raw, 16));
            }
        }
        const target = tokensToCanonicalKey(rest);
        if (rest.length === 1 && /^[0-9a-fA-F]+$/.test(target) && !(target in this.commands)) {
            return new ast.CallStmt(first.line, first.col, target, true, parseInt(target, 16));
        }
        return new ast.CallStmt(first.line, first.col, target, false);
    }

    _parseDefStmt(tokens) {
        const first = tokens[0];
        const arrowIdx = tokens.findIndex(t => t.type === "ARROW");
        if (arrowIdx !== -1) {
            const pat = tokensToRawText(tokens.slice(1, arrowIdx)).trim();
            const bodyLine = tokensToRawText(tokens.slice(arrowIdx + 1)).trim();
            return new ast.MacroDefStmt(first.line, first.col, pat, bodyLine ? [bodyLine] : []);
        }
        const colonIdx = tokens.findIndex(t => t.type === "COLON");
        if (colonIdx === -1) {
            throw this._error("Invalid 'def' syntax; expected `def <gadget>: <addr>` or `def <pattern> => <output>`", first);
        }
        const cmdToks = tokens.slice(1, colonIdx);
        const addrToks = tokens.slice(colonIdx + 1);
        const tags = [];
        let idx = 0;
        while (idx < cmdToks.length && cmdToks[idx].type === "LBRACE") {
            let end = idx + 1;
            while (end < cmdToks.length && cmdToks[end].type !== "RBRACE") end++;
            if (end >= cmdToks.length) throw this._error("Unmatched '{' in inline def tag", cmdToks[idx]);
            tags.push(tokensToCanonicalKey(cmdToks.slice(idx + 1, end)));
            idx = end + 1;
        }
        const cmd = tokensToCanonicalKey(cmdToks.slice(idx));
        const addrStr = tokensToRawText(addrToks).trim();
        const addr = parseInt(addrStr, 16);
        if (isNaN(addr)) {
            throw this._error(`Invalid hex address ${JSON.stringify(addrStr)} in 'def'`, addrToks[0] || first);
        }
        return new ast.DefGadgetStmt(first.line, first.col, cmd, tags, addr);
    }

    _parseLblStmt(tokens) {
        const first = tokens[0];
        const rest = tokens.slice(1);
        if (!rest.length) throw this._error("Expected label name after 'lbl'", first);
        const atIdx = findIdent(rest, "at");
        if (atIdx !== -1) {
            const name = tokensToRawText(rest.slice(0, atIdx)).trim().toLowerCase();
            if (!rest.slice(atIdx + 1).length) throw this._error("Expected address after 'at'", rest[atIdx]);
            const atExpr = this.parseExpressionTokens(rest.slice(atIdx + 1));
            return new ast.LabelStmt(first.line, first.col, name, atExpr);
        }
        const name = tokensToRawText(rest).trim().toLowerCase();
        return new ast.LabelStmt(first.line, first.col, name);
    }

    _parseStrStmt(tokens) {
        const first = tokens[0];
        if (tokens.length === 2 && tokens[1].type === "STRING") {
            return new ast.StrStmt(first.line, first.col, null, String(tokens[1].value));
        }
        if (tokens.length === 3 && tokens[1].type === "IDENT" && tokens[2].type === "STRING") {
            return new ast.StrStmt(first.line, first.col, String(tokens[1].value).toLowerCase(), String(tokens[2].value));
        }
        if (tokens.length === 2 && tokens[1].type === "IDENT") {
            return new ast.StrStmt(first.line, first.col, String(tokens[1].value).toLowerCase(), null);
        }
        throw this._error("Invalid 'str' syntax", first);
    }

    _parseAdrOfStmt(tokens) {
        const first = tokens[0];
        let idx = 1;
        const brackets = [];
        while (idx < tokens.length && tokens[idx].type === "LBRACKET" && brackets.length < 2) {
            let depth = 1;
            let j = idx + 1;
            while (j < tokens.length && depth > 0) {
                if (tokens[j].type === "LBRACKET") depth++;
                else if (tokens[j].type === "RBRACKET") depth--;
                j++;
            }
            if (depth !== 0) throw this._error("Unmatched '[' in adr_of", tokens[idx]);
            brackets.push(tokens.slice(idx + 1, j - 1));
            idx = j;
        }
        if (idx !== tokens.length - 1 || tokens[idx].type !== "IDENT") {
            throw this._error("Invalid adr_of syntax; expected label name", first);
        }
        const lbl = String(tokens[idx].value).toLowerCase();
        const offsetExpr = brackets.length >= 1 && brackets[0].length ? this.parseExpressionTokens(brackets[0]) : null;
        const baseExpr = brackets.length >= 2 && brackets[1].length ? this.parseExpressionTokens(brackets[1]) : null;
        return new ast.AdrOfStmt(first.line, first.col, lbl, offsetExpr, baseExpr);
    }

    _parseAdrArithStmt(tokens) {
        const first = tokens[0];
        let idx = 1;
        const terms = [];
        const ops = [];
        while (idx < tokens.length) {
            const tok = tokens[idx];
            if (tok.type === "IDENT" && ["adr_arith", "adr_of", "adr"].includes(String(tok.value).toLowerCase())) {
                idx++;
                continue;
            }
            let offExpr = null;
            if (idx < tokens.length && tokens[idx].type === "LBRACKET") {
                let depth = 1;
                let j = idx + 1;
                while (j < tokens.length && depth > 0) {
                    if (tokens[j].type === "LBRACKET") depth++;
                    else if (tokens[j].type === "RBRACKET") depth--;
                    j++;
                }
                if (depth !== 0) throw this._error("Unmatched '[' in adr_arith", tokens[idx]);
                if (tokens.slice(idx + 1, j - 1).length) {
                    offExpr = this.parseExpressionTokens(tokens.slice(idx + 1, j - 1));
                }
                idx = j;
            }
            if (idx >= tokens.length || tokens[idx].type !== "IDENT") {
                throw this._error("Expected label name in adr_arith", tok);
            }
            const lblName = String(tokens[idx].value).toLowerCase();
            idx++;
            let term = new ast.CallExpr(
                tok.line, tok.col,
                new ast.Ident(tok.line, tok.col, "adr"),
                [new ast.StringLit(tok.line, tok.col, lblName)]
            );
            if (offExpr !== null) {
                term = new ast.BinaryOp(tok.line, tok.col, "+", term, offExpr);
            }
            terms.push(term);
            if (idx < tokens.length) {
                if (tokens[idx].type === "OP" && (tokens[idx].value === "+" || tokens[idx].value === "-")) {
                    ops.push(String(tokens[idx].value));
                    idx++;
                } else {
                    throw this._error("Expected '+' or '-' in adr_arith", tokens[idx]);
                }
            }
        }
        if (!terms.length || ops.length !== terms.length - 1) {
            throw this._error("Invalid adr_arith syntax", first);
        }
        let expr = terms[0];
        for (let i = 0; i < ops.length; i++) {
            expr = new ast.BinaryOp(first.line, first.col, ops[i], expr, terms[i + 1]);
        }
        return new ast.AdrArithStmt(first.line, first.col, expr);
    }

    _parseAssignment(lhsTokens, rhsTokens, startTok) {
        if (!lhsTokens.length || !rhsTokens.length) {
            throw this._error("Invalid assignment syntax", startTok);
        }
        const lhsFirst = lhsTokens[0];
        const explicitVar = lhsFirst.type === "IDENT" && String(lhsFirst.value).toLowerCase() === "var";
        const explicitReg = lhsFirst.type === "IDENT" && String(lhsFirst.value).toLowerCase() === "reg";
        const explicitLbl = lhsFirst.type === "IDENT" && String(lhsFirst.value).toLowerCase() === "lbl";

        if (explicitLbl) {
            const lblStmt = this._parseLblStmt(lhsTokens);
            const rhsStmt = this.parseStatementTokens(rhsTokens);
            return new ast.ListStmt(startTok.line, startTok.col, [lblStmt, rhsStmt]);
        }

        const targetToks = (explicitVar || explicitReg) ? lhsTokens.slice(1) : lhsTokens;
        if (!targetToks.length) throw this._error("Missing target name on left-hand side of '='", startTok);
        const targetName = tokensToCanonicalKey(targetToks);

        const isReg = explicitReg || REG_RE.test(targetName);
        if (isReg) {
            const items = splitTopLevel(rhsTokens, "COMMA")
                .filter(g => g.length > 0)
                .map(g => this.parseStatementTokens(g));
            return new ast.RegAssignStmt(startTok.line, startTok.col, targetName, items);
        }

        const rawRhs = tokensToRawText(rhsTokens).trim();
        if (rhsTokens[0].type === "LBRACKET" && rhsTokens[rhsTokens.length - 1].type === "RBRACKET") {
            const listStmts = splitTopLevel(rhsTokens.slice(1, -1), "SEMI")
                .filter(g => g.length > 0)
                .map(g => this.parseStatementTokens(g));
            return new ast.VarAssignStmt(startTok.line, startTok.col, targetName, {
                rawValue: rawRhs.slice(1, -1).trim(),
                isListBlock: true,
                listStmts,
                explicitVar,
            });
        }

        const rhsCkey = tokensToCanonicalKey(rhsTokens);
        let valExpr = null;
        if (!(rhsCkey in this.commands) && !(rhsTokens[0].type === "IDENT" && String(rhsTokens[0].value).toLowerCase() === "hex")) {
            try {
                valExpr = this.parseExpressionTokens(rhsTokens);
            } catch (e) {
                if (!(e instanceof ParseError)) throw e;
                valExpr = null;
            }
        }
        return new ast.VarAssignStmt(startTok.line, startTok.col, targetName, {
            valueExpr: valExpr,
            rawValue: rawRhs,
            explicitVar,
        });
    }

    parseExpressionTokens(tokens) {
        if (!tokens.length) throw this._error("Expected expression");
        const sub = new ExprParser(tokens, this.sourceLines);
        const node = sub.parseExpr(0);
        if (!sub.atEnd()) {
            const bad = sub.peek();
            throw new ParseError(
                `Unexpected token ${JSON.stringify(bad.raw || bad.value)} in expression`,
                bad.line,
                bad.col,
                this.sourceLines.get(bad.line) || ""
            );
        }
        return node;
    }
}

class ExprParser {
    constructor(tokens, sourceLines) {
        this.tokens = tokens;
        this.sourceLines = sourceLines;
        this.pos = 0;
    }

    atEnd() { return this.pos >= this.tokens.length; }
    peek() { return this.tokens[this.pos]; }
    advance() { return this.tokens[this.pos++]; }

    _error(msg, tok = null) {
        const tErr = tok || (this.tokens.length ? this.tokens[this.tokens.length - 1] : { line: 1, col: 1 });
        return new ParseError(msg, tErr.line, tErr.col, this.sourceLines.get(tErr.line) || "");
    }

    parseExpr(minPrec) {
        let left = this._parsePrefix();
        while (!this.atEnd()) {
            const tok = this.peek();
            if (tok.type === "OP" && String(tok.value) in PRECEDENCE) {
                const op = String(tok.value);
                const prec = PRECEDENCE[op];
                if (prec < minPrec) break;
                this.advance();
                const nextMin = op === "**" ? prec : prec + 1;
                const right = this.parseExpr(nextMin);
                left = new ast.BinaryOp(tok.line, tok.col, op, left, right);
            } else {
                break;
            }
        }
        return left;
    }

    _parsePrefix() {
        if (this.atEnd()) throw this._error("Unexpected end of expression");
        const tok = this.advance();

        if (tok.type === "NUMBER" || tok.type === "BIN_LIT") {
            return new ast.NumberLit(tok.line, tok.col, Number(tok.value), tok.raw);
        }
        if (tok.type === "HEX_LIT") {
            const digits = tok.raw.slice(2);
            return new ast.NumberLit(tok.line, tok.col, Number(tok.value), tok.raw, Math.ceil(digits.length / 2));
        }
        if (tok.type === "STRING") {
            return new ast.StringLit(tok.line, tok.col, String(tok.value));
        }
        if (tok.type === "IDENT") {
            const name = String(tok.value);
            if (name.startsWith("$") && name.length > 1) {
                const callNode = new ast.CallExpr(
                    tok.line, tok.col,
                    new ast.Ident(tok.line, tok.col, "adr"),
                    [new ast.StringLit(tok.line, tok.col, name.slice(1).toLowerCase())]
                );
                return this._parsePostfix(callNode);
            }
            return this._parsePostfix(new ast.Ident(tok.line, tok.col, name.toLowerCase()));
        }
        if (tok.type === "OP" && (tok.value === "+" || tok.value === "-" || tok.value === "~")) {
            const operand = this.parseExpr(8);
            return new ast.UnaryOp(tok.line, tok.col, String(tok.value), operand);
        }
        if (tok.type === "LPAREN") {
            if (!this.atEnd() && this.peek().type === "RPAREN") {
                throw this._error("Empty parentheses '()' in expression", tok);
            }
            const expr = this.parseExpr(0);
            if (this.atEnd() || this.peek().type !== "RPAREN") {
                throw this._error("Unmatched '(' in expression", tok);
            }
            this.advance();
            return this._parsePostfix(expr);
        }
        if (tok.type === "LBRACKET") {
            const elts = [];
            if (!this.atEnd() && this.peek().type !== "RBRACKET") {
                while (true) {
                    elts.push(this.parseExpr(0));
                    if (!this.atEnd() && this.peek().type === "COMMA") {
                        this.advance();
                    } else break;
                }
            }
            if (this.atEnd() || this.peek().type !== "RBRACKET") {
                throw this._error("Unmatched '[' in list literal", tok);
            }
            this.advance();
            return this._parsePostfix(new ast.ListLit(tok.line, tok.col, elts));
        }
        throw this._error(`Unexpected token ${JSON.stringify(tok.raw || tok.value)} in expression`, tok);
    }

    _parsePostfix(node) {
        while (!this.atEnd()) {
            const tok = this.peek();
            if (tok.type === "LPAREN") {
                this.advance();
                const args = [];
                const rawArgs = [];
                if (!this.atEnd() && this.peek().type !== "RPAREN") {
                    while (true) {
                        const argStart = this.pos;
                        args.push(this.parseExpr(0));
                        rawArgs.push(tokensToRawText(this.tokens.slice(argStart, this.pos)));
                        if (!this.atEnd() && this.peek().type === "COMMA") {
                            this.advance();
                            if (!this.atEnd() && this.peek().type === "RPAREN") break;
                        } else break;
                    }
                }
                if (this.atEnd() || this.peek().type !== "RPAREN") {
                    throw this._error("Unmatched '(' in function call", tok);
                }
                this.advance();
                node = new ast.CallExpr(tok.line, tok.col, node, args, rawArgs);
            } else if (tok.type === "DOT") {
                this.advance();
                if (this.atEnd() || this.peek().type !== "IDENT") {
                    throw this._error("Expected attribute name after '.'", tok);
                }
                const attrTok = this.advance();
                node = new ast.AttrExpr(tok.line, tok.col, node, String(attrTok.value).toLowerCase());
            } else if (tok.type === "LBRACKET") {
                this.advance();
                let startExpr = null;
                if (!this.atEnd() && this.peek().type === "COLON") {
                    startExpr = null;
                } else {
                    startExpr = this.parseExpr(0);
                }
                if (!this.atEnd() && this.peek().type === "COLON") {
                    this.advance();
                    let endExpr = null;
                    if (!this.atEnd() && this.peek().type !== "COLON" && this.peek().type !== "RBRACKET") {
                        endExpr = this.parseExpr(0);
                    }
                    let stepExpr = null;
                    if (!this.atEnd() && this.peek().type === "COLON") {
                        this.advance();
                        if (!this.atEnd() && this.peek().type !== "RBRACKET") {
                            stepExpr = this.parseExpr(0);
                        }
                    }
                    if (this.atEnd() || this.peek().type !== "RBRACKET") {
                        throw this._error("Unmatched '[' in slice", tok);
                    }
                    this.advance();
                    node = new ast.SliceExpr(tok.line, tok.col, node, startExpr, endExpr, stepExpr);
                } else {
                    if (this.atEnd() || this.peek().type !== "RBRACKET") {
                        throw this._error("Unmatched '[' in subscript", tok);
                    }
                    this.advance();
                    node = new ast.SubscriptExpr(tok.line, tok.col, node, startExpr);
                }
            } else {
                break;
            }
        }
        return node;
    }
}

function matchingRparenAtEnd(tokens, lparenIdx) {
    let depth = 0;
    for (let i = lparenIdx; i < tokens.length; i++) {
        if (tokens[i].type === "LPAREN") depth++;
        else if (tokens[i].type === "RPAREN") {
            depth--;
            if (depth === 0) return i === tokens.length - 1;
        }
    }
    return false;
}

function splitTopLevel(tokens, sepType) {
    const groups = [];
    let cur = [];
    let paren = 0, bracket = 0, brace = 0;
    for (const tok of tokens) {
        if (tok.type === "LPAREN") paren++;
        else if (tok.type === "RPAREN" && paren > 0) paren--;
        else if (tok.type === "LBRACKET") bracket++;
        else if (tok.type === "RBRACKET" && bracket > 0) bracket--;
        else if (tok.type === "LBRACE") brace++;
        else if (tok.type === "RBRACE" && brace > 0) brace--;
        else if (tok.type === sepType && paren === 0 && bracket === 0 && brace === 0) {
            groups.push(cur);
            cur = [];
            continue;
        }
        cur.push(tok);
    }
    groups.push(cur);
    return groups;
}

function findTopLevelOp(tokens, opVal) {
    let paren = 0, bracket = 0, brace = 0;
    for (let i = 0; i < tokens.length; i++) {
        const tok = tokens[i];
        if (tok.type === "LPAREN") paren++;
        else if (tok.type === "RPAREN" && paren > 0) paren--;
        else if (tok.type === "LBRACKET") bracket++;
        else if (tok.type === "RBRACKET" && bracket > 0) bracket--;
        else if (tok.type === "LBRACE") brace++;
        else if (tok.type === "RBRACE" && brace > 0) brace--;
        else if (tok.type === "OP" && tok.value === opVal && paren === 0 && bracket === 0 && brace === 0) {
            return i;
        }
    }
    return -1;
}

function findIdent(tokens, name) {
    const low = name.toLowerCase();
    return tokens.findIndex(t => t.type === "IDENT" && String(t.value).toLowerCase() === low);
}
