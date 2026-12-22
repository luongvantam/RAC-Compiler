/** Shared runtime safety limits and byte helpers for RAC JS. */
import * as utils from "../core/utils.js";

export function intToLittleEndianBytes(val, nBytes) {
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

export function minByteWidth(val) {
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

export const MAX_EXPAND_BYTES = 1000;
export const MAX_OUTPUT_BYTES = 65536;
export const MAX_STEPS = 50000;
export const MAX_CALL_DEPTH = 64;
export const MAX_SHIFT = 64;
export const MAX_EXPONENT = 64;

export class ResourceLimitError extends utils.CompilerError {
    constructor(message) {
        super(message);
        this.name = "ResourceLimitError";
    }
}


export function _pySliceIndices(start, stop, step, length) {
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
