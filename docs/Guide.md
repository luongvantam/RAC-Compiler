# RAC COMPILER — USAGE GUIDE

🇻🇳 [Tiếng Việt](Guide.vi.md) | 🌍 [中文](Guide.zh.md)

---

## 1. Comments
* **Syntax:**
  - `# <comment>`
  - `/* <comment> */`

```
# Single-line comment
/* 
   Multi-line 
   comment 
*/
```

## 2. Variables & Registers
* **Syntax:**
  - `var <var> = <value>`
  - `reg <reg> = <value>`
  - `<reg> = <value>`
  - `<var> = <value>`
* **Call / Recall:**
  - `<name_var>` (e.g., `a`, `b`, `c`, `var`)

```
var count = 10         # Declares count variable
reg r1 = 0x5           # Initializes register r1
r2 = 0xFF              # Directly assigns to r2
count = 20             # Re-assigns variable count
count                  # Recalls/evaluates count
```

## 3. Data Types & String Handling
* **Syntax:**
  - Integer / Hex / Binary:
    - `<int(hex)>` (e.g., `0x02`, `10`, `0b1010`) or `hex <int(hex)>`
    - `bin <binary bits>` (big-endian bytes, e.g., `bin 1010_0101 0b00001111, 11110000`)
    - Bare number base mode:
      - `@using hex` — bare numbers on a line are parsed as hex bytes (e.g., `00 d4 05 00`, `1e, 00`)
      - `@using dec` — (default) bare number sequences are decimal (e.g., `10 20, 300`)
  - Strings:
    - `"<string>"` (use `~` to represent spaces, e.g., `"hello~world"`)
    - `"<f-string>"` (supports expressions, e.g., `"hello {name + 1}"`)
    - `'<token string>'` (keeps structure intact for math engines)
    - `str "<string>"` (compiles raw string)
    - `str <var> "<var_string>"` (declares string variable)
    - `str <var>` (recalls string variable value)
  - Arrays / Lists:
    - `[<item>; <item>; ...]` (inline — use `;`, not `,`)
    - Multi-line block:
      ```
      [
          <item>
          <item>
      ]
      ```
  - Memory Metrics:
    - `pr_length` / `sizeof()` (size of current section)
    - `sizeof(<section>)` (size of specified section)
    - `dist.<section>` (byte distance between org and backup)
    - `pr_org()` (origin address of the current section)
    - `pr_org(<section>)` (origin address of the specified section)
    - `pr_backup()` (backup address of the current section)
    - `pr_backup(<section>)` (backup address of the specified section)

```
var ten = "World"
"Xin~chào,~{ten}!"        # Interpolation with spaces: "Xin chào, World!"
'sin( 9 0 )'              # Token string
str greeting "Hi"         # String variable
str greeting              # Compiles "Hi"
[0x1; 0x2]                # Inline list
[                         # Block list
  0x3
  0x4
]
var size = sizeof(main)
var delta = dist.launcher
```

## 4. Aliases
* **Syntax:**
  - `<var/reg/gadget/label/...> as <new_name>` (only when there is no top-level `=` assignment on the line)
  - `@using <new_name> = <target>`
  - `@section.<old_name> [at <addr_org> backup <addr_backup>] as <new_name>`
  - `@set.<old_name> [at <addr_org> backup <addr_backup>] as <new_name>`

```
er0 as tmp
@using idx = r0
tmp = 0x1200                             # Compiles to: er0 = 0x1200

@section.init at 0x1000 backup 0x2000 as start
```

## 5. Labels & Jump
* **Syntax:**
  - Declaration:
    - `lbl <label>`
    - `lbl <label> at <address>`
    - `<label>:`
  - Address Retrieval:
    - `adr(<label>)`
    - `adr(<label>, <offset>)`
    - `adr(<label>, <offset>, <base_addr>)`
    - `adr(<label>)[<index>]` (get 1 byte at index: [0] = lower byte, [1] = upper byte)
    - `$<label>` (shorthand for `adr(<label>)`, e.g., `$main`, `$loop + dist.main`, `$tbl[0]`)
    - `adr($)` (gets the current address of this line)
    - `adr_of <label>`
    - `adr_of [<offset>] <label>`
    - `adr_of [<offset>][<base_addr>] <label>`
  - Jump:
    - `goto <label>` (expands to: `er14 = adr(<label>) - 0x02; sp = er14, pop er14`)
    - `goto_er14 <label>` / `goto_er6 <label>` (jump using `er14` or `er6`)

