/** 2-Pass Tree-Walking AST Interpreter package for RAC JS. */
import { StatementsMixin } from "./statements.js";
import { ExpressionsMixin } from "./expressions.js";
import { BuiltinsMixin } from "./builtins.js";
import { LinkerMixin } from "./linker.js";

export {
    MAX_EXPAND_BYTES,
    MAX_OUTPUT_BYTES,
    MAX_STEPS,
    MAX_CALL_DEPTH,
    MAX_SHIFT,
    MAX_EXPONENT,
    ResourceLimitError,
} from "./limits.js";

function applyMixin(target, mixin) {
    for (const key of Object.getOwnPropertyNames(mixin.prototype)) {
        if (key !== "constructor") {
            Object.defineProperty(
                target.prototype,
                key,
                Object.getOwnPropertyDescriptor(mixin.prototype, key)
            );
        }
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
}

applyMixin(Interpreter, StatementsMixin);
applyMixin(Interpreter, ExpressionsMixin);
applyMixin(Interpreter, BuiltinsMixin);
applyMixin(Interpreter, LinkerMixin);
