/**
 * AST Node definitions for RAC Interpreter (JS).
 */

export class ASTNode {
    constructor(line = 0, col = 0) {
        this.line = line;
        this.col = col;
    }
}

// === Expressions ===

export class NumberLit extends ASTNode {
    constructor(line, col, value, raw = "", byteWidth = null) {
        super(line, col);
        this.value = value;
        this.raw = raw;
        this.byteWidth = byteWidth;
    }
}

export class StringLit extends ASTNode {
    constructor(line, col, value) {
        super(line, col);
        this.value = value;
    }
}

export class Ident extends ASTNode {
    constructor(line, col, name) {
        super(line, col);
        this.name = name;
    }
}

export class BinaryOp extends ASTNode {
    constructor(line, col, op, left, right) {
        super(line, col);
        this.op = op;
        this.left = left;
        this.right = right;
    }
}

export class UnaryOp extends ASTNode {
    constructor(line, col, op, operand) {
        super(line, col);
        this.op = op;
        this.operand = operand;
    }
}

export class CallExpr extends ASTNode {
    constructor(line, col, func, args = [], rawArgs = null) {
        super(line, col);
        this.func = func;
        this.args = args;
        this.rawArgs = rawArgs;
    }
}

export class AttrExpr extends ASTNode {
    constructor(line, col, obj, attr) {
        super(line, col);
        this.obj = obj;
        this.attr = attr;
    }
}

export class SubscriptExpr extends ASTNode {
    constructor(line, col, value, index) {
        super(line, col);
        this.value = value;
        this.index = index;
    }
}

export class SliceExpr extends ASTNode {
    constructor(line, col, value, start = null, end = null, step = null) {
        super(line, col);
        this.value = value;
        this.start = start;
        this.end = end;
        this.step = step;
    }
}

export class ListLit extends ASTNode {
    constructor(line, col, elements = []) {
        super(line, col);
        this.elements = elements;
    }
}

// === Statements ===

export class Program extends ASTNode {
    constructor(line = 1, col = 1, statements = []) {
        super(line, col);
        this.statements = statements;
    }
}

export class SectionStmt extends ASTNode {
    constructor(line, col, name, orgExpr = null, backupExpr = null, alias = null) {
        super(line, col);
        this.name = name;
        this.orgExpr = orgExpr;
        this.backupExpr = backupExpr;
        this.alias = alias;
    }
}

export class BuildStmt extends ASTNode {
    constructor(line, col, rawText = "") {
        super(line, col);
        this.rawText = rawText;
    }
}

export class OrgStmt extends ASTNode {
    constructor(line, col, expr) {
        super(line, col);
        this.expr = expr;
    }
}

export class BackupStmt extends ASTNode {
    constructor(line, col, expr) {
        super(line, col);
        this.expr = expr;
    }
}

export class LabelStmt extends ASTNode {
    constructor(line, col, name, atExpr = null) {
        super(line, col);
        this.name = name;
        this.atExpr = atExpr;
    }
}

export class VarAssignStmt extends ASTNode {
    constructor(line, col, name, { valueExpr = null, rawValue = "", isListBlock = false, listStmts = [], explicitVar = false } = {}) {
        super(line, col);
        this.name = name;
        this.valueExpr = valueExpr;
        this.rawValue = rawValue;
        this.isListBlock = isListBlock;
        this.listStmts = listStmts;
        this.explicitVar = explicitVar;
    }
}

export class RegAssignStmt extends ASTNode {
    constructor(line, col, reg, items = []) {
        super(line, col);
        this.reg = reg;
        this.items = items;
    }
}

export class HexStmt extends ASTNode {
    constructor(line, col, dataBytes = []) {
        super(line, col);
        this.dataBytes = dataBytes;
    }
}

export class StringStmt extends ASTNode {
    constructor(line, col, rawText = "", parts = []) {
        super(line, col);
        this.rawText = rawText;
        this.parts = parts;
    }
}

export class TokenLiteralStmt extends ASTNode {
    constructor(line, col, content = "") {
        super(line, col);
        this.content = content;
    }
}