```
lbl start
# or:
start:
  goto end

lbl end
  var addr1 = adr(start)
  var addr2 = adr_of [-2][0x8000] end
```

## 6. Calls & Gadgets
* **Syntax:**
  - `call <address/function_name>`
  - `def <gadget> : <address>` (defines gadget into command_dict)
  - `def {<tag>} <name_gadget>: <address>`

```
def my_gadget : 0x17b34
call my_gadget
call 0x1234
def {memcpy} memcpy_auto_jmp: 0x12345
```

## 7. Compound Statements
* **Syntax:** `<statement1> ; <statement2> ; ...`

```
call 0x1234 ; goto end
```

## 8. Dynamic Macros
* **Syntax:**
  - Single-line: `def <macro_name>(<args>) => <single_line_expr>`
  - Block form: `def <macro_name>(<args>) => { <block_of_code> }`

```
def add_hex(<val1>, <val2>) => eval(<val1> + <val2>)

def my_macro(<addr>, <val>) => {
    er0 = <addr>
    er2 = <val>
}
```

## 9. Functions
* **Syntax:**
  - Multi-line block:
    ```
    func <function>(<args>) {
        <code>
    }
    ```
  - Standalone call: `<function>(<args>)`
  - Single-line return (can be assigned to variables/registers):
    `func <function>(<args>) { return <expression> }`

```
func greet(person) {
  "Hello,~{person}!"
}
greet("Alice")

func add(x, y) { return x + y }
r1 = add(5, 10)
```

## 10. Location & Alignment Directives
* **Syntax:**
  - `org <addr_org>` (sets mapping origin address; skip if using `@set` inline `at`)
  - `backup <addr_backup>` (sets backup storage address)

```
org 0xe9e0
backup 0xd000
```

## 11. Phased Memory Blocks (Sections)
* **Syntax:**
  - `@section.<section> [at <addr_org> backup <addr_backup>]`
  - `@set.<section> [at <addr_org> backup <addr_backup>]`

```
@set.main at 0xe9e0 backup 0xf000
0x1234

@section.launcher at 0xd180
r1 = 0x5
```

## 12. Build Configuration (`@build`)
* **Syntax:**
  - Block form:
    ```
    @build {
        emu.inj = <true|false>
        emu.inj_file = "<file_name>"
        emu.inj_var = "<name_var>"
        emu.inj_adr[<section>] = <address>
        line.bytes = <count>
        line.gadgets = <base_offset>
        output.file = <true|false>
        output.file_name = "<file_name>"
    }
    ```
  - Inline form: `@build <key> = <value>; ...;`

```
@build {
    emu.inj = true
    emu.inj_file = "payload.txt"
    emu.inj_var = "payload"
    line.bytes = 16
    line.gadgets = 0x30300000
    output.file = true
    output.file_name = "build_output.txt"
}
```

