/**
 * Lexical analyzer (Tokenizer) for RAC Interpreter (JS).
 */

import { CompilerError } from './utils.js';

export class Token {
    constructor(type, value, line, col, raw = "") {
        this.type = type;
        this.value = value;
        this.line = line;
        this.col = col;
        this.raw = raw;
    }
}

export class LexerError extends CompilerError {
    constructor(message, line, col, sourceLine = "") {
        super(message);
        this.name = "LexerError";
        this.line = line;
        this.col = col;
        this.source_line = sourceLine;
    }
}

const MULTI_OPS = [
    "**", "//", "<<", ">>", "==", "!=", "<=", ">=", "=>",
    "+=", "-=", "*=", "/=", "&=", "|=", "^="
];
const SINGLE_OPS = new Set("+-*/%&|^~<>=".split(""));
const PUNCT = {
    "(": "LPAREN",
    ")": "RPAREN",
    "[": "LBRACKET",
    "]": "RBRACKET",
    "{": "LBRACE",
    "}": "RBRACE",
    ",": "COMMA",
    ":": "COLON",
    ";": "SEMI",
    ".": "DOT",
    "@": "AT"
};

function isAlpha(ch) {
    return (ch >= 'a' && ch <= 'z') || (ch >= 'A' && ch <= 'Z');
}

function isDigit(ch) {
    return ch >= '0' && ch <= '9';
}

function isAlnum(ch) {
    return isAlpha(ch) || isDigit(ch);
}

function isHexChar(ch) {
    return isDigit(ch) || (ch >= 'a' && ch <= 'f') || (ch >= 'A' && ch <= 'F');
}

export class Lexer {
    /**
     * @param {Array<[number, string]>} sourceLines
     */
    constructor(sourceLines) {
        this.sourceLines = sourceLines;
        this.lineMap = new Map();
        for (const [ln, txt] of sourceLines) {
            this.lineMap.set(ln, txt);
        }
    }

