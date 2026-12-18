"""Lexical analyzer (Tokenizer) for RAC Interpreter."""

from dataclasses import dataclass
from typing import List, Optional, Tuple
from libcompiler import utils


@dataclass
class Token:
    type: str
    value: object
    line: int
    col: int
    raw: str = ""

    def __repr__(self) -> str:
        return f"Token({self.type}, {self.value!r}, {self.line}:{self.col})"


class LexerError(utils.CompilerError):
    """Raised when the lexer encounters an invalid character or unterminated literal."""

    def __init__(self, message: str, line: int, col: int, source_line: str = ""):
        super().__init__(message)
        self.line = line
        self.col = col
        self.source_line = source_line


_MULTI_OPS = (
    "**", "//", "<<", ">>", "==", "!=", "<=", ">=", "=>",
    "+=", "-=", "*=", "/=", "&=", "|=", "^=",
)
_SINGLE_OPS = set("+-*/%&|^~<>=")
_PUNCT = {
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
    "@": "AT",
}


class Lexer:
    """Converts RAC source code (string or list of lines) into a stream of Tokens."""

    def __init__(self, source_lines: List[Tuple[int, str]]):
        """
        Args:
            source_lines: List of (line_num, raw_line_text) tuples.
        """
        self.source_lines = source_lines
        self.line_map = {ln: txt for ln, txt in source_lines}

    def tokenize(self) -> List[Token]:
        tokens: List[Token] = []
        paren_depth = 0
        in_block_comment = False

        idx = 0
        n_lines = len(self.source_lines)
        while idx < n_lines:
            line_num, text = self.source_lines[idx]
            i = 0
            length = len(text)
            line_continued = False

            while i < length:
                ch = text[i]

                if in_block_comment:
                    end_idx = text.find("*/", i)
                    if end_idx == -1:
                        i = length
                        break
                    in_block_comment = False
                    i = end_idx + 2
                    continue

                if ch in (" ", "\t", "\r", "\n"):
                    i += 1
                    continue

                # Line comment
                if ch == "#":
                    break

                # Block comment start
                if text.startswith("/*", i):
                    end_idx = text.find("*/", i + 2)
                    if end_idx == -1:
                        in_block_comment = True
                        break
                    i = end_idx + 2
                    continue

                # Line continuation backslash
                if ch == "\\" and text[i + 1:].strip() == "":
                    line_continued = True
                    break

                col = i + 1

                # Check @python / @build special blocks
                if ch == "@":
                    rest_after_at = text[i + 1:]
                    m_special = None
                    if rest_after_at.startswith("python") and (
                        len(rest_after_at) == 6 or not (rest_after_at[6].isalnum() or rest_after_at[6] == "_")
                    ):
                        m_special = "python"
                    elif rest_after_at.startswith("build") and (
                        len(rest_after_at) == 5 or not (rest_after_at[5].isalnum() or rest_after_at[5] == "_")
                    ):
                        m_special = "build"

                    if m_special is not None:
                        block_tokens, new_idx, new_i, block_raw = self._consume_special_brace_block(
                            m_special, idx, i
                        )
                        if block_raw is not None:
                            tok_type = "PYTHON_BLOCK" if m_special == "python" else "BUILD_BLOCK"
                            tokens.append(Token(tok_type, block_raw, line_num, col, block_raw))
                            idx = new_idx
                            line_num, text = self.source_lines[idx]
                            length = len(text)
                            i = new_i
                            continue

                # String literal "..."
                if ch == '"':
                    val, new_i, raw = self._read_string(text, i, '"', line_num)
                    tokens.append(Token("STRING", val, line_num, col, raw))
                    i = new_i
                    continue

                # Token literal '...'
                if ch == "'":
                    val, new_i, raw = self._read_string(text, i, "'", line_num)
                    tokens.append(Token("TOKEN_LIT", val, line_num, col, raw))
                    i = new_i
                    continue

                # Numbers: 0x..., 0b..., decimal, or hex-word (e.g. 1e, 0981e, 2840c)
                if ch.isdigit():
                    tok, new_i = self._read_number_or_hexword(text, i, line_num, col)
                    tokens.append(tok)
                    i = new_i
                    continue

                # Identifiers (including $ and _)
                if ch.isalpha() or ch in ("_", "$"):
                    start = i
                    i += 1
                    while i < length and (text[i].isalnum() or text[i] in ("_", "$")):
                        i += 1
                    word = text[start:i]
                    tokens.append(Token("IDENT", word, line_num, col, word))
                    continue

                # Multi-char operators
                matched_op = None
                for op in _MULTI_OPS:
                    if text.startswith(op, i):
                        matched_op = op
                        break
                if matched_op:
                    tok_type = "ARROW" if matched_op == "=>" else "OP"
                    tokens.append(Token(tok_type, matched_op, line_num, col, matched_op))
                    i += len(matched_op)
                    continue

                # Punctuation
                if ch in _PUNCT:
                    tok_type = _PUNCT[ch]
                    if tok_type == "LPAREN":
                        paren_depth += 1
                    elif tok_type == "RPAREN" and paren_depth > 0:
                        paren_depth -= 1
                    tokens.append(Token(tok_type, ch, line_num, col, ch))
                    i += 1
                    continue

                # Single-char operators
                if ch in _SINGLE_OPS:
                    tokens.append(Token("OP", ch, line_num, col, ch))
                    i += 1
                    continue

                raise LexerError(
                    f"Unexpected character {ch!r}",
                    line_num,
                    col,
                    self.line_map.get(line_num, text),
                )

            if not line_continued and paren_depth == 0 and not in_block_comment:
                if tokens and tokens[-1].type != "NEWLINE":
                    tokens.append(Token("NEWLINE", "\n", line_num, len(text) + 1, "\n"))

            idx += 1

        if tokens and tokens[-1].type != "NEWLINE":
            last_ln = self.source_lines[-1][0] if self.source_lines else 1
            tokens.append(Token("NEWLINE", "\n", last_ln, 1, "\n"))
        last_ln = self.source_lines[-1][0] if self.source_lines else 1
        tokens.append(Token("EOF", "", last_ln, 1, ""))
        return tokens

    def _read_string(self, text: str, start: int, quote: str, line_num: int) -> Tuple[str, int, str]:
        i = start + 1
        chars: List[str] = []
        length = len(text)
        while i < length:
            c = text[i]
            if c == "\\" and i + 1 < length:
                nxt = text[i + 1]
                if nxt == quote or nxt == "\\":
                    chars.append(nxt)
                    i += 2
                    continue
                chars.append(c)
                chars.append(nxt)
                i += 2
                continue
            if c == quote:
                raw = text[start : i + 1]
                return "".join(chars), i + 1, raw
            chars.append(c)
            i += 1
        raise LexerError(
            f"Unterminated {quote} literal",
            line_num,
            start + 1,
            self.line_map.get(line_num, text),
        )

    def _read_number_or_hexword(self, text: str, start: int, line_num: int, col: int) -> Tuple[Token, int]:
        length = len(text)
        # 0x... hex literal
        if text[start : start + 2].lower() == "0x":
            i = start + 2
            while i < length and text[i] in "0123456789abcdefABCDEF":
                i += 1
            if i == start + 2:
                raise LexerError(
                    "Invalid hexadecimal literal",
                    line_num,
                    col,
                    self.line_map.get(line_num, text),
                )
            if i < length and (text[i].isalpha() or text[i] == "_"):
                while i < length and (text[i].isalnum() or text[i] == "_"):
                    i += 1
                raw = text[start:i]
                return Token("HEX_WORD", raw, line_num, col, raw), i
            raw = text[start:i]
            return Token("HEX_LIT", int(raw, 16), line_num, col, raw), i

        # 0b... binary literal (only if followed solely by [01]+ and no non-binary hex/alnum suffix;
        # otherwise e.g. `0b` in `hex 0a 0b` is a HEX_WORD)
        if text[start : start + 2].lower() == "0b":
            i = start + 2
            while i < length and text[i] in "01":
                i += 1
            if i > start + 2 and (i == length or not (text[i].isalnum() or text[i] == "_")):
                raw = text[start:i]
                return Token("BIN_LIT", int(raw, 2), line_num, col, raw), i

        # Pure digits or digits+hex letters (like 1E, 0981E, 2840C, or gadget tokens like 2048_foo)
        i = start
        has_hex_letter = False
        has_non_hex_alnum = False
        while i < length and (text[i].isalnum() or text[i] == "_"):
            c = text[i]
            if c.isdigit():
                pass
            elif c in "abcdefABCDEF":
                has_hex_letter = True
            else:
                has_non_hex_alnum = True
            i += 1

        raw = text[start:i]
        if has_non_hex_alnum:
            return Token("IDENT", raw, line_num, col, raw), i
        if has_hex_letter:
            return Token("HEX_WORD", raw, line_num, col, raw), i
        return Token("NUMBER", int(raw), line_num, col, raw), i

    def _consume_special_brace_block(
        self, kind: str, start_idx: int, at_pos: int
    ) -> Tuple[Optional[str], int, int, Optional[str]]:
        """Reads `@python { ... }` or `@build { ... }` preserving inner raw text."""
        _, first_text = self.source_lines[start_idx]
        kw_len = 1 + len(kind)  # '@python' or '@build'
        brace_pos = first_text.find("{", at_pos + kw_len)
        if brace_pos == -1:
            # Could be single-line `@build ...; ...` without braces
            return None, start_idx, at_pos, None
        # Only whitespace allowed between @python/@build and '{'
        between = first_text[at_pos + kw_len : brace_pos].strip()
        if between:
            return None, start_idx, at_pos, None

        depth = 0
        collected: List[str] = []
        idx = start_idx
        i = brace_pos
        n_lines = len(self.source_lines)

        while idx < n_lines:
            _, txt = self.source_lines[idx]
            seg_start = i if idx == start_idx else 0
            j = seg_start
            tlen = len(txt)
            in_str: Optional[str] = None
            escaped = False
            while j < tlen:
                c = txt[j]
                if in_str:
                    if escaped:
                        escaped = False
                    elif c == "\\":
                        escaped = True
                    elif c == in_str:
                        in_str = None
                else:
                    if c in ('"', "'"):
                        in_str = c
                    elif c == "#" and kind == "python":
                        # inside python block, braces in comments shouldn't affect depth
                        break
                    elif c == "{":
                        depth += 1
                        if depth == 1:
                            seg_start = j + 1
                    elif c == "}":
                        depth -= 1
                        if depth == 0:
                            collected.append(txt[seg_start:j])
                            return kind, idx, j + 1, "\n".join(collected)
                j += 1
            if depth > 0:
                collected.append(txt[seg_start:])
            idx += 1

        ln = self.source_lines[start_idx][0]
        raise LexerError(
            f"Unterminated @{kind} block (missing '}}')",
            ln,
            at_pos + 1,
            self.line_map.get(ln, first_text),
        )