## 13. Compile-Time Evaluation & Arithmetic
* **Syntax (direct expressions — no `eval()` or `calc()` required):**
  - `<expression>` (e.g., `a = 1 + 2`, `er14 = adr(ac) + 0x0e`, `$target + dist.main`)
  - `eval(<expression>)` (legacy alias, identical to writing `<expression>` directly)
  - `calc(<expression>)` (legacy alias, identical to writing `<expression>` directly)
  - `adr_arith <label1> <+/-> adr_arith <label2> ...`
  - `adr_arith [<offset1>] <label1> <+/-> adr_arith [<offset2>] <label2> ...`
  - **Add/Subtract Byte-Width Rule** (when not assigned to a register):
    - `+`: minimum byte width = `max(bytes(a), bytes(b))` (e.g., `0x01 + 0x0002` → `03 00`, `0x01 + 0x00000002` → `03 00 00 00`).
    - `-`: minimum byte width = `min(bytes(a), bytes(b))` (e.g., `0x0005 - 0x01` → `04`, `0x00000005 - 0x01` → `04`).
    - If the actual result does not fit in that width, it auto-expands to avoid silent truncation (e.g., `0x0200 - 0x01` → `ff 01`, `adr(target) - 0x02` → `2e d7`).
  - **Indexing & Slicing:**
    - Supports `[index]` and `[start:end]` / `[start:end:step]` (including `[:end]`, `[start:]`, `[:]`, negative indices, and negative steps).
    - Works on `adr(...)[...]`, `eval(...)[...]` / `calc(...)[...]`, `(...)[...]`, variables (`int`, `adr`, strings `"..."`, `[1; 2; 3]` lists), returning functions, and byte-emitting functions without `return` (captures emitted bytes, including deferred expressions).

```
var x = 0x1 + 0x2 * 0x3                   # Evaluates to 0x7
er14 = $target + dist.main
eval(0x1 + 0x2 * 0x3)                     # Legacy alias -> 0x7
eval(a) + (b)                             # Normal compound expression
calc(adr(label1) - adr(label2))
adr_arith start - adr_arith end
adr_arith [+4] start - adr_arith [-2] end

0x01 + 0x0002                             # -> 03 00 (2 bytes)
0x0005 - 0x01                             # -> 04 (1 byte)
(0x123456)[0:2]                           # -> 56 34
eval(adr(zero, 0x1234))[0]                # -> 34
var s = "hello" ; s[0:3]                  # -> "hel"
var arr = [1; 2; 3] ; arr[1]              # -> 02
```

## 14. Compile-Time Loops & Padding
* **Loops:**
  - `loop <range> { <code> }`
  - `repeat <range> { <code> }`
* **Padding:**
  - `fill(<count>, [<value>])`: Fills `<count>` bytes with `<value>` (default 0).
  - `align(<size>, [<value>])`: Pads bytes until the address is a multiple of `<size>`.
  - `pad(<offset>, [<value>])`: Pads bytes until the section length reaches `<offset>`.
  - `pad_abs(<address>, [<value>])`: Pads bytes until the absolute address reaches `<address>`.

```
loop 4 {
  0x67
}

fill(16, 0xFF)
align(4)
pad(0x100, 0x00)
```

## 15. Embedded Python Scripting
* **Syntax:** `@python { <python_code> }`
* Allows executing Python code directly during compilation. Variables can be injected into the compiler environment (`loader.vars_dict`).

```
@python {
    # Complex Python logic
    loader.vars_dict["calculated_val"] = 0x1234 * 2
}
var my_val = calculated_val
```

## 16. Line Continuation & Multi-line
* **Syntax:**
  - Use `\` at the end of a line to continue a raw statement.
  - Parentheses `()`, brackets `[]`, or braces `{}` automatically support multi-line without `\`.

```
hex 30 \
31

eval(
    0x01 + 0x02
)
```

## 17. Custom Syntax Plugins & Safety Limits
* **Custom Syntax Plugin API:**
  - **Python** (`libcompiler/extensions.py`): `@syntax_rule("pattern {arg}")` or `register_syntax(keyword, parser_fn, mode="parser")`
  - **JavaScript** (`libcompiler_js/main.js`): `registerSyntax("pattern {arg}", handler)` or `mode: "parser"`
* **Interpreter Safety Limits (Python & JS):**
  - `MAX_EXPAND_BYTES = 1000` for `fill()`, `align()`, `pad()`, `pad_abs()`, and `repeat` / `loop`
  - `MAX_OUTPUT_BYTES = 65536` per section
  - `MAX_STEPS = 50000` statements/iterations per section
  - `MAX_CALL_DEPTH = 64` for functions, macros, aliases, and variable evaluation
  - `MAX_SHIFT = 64` (`<<`) and `MAX_EXPONENT = 64` (`**`)

---

**Document Maintainer:** `luongvantam`