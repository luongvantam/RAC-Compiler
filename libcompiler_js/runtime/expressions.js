/** AST expression evaluator and byte-width rules for RAC JS. */
import * as ast from "../core/ast_nodes.js";
import * as utils from "../core/utils.js";
import { Lexer } from "../core/lexer.js";
import { Parser } from "../parser/index.js";
import { MAX_EXPONENT, MAX_SHIFT, ResourceLimitError, minByteWidth, _pySliceIndices } from "./limits.js";

export class ExpressionsMixin {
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
            const est = this.evalExpr(expr, { pass1Estimate: true });
            if (Array.isArray(est) || typeof est === "string") return est.length;
        } catch (_) {}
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

}
