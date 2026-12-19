/**
 * 2-Pass Tree-Walking AST Interpreter for RAC (JS).
 */

import * as ast from './ast_nodes.js';
import * as utils from './utils.js';
import { sizeofRegister } from './context.js';
import { Lexer } from './lexer.js';
import { Parser } from './parser.js';

function intToLittleEndianBytes(val, nBytes) {
    let v = BigInt(Math.trunc(val));
    const mask = (1n << BigInt(nBytes * 8)) - 1n;
    v = v & mask;
    const out = [];
    for (let i = 0; i < nBytes; i++) {
        out.push(Number(v & 0xFFn));
        v >>= 8n;
    }
    return out;
}

function minByteWidth(val) {
    const v = Math.trunc(val);
    if (v < 0) {
        let n = 1;
        while (v < -Math.pow(2, n * 8 - 1)) n++;
        return n;
    }
    let n = 1;
    while (v >= Math.pow(2, n * 8)) n++;
    return n;
}

const MAX_EXPAND_BYTES = 1000;
const MAX_OUTPUT_BYTES = 65536;
const MAX_STEPS = 50000;
const MAX_CALL_DEPTH = 64;
const MAX_SHIFT = 64;
const MAX_EXPONENT = 64;

export class ResourceLimitError extends utils.CompilerError {
    constructor(message) {
        super(message);
        this.name = "ResourceLimitError";
    }
}

export class Interpreter {
    constructor(ctx, loaderCompat = null) {
        this.ctx = ctx;
        this.loaderCompat = loaderCompat;
        this.knownSectionLabels = new Set();
        this.localScopes = [];
        this._steps = 0;
        this._depth = 0;
    }

    _setExecInfo(node, ctxLabel = "") {
        const ln = node && node.line ? node.line : 0;
        const col = node && node.col ? node.col : 0;
        const raw = this.ctx.sourceLines.get(ln) ?? null;
        this.ctx.current_exec_info = {
            line: raw ? raw.trim() : "",
            raw,
            num: ln || "?",
            col,
            ctx: ctxLabel,
        };
        if (this.loaderCompat && this.loaderCompat.set_state) {
            this.loaderCompat.set_state('current_exec_info', this.ctx.current_exec_info);
        }
    }

    _collectSectionLabels(stmts) {
        const found = new Set();
        for (const s of stmts) {
            if (s instanceof ast.LabelStmt) found.add(s.name);
            else if (s instanceof ast.RepeatStmt) {
                for (const l of this._collectSectionLabels(s.body)) found.add(l);
            } else if (s instanceof ast.ListStmt) {
                for (const l of this._collectSectionLabels(s.items)) found.add(l);
            }
        }
        return found;
    }

    runSection(stmts, overflowInitialSp) {
        this.ctx.resetSectionState();
        this.knownSectionLabels = this._collectSectionLabels(stmts);
        this._steps = 0;
        this._depth = 0;
        if (this.loaderCompat) this.ctx.syncToLoader(this.loaderCompat);

        for (const stmt of stmts) {
            this._setExecInfo(stmt);
            try {
                this.execStmt(stmt);
            } catch (e) {
                if (e instanceof ResourceLimitError) {
                    utils.report_error(e, this.ctx.inputFile, this.ctx.current_exec_info, true);
                }
                utils.report_error(e, this.ctx.inputFile, this.ctx.current_exec_info, false);
            }
        }

        try {
            const homeDeps = this._resolveDeferredEvals();
            this._finishMath();
            this._configureMemoryLayout(overflowInitialSp, [], homeDeps);
        } catch (e) {
            utils.report_error(e, this.ctx.inputFile, this.ctx.current_exec_info, true);
        }

        if (this.ctx.is_pass1 || (this.ctx.home === this.ctx.home + this.ctx.result.length && this.ctx.current_section_name === null)) {
            return [null, null];
        }
        return [this.ctx.home, this.ctx.result];
    }

    _checkLimits() {
        this._steps++;
        if (this._steps > MAX_STEPS) {
            throw new ResourceLimitError(`Execution exceeded maximum step limit (${MAX_STEPS})`);
        }
        if (this.ctx.result.length > MAX_OUTPUT_BYTES) {
            throw new ResourceLimitError(`Output exceeded maximum size limit (${MAX_OUTPUT_BYTES} bytes)`);
        }
    }

    _enterDepth() {
        this._depth++;
        if (this._depth > MAX_CALL_DEPTH) {
            throw new ResourceLimitError(`Maximum recursion/expansion depth exceeded (${MAX_CALL_DEPTH})`);
        }
    }

    execStmt(node) {
        this._checkLimits();
        if (node instanceof ast.BuildStmt) return;
        if (node instanceof ast.SectionStmt) {
            this.ctx.current_section_name = node.name;
            if (node.alias) this.ctx.aliases[node.alias] = node.name;
            if (node.orgExpr !== null) this.execStmt(new ast.OrgStmt(node.line, node.col, node.orgExpr));
            if (node.backupExpr !== null) this.execStmt(new ast.BackupStmt(node.line, node.col, node.backupExpr));
            return;
        }
        if (node instanceof ast.OrgStmt) {
            const val = Math.trunc(this.evalExpr(node.expr));
            const newHome = val - this.ctx.result.length;
            if (this.ctx.home !== null && this.ctx.home !== newHome) {
                throw new utils.CompilerError("Inconsistent value of home");
            }
            this.ctx.home = newHome;
            return;
        }
        if (node instanceof ast.BackupStmt) {
            this.ctx.backup_address = Math.trunc(this.evalExpr(node.expr));
            return;
        }
        if (node instanceof ast.LabelStmt) return this._execLabel(node);
        if (node instanceof ast.HexStmt) {
            this.ctx.result.push(...node.dataBytes);
            return;
        }
        if (node instanceof ast.StringStmt) return this._execStringStmt(node);
        if (node instanceof ast.TokenLiteralStmt) return this._execTokenLiteral(node);
        if (node instanceof ast.StrStmt) return this._execStrStmt(node);
        if (node instanceof ast.DataLabelStmt) return this._emitIntHex(this.ctx.datalabels[node.name]);
        if (node instanceof ast.GadgetStmt) return this._callGadget(node.name);
        if (node instanceof ast.CallStmt) return this._execCallStmt(node);
        if (node instanceof ast.GotoStmt) return this._execGotoStmt(node);
        if (node instanceof ast.DefGadgetStmt) return this._execDefGadget(node);
        if (node instanceof ast.MacroDefStmt) return this._execMacroDef(node);
        if (node instanceof ast.AliasStmt) {
            this.ctx.aliases[node.alias] = node.target;
            return;
        }
        if (node instanceof ast.FuncDefStmt) {
            this.ctx.defined_functions[node.name] = node;
            return;
        }
        if (node instanceof ast.RepeatStmt) return this._execRepeat(node);
        if (node instanceof ast.FillStmt) return this._execFill(node);
        if (node instanceof ast.AlignStmt) return this._execAlign(node);
        if (node instanceof ast.PadStmt) return this._execPad(node);
        if (node instanceof ast.ListStmt) {
            for (const item of node.items) {
                this._setExecInfo(item);
                this.execStmt(item);
            }
            return;
        }
        if (node instanceof ast.PythonBlockStmt) {
            if (!this.ctx.is_pass1) {
                utils.note("[WARN] @python block ignored in JavaScript mode\n");
            }
            return;
        }
        if (node instanceof ast.VarAssignStmt) return this._execVarAssign(node);
        if (node instanceof ast.RegAssignStmt) return this._execRegAssign(node);
        if (node instanceof ast.AdrOfStmt) return this._execAdrOf(node);
        if (node instanceof ast.AdrArithStmt) {
            return this._execExprStmt(new ast.ExprStmt(node.line, node.col, node.expr, true));
        }
        if (node instanceof ast.CustomSyntaxStmt) {
            node.handler(this, node.payload);
            return;
        }
        if (node instanceof ast.UsingStmt) {
            if (node.mode !== null) this.ctx.number_base = node.mode;
            if (node.alias && node.target) this.ctx.aliases[node.alias] = node.target;
            return;
        }
        if (node instanceof ast.ExprStmt) return this._execExprStmt(node);
        throw new utils.CompilerError(`Unsupported AST statement: ${node.constructor.name}`);
    }