    tokenize() {
        const tokens = [];
        let parenDepth = 0;
        let inBlockComment = false;

        let idx = 0;
        const nLines = this.sourceLines.length;

        while (idx < nLines) {
            let [lineNum, text] = this.sourceLines[idx];
            let i = 0;
            let length = text.length;
            let lineContinued = false;

            while (i < length) {
                const ch = text[i];

                if (inBlockComment) {
                    const endIdx = text.indexOf("*/", i);
                    if (endIdx === -1) {
                        i = length;
                        break;
                    }
                    inBlockComment = false;
                    i = endIdx + 2;
                    continue;
                }

                if (ch === ' ' || ch === '\t' || ch === '\r' || ch === '\n') {
                    i++;
                    continue;
                }

                if (ch === '#') {
                    break;
                }

                if (text.startsWith("/*", i)) {
                    const endIdx = text.indexOf("*/", i + 2);
                    if (endIdx === -1) {
                        inBlockComment = true;
                        break;
                    }
                    i = endIdx + 2;
                    continue;
                }

                if (ch === '\\' && text.slice(i + 1).trim() === "") {
                    lineContinued = true;
                    break;
                }

                const col = i + 1;

                if (ch === '@') {
                    const rest = text.slice(i + 1);
                    let kind = null;
                    if (rest.startsWith("python") && (rest.length === 6 || (!isAlnum(rest[6]) && rest[6] !== '_'))) {
                        kind = "python";
                    } else if (rest.startsWith("build") && (rest.length === 5 || (!isAlnum(rest[5]) && rest[5] !== '_'))) {
                        kind = "build";
                    }
                    if (kind !== null) {
                        const res = this._consumeSpecialBraceBlock(kind, idx, i);
                        if (res.blockRaw !== null) {
                            const tokType = kind === "python" ? "PYTHON_BLOCK" : "BUILD_BLOCK";
                            tokens.push(new Token(tokType, res.blockRaw, lineNum, col, res.blockRaw));
                            idx = res.newIdx;
                            [lineNum, text] = this.sourceLines[idx];
                            length = text.length;
                            i = res.newI;
                            continue;
                        }
                    }
                }

                if (ch === '"') {
                    const { val, nextI, raw } = this._readString(text, i, '"', lineNum);
                    tokens.push(new Token("STRING", val, lineNum, col, raw));
                    i = nextI;
                    continue;
                }

                if (ch === "'") {
                    const { val, nextI, raw } = this._readString(text, i, "'", lineNum);
                    tokens.push(new Token("TOKEN_LIT", val, lineNum, col, raw));
                    i = nextI;
                    continue;
                }

                if (isDigit(ch)) {
                    const { tok, nextI } = this._readNumberOrHexword(text, i, lineNum, col);
                    tokens.push(tok);
                    i = nextI;
                    continue;
                }

                if (isAlpha(ch) || ch === '_' || ch === '$') {
                    const start = i;
                    i++;
                    while (i < length && (isAlnum(text[i]) || text[i] === '_' || text[i] === '$')) {
                        i++;
                    }
                    const word = text.slice(start, i);
                    tokens.push(new Token("IDENT", word, lineNum, col, word));
                    continue;
                }

                let matchedOp = null;
                for (const op of MULTI_OPS) {
                    if (text.startsWith(op, i)) {
                        matchedOp = op;
                        break;
                    }
                }
                if (matchedOp) {
                    const tokType = matchedOp === "=>" ? "ARROW" : "OP";
                    tokens.push(new Token(tokType, matchedOp, lineNum, col, matchedOp));
                    i += matchedOp.length;
                    continue;
                }

                if (ch in PUNCT) {
                    const tokType = PUNCT[ch];
                    if (tokType === "LPAREN") parenDepth++;
                    else if (tokType === "RPAREN" && parenDepth > 0) parenDepth--;
                    tokens.push(new Token(tokType, ch, lineNum, col, ch));
                    i++;
                    continue;
                }

                if (SINGLE_OPS.has(ch)) {
                    tokens.push(new Token("OP", ch, lineNum, col, ch));
                    i++;
                    continue;
                }

                throw new LexerError(
                    `Unexpected character ${JSON.stringify(ch)}`,
                    lineNum,
                    col,
                    this.lineMap.get(lineNum) ?? text
                );
            }

            if (!lineContinued && parenDepth === 0 && !inBlockComment) {
                if (tokens.length > 0 && tokens[tokens.length - 1].type !== "NEWLINE") {
                    tokens.push(new Token("NEWLINE", "\n", lineNum, text.length + 1, "\n"));
                }
            }
            idx++;
        }

        const lastLn = this.sourceLines.length > 0 ? this.sourceLines[this.sourceLines.length - 1][0] : 1;
        if (tokens.length > 0 && tokens[tokens.length - 1].type !== "NEWLINE") {
            tokens.push(new Token("NEWLINE", "\n", lastLn, 1, "\n"));
        }
        tokens.push(new Token("EOF", "", lastLn, 1, ""));
        return tokens;
    }

    _readString(text, start, quote, lineNum) {
        let i = start + 1;
        let out = "";
        const length = text.length;
        while (i < length) {
            const c = text[i];
            if (c === '\\' && i + 1 < length) {
                const nxt = text[i + 1];
                if (nxt === quote || nxt === '\\') {
                    out += nxt;
                    i += 2;
                    continue;
                }
                out += c + nxt;
                i += 2;
                continue;
            }
            if (c === quote) {
                return { val: out, nextI: i + 1, raw: text.slice(start, i + 1) };
            }
            out += c;
            i++;
        }
        throw new LexerError(
            `Unterminated ${quote} literal`,
            lineNum,
            start + 1,
            this.lineMap.get(lineNum) ?? text
        );
    }

