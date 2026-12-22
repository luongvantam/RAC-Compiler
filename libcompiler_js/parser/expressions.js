/** Expression parser (Pratt + postfix) and token helpers for RAC JS. */
import * as ast from "../core/ast_nodes.js";
import { CompilerError } from "../core/utils.js";

export class ParseError extends CompilerError {
    constructor(message, line, col, sourceLine = "") {
        super(message);
        this.name = "ParseError";
        this.line = line;
        this.col = col;
        this.source_line = sourceLine;
    }
}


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


export class ExprParser {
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
                    if (!this.atEnd() && (this.peek().type === "COMMA" || this.peek().type === "SEMI")) {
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


export function matchingRparenAtEnd(tokens, lparenIdx) {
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


export function splitTopLevel(tokens, sepType) {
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


export function findTopLevelOp(tokens, opVal) {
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


export function findIdent(tokens, name) {
    const low = name.toLowerCase();
    return tokens.findIndex(t => t.type === "IDENT" && String(t.value).toLowerCase() === low);
}
