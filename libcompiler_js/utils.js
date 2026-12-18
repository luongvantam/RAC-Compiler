
class CompilerError extends Error {
    constructor(message) {
        super(message);
        this.name = "CompilerError";
    }
}

class Diagnostics {
    constructor() {
        this.error_buffer = [];
        this.notes_buffer = [];
    }

    report_error(e, input_file = null, exec_info = null, fatal = true) {
        let info = { ...(exec_info || {}) };
        if (e && e.line && !info.num) info.num = e.line;
        if (e && e.col && !info.col) info.col = e.col;
        if (e && e.source_line && info.raw == null) info.raw = e.source_line;
        let line_num = info.num;
        let col_num = info.col;
        let raw = info.raw;
        let ctx = info.ctx || "";
        let fname = input_file ? input_file.split('/').pop().split('\\').pop() : "SOURCE";

        let err_msg = "";

        if (raw == null) {
            err_msg = `error: ${e.message}\n`;
        } else {
            let caret, locStr;
            if (typeof col_num === 'number' && col_num > 0) {
                caret = " ".repeat(col_num - 1) + "^";
                locStr = `${fname}:${line_num}:${col_num}`;
            } else {
                let leftPadLength = raw.length - raw.trimStart().length;
                caret = " ".repeat(leftPadLength) + "^".repeat(Math.max(1, raw.trim().length));
                locStr = `${fname}:${line_num}`;
            }
            let pfx = " ".repeat(String(line_num).length + 1);
            let arw = " ".repeat(Math.max(1, String(line_num).length - 2));

            err_msg += `error: ${e.message}${ctx ? ` (inside ${ctx})` : ''}\n`;
            err_msg += `${arw}--> ${locStr}\n${pfx}|\n`;
            err_msg += `${line_num} | ${raw.trimEnd()}\n${pfx}| ${caret}\n`;
        }

        if (fatal) {
            this.error_buffer.push(err_msg);
            throw new CompilerError(err_msg); // Throw to halt execution in JS
        } else {
            this.error_buffer.push(err_msg);
            if (this.error_buffer.length >= 50) {
                this.error_buffer.push(`error: Too many errors, aborting.\n`);
                throw new CompilerError("Too many errors");
            }
        }
    }

    check_errors() {
        if (this.error_buffer.length > 0) {
            throw new CompilerError(this.error_buffer.join('\n'));
        }
    }

    note(st) {
        this.notes_buffer.push(String(st));
    }

    get_notes() {
        let res = this.notes_buffer.join('');
        this.notes_buffer = [];
        return res;
    }

    reset() {
        this.error_buffer = [];
        this.notes_buffer = [];
    }
}

const _default_diagnostics = new Diagnostics();

function report_error(e, input_file = null, exec_info = null, fatal = true) {
    _default_diagnostics.report_error(e, input_file, exec_info, fatal);
}

function check_errors() {
    _default_diagnostics.check_errors();
}

function note(st) {
    _default_diagnostics.note(st);
}

function get_notes() {
    return _default_diagnostics.get_notes();
}

let _KEYWORDS = new Set();
let _SUGGESTION_KEYWORDS = [];

function setKeywords(keywordsList) {
    _SUGGESTION_KEYWORDS = keywordsList;
    _KEYWORDS.clear();
    for (let line_to_process of keywordsList) {
        if (!line_to_process.startsWith('"') && !line_to_process.startsWith("'")) {
            line_to_process = line_to_process.toLowerCase();
        }
        if (!line_to_process.endsWith('(') && !line_to_process.endsWith('.')) {
            _KEYWORDS.add(line_to_process);
        }
    }
}

function check_keyword(name) {
    if (_KEYWORDS.has(name)) {
        throw new CompilerError(`Name '${name}' is a reserved keyword`);
    }
}

function canonicalize(st) {
    let parts = st.trim().split(/(".*?")/);
    for (let i = 0; i < parts.length; i++) {
        if (i % 2 === 0) {
            parts[i] = parts[i].replace(/ *([^a-zA-Z0-9_]) */g, '$1');
        }
    }
    return parts.join('');
}

function del_inline_comment(line) {
    let in_quote = null;
    let escaped = false;
    for (let i = 0; i < line.length; i++) {
        let char = line[i];
        if (in_quote) {
            if (escaped) {
                escaped = false;
            } else if (char === '\\') {
                escaped = true;
            } else if (char === in_quote) {
                in_quote = null;
            }
        } else {
            if (char === '"' || char === "'") {
                in_quote = char;
            } else if (char === '#') {
                return line.substring(0, i).trimEnd();
            }
        }
    }
    return line;
}

function getCloseMatches(word, possibilities, n = 1, cutoff = 0.6) {
    function similarity(a, b) {
        if (a === b) return 1;
        if (!a.length || !b.length) return 0;
        const dp = Array.from({ length: a.length + 1 }, () => new Array(b.length + 1).fill(0));
        let matches = 0;
        // LCS-based ratio approximation
        for (let i = 1; i <= a.length; i++) {
            for (let j = 1; j <= b.length; j++) {
                dp[i][j] = a[i - 1] === b[j - 1] ? dp[i - 1][j - 1] + 1 : Math.max(dp[i - 1][j], dp[i][j - 1]);
            }
        }
        matches = dp[a.length][b.length];
        return (2 * matches) / (a.length + b.length);
    }
    return possibilities
        .map(p => ({ p, score: similarity(word, p) }))
        .filter(x => x.score >= cutoff)
        .sort((a, b) => b.score - a.score)
        .slice(0, n)
        .map(x => x.p);
}

export {
    CompilerError,
    report_error,
    check_errors,
    note,
    get_notes,
    setKeywords,
    check_keyword,
    _SUGGESTION_KEYWORDS,
    getCloseMatches,
    canonicalize,
    del_inline_comment,
    _default_diagnostics
};
