/**
 * Compilation context encapsulating interpreter state (JS).
 */

export function sizeofRegister(regName) {
    const map = { r: 2, e: 2, x: 4, q: 8, l: 4 };
    return map[regName[0].toLowerCase()] || 0;
}

export class CompilerContext {
    constructor({
        commands = {},
        datalabels = {},
        disasm = {},
        char_to_hex = {},
        token_to_hex = {},
        inputFile = null,
        sourceLines = new Map(),
        safeMode = false,
        gadgetsOffsetApplied = false,
        overflowInitialSp = 0,
        vars_dict = {},
    } = {}) {
        this.commands = { ...commands };
        this.datalabels = { ...datalabels };
        this.disasm = { ...disasm };
        this.char_to_hex = { ...char_to_hex };
        this.token_to_hex = { ...token_to_hex };
        this.sorted_tokens = Object.keys(this.token_to_hex).sort((a, b) => b.length - a.length);

        this.inputFile = inputFile;
        this.sourceLines = sourceLines;
        this.safeMode = safeMode;
        this.gadgetsOffsetApplied = gadgetsOffsetApplied;
        this.overflowInitialSp = overflowInitialSp;

        this.global_labels = {};
        this.section_addresses = {};
        this.label_sections = {};
        this.aliases = {};
        this.vars_dict = { ...vars_dict };
        this.defined_functions = {};
        this.dynamic_macros = [];
        this.is_pass1 = false;
        this.current_section_name = null;
        this.number_base = "dec";

        this.resetSectionState();
        this.current_exec_info = {};
        this.current_pos = 0;
    }

    resetSectionState() {
        this.result = [];
        this.labels = {};
        this.home = null;
        this.backup_address = null;
        this.sizeof_cmds = [];
        this.deferred_evals = [];
        this.subscript_deps = [];
        this.pr_org_cmds = [];
        this.pr_backup_cmds = [];
        this.dist_cmds = [];
        this.defined_functions = {};
        this.dynamic_macros = [];
    }

    static fromLoader(loaderMod, inputFile = null, overflowSp = 0) {
        return new CompilerContext({
            commands: loaderMod.commands || {},
            datalabels: loaderMod.datalabels || {},
            disasm: loaderMod.disasm || {},
            char_to_hex: loaderMod.char_to_hex || {},
            token_to_hex: loaderMod.token_to_hex || {},
            inputFile,
            gadgetsOffsetApplied: Boolean(loaderMod.gadgets_offset_applied),
            overflowInitialSp: overflowSp,
            vars_dict: loaderMod.vars_dict || {},
        });
    }

    syncToLoader(loaderMod) {
        if (!loaderMod || !loaderMod.set_state) return;
        loaderMod.set_state('home', this.home);
        loaderMod.set_state('current_section_name', this.current_section_name);
        loaderMod.set_state('is_pass1', this.is_pass1);
        loaderMod.set_state('current_exec_info', this.current_exec_info);
        loaderMod.set_state('current_pos', this.current_pos);
        loaderMod.set_state('backup_address', this.backup_address);
    }
}
