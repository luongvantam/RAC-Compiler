/** Deferred expression resolution and section memory layout for RAC JS. */
import * as ast from "../core/ast_nodes.js";
import * as utils from "../core/utils.js";
import { intToLittleEndianBytes } from "./limits.js";

export class LinkerMixin {
    _deferExpr(expr, maxBytes = 2) {
        const scopesSnap = this.localScopes.length ? this.localScopes.map(s => ({ ...s })) : [];
        this.ctx.deferred_evals.push([this.ctx.result.length, expr, this.ctx.current_exec_info, maxBytes, scopesSnap]);
        for (let i = 0; i < maxBytes; i++) this.ctx.result.push(0);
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
                let note = `Label ${symName} is at address 0x${absAddr.toString(16)}\n`;
                if (this.ctx.backup_address !== undefined && this.ctx.backup_address !== null) {
                    note = `Label ${symName} is at address 0x${absAddr.toString(16)} | 0x${(this.ctx.backup_address + symOffset).toString(16)}\n`;
                }
                utils.note(note);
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
