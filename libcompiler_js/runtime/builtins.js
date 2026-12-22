/** Builtin address and section metric helpers for RAC JS. */
import * as ast from "../core/ast_nodes.js";
import * as utils from "../core/utils.js";

export class BuiltinsMixin {
    _extractSecArg(call) {
        if (!call.args.length) return this.ctx.current_section_name;
        const a = call.args[0];
        if (a instanceof ast.Ident) return this.ctx.aliases[a.name] || a.name;
        if (a instanceof ast.StringLit) return this.ctx.aliases[a.value] || a.value;
        return this.ctx.current_section_name;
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

}