    _readNumberOrHexword(text, start, lineNum, col) {
        const length = text.length;
        const prefix = text.slice(start, start + 2).toLowerCase();

        if (prefix === "0x") {
            let i = start + 2;
            while (i < length && isHexChar(text[i])) i++;
            if (i === start + 2) {
                throw new LexerError("Invalid hexadecimal literal", lineNum, col, this.lineMap.get(lineNum) ?? text);
            }
            if (i < length && (isAlpha(text[i]) || text[i] === '_')) {
                while (i < length && (isAlnum(text[i]) || text[i] === '_')) i++;
                const raw = text.slice(start, i);
                return { tok: new Token("HEX_WORD", raw, lineNum, col, raw), nextI: i };
            }
            const raw = text.slice(start, i);
            return { tok: new Token("HEX_LIT", parseInt(raw, 16), lineNum, col, raw), nextI: i };
        }

        if (prefix === "0b") {
            let i = start + 2;
            while (i < length && (text[i] === '0' || text[i] === '1')) i++;
            if (i > start + 2 && (i === length || (!isAlnum(text[i]) && text[i] !== '_'))) {
                const raw = text.slice(start, i);
                return { tok: new Token("BIN_LIT", parseInt(raw.slice(2), 2), lineNum, col, raw), nextI: i };
            }
        }

        let i = start;
        let hasHexLetter = false;
        let hasNonHexAlnum = false;
        while (i < length && (isAlnum(text[i]) || text[i] === '_')) {
            const c = text[i];
            if (isDigit(c)) {
                // digit
            } else if ((c >= 'a' && c <= 'f') || (c >= 'A' && c <= 'F')) {
                hasHexLetter = true;
            } else {
                hasNonHexAlnum = true;
            }
            i++;
        }

        const raw = text.slice(start, i);
        if (hasNonHexAlnum) {
            return { tok: new Token("IDENT", raw, lineNum, col, raw), nextI: i };
        }
        if (hasHexLetter) {
            return { tok: new Token("HEX_WORD", raw, lineNum, col, raw), nextI: i };
        }
        return { tok: new Token("NUMBER", parseInt(raw, 10), lineNum, col, raw), nextI: i };
    }

    _consumeSpecialBraceBlock(kind, startIdx, atPos) {
        const [, firstText] = this.sourceLines[startIdx];
        const kwLen = 1 + kind.length;
        const bracePos = firstText.indexOf("{", atPos + kwLen);
        if (bracePos === -1) {
            return { newIdx: startIdx, newI: atPos, blockRaw: null };
        }
        const between = firstText.slice(atPos + kwLen, bracePos).trim();
        if (between) {
            return { newIdx: startIdx, newI: atPos, blockRaw: null };
        }

        let depth = 0;
        const collected = [];
        let idx = startIdx;
        let i = bracePos;
        const nLines = this.sourceLines.length;

        while (idx < nLines) {
            const [, txt] = this.sourceLines[idx];
            let segStart = idx === startIdx ? i : 0;
            let j = segStart;
            const tlen = txt.length;
            let inStr = null;
            let escaped = false;
            while (j < tlen) {
                const c = txt[j];
                if (inStr) {
                    if (escaped) escaped = false;
                    else if (c === '\\') escaped = true;
                    else if (c === inStr) inStr = null;
                } else {
                    if (c === '"' || c === "'") inStr = c;
                    else if (c === '#' && kind === "python") break;
                    else if (c === '{') {
                        depth++;
                        if (depth === 1) segStart = j + 1;
                    } else if (c === '}') {
                        depth--;
                        if (depth === 0) {
                            collected.push(txt.slice(segStart, j));
                            return { newIdx: idx, newI: j + 1, blockRaw: collected.join("\n") };
                        }
                    }
                }
                j++;
            }
            if (depth > 0) {
                collected.push(txt.slice(segStart));
            }
            idx++;
        }

        const ln = this.sourceLines[startIdx][0];
        throw new LexerError(
            `Unterminated @${kind} block (missing '}')`,
            ln,
            atPos + 1,
            this.lineMap.get(ln) ?? firstText
        );
    }
}
