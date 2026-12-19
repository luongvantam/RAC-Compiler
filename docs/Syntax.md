# Notation

```
<...> : value to be replaced
[...] : optional
... : placeholder for something else
```

# alias

```
<var/reg/gadget/label/...> as <new_name>
@using <new_name> = <target>
<new_name>

@section.<old_name> [at ... backup ...] as <new_name>
# if using sizeof(<new_name>) it will automatically map to sizeof(<old_name>)
```

# @using number base & bare number sequences

```
@using hex          # bare numbers on a line are parsed as hex bytes (e.g. `00 d4 05 00`, `1e, 00`)
@using dec          # (default) bare number sequences are decimal (e.g. `10 20, 300`)
```

# define gadget

```
def {tag} <name_gadget>: <address>

example:
def {memcpy} memcpy_auto_jmp: 0x12345
```

# build (test)

```
@build {
    emu.inj = <true|false>
    emu.inj_file = "<file_name>"
    emu.inj_var = "<name_var>"
    emu.inj_adr[<section>] = <address>

    line.bytes = <hex_bytes_per_line>
    line.gadgets = <>

    output.file = <true|false>
    output.file_name = "<file_name>"

    # these lines can be optionally declared
}

# it can also be declared in a single line
@build ...; ...; ...;
```

# section

```
@section.<section> [at <addr_org> backup <addr_backup>]
@set.<section> [at <addr_org> backup <addr_backup>]
```

# set program location

```
org <addr_org>              # if you use `@set.<section> at <addr_org>` or `@section.<section> at <addr_org>`, then do not use this command.
backup <addr_backup>
```

# variable and register declaration

```
var <var> = <value>
reg <reg> = <value>
<reg> = <value>
<var> = <value>

# Register sizes:
# r<N>: 1 or 2 bytes (no auto-padding: `r0 = 0x01` emits 1 byte so the next line can supply `0x00`, or write `r0 = 0x0001`)
# er<N>: 2 bytes | xr<N>: 4 bytes | qr<N>: 8 bytes | lr: 4 bytes
```

# call variable

```
<name_var>      # like `a`, `b`, `c`, `var`, ...
```

# data type

```
<int(hex) like 0x02>
hex <int(hex)>
bin <binary bits>       # e.g. `bin 1010_0101 0b00001111, 11110000` (big-endian bytes)

"<string>"
"<f-string (ex : "hello {name + 1}")>"
'<token string>'

[
    <list>
    ...
    ...
]
[<list>;...;...]

pr_length               # length of section

dist.<section>          # distance backup to src
sizeof(<section>)       # like pr_length
```

# function

```
func <function>(<args>) {
    <code>
}
<function>(<args>)
```

```
# like `lambda <name>: <args> => <expression>`
func <function>(<args>) {
    return <expression>
}

# can be used to assign to a variable or register
# however, it must be on a single line
```

# repeat & padding

```
repeat <range> {
    <code>
}
loop <range> {
    <code>
}

fill(<count>, [<value>])        # fill <count> bytes with <value> (default 0)
align(<size>, [<value>])        # pad bytes until address is multiple of <size>
pad(<offset>, [<value>])        # pad bytes until section length reaches <offset>
pad_abs(<address>, [<value>])   # pad bytes until absolute address reaches <address>
```

# label

```
# label declaration
lbl <label>
lbl <label> at <address>
<label>:

# get the label address
adr(<label>)
adr(<label>, <offset>)
adr(<label>, <offset>, <base_addr>)
adr(<label>)[<index>]   # get byte at index (0 = lower byte, 1 = upper byte)
$<label>                # shorthand for adr(<label>), e.g. `$main`, `$loop + dist.main`, `$tbl[0]`
adr($)      # current address of this line
pr_org()    # origin address of the current section
pr_org(<section>)
pr_backup() # backup address of the current section
pr_backup(<section>)

# jump to label
goto <label>            # it's `er14 = adr(<label>) - 0x02; sp = er14, pop er14`
goto_er14 <label>       # jump using er14
goto_er6 <label>        # jump using er6
```

# call gadget

```
def <gadget> : <address>            # define a new gadget into command_dict
call <address/function_name>        # like `call 0x17b34`
```

# calculate (direct expressions — no eval() or calc() required)

```
<expression>                # e.g. `a = 1 + 2`, `er14 = adr(ac) + 0x0e`, `$target + dist.main`
eval(<expression>)          # legacy alias, identical to writing `<expression>` directly
calc(<expression>)          # legacy alias, identical to writing `<expression>` directly
```

# Comment

```
# <comment>
/*
    <big comment>
*/
```

---

# New Updates (Draft)

### Line Continuation

```
# Use \ at the end of the line to continue the statement
hex 30 \
31

# Write parentheses expressions on multiple lines
eval(
    0x01 + 0x02
)
```

### Dynamic macro

```
# Single-line format
def add_hex(<val1>, <val2>) => eval(<val1> + <val2>)

# Block format
def my_macro(<addr>, <val>) => {
    er0 = <addr>
    er2 = <val>
}
```

### Legacy Syntax (HD Compiler)

These are syntaxes from the HD compiler. They are still supported for backward compatibility, but it is not recommended to use them together with the new eval() expressions as they can cause parsing errors.

```
str "<string>"
str <var> "<var_string>"        # variable declaration
str <var>                       # it's `str "<var_string>"`

adr_of <label>
adr_of [<offset>] <label>
adr_of [<offset>][<base_addr>] <label>

adr_arith <label1> <+/-> adr_arith <label2> <+/-> ...
adr_arith [<offset1>] <label1> <+/-> adr_arith [<offset2>] <label2> <+/-> ...
```

---

# Custom Syntax Plugins & Safety Limits

### Custom Syntax Plugin API
- **Python** (`libcompiler/extensions.py`): `@syntax_rule("pattern {arg}")` or `register_syntax(keyword, parser_fn, mode="parser")`
- **JavaScript** (`libcompiler_js/main.js`): `registerSyntax("pattern {arg}", handler)` or `mode: "parser"`

### Interpreter Safety Limits (Python & JS)
- `MAX_EXPAND_BYTES = 1000` for `fill()`, `align()`, `pad()`, `pad_abs()`, and `repeat` / `loop`
- `MAX_OUTPUT_BYTES = 65536` per section
- `MAX_STEPS = 50000` statements/iterations per section
- `MAX_CALL_DEPTH = 64` for functions, macros, aliases, and variable evaluation
- `MAX_SHIFT = 64` (`<<`) and `MAX_EXPONENT = 64` (`**`)