export class CallStmt extends ASTNode {
    constructor(line, col, target, isHexAddr = false, addrVal = 0) {
        super(line, col);
        this.target = target;
        this.isHexAddr = isHexAddr;
        this.addrVal = addrVal;
    }
}

export class GadgetStmt extends ASTNode {
    constructor(line, col, name) {
        super(line, col);
        this.name = name;
    }
}

export class DataLabelStmt extends ASTNode {
    constructor(line, col, name) {
        super(line, col);
        this.name = name;
    }
}

export class GotoStmt extends ASTNode {
    constructor(line, col, reg, label) {
        super(line, col);
        this.reg = reg;
        this.label = label;
    }
}

export class DefGadgetStmt extends ASTNode {
    constructor(line, col, cmd, tags = [], addr = 0) {
        super(line, col);
        this.cmd = cmd;
        this.tags = tags;
        this.addr = addr;
    }
}

export class MacroDefStmt extends ASTNode {
    constructor(line, col, pattern, bodyLines = []) {
        super(line, col);
        this.pattern = pattern;
        this.bodyLines = bodyLines;
    }
}

export class AliasStmt extends ASTNode {
    constructor(line, col, target, alias) {
        super(line, col);
        this.target = target;
        this.alias = alias;
    }
}

export class FuncDefStmt extends ASTNode {
    constructor(line, col, name, params = [], body = [], returnExpr = null) {
        super(line, col);
        this.name = name;
        this.params = params;
        this.body = body;
        this.returnExpr = returnExpr;
    }
}

export class RepeatStmt extends ASTNode {
    constructor(line, col, countExpr, body = []) {
        super(line, col);
        this.countExpr = countExpr;
        this.body = body;
    }
}

export class FillStmt extends ASTNode {
    constructor(line, col, countExpr, valueExpr = null) {
        super(line, col);
        this.countExpr = countExpr;
        this.valueExpr = valueExpr;
    }
}

export class AlignStmt extends ASTNode {
    constructor(line, col, sizeExpr, valueExpr = null) {
        super(line, col);
        this.sizeExpr = sizeExpr;
        this.valueExpr = valueExpr;
    }
}

export class PadStmt extends ASTNode {
    constructor(line, col, targetExpr, valueExpr = null, isAbs = false) {
        super(line, col);
        this.targetExpr = targetExpr;
        this.valueExpr = valueExpr;
        this.isAbs = isAbs;
    }
}

export class ListStmt extends ASTNode {
    constructor(line, col, items = []) {
        super(line, col);
        this.items = items;
    }
}

export class PythonBlockStmt extends ASTNode {
    constructor(line, col, code = "") {
        super(line, col);
        this.code = code;
    }
}

export class AdrOfStmt extends ASTNode {
    constructor(line, col, label, offsetExpr = null, baseExpr = null) {
        super(line, col);
        this.label = label;
        this.offsetExpr = offsetExpr;
        this.baseExpr = baseExpr;
    }
}

export class AdrArithStmt extends ASTNode {
    constructor(line, col, expr) {
        super(line, col);
        this.expr = expr;
    }
}

export class StrStmt extends ASTNode {
    constructor(line, col, varName = null, text = null) {
        super(line, col);
        this.varName = varName;
        this.text = text;
    }
}

export class ExprStmt extends ASTNode {
    constructor(line, col, expr, legacyEval = false, rawExprStr = "") {
        super(line, col);
        this.expr = expr;
        this.legacyEval = legacyEval;
        this.rawExprStr = rawExprStr;
    }
}

export class CustomSyntaxStmt extends ASTNode {
    constructor(line, col, handler, payload = {}) {
        super(line, col);
        this.handler = handler;
        this.payload = payload;
    }
}

export class UsingStmt extends ASTNode {
    constructor(line, col, { mode = null, alias = null, target = null } = {}) {
        super(line, col);
        this.mode = mode;
        this.alias = alias;
        this.target = target;
    }
}