    _execLabel(node) {
        if (node.atExpr !== null) {
            const address = Math.trunc(this.evalExpr(node.atExpr));
            if (node.name in this.ctx.labels) {
                throw new utils.CompilerError(`Duplicate label: ${node.name}`);
            }
            this.ctx.global_labels[node.name] = address;
            if (this.ctx.is_pass1) {
                this.ctx.label_sections[node.name] = this.ctx.current_section_name;
            } else {
                utils.note(`Label ${node.name} is at address 0x${address.toString(16)}\n`);
            }
            return;
        }
        if (node.name in this.ctx.labels) {
            throw new utils.CompilerError(`Duplicate label: ${node.name}`);
        }
        this.ctx.labels[node.name] = this.ctx.result.length;
    }

    _appendChars(content) {
        const mapped = content.replace(/\s/g, "~");
        for (const c of mapped) {
            const hx = this.ctx.char_to_hex[c];
            if (hx === undefined) {
                throw new utils.CompilerError(`Character '${c}' not found in char_to_hex`);
            }
            if (hx.length === 2) {
                this.ctx.result.push(parseInt(hx, 16));
            } else {
                this.ctx.result.push(parseInt(hx.slice(0, 2), 16), parseInt(hx.slice(2), 16));
            }
        }
    }

    _execStringStmt(node) {
        for (const part of node.parts) {
            if (typeof part === "string") {
                this._appendChars(part);
            } else {
                this._execExprStmt(new ast.ExprStmt(part.line, part.col, part, true));
            }
        }
    }

    _execTokenLiteral(node) {
        const content = node.content.replace(/ /g, "").toLowerCase();
        let i = 0;
        while (i < content.length) {
            let matched = false;
            for (const tok of this.ctx.sorted_tokens) {
                if (content.startsWith(tok.toLowerCase(), i)) {
                    const hx = this.ctx.token_to_hex[tok];
                    if (hx.length === 2) this.ctx.result.push(parseInt(hx, 16));
                    else this.ctx.result.push(parseInt(hx.slice(0, 2), 16), parseInt(hx.slice(2), 16));
                    i += tok.length;
                    matched = true;
                    break;
                }
            }
            if (!matched) {
                const hx = this.ctx.token_to_hex[content[i]];
                if (!hx) throw new utils.CompilerError(`Unknown token: ${content[i]}`);
                if (hx.length === 2) this.ctx.result.push(parseInt(hx, 16));
                else this.ctx.result.push(parseInt(hx.slice(0, 2), 16), parseInt(hx.slice(2), 16));
                i++;
            }
        }
    }

    _execStrStmt(node) {
        if (node.varName !== null && node.text !== null) {
            this.ctx.vars_dict[node.varName] = node.text;
            return;
        }
        const val = node.text !== null ? node.text : String(this._lookupVar(node.varName || "", ""));
        this._appendChars(val);
    }

    _emitIntHex(val, minBytes = 1) {
        const nBytes = Math.max(minBytes, minByteWidth(val));
        this.ctx.result.push(...intToLittleEndianBytes(val, nBytes));
    }

    _emitFixedAddr32(adr) {
        let offset = 0;
        if (!this.ctx.gadgetsOffsetApplied) {
            let irange = "input_range" in this.ctx.datalabels
                ? this.ctx.datalabels["input_range"]
                : this.ctx.datalabels["input_area"];
            if (irange !== undefined) {
                offset = (this.ctx.home && irange <= this.ctx.home && this.ctx.home < irange + 0xC8) ? 0x30300000 : 0;
            } else {
                offset = 0x30300000;
            }
        }
        const val = adr + offset;
        this.ctx.result.push(...intToLittleEndianBytes(val, 4));
    }

    _callGadget(cmd) {
        const cmdKey = (this.ctx.aliases[cmd] || cmd).toLowerCase();
        if (!(cmdKey in this.ctx.commands)) {
            const matches = utils.getCloseMatches(cmdKey, Object.keys(this.ctx.commands), 1, 0.6);
            if (matches.length) {
                throw new utils.CompilerError(`Call target not found: ${cmdKey}. Did you mean ${matches[0]}?`);
            }
            throw new utils.CompilerError(`Call target not found: ${cmdKey}`);
        }
        const [adr, tags] = this.ctx.commands[cmdKey];
        for (const tag of tags) {
            if (tag.startsWith("warning") && !this.ctx.is_pass1) {
                utils.note(tag + "\n");
            }
        }
        this._emitFixedAddr32(adr);
    }

    _execCallStmt(node) {
        if (node.isHexAddr) this._emitFixedAddr32(node.addrVal);
        else this._callGadget(node.target);
    }

    _execGotoStmt(node) {
        const adrMinus2 = new ast.BinaryOp(
            node.line, node.col, "-",
            new ast.CallExpr(node.line, node.col, new ast.Ident(node.line, node.col, "adr"), [
                new ast.StringLit(node.line, node.col, node.label),
            ]),
            new ast.NumberLit(node.line, node.col, 2)
        );
        this._execRegAssign(
            new ast.RegAssignStmt(node.line, node.col, node.reg, [
                new ast.ExprStmt(node.line, node.col, adrMinus2, true),
            ])
        );
        const popReg = node.reg === "er6" ? "er8" : node.reg;
        this._callGadget(`sp=${node.reg},pop ${popReg}`);
    }

    _execDefGadget(node) {
        if (node.cmd.startsWith("0x") || node.cmd.startsWith("call") || node.cmd.startsWith("goto")) {
            throw new utils.CompilerError(`Command starts with disallowed ${node.cmd}`);
        }
        if (node.cmd.endsWith(":") || node.cmd.includes(";")) {
            throw new utils.CompilerError(`Invalid command syntax in inline def`);
        }
        if (node.cmd in this.ctx.commands) {
            const existing = this.ctx.commands[node.cmd];
            if (existing[0] === node.addr && JSON.stringify(existing[1]) === JSON.stringify(node.tags)) return;
            throw new utils.CompilerError(`Command ${node.cmd} appears twice in inline def`);
        }
        this.ctx.commands[node.cmd] = [node.addr, node.tags];
        if (!this.ctx.is_pass1) {
            utils.note(`Gadget ${node.cmd} is ${node.addr.toString(16)}\n`);
        }
    }

    _execMacroDef(node) {
        const pat = node.pattern;
        const canonicalPat = utils.canonicalize(pat);
        const converted = canonicalPat
            .replace(/[-\/\\^$*+?.()|[\]{}]/g, "\\$&")
            .replace(/\\</g, "(?<")
            .replace(/</g, "(?<")
            .replace(/\\>/g, ">.+?)")
            .replace(/>/g, ">.+?)");
        const keyword = pat.split("<", 1)[0].trim();
        const mKw = keyword.match(/^([a-zA-Z_]\w*)/);
        const macroKeyword = utils.canonicalize(mKw ? mKw[1] : keyword.replace(/\(+$/, "").trim()).toLowerCase();
        this.ctx.dynamic_macros.push({
            pattern: pat,
            keyword: macroKeyword,
            compiledPattern: new RegExp(converted, "i"),
            output: node.bodyLines,
        });
        this.ctx.dynamic_macros.sort((a, b) => b.pattern.length - a.pattern.length);
    }

    _execRepeat(node) {
        const count = Math.trunc(this.evalExpr(node.countExpr));
        if (count < 0 || count > MAX_EXPAND_BYTES) {
            throw new utils.CompilerError(`Repeat expanded too large (${count} > ${MAX_EXPAND_BYTES})`);
        }
        const initialLen = this.ctx.result.length;
        for (let i = 0; i < count; i++) {
            this._checkLimits();
            for (const s of node.body) {
                this._setExecInfo(s);
                this.execStmt(s);
            }
            if (this.ctx.result.length - initialLen > MAX_EXPAND_BYTES) {
                throw new utils.CompilerError(`Repeat expanded too large (${this.ctx.result.length - initialLen} > ${MAX_EXPAND_BYTES})`);
            }
        }
    }

    _doFill(count, value) {
        if (count < 0) {
            if (this.ctx.is_pass1) count = 0;
            else throw new utils.CompilerError(`Padding count cannot be negative: ${count}`);
        }
        if (count === 0) return;
        let h = Math.trunc(value).toString(16);
        if (h.length % 2) h = "0" + h;
        const byteSeq = intToLittleEndianBytes(parseInt(h, 16), h.length / 2);
        const totalBytes = byteSeq.length * count;
        if (totalBytes > MAX_EXPAND_BYTES) {
            throw new utils.CompilerError(`Padding/fill expanded too large (${totalBytes} > ${MAX_EXPAND_BYTES})`);
        }
        for (let i = 0; i < count; i++) {
            this.ctx.result.push(...byteSeq);
        }
    }

    _execFill(node) {
        const count = Math.trunc(this.evalExpr(node.countExpr, { allowPass1Zero: true }));
        const value = node.valueExpr !== null ? Math.trunc(this.evalExpr(node.valueExpr, { allowPass1Zero: true })) : 0;
        this._doFill(count, value);
    }

    _execAlign(node) {
        const size = Math.trunc(this.evalExpr(node.sizeExpr, { allowPass1Zero: true }));
        const value = node.valueExpr !== null ? Math.trunc(this.evalExpr(node.valueExpr, { allowPass1Zero: true })) : 0;
        if (size <= 0) throw new utils.CompilerError(`Align size must be positive: ${size}`);
        const currentAddr = (this.ctx.home || 0) + this.ctx.result.length;
        const count = (size - (currentAddr % size)) % size;
        this._doFill(count, value);
    }

    _execPad(node) {
        const target = Math.trunc(this.evalExpr(node.targetExpr, { allowPass1Zero: true }));
        const value = node.valueExpr !== null ? Math.trunc(this.evalExpr(node.valueExpr, { allowPass1Zero: true })) : 0;
        let count;
        if (node.isAbs) {
            if (this.ctx.home === null) throw new utils.CompilerError("pad_abs requires section origin");
            count = target - (this.ctx.home + this.ctx.result.length);
        } else {
            count = target - this.ctx.result.length;
        }
        this._doFill(count, value);
    }

    _execVarAssign(node) {
        const aliasTarget = this.ctx.aliases[node.name];
        if (aliasTarget && /^(?:ea|lr|(?:r|er|xr|qr)\d+)$/i.test(aliasTarget)) {
            const rhsItems = node.isListBlock
                ? node.listStmts
                : (node.valueExpr !== null
                    ? [new ast.ExprStmt(node.line, node.col, node.valueExpr)]
                    : this._parseInlineStmts(node.rawValue, node.line));
            return this._execRegAssign(new ast.RegAssignStmt(node.line, node.col, aliasTarget.toLowerCase(), rhsItems));
        }

        if (node.isListBlock) {
            this.ctx.vars_dict[node.name] = node.listStmts;
            if (!this.ctx.is_pass1) utils.note(`Variable '${node.name}' set to ${node.rawValue}\n`);
            return;
        }

        if (node.valueExpr !== null) {
            if (!this._dependsOnAddresses(node.valueExpr)) {
                try {
                    const val = this.evalExpr(node.valueExpr);
                    this.ctx.vars_dict[node.name] = val;
                    if (!this.ctx.is_pass1) utils.note(`Variable '${node.name}' set to ${val}\n`);
                    return;
                } catch (_) {
                    // Fallback to rawValue for legacy `var a = True`
                }
            } else {
                this.ctx.vars_dict[node.name] = node.valueExpr;
                if (!this.ctx.is_pass1) utils.note(`Variable '${node.name}' set to ${node.rawValue}\n`);
                return;
            }
        }

        this.ctx.vars_dict[node.name] = node.rawValue;
        if (!this.ctx.is_pass1) utils.note(`Variable '${node.name}' set to ${node.rawValue}\n`);
    }

    _execRegAssign(node) {
        const reg = (this.ctx.aliases[node.reg] || node.reg).toLowerCase();
        this._callGadget(`pop ${reg}`);
        const l1 = this.ctx.result.length;
        const regSize = sizeofRegister(reg);
        const isShortR = /^r\d+\b/i.test(reg);
        const targetBytes = isShortR ? 1 : regSize;
        const isSingleExpr =
            node.items.length === 1 &&
            node.items[0] instanceof ast.ExprStmt &&
            !(node.items[0].expr instanceof ast.NumberLit);

        for (const item of node.items) {
            if (isSingleExpr && item instanceof ast.ExprStmt) {
                this._execExprStmt(item, targetBytes);
            } else {
                this.execStmt(item);
            }
        }
        const written = this.ctx.result.length - l1;
        const valid = isShortR ? (written === 1 || written === 2) : (written === regSize);
        if (!valid) {
            const rawLine = this.ctx.sourceLines.get(node.line) || `${reg} = ...`;
            throw new utils.CompilerError(`Line '${rawLine.trim()}' source/dest size mismatch`);
        }
    }

    _execAdrOf(node) {
        const lblArg = new ast.StringLit(node.line, node.col, node.label);
        const args = [lblArg];
        if (node.offsetExpr !== null || node.baseExpr !== null) {
            args.push(node.offsetExpr || new ast.NumberLit(node.line, node.col, 0));
        }
        if (node.baseExpr !== null) {
            args.push(node.baseExpr);
        }
        const call = new ast.CallExpr(node.line, node.col, new ast.Ident(node.line, node.col, "adr"), args);
        if (args.length === 1) this._deferExpr(call, 2);
        else this._deferExpr(call, this._estimateExprBytes(call));
    }

    _execExprStmt(node, targetRegBytes = null) {
        let expr = node.expr;

        if (node.rawExprStr && this._tryRunMacro(node.rawExprStr, node.line)) {
            return;
        }

        while (
            expr instanceof ast.CallExpr &&
            expr.func instanceof ast.Ident &&
            (expr.func.name === "eval" || expr.func.name === "calc") &&
            expr.args.length === 1
        ) {
            expr = expr.args[0];
        }

        if (expr instanceof ast.CallExpr && expr.func instanceof ast.Ident) {
            const fname = expr.func.name;
            if (fname in this.ctx.defined_functions) {
                return this._invokeUserFunc(fname, expr.args, expr.rawArgs || [], node.line, targetRegBytes);
            }
        }

        if (expr instanceof ast.Ident) {
            if (expr.name === "pr_length") {
                this.ctx.sizeof_cmds.push([this.ctx.result.length, this.ctx.current_section_name, this.ctx.current_exec_info]);
                this.ctx.result.push(0, 0);
                return;
            }
            if (expr.name in this.ctx.aliases) {
                return this._execInlineSource(this.ctx.aliases[expr.name], node.line);
            }
            if (expr.name in this.ctx.commands) {
                return this._callGadget(expr.name);
            }
            if (this._hasVar(expr.name)) {
                return this._emitVarValue(this._lookupVar(expr.name), node.line, targetRegBytes);
            }
            if (expr.name in this.ctx.datalabels) {
                return this._emitIntHex(this.ctx.datalabels[expr.name]);
            }
        }

        if (expr instanceof ast.AttrExpr && expr.obj instanceof ast.Ident && expr.obj.name === "dist") {
            const secKey = this.ctx.aliases[expr.attr] || expr.attr;
            this.ctx.dist_cmds.push([this.ctx.result.length, secKey, this.ctx.current_exec_info]);
            this.ctx.result.push(0, 0);
            return;
        }

        if (expr instanceof ast.CallExpr && expr.func instanceof ast.Ident) {
            const fn = expr.func.name;
            if (fn === "sizeof") {
                this.ctx.sizeof_cmds.push([this.ctx.result.length, this._extractSecArg(expr), this.ctx.current_exec_info]);
                this.ctx.result.push(0, 0);
                return;
            }
            if (fn === "pr_org") {
                this.ctx.pr_org_cmds.push([this.ctx.result.length, this._extractSecArg(expr), this.ctx.current_exec_info]);
                this.ctx.result.push(0, 0);
                return;
            }
            if (fn === "pr_backup") {
                this.ctx.pr_backup_cmds.push([this.ctx.result.length, this._extractSecArg(expr), this.ctx.current_exec_info]);
                this.ctx.result.push(0, 0);
                return;
            }
            if (fn === "adr" && expr.args.length === 1) {
                this._deferExpr(expr, 2);
                return;
            }
        }

        if (
            (expr instanceof ast.SubscriptExpr || expr instanceof ast.SliceExpr) &&
            expr.value instanceof ast.CallExpr &&
            expr.value.func instanceof ast.Ident &&
            expr.value.func.name in this.ctx.defined_functions &&
            this.ctx.defined_functions[expr.value.func.name].returnExpr === null
        ) {
            if (expr instanceof ast.SliceExpr) this._execSliceFuncStmt(expr, targetRegBytes);
            else this._execSubscriptFuncStmt(expr, targetRegBytes);
            return;
        }

        if (
            expr instanceof ast.SubscriptExpr &&
            (
                this._dependsOnAddresses(expr) ||
                (
                    expr.value instanceof ast.CallExpr &&
                    expr.value.func instanceof ast.Ident &&
                    expr.value.func.name === "adr"
                )
            )
        ) {
            const maxBytes = targetRegBytes !== null ? targetRegBytes : 1;
            this._deferExpr(expr, maxBytes);
            return;
        }

        if (expr instanceof ast.SliceExpr && this._dependsOnAddresses(expr)) {
            const maxBytes = targetRegBytes !== null ? targetRegBytes : this._estimateSliceBytes(expr);
            this._deferExpr(expr, maxBytes);
            return;
        }

        if (this._dependsOnAddresses(expr)) {
            const maxBytes = targetRegBytes !== null ? targetRegBytes : this._estimateExprBytes(expr);
            this._deferExpr(expr, maxBytes);
            return;
        }

        if ((expr instanceof ast.SubscriptExpr || expr instanceof ast.SliceExpr) && expr.value instanceof ast.Ident && this._hasVar(expr.value.name)) {
            const rawVal = this._lookupVar(expr.value.name);
            if (Array.isArray(rawVal) && rawVal.length && rawVal.every(x => x instanceof ast.ASTNode)) {
                if (expr instanceof ast.SliceExpr) {
                    const s = expr.start !== null ? Math.trunc(this.evalExpr(expr.start)) : null;
                    const e = expr.end !== null ? Math.trunc(this.evalExpr(expr.end)) : null;
                    const st = expr.step !== null ? Math.trunc(this.evalExpr(expr.step)) : null;
                    for (const i of _pySliceIndices(s, e, st, rawVal.length)) {
                        this.execStmt(rawVal[i]);
                    }
                    return;
                }
                const idx = Math.trunc(this.evalExpr(expr.index));
                const rIdx = idx < 0 ? rawVal.length + idx : idx;
                if (rIdx >= 0 && rIdx < rawVal.length) {
                    this.execStmt(rawVal[rIdx]);
                    return;
                }
                throw new utils.CompilerError(`Index ${idx} out of range for list '${expr.value.name}' (length ${rawVal.length})`);
            }
            if (typeof rawVal === "string") {
                if (expr instanceof ast.SliceExpr) {
                    const s = expr.start !== null ? Math.trunc(this.evalExpr(expr.start)) : null;
                    const e = expr.end !== null ? Math.trunc(this.evalExpr(expr.end)) : null;
                    const st = expr.step !== null ? Math.trunc(this.evalExpr(expr.step)) : null;
                    if (rawVal.includes(";")) {
                        const items = rawVal.split(";").map(x => x.trim()).filter(Boolean);
                        for (const idx of _pySliceIndices(s, e, st, items.length)) {
                            this._execInlineSource(items[idx], node.line);
                        }
                        return;
                    }
                    if (rawVal.startsWith('"') && rawVal.endsWith('"')) {
                        const inner = rawVal.slice(1, -1);
                        for (const idx of _pySliceIndices(s, e, st, inner.length)) {
                            this._appendChars(inner[idx]);
                        }
                        return;
                    }
                    if (!/^[+-]?(?:0[xX][0-9a-fA-F]+|0[bB][01]+|0[oO][0-7]+|\d+)$/.test(rawVal.trim())) {
                        for (const idx of _pySliceIndices(s, e, st, rawVal.length)) {
                            this._appendChars(rawVal[idx]);
                        }
                        return;
                    }
                } else {
                    const idx = Math.trunc(this.evalExpr(expr.index));
                    if (rawVal.includes(";")) {
                        const items = rawVal.split(";").map(x => x.trim()).filter(Boolean);
                        if (idx >= 0 && idx < items.length) this._execInlineSource(items[idx], node.line);
                        return;
                    }
                    if (rawVal.startsWith('"') && rawVal.endsWith('"')) {
                        const inner = rawVal.slice(1, -1);
                        if (idx >= 0 && idx < inner.length) this._appendChars(inner[idx]);
                        return;
                    }
                    if (!/^[+-]?(?:0[xX][0-9a-fA-F]+|0[bB][01]+|0[oO][0-7]+|\d+)$/.test(rawVal.trim())) {
                        if (idx >= 0 && idx < rawVal.length) {
                            this._appendChars(rawVal[idx]);
                            return;
                        }
                        throw new utils.CompilerError(`Index ${idx} out of range for string '${expr.value.name}' (length ${rawVal.length})`);
                    }
                }
            }
        }

        if (expr instanceof ast.Ident && !this._hasVar(expr.name) && !(expr.name in this.ctx.labels) && !(expr.name in this.ctx.global_labels)) {
            this._raiseUnrecognized(expr.name);
        }

        const val = this.evalExpr(expr);
        if (Array.isArray(val)) {
            for (const item of val) {
                if (typeof item === "number") this._emitIntHex(item, 1);
                else if (typeof item === "string") this._appendChars(item);
                else throw new utils.CompilerError(`Unsupported eval type: ${typeof item}`);
            }
        } else if (typeof val === "number") {
            let minB = targetRegBytes;
            if (minB === null) {
                let inner = expr;
                while (
                    inner instanceof ast.CallExpr &&
                    inner.func instanceof ast.Ident &&
                    (inner.func.name === "eval" || inner.func.name === "calc") &&
                    inner.args.length === 1
                ) {
                    inner = inner.args[0];
                }
                if (inner instanceof ast.BinaryOp && (inner.op === "+" || inner.op === "-")) {
                    const opW = this._exprByteWidth(inner);
                    minB = opW !== null ? opW : 1;
                } else {
                    minB = 1;
                }
            }
            this._emitIntHex(val, minB);
        } else if (typeof val === "string") {
            this._appendChars(val);
        } else {
            throw new utils.CompilerError(`Unsupported eval type: ${typeof val}`);
        }
    }

    _emitVarValue(val, lineNum, targetRegBytes = null) {
        if (val instanceof ast.ASTNode) {
            return this._execExprStmt(new ast.ExprStmt(lineNum, 1, val), targetRegBytes);
        }
        if (Array.isArray(val)) {
            for (const stmt of val) {
                this._setExecInfo(stmt);
                this.execStmt(stmt);
            }
            return;
        }
        if (typeof val === "number") {
            return this._emitIntHex(val, targetRegBytes || 1);
        }
        if (typeof val === "string") {
            return this._execInlineSource(val, lineNum);
        }
        throw new utils.CompilerError(`Unsupported variable type: ${typeof val}`);
    }

    _parseInlineStmts(text, lineNum) {
        const toks = new Lexer([[lineNum, text]]).tokenize();
        const p = new Parser(toks, {
            commands: this.ctx.commands,
            datalabels: this.ctx.datalabels,
            sourceLines: new Map([[lineNum, text]]),
        });
        return p.parseProgram().statements;
    }

    _execInlineSource(text, lineNum) {
        this._enterDepth();
        try {
            for (const stmt of this._parseInlineStmts(text, lineNum)) {
                this.execStmt(stmt);
            }
        } finally {
            this._depth--;
        }
    }

    _execSliceFuncStmt(expr, targetRegBytes = null) {
        const call = expr.value;
        const fname = call.func.name;
        const s = expr.start !== null ? Math.trunc(this.evalExpr(expr.start)) : null;
        const e = expr.end !== null ? Math.trunc(this.evalExpr(expr.end)) : null;
        const st = expr.step !== null ? Math.trunc(this.evalExpr(expr.step)) : null;
        const startLen = this.ctx.result.length;
        const defStart = this.ctx.deferred_evals.length;
        this._invokeUserFunc(fname, call.args, call.rawArgs || [], call.line, null);
        const capturedBytes = this.ctx.result.slice(startLen);
        const capturedDeferred = this.ctx.deferred_evals.slice(defStart);
        this.ctx.result.length = startLen;
        this.ctx.deferred_evals.length = defStart;
        for (const idx of _pySliceIndices(s, e, st, capturedBytes.length)) {
            const target = startLen + idx;
            let matched = false;
            for (const [dPos, dExpr, dExecInfo, dMaxBytes, dScopes = []] of capturedDeferred) {
                if (dPos <= target && target < dPos + dMaxBytes) {
                    const byteOff = target - dPos;
                    let outExpr = dExpr;
                    if (dMaxBytes > 1 || byteOff !== 0) {
                        outExpr = new ast.SubscriptExpr(
                            expr.line,
                            expr.col,
                            dExpr,
                            new ast.NumberLit(expr.line, expr.col, byteOff, String(byteOff))
                        );
                    }
                    const savedExec = this.ctx.current_exec_info;
                    this.ctx.current_exec_info = dExecInfo;
                    this.ctx.deferred_evals.push([this.ctx.result.length, outExpr, dExecInfo, 1, dScopes]);
                    this.ctx.result.push(0);
                    this.ctx.current_exec_info = savedExec;
                    matched = true;
                    break;
                }
            }
            if (!matched) this._emitIntHex(capturedBytes[idx], 1);
        }
    }

    _execSubscriptFuncStmt(expr, targetRegBytes = null) {
        const call = expr.value;
        const fname = call.func.name;
        const idx = Math.trunc(this.evalExpr(expr.index));
        const startLen = this.ctx.result.length;
        const defStart = this.ctx.deferred_evals.length;
        this._invokeUserFunc(fname, call.args, call.rawArgs || [], call.line, null);
        const capturedBytes = this.ctx.result.slice(startLen);
        const capturedDeferred = this.ctx.deferred_evals.slice(defStart);
        this.ctx.result.length = startLen;
        this.ctx.deferred_evals.length = defStart;
        if (idx < 0 || idx >= capturedBytes.length) {
            throw new utils.CompilerError(`Index ${idx} out of range for output of '${fname}' (length ${capturedBytes.length})`);
        }
        const target = startLen + idx;
        for (const [dPos, dExpr, dExecInfo, dMaxBytes, dScopes = []] of capturedDeferred) {
            if (dPos <= target && target < dPos + dMaxBytes) {
                const byteOff = target - dPos;
                let outExpr = dExpr;
                if (dMaxBytes > 1 || byteOff !== 0) {
                    outExpr = new ast.SubscriptExpr(
                        expr.line,
                        expr.col,
                        dExpr,
                        new ast.NumberLit(expr.line, expr.col, byteOff, String(byteOff))
                    );
                }
                const emitBytes = targetRegBytes !== null ? targetRegBytes : 1;
                const savedExec = this.ctx.current_exec_info;
                this.ctx.current_exec_info = dExecInfo;
                this.ctx.deferred_evals.push([this.ctx.result.length, outExpr, dExecInfo, emitBytes, dScopes]);
                for (let i = 0; i < emitBytes; i++) this.ctx.result.push(0);
                this.ctx.current_exec_info = savedExec;
                return;
            }
        }
        this._emitIntHex(capturedBytes[idx], targetRegBytes || 1);
    }

    _invokeUserFunc(fname, argNodes, rawArgs, lineNum, targetRegBytes = null) {
        this._enterDepth();
        try {
            const fdef = this.ctx.defined_functions[fname];
            const params = fdef.params;
            const required = params.filter(([, d]) => d === null).length;
            if (argNodes.length > params.length || argNodes.length < required) {
                throw new utils.CompilerError(`Arguments mismatch in ${fname}`);
            }
            const boundNodes = [...argNodes];
            for (let i = boundNodes.length; i < params.length; i++) {
                const defaultStr = params[i][1];
                const subToks = new Lexer([[lineNum, defaultStr]]).tokenize().filter(t => t.type !== "NEWLINE" && t.type !== "EOF");
                const p = new Parser(subToks, { commands: this.ctx.commands, datalabels: this.ctx.datalabels });
                boundNodes.push(p.parseExpressionTokens(subToks));
            }
            const scope = {};
            for (let i = 0; i < params.length; i++) {
                const pname = params[i][0];
                const anode = boundNodes[i];
                if (pname) {
                    if (!this._dependsOnAddresses(anode)) {
                        try {
                            scope[pname] = this.evalExpr(anode);
                        } catch (err) {
                            if (err instanceof ResourceLimitError) throw err;
                            scope[pname] = anode;
                        }
                    } else {
                        scope[pname] = anode;
                    }
                }
            }
            this.localScopes.push(scope);
            try {
                if (fdef.returnExpr !== null) {
                    this._execExprStmt(new ast.ExprStmt(lineNum, 1, fdef.returnExpr), targetRegBytes);
                } else {
                    for (const stmt of fdef.body) {
                        this._setExecInfo(stmt, `inside '${fname}'`);
                        this.execStmt(stmt);
                    }
                }
            } finally {
                this.localScopes.pop();
            }
        } finally {
            this._depth--;
        }
    }

    _tryRunMacro(rawStmt, lineNum) {
        if (!this.ctx.dynamic_macros.length) return false;
        const canonical = utils.canonicalize(rawStmt);
        for (const macro of this.ctx.dynamic_macros) {
            if (!canonical.toLowerCase().includes(macro.keyword)) continue;
            const m = macro.compiledPattern.exec(canonical);
            if (m) {
                this._enterDepth();
                try {
                    const env = m.groups || {};
                    const outLines = [];
                    for (const out of macro.output) {
                        let tmp = out;
                        for (const [k, v] of Object.entries(env)) {
                            tmp = tmp.replace(new RegExp(`<${k}>`, "g"), String(v));
                        }
                        outLines.push(tmp);
                    }
                    if (outLines.length === 1) {
                        const replaced = canonical.slice(0, m.index) + outLines[0] + canonical.slice(m.index + m[0].length);
                        this._execInlineSource(replaced, lineNum);
                    } else {
                        for (const ol of outLines) this._execInlineSource(ol, lineNum);
                    }
                    return true;
                } finally {
                    this._depth--;
                }
            }
        }
        return false;
    }

    _raiseUnrecognized(name) {
        utils.check_keyword(name);
        const valid = [
            ...utils._SUGGESTION_KEYWORDS,
            ...Object.keys(this.ctx.commands),
            ...Object.keys(this.ctx.datalabels),
            ...Object.keys(this.ctx.vars_dict),
        ];
        const matches = utils.getCloseMatches(name, valid, 1, 0.7);
        if (matches.length) {
            throw new utils.CompilerError(`Unrecognized command: '${name}'. Did you mean '${matches[0]}'?`);
        }
        throw new utils.CompilerError(`Unrecognized command or undefined identifier: '${name}'`);
    }

    _hasVar(name) {
        for (let i = this.localScopes.length - 1; i >= 0; i--) {
            if (name in this.localScopes[i]) return true;
        }
        return name in this.ctx.vars_dict;
    }

    _lookupVar(name, defaultVal = undefined) {
        for (let i = this.localScopes.length - 1; i >= 0; i--) {
            if (name in this.localScopes[i]) return this.localScopes[i][name];
        }
        return name in this.ctx.vars_dict ? this.ctx.vars_dict[name] : defaultVal;
    }

    _extractSecArg(call) {
        if (!call.args.length) return this.ctx.current_section_name;
        const a = call.args[0];
        if (a instanceof ast.Ident) return this.ctx.aliases[a.name] || a.name;
        if (a instanceof ast.StringLit) return this.ctx.aliases[a.value] || a.value;
        return this.ctx.current_section_name;
    }

    _dependsOnAddresses(node) {
        if (node instanceof ast.Ident) {
            if (node.name === "pr_length" || node.name === "$") return true;
            if (node.name in this.ctx.labels || node.name in this.ctx.global_labels || this.knownSectionLabels.has(node.name)) {
                return true;
            }
            if (this._hasVar(node.name)) {
                const val = this._lookupVar(node.name);
                if (val instanceof ast.ASTNode) return this._dependsOnAddresses(val);
            }
            return false;
        }
        if (node instanceof ast.CallExpr) {
            if (node.func instanceof ast.Ident && ["adr", "sizeof", "dist", "homeof", "pr_org", "pr_backup"].includes(node.func.name)) {
                return true;
            }
            if (node.func instanceof ast.Ident && node.func.name in this.ctx.defined_functions) {
                const fdef = this.ctx.defined_functions[node.func.name];
                if (fdef.returnExpr && this._dependsOnAddresses(fdef.returnExpr)) return true;
            }
            return this._dependsOnAddresses(node.func) || node.args.some(a => this._dependsOnAddresses(a));
        }
        if (node instanceof ast.AttrExpr) {
            if (node.obj instanceof ast.Ident && node.obj.name === "dist") return true;
            return this._dependsOnAddresses(node.obj);
        }
        if (node instanceof ast.BinaryOp) return this._dependsOnAddresses(node.left) || this._dependsOnAddresses(node.right);
        if (node instanceof ast.UnaryOp) return this._dependsOnAddresses(node.operand);
        if (node instanceof ast.SubscriptExpr) return this._dependsOnAddresses(node.value) || this._dependsOnAddresses(node.index);
        if (node instanceof ast.SliceExpr) {
            return (
                this._dependsOnAddresses(node.value) ||
                (node.start !== null && this._dependsOnAddresses(node.start)) ||
                (node.end !== null && this._dependsOnAddresses(node.end)) ||
                (node.step !== null && this._dependsOnAddresses(node.step))
            );
        }
        if (node instanceof ast.ListLit) return node.elements.some(e => this._dependsOnAddresses(e));
        return false;
    }

    _estimateSliceBytes(expr) {
        try {
            const s = expr.start !== null ? Math.trunc(this.evalExpr(expr.start)) : 0;
            const e = expr.end !== null ? Math.trunc(this.evalExpr(expr.end)) : null;
            const st = expr.step !== null ? Math.trunc(this.evalExpr(expr.step)) : 1;
            if (e !== null && st !== 0) {
                if (st > 0 && s >= 0 && e >= 0) return Math.max(0, Math.ceil((e - s) / st));
                if (st < 0 && s >= 0 && e >= 0) return Math.max(0, Math.ceil((s - e) / (-st)));
                return _pySliceIndices(s, e, st, Math.max(s, e) + 1).length;
            }
        } catch (_) {}
        return this._estimateExprBytes(expr.value);
    }

    _exprByteWidth(node) {
        if (node instanceof ast.NumberLit) {
            if (node.byteWidth !== null && node.byteWidth !== undefined) return node.byteWidth;
            return minByteWidth(node.value);
        }
        if (node instanceof ast.UnaryOp) return this._exprByteWidth(node.operand);
        if (node instanceof ast.BinaryOp) {
            const lw = this._exprByteWidth(node.left);
            const rw = this._exprByteWidth(node.right);
            if (lw !== null && rw !== null) {
                if (node.op === "+") return Math.max(lw, rw);
                if (node.op === "-") return Math.min(lw, rw);
                return Math.max(lw, rw);
            }
            return lw !== null ? lw : rw;
        }
        if (node instanceof ast.CallExpr && node.func instanceof ast.Ident) {
            const fn = node.func.name;
            if ((fn === "eval" || fn === "calc") && node.args.length === 1) {
                return this._exprByteWidth(node.args[0]);
            }
            if (["adr", "sizeof", "dist", "homeof", "pr_org", "pr_backup"].includes(fn)) return 2;
            return null;
        }
        if (node instanceof ast.SubscriptExpr) return 1;
        if (node instanceof ast.Ident) {
            if (this._hasVar(node.name)) {
                const v = this._lookupVar(node.name);
                if (v instanceof ast.ASTNode) return this._exprByteWidth(v);
                if (typeof v === "number") return minByteWidth(v);
            }
            if (node.name in this.ctx.labels || node.name in this.ctx.global_labels || node.name === "$") return 2;
        }
        return null;
    }

    _estimateExprBytes(expr) {
        const opW = expr instanceof ast.BinaryOp && (expr.op === "+" || expr.op === "-") ? this._exprByteWidth(expr) : null;
        try {
            const valEst = this.evalExpr(expr, { pass1Estimate: true });
            if (typeof valEst === "number") {
                const nBytes = minByteWidth(valEst);
                if (opW !== null) return Math.max(opW, nBytes);
                return Math.max(2, nBytes);
            }
        } catch (_) {}
        if (opW !== null) return opW;
        return Math.max(2, this._maxHexLitBytes(expr));
    }

    _maxHexLitBytes(node) {
        if (node instanceof ast.NumberLit && node.byteWidth) return node.byteWidth;
        if (node instanceof ast.BinaryOp) return Math.max(this._maxHexLitBytes(node.left), this._maxHexLitBytes(node.right));
        if (node instanceof ast.UnaryOp) return this._maxHexLitBytes(node.operand);
        if (node instanceof ast.CallExpr) return Math.max(0, ...node.args.map(a => this._maxHexLitBytes(a)));
        return 2;
    }

    _deferExpr(expr, maxBytes = 2) {
        const scopesSnap = this.localScopes.length ? this.localScopes.map(s => ({ ...s })) : [];
        this.ctx.deferred_evals.push([this.ctx.result.length, expr, this.ctx.current_exec_info, maxBytes, scopesSnap]);
        for (let i = 0; i < maxBytes; i++) this.ctx.result.push(0);
    }

    evalExpr(node, opts = {}) {
        const { homeShift = 0, pass1Estimate = false, allowPass1Zero = false } = opts;

        if (node instanceof ast.NumberLit) return node.value;
        if (node instanceof ast.StringLit) return node.value;
        if (node instanceof ast.ListLit) return node.elements.map(e => this.evalExpr(e, opts));
        if (node instanceof ast.UnaryOp) {
            const val = this.evalExpr(node.operand, opts);
            if (node.op === "+") return +val;
            if (node.op === "-") return -val;
            if (node.op === "~") return ~val;
        }
        if (node instanceof ast.BinaryOp) {
            const left = this.evalExpr(node.left, opts);
            const right = this.evalExpr(node.right, opts);
            switch (node.op) {
                case "+": return left + right;
                case "-": return left - right;
                case "*": return left * right;
                case "/": return left / right;
                case "//": return Math.floor(left / right);
                case "%": return ((left % right) + right) % right;
                case "**":
                    if (right > MAX_EXPONENT) throw new ResourceLimitError(`Exponent too large (> ${MAX_EXPONENT})`);
                    return Math.pow(left, right);
                case "<<":
                    if (right < 0 || right > MAX_SHIFT) throw new ResourceLimitError(`Shift count out of safe range (0..${MAX_SHIFT})`);
                    return left << right;
                case ">>":
                    if (right < 0) throw new utils.CompilerError("Negative shift count");
                    return left >> right;
                case "&": return left & right;
                case "|": return left | right;
                case "^": return left ^ right;
                case "==": return left === right ? 1 : 0;
                case "!=": return left !== right ? 1 : 0;
                case "<": return left < right ? 1 : 0;
                case "<=": return left <= right ? 1 : 0;
                case ">": return left > right ? 1 : 0;
                case ">=": return left >= right ? 1 : 0;
            }
        }
        if (node instanceof ast.SubscriptExpr) {
            const val = this.evalExpr(node.value, opts);
            const idx = Math.trunc(this.evalExpr(node.index, opts));
            if (Array.isArray(val)) return val[idx];
            if (typeof val === "number") {
                if (idx < 0) throw new utils.CompilerError("Address index must be non-negative");
                return Number((BigInt(Math.trunc(val)) >> BigInt(idx * 8)) & 0xFFn);
            }
            return val[idx];
        }
        if (node instanceof ast.SliceExpr) {
            const val = this.evalExpr(node.value, opts);
            const s = node.start !== null ? Math.trunc(this.evalExpr(node.start, opts)) : null;
            const e = node.end !== null ? Math.trunc(this.evalExpr(node.end, opts)) : null;
            const st = node.step !== null ? Math.trunc(this.evalExpr(node.step, opts)) : null;
            if (Array.isArray(val)) return _pySliceIndices(s, e, st, val.length).map(i => val[i]);
            if (typeof val === "string") return _pySliceIndices(s, e, st, val.length).map(i => val[i]).join("");
            if (typeof val === "number") {
                const step = st === null ? 1 : st;
                if (step === 0) throw new utils.CompilerError("Slice step cannot be zero");
                const big = BigInt(Math.trunc(val));
                if (e !== null && s !== null && s >= 0 && e >= 0) {
                    const out = [];
                    if (step > 0) {
                        for (let i = s; i < e; i += step) out.push(Number((big >> BigInt(i * 8)) & 0xFFn));
                    } else {
                        for (let i = s; i > e; i += step) out.push(Number((big >> BigInt(i * 8)) & 0xFFn));
                    }
                    return out;
                }
                const nBytes = Math.max(2, minByteWidth(Math.trunc(val)));
                const allBytes = [];
                for (let i = 0; i < nBytes; i++) allBytes.push(Number((big >> BigInt(i * 8)) & 0xFFn));
                return _pySliceIndices(s, e, st, allBytes.length).map(i => allBytes[i]);
            }
            return val;
        }
        if (node instanceof ast.AttrExpr) {
            if (node.obj instanceof ast.Ident && node.obj.name === "dist") {
                const secName = this.ctx.aliases[node.attr] || node.attr;
                return this._builtinDist(secName, pass1Estimate);
            }
            throw new utils.CompilerError(`Unsupported attribute access: ${node.attr}`);
        }
        if (node instanceof ast.Ident) {
            const name = node.name;
            if (name === "pr_length") return this.ctx.result.length;
            if (name === "$") return this._builtinAdr("$", 0, homeShift, pass1Estimate);
            if (this._hasVar(name)) {
                const v = this._lookupVar(name);
                if (v instanceof ast.ASTNode) {
                    this._enterDepth();
                    try {
                        return this.evalExpr(v, opts);
                    } finally {
                        this._depth--;
                    }
                }
                if (Array.isArray(v)) {
                    let num = 0;
                    for (let i = 0; i < v.length; i++) num += v[i] * Math.pow(256, i);
                    return num;
                }
                if (typeof v === "string") {
                    if (/^(?:0x[0-9a-f]+|0b[01]+|-?\d+)$/i.test(v.trim())) return Number(v.trim());
                    const subToks = new Lexer([[node.line, v]]).tokenize().filter(t => t.type !== "NEWLINE" && t.type !== "EOF");
                    if (subToks.length) {
                        const p = new Parser(subToks, { commands: this.ctx.commands, datalabels: this.ctx.datalabels });
                        this._enterDepth();
                        try {
                            return this.evalExpr(p.parseExpressionTokens(subToks), opts);
                        } finally {
                            this._depth--;
                        }
                    }
                    return v;
                }
                return v;
            }
            if (name in this.ctx.datalabels) return this.ctx.datalabels[name];
            if (name in this.ctx.labels || name in this.ctx.global_labels) {
                return this._builtinAdr(name, 0, homeShift, pass1Estimate);
            }
            if ((this.ctx.is_pass1 || pass1Estimate || allowPass1Zero) && this.knownSectionLabels.has(name)) {
                return 0;
            }
            throw new utils.CompilerError(`Undefined identifier '${name}'`);
        }
        if (node instanceof ast.CallExpr) {
            return this._evalCall(node, opts);
        }
        throw new utils.CompilerError(`Unsupported syntax: ${node.constructor.name}`);
    }

    _evalCall(node, opts) {
        const { homeShift = 0, pass1Estimate = false } = opts;
        if (!(node.func instanceof ast.Ident)) {
            throw new utils.CompilerError(`Not callable`);
        }
        const fname = node.func.name;

        if (fname === "eval" || fname === "calc") {
            if (node.args.length !== 1) throw new utils.CompilerError(`${fname}() expects 1 argument`);
            const res = this.evalExpr(node.args[0], opts);
            return Array.isArray(res) ? res[0] : res;
        }
        if (fname === "adr") {
            if (!node.args.length || node.args.length > 3) throw new utils.CompilerError("Invalid adr syntax");
            const arg0 = node.args[0];
            let lblVal;
            if (arg0 instanceof ast.Ident) {
                lblVal = (arg0.name !== "$" && this._hasVar(arg0.name)) ? this.evalExpr(arg0, opts) : arg0.name;
            } else if (arg0 instanceof ast.StringLit) {
                lblVal = arg0.value;
            } else {
                lblVal = this.evalExpr(arg0, opts);
            }
            const offset = node.args.length >= 2 ? Math.trunc(this.evalExpr(node.args[1], opts)) : 0;
            let val = this._builtinAdr(lblVal, offset, homeShift, pass1Estimate);
            if (node.args.length === 3) {
                const baseVal = Math.trunc(this.evalExpr(node.args[2], opts));
                const homeVal = this._builtinHomeof(lblVal, homeShift, pass1Estimate);
                val = val + baseVal - homeVal;
            }
            return val;
        }
        if (fname === "sizeof") return this._builtinSizeof(this._extractSecArg(node) || "", pass1Estimate);
        if (fname === "dist") return this._builtinDist(this._extractSecArg(node) || "", pass1Estimate);
        if (fname === "homeof") {
            if (!node.args.length) throw new utils.CompilerError("homeof() expects 1 argument");
            const a0 = node.args[0];
            const lbl = a0 instanceof ast.Ident ? a0.name : a0 instanceof ast.StringLit ? a0.value : String(this.evalExpr(a0, opts));
            return this._builtinHomeof(lbl, homeShift, pass1Estimate);
        }
        if (fname === "pr_org") return this._builtinPrOrg(this._extractSecArg(node) || "", homeShift, pass1Estimate);
        if (fname === "pr_backup") return this._builtinPrBackup(this._extractSecArg(node) || "", pass1Estimate);

        if (fname in this.ctx.defined_functions) {
            const fdef = this.ctx.defined_functions[fname];
            if (fdef.returnExpr === null) throw new utils.CompilerError(`Function '${fname}' cannot be used in an expression`);
            const params = fdef.params;
            const required = params.filter(([, d]) => d === null).length;
            if (node.args.length > params.length || node.args.length < required) {
                throw new utils.CompilerError(`Arguments mismatch in ${fname}`);
            }
            const bound = node.args.map(a => this.evalExpr(a, opts));
            for (let i = bound.length; i < params.length; i++) {
                const defaultStr = params[i][1];
                const subToks = new Lexer([[node.line, defaultStr]]).tokenize().filter(t => t.type !== "NEWLINE" && t.type !== "EOF");
                const p = new Parser(subToks, { commands: this.ctx.commands, datalabels: this.ctx.datalabels });
                bound.push(this.evalExpr(p.parseExpressionTokens(subToks), opts));
            }
            const scope = {};
            for (let i = 0; i < params.length; i++) {
                if (params[i][0]) scope[params[i][0]] = bound[i];
            }
            this._enterDepth();
            this.localScopes.push(scope);
            try {
                return this.evalExpr(fdef.returnExpr, opts);
            } finally {
                this.localScopes.pop();
                this._depth--;
            }
        }
        throw new utils.CompilerError(`Not callable: ${fname}`);
    }

    _builtinAdr(label, offset = 0, homeShift = 0, pass1Estimate = false) {
        if (typeof label === "number") return label + offset;
        if (typeof label !== "string") throw new utils.CompilerError(`Label must be string`);
        if (label === "$") return this.ctx.current_pos + (this.ctx.home || 0) + offset + homeShift;
        if (label in this.ctx.labels) return (this.ctx.home || 0) + this.ctx.labels[label] + offset + homeShift;
        if (label in this.ctx.global_labels) return this.ctx.global_labels[label] + offset + homeShift;
        if (pass1Estimate) return (this.ctx.home !== null ? this.ctx.home : 0xE000) + this.ctx.result.length + offset;
        if (this.ctx.is_pass1) return 0;
        throw new utils.CompilerError(`Label not found: ${label}`);
    }

    _builtinSizeof(secName = "", pass1Estimate = false) {
        if (!secName || secName === this.ctx.current_section_name) return this.ctx.result.length;
        if (secName in this.ctx.section_addresses) return this.ctx.section_addresses[secName].length || 0;
        if (this.ctx.is_pass1 || pass1Estimate) return 0;
        throw new utils.CompilerError(`Section '${secName}' not found`);
    }

    _builtinDist(secName, pass1Estimate = false) {
        const sec = this.ctx.section_addresses[secName] || {};
        let org = sec.org;
        let backup = sec.backup;
        if (secName === this.ctx.current_section_name) {
            org = this.ctx.home;
            backup = this.ctx.backup_address;
        }
        if (org !== undefined && org !== null && backup !== undefined && backup !== null) {
            return Math.abs(backup - org) & 0xFFFF;
        }
        if (this.ctx.is_pass1 || pass1Estimate) return 0;
        throw new utils.CompilerError(`Section '${secName}' dist information missing`);
    }

    _builtinHomeof(label, homeShift = 0, pass1Estimate = false) {
        if (typeof label === "number") label = String(label);
        if (label in this.ctx.labels) return (this.ctx.home || 0) + homeShift;
        if (label in this.ctx.global_labels) {
            const sec = this.ctx.label_sections[label];
            if (sec && sec in this.ctx.section_addresses) {
                return (this.ctx.section_addresses[sec].org || 0) + homeShift;
            }
            return homeShift;
        }
        if (this.ctx.is_pass1 || pass1Estimate) return 0;
        throw new utils.CompilerError(`Home of label '${label}' not found`);
    }

    _builtinPrOrg(secName = "", homeShift = 0, pass1Estimate = false) {
        const sec = this.ctx.section_addresses[secName] || {};
        const isCur = !secName || secName === this.ctx.current_section_name;
        const org = isCur ? this.ctx.home : sec.org;
        if (org !== undefined && org !== null) return (org & 0xFFFF) + (isCur ? homeShift : 0);
        if (isCur && homeShift) return homeShift;
        if (this.ctx.is_pass1 || pass1Estimate) return 0;
        throw new utils.CompilerError(`Section '${secName}' org information missing`);
    }

    _builtinPrBackup(secName = "", pass1Estimate = false) {
        const sec = this.ctx.section_addresses[secName] || {};
        const backup = (!secName || secName === this.ctx.current_section_name) ? this.ctx.backup_address : sec.backup;
        if (backup !== undefined && backup !== null) return backup & 0xFFFF;
        if (this.ctx.is_pass1 || pass1Estimate) return 0;
        throw new utils.CompilerError(`Section '${secName}' backup information missing`);
    }

    _hasSubscript(node) {
        if (node instanceof ast.SubscriptExpr || node instanceof ast.SliceExpr) return true;
        if (node instanceof ast.BinaryOp) return this._hasSubscript(node.left) || this._hasSubscript(node.right);
        if (node instanceof ast.UnaryOp) return this._hasSubscript(node.operand);
        if (node instanceof ast.CallExpr) return node.args.some(a => this._hasSubscript(a));
        return false;
    }

    _resolveDeferredEvals() {
        const homeDeps = [];
        const tempDeferred = [...this.ctx.deferred_evals];
        this.ctx.deferred_evals = [];
        this.ctx.subscript_deps = [];

        for (const [pos, expr, execInfo, maxBytes, scopesSnap = []] of tempDeferred) {
            this.ctx.current_pos = pos;
            this.ctx.current_exec_info = execInfo;
            const savedScopes = this.localScopes;
            this.localScopes = scopesSnap.length ? [...scopesSnap] : [];
            let val, mult = 0;
            try {
                val = this.evalExpr(expr);
                if (Array.isArray(val)) {
                    mult = 0;
                    if (this.ctx.home === null) this.ctx.subscript_deps.push([pos, expr, execInfo, maxBytes, scopesSnap]);
                } else {
                    if (typeof val !== "number") {
                        throw new utils.CompilerError(`Deferred expression did not evaluate to integer`);
                    }
                    if (this._hasSubscript(expr)) {
                        mult = 0;
                        if (this.ctx.home === null) this.ctx.subscript_deps.push([pos, expr, execInfo, maxBytes, scopesSnap]);
                    } else if (this.ctx.home !== null) {
                        mult = 0;
                    } else {
                        const val1m = this.evalExpr(expr, { homeShift: 1_000_000 });
                        mult = Math.trunc((val1m - val) / 1_000_000);
                    }
                }
            } finally {
                this.localScopes = savedScopes;
            }

            if (Array.isArray(val)) {
                for (let i = 0; i < Math.min(maxBytes, val.length); i++) {
                    this.ctx.result[pos + i] = Math.trunc(val[i]) & 0xFF;
                }
                continue;
            }

            if (mult === 0) {
                const bytes = intToLittleEndianBytes(val, maxBytes);
                if (!this.ctx.is_pass1 && this.ctx.result.slice(pos, pos + maxBytes).some(b => b !== 0)) {
                    utils.note(`Warning: Eval overwrote memory at 0x${pos.toString(16)}\n`);
                }
                for (let i = 0; i < maxBytes; i++) this.ctx.result[pos + i] = bytes[i];
            } else {
                homeDeps.push([pos, Math.trunc(val), mult, maxBytes]);
            }
        }
        return homeDeps;
    }

    _finishMath() {
        for (const [pos, sec, execInfo] of this.ctx.sizeof_cmds) {
            this.ctx.current_exec_info = execInfo;
            const val = this._builtinSizeof(sec || "");
            this.ctx.result[pos] = val & 0xFF;
            this.ctx.result[pos + 1] = (val >> 8) & 0xFF;
        }
        for (const [pos, sec, execInfo] of this.ctx.pr_org_cmds) {
            this.ctx.current_exec_info = execInfo;
            const val = this._builtinPrOrg(sec || "");
            this.ctx.result[pos] = val & 0xFF;
            this.ctx.result[pos + 1] = (val >> 8) & 0xFF;
        }
        for (const [pos, sec, execInfo] of this.ctx.pr_backup_cmds) {
            this.ctx.current_exec_info = execInfo;
            const val = this._builtinPrBackup(sec || "");
            this.ctx.result[pos] = val & 0xFF;
            this.ctx.result[pos + 1] = (val >> 8) & 0xFF;
        }
        this.ctx.sizeof_cmds = [];
        this.ctx.pr_org_cmds = [];
        this.ctx.pr_backup_cmds = [];
    }

    _configureMemoryLayout(baseSp, addrResolutionList, dependencies) {
        if (this.ctx.home === null) {
            this.ctx.home = baseSp - (this.ctx.labels["home"] || 0);
            if (!this.ctx.is_pass1 && this.ctx.current_section_name === null) {
                const maxSize = 0x8E00 - this.ctx.home;
                if (this.ctx.result.length > maxSize) {
                    utils.note(`[WARN] Total length after home = ${this.ctx.result.length} bytes > ${maxSize} bytes\n`);
                }
            }
        }

        if (this.ctx.subscript_deps.length) {
            for (const [pos, expr, execInfo, maxBytes, scopesSnap = []] of this.ctx.subscript_deps) {
                this.ctx.current_pos = pos;
                this.ctx.current_exec_info = execInfo;
                const savedScopes = this.localScopes;
                this.localScopes = scopesSnap.length ? [...scopesSnap] : [];
                try {
                    const val = this.evalExpr(expr);
                    if (Array.isArray(val)) {
                        for (let i = 0; i < Math.min(maxBytes, val.length); i++) {
                            this.ctx.result[pos + i] = Math.trunc(val[i]) & 0xFF;
                        }
                    } else {
                        const bytes = intToLittleEndianBytes(Math.trunc(val), maxBytes);
                        for (let i = 0; i < maxBytes; i++) this.ctx.result[pos + i] = bytes[i];
                    }
                } catch (_) {} finally {
                    this.localScopes = savedScopes;
                }
            }
            this.ctx.subscript_deps = [];
        }

        const isFinalPass = !this.ctx.is_pass1;
        for (const req of [...addrResolutionList, ...dependencies]) {
            let index, target, maxBytes;
            if (req.length === 4) {
                const [idx, off, mult, mb] = req;
                index = idx;
                target = off + mult * this.ctx.home;
                maxBytes = mb;
            } else if (req.length === 3) {
                const [idx, off, mult] = req;
                index = idx;
                target = off + mult * this.ctx.home;
                maxBytes = 2;
            } else {
                const [idx, off] = req;
                index = idx;
                target = this.ctx.home + off;
                maxBytes = 2;
            }
            if (isFinalPass && this.ctx.result.slice(index, index + maxBytes).some(b => b !== 0)) {
                utils.note(`Warning: Memory overwrite at 0x${index.toString(16)} with 0x${target.toString(16)}\n`);
            }
            const bytes = intToLittleEndianBytes(target, maxBytes);
            for (let i = 0; i < maxBytes; i++) this.ctx.result[index + i] = bytes[i];
        }

        for (const [symName, symOffset] of Object.entries(this.ctx.labels)) {
            const absAddr = this.ctx.home + symOffset;
            this.ctx.global_labels[symName] = absAddr;
            this.ctx.label_sections[symName] = this.ctx.current_section_name;
            if (isFinalPass) {
                utils.note(`Label ${symName} is at address 0x${absAddr.toString(16)}\n`);
            }
        }

        const activeSection = this.ctx.current_section_name;
        if (activeSection) {
            this.ctx.section_addresses[activeSection] = {
                org: this.ctx.home,
                backup: this.ctx.backup_address,
                length: this.ctx.result.length,
            };
        }

        for (const [index, secKey, execCtx] of this.ctx.dist_cmds) {
            this.ctx.current_exec_info = execCtx;
            const secData = this.ctx.section_addresses[secKey];
            if (!secData || secData.backup === undefined || secData.backup === null) {
                if (!isFinalPass) continue;
                throw new utils.CompilerError(`Missing section reference: ${secKey}`);
            }
            const delta = Math.abs(secData.backup - secData.org) & 0xFFFF;
            this.ctx.result[index] = delta & 0xFF;
            this.ctx.result[index + 1] = (delta >> 8) & 0xFF;
        }
    }
}

function _pySliceIndices(start, stop, step, length) {
    const st = step === null || step === undefined ? 1 : step;
    if (st === 0) throw new utils.CompilerError("Slice step cannot be zero");
    let lower, upper;
    if (st > 0) {
        lower = start === null || start === undefined ? 0 : (start < 0 ? Math.max(0, start + length) : Math.min(length, start));
        upper = stop === null || stop === undefined ? length : (stop < 0 ? Math.max(0, stop + length) : Math.min(length, stop));
        const out = [];
        for (let i = lower; i < upper; i += st) out.push(i);
        return out;
    } else {
        lower = start === null || start === undefined ? length - 1 : (start < 0 ? Math.max(-1, start + length) : Math.min(length - 1, start));
        upper = stop === null || stop === undefined ? -1 : (stop < 0 ? Math.max(-1, stop + length) : Math.min(length - 1, stop));
        const out = [];
        for (let i = lower; i > upper; i += st) out.push(i);
        return out;
    }
}
