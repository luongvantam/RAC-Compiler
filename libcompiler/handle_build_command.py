from libcompiler.i18n import t
import os, re

from libcompiler import utils

def _parse_config_lines(lines, cfg):
    for part in lines:
        if not (part := utils.del_inline_comment(part).strip()) or "=" not in part: continue
        k, v = [x.strip() for x in part.split("=", 1)]
        if v in ("true", "false"): v = v == "true"
        elif v.startswith(('"','\'')) and v.endswith(('"','\'')): v = v[1:-1]
        else:
            try: v = int(v, 0)
            except ValueError: pass
        cfg[k] = v

def parse_build_block(raw_content, safe_mode=False):
    cfg = {}
    if not safe_mode and os.path.exists("local.txt"): _parse_config_lines(open("local.txt", "r", encoding="utf-8").read().replace("\n", ";").split(";"), cfg)
    
    text = "\n".join(raw_content)
    if m := re.search(r'@build\s*\{([^}]*)\}', text, re.DOTALL):
        _parse_config_lines(m.group(1).replace("\n", ";").split(";"), cfg)
        text = text[:m.start()] + ("\n" * m.group(0).count("\n")) + text[m.end():]
        
    if 'line.gadgets' in cfg:
        from libcompiler import loader
        offset = cfg['line.gadgets']
        for cmd, (adr, tags) in loader.commands.items():
            loader.commands[cmd] = (adr + offset, tags)
        loader.gadgets_offset_applied = True
        
    return cfg, text.splitlines()

def _format_toks(toks, lb, quickcpy, pad_quickcpy=True):
    if not (isinstance(lb, int) and lb > 0):
        return [" ".join(toks)] if toks else []
    use_qc = quickcpy and pad_quickcpy
    if use_qc and toks:
        block = lb * 6
        if rem := len(toks) % block:
            toks = toks + ["00"] * (block - rem)
    chunks = [" ".join(toks[i:i+lb]) for i in range(0, len(toks), lb)]
    if use_qc:
        out = []
        for idx, chunk in enumerate(chunks):
            if idx > 0 and idx % 6 == 0:
                out.append("")
            out.append(chunk)
        return out
    return chunks

def _parse_section_backups(stdout_str):
    # Matches: === 0xd730 -> 0xd8a4 (0xe9e0 -> 0xeb54) (372 bytes - 0x174 bytes) ===
    backups = {}
    for m in re.finditer(r"===\s*(0x[0-9a-fA-F]+)\s*->\s*(0x[0-9a-fA-F]+)(?:\s*\((0x[0-9a-fA-F]+)\s*->\s*(0x[0-9a-fA-F]+)\))?", stdout_str):
        org_s, org_e, bk_s, bk_e = m.groups()
        backups[int(org_s, 16)] = (int(org_e, 16), int(bk_s, 16) if bk_s else None, int(bk_e, 16) if bk_e else None)
    return backups

def _eval_guide_cond(expr, scope):
    expr = expr.strip()
    neg = False
    if expr.startswith("not "):
        neg, expr = True, expr[4:].strip()
    elif expr.startswith("!"):
        neg, expr = True, expr[1:].strip()

    res = False
    if m := re.match(r"^([a-zA-Z0-9_.]+)\s*(==|!=|>=|<=|>|<)\s*(.+)$", expr):
        lhs_k, op, rhs_s = m.group(1), m.group(2), m.group(3).strip().strip("\"'")
        lhs_v = scope.get(lhs_k, "")
        try:
            lv, rv = int(lhs_v, 0), int(rhs_s, 0)
            res = {"==": lv == rv, "!=": lv != rv, ">=": lv >= rv, "<=": lv <= rv, ">": lv > rv, "<": lv < rv}[op]
        except ValueError:
            ls = str(lhs_v)
            res = {"==": ls == rhs_s, "!=": ls != rhs_s, ">=": ls >= rhs_s, "<=": ls <= rhs_s, ">": ls > rhs_s, "<": ls < rhs_s}[op]
    else:
        v = str(scope.get(expr, "")).strip()
        res = bool(v) and v.lower() not in ("0", "false", "none")
    return (not res) if neg else res

def _render_guide_scope(text, scope):
    # Resolve <if cond>...</if> (innermost first, supports optional <else/>)
    if_pat = re.compile(r"<if\s+([^>]+)>((?:(?!</?if\b).)*?)</if>", re.DOTALL | re.IGNORECASE)
    while True:
        new_text = if_pat.sub(
            lambda m: (
                (parts := re.split(r"<else\s*/?>", m.group(2), maxsplit=1, flags=re.IGNORECASE))
                and (parts[0] if _eval_guide_cond(m.group(1), scope) else (parts[1] if len(parts) > 1 else ""))
            ),
            text,
        )
        if new_text == text:
            break
        text = new_text
    # Resolve <tag> and self-closing <tag/>
    return re.sub(r"<([a-zA-Z0-9_.]+)\s*/?>", lambda m: scope.get(m.group(1), m.group(0)), text)

def _render_guide(template, results, stdout_str, lb, quickcpy, full_out, model=None, base_name="guide"):
    backups = _parse_section_backups(stdout_str)
    total = sum(len(b) for _, _, b in results)
    model_str = str(model or "")
    vals = {
        "model": model_str,
        "MODEL": model_str.upper(),
        "file": str(base_name),
        "section_count": str(len(results)),
        "sections": str(len(results)),
        "total_size": str(total),
        "total": str(total),
        "total_size_hex": f"0x{total:x}",
        "total_hex": f"0x{total:x}",
        "labels": "\n".join(ln for ln in stdout_str.splitlines() if ln.startswith("Label ")),
        "full_output": full_out,
        "output": full_out,
    }
    section_items = []
    for idx, (name, addr, b) in enumerate(results, 1):
        org_e, bk_s, bk_e = backups.get(addr, (addr + len(b), None, None))
        toks = [f"{x:02x}" if isinstance(x, int) else str(x) for x in b]
        raw_fmt = "\n".join(_format_toks(toks, lb, quickcpy, pad_quickcpy=(addr != 0xd180)))
        raw_plain = " ".join(toks)
        sec_vals = {
            "index": str(idx),
            "name": str(name or f"section_{idx}"),
            "org": f"0x{addr:04x}",
            "org_HEX": f"0x{addr:04X}",
            "org_raw": f"{addr:04x}",
            "org_end": f"0x{org_e:04x}",
            "backup": f"0x{bk_s:04x}" if bk_s is not None else "",
            "backup_HEX": f"0x{bk_s:04X}" if bk_s is not None else "",
            "backup_raw": f"{bk_s:04x}" if bk_s is not None else "",
            "backup_end": f"0x{bk_e:04x}" if bk_e is not None else "",
            "size": str(len(b)),
            "size_hex": f"0x{len(b):x}",
            "raw": raw_fmt,
            "plain": raw_plain,
        }
        section_items.append(sec_vals)
        # Short dot syntax: <s1.org>, <main.raw>, and bare <s1> / <main> -> raw bytes
        for sk in ([f"s{idx}"] + ([str(name)] if name else [])):
            vals[sk] = raw_fmt
            for field, val in sec_vals.items():
                vals[f"{sk}.{field}"] = val
        # Classic underscore syntax: <org_section_1>, <backup_section_1_HEX>, <raw_section_1>
        for k in [f"section_{idx}"] + ([str(name)] if name else []):
            vals[f"name_{k}"] = sec_vals["name"]
            vals[f"org_{k}"] = sec_vals["org"]
            vals[f"org_{k}_HEX"] = sec_vals["org_HEX"]
            vals[f"org_{k}_raw"] = sec_vals["org_raw"]
            vals[f"org_end_{k}"] = sec_vals["org_end"]
            vals[f"backup_{k}"] = sec_vals["backup"]
            vals[f"backup_{k}_HEX"] = sec_vals["backup_HEX"]
            vals[f"backup_{k}_raw"] = sec_vals["backup_raw"]
            vals[f"backup_end_{k}"] = sec_vals["backup_end"]
            vals[f"size_{k}"] = sec_vals["size"]
            vals[f"size_hex_{k}"] = sec_vals["size_hex"]
            vals[f"raw_{k}"] = raw_fmt
            vals[f"raw_plain_{k}"] = raw_plain

    def _expand_loop(m):
        attrs_str, body = m.group(1) or "", m.group(2)
        if body.startswith("\n"):
            body = body[1:]
        if body.endswith("\n"):
            body = body[:-1]
        attrs = dict(re.findall(r'(\w+)\s*=\s*"([^"]*)"', attrs_str))
        only = {x.strip() for x in attrs["only"].split(",") if x.strip()} if "only" in attrs else None
        skip = {x.strip() for x in attrs["skip"].split(",") if x.strip()} if "skip" in attrs else set()
        has_backup = attrs.get("backup", "").lower()

        rendered_parts = []
        for sec_vals in section_items:
            nm = sec_vals["name"]
            if only is not None and nm not in only:
                continue
            if nm in skip:
                continue
            if has_backup == "true" and not sec_vals["backup"]:
                continue
            if has_backup == "false" and sec_vals["backup"]:
                continue
            local = dict(vals)
            local["s"] = sec_vals["raw"]
            for field, val in sec_vals.items():
                local[f"s.{field}"] = val
            rendered_parts.append(_render_guide_scope(body, local))
        sep = attrs.get("sep", "\n\n").replace("\\n", "\n")
        return sep.join(rendered_parts)

    out = re.sub(r"<for_sections(\s+[^>]*)?>(.*?)</for_sections>", _expand_loop, template, flags=re.DOTALL | re.IGNORECASE)
    return _render_guide_scope(out, vals)

def handle_build_output(cfg, results, stdout_str, safe_mode=False, input_file=None, model=None):
    quickcpy = bool(cfg.get("line.quickcpy"))
    fmt_lines, lb = [], (16 if quickcpy else cfg.get("line.bytes"))

    cur_addr = None
    for ln in stdout_str.splitlines():
        if m := re.match(r"===\s*(0x[0-9a-fA-F]+)\s*->", ln):
            cur_addr = int(m.group(1), 16)
        if isinstance(lb, int) and lb > 0:
            if ":" in ln and not ln.startswith("Address"):
                addr, b_str = ln.split(":", 1)
                fmt_lines.append(addr.strip() + ":")
                fmt_lines.extend(_format_toks(b_str.split(), lb, quickcpy, pad_quickcpy=(cur_addr != 0xd180)))
                continue
            elif not ln.startswith("=") and ln.strip() and all(len(c) <= 6 for c in ln.split()):
                fmt_lines.extend(_format_toks(ln.split(), lb, quickcpy, pad_quickcpy=(cur_addr != 0xd180)))
                continue
        fmt_lines.append(ln)

    final_out = "\n".join(fmt_lines)
    guide_written = False
    if cfg.get("output.guide") and results:
        gpath = cfg.get("output.guide_file", os.path.join("create_guide", "guide_temp.xml"))
        if os.path.exists(gpath):
            base_name = cfg.get("output.guide_name") or (
                os.path.splitext(os.path.basename(input_file))[0] if input_file else "guide"
            )
            tmpl = open(gpath, "r", encoding="utf-8").read()
            guide_out = _render_guide(tmpl, results, stdout_str, lb, quickcpy, final_out, model=model, base_name=base_name)
            if not safe_mode:
                os.makedirs("create_guide", exist_ok=True)
                out_md = os.path.join("create_guide", f"{base_name}.md")
                open(out_md, "w", encoding="utf-8").write(guide_out)
                print(t("msg_output_written", file=out_md))
            else:
                print(guide_out)
            guide_written = True
        else:
            print(f"[warning] guide template not found: {gpath}")

    if not guide_written and final_out: print(final_out)
    
    if safe_mode:
        return
        
    if cfg.get("output.file") and (fn := cfg.get("output.file_name")):
        open(fn, "w", encoding="utf-8").write(final_out + "\n")

        print(t("msg_output_written", file=fn))
        
    if cfg.get('emu.inj') and (ef := cfg.get('emu.inj_file')) and (ev := cfg.get('emu.inj_var')) and results:
        entries = [f"    {cfg.get(f'emu.inj_addr[{n}]', cfg.get(f'emu.inj_adr[{n}]', a)):#06x} = \"{' '.join(f'{x:02x}' if isinstance(x, int) else str(x) for x in b)}\"" for n, a, b in results]
        new_block = f"{ev} = {{\n" + ",\n".join(entries) + "\n}"
        
        inj_content = open(ef, 'r', encoding='utf-8').read() if os.path.exists(ef) else ""
        if re.search(rf'^{re.escape(ev)}\s*=\s*\{{.*?\}}', inj_content, re.M | re.S):
            inj_content = re.sub(rf'^{re.escape(ev)}\s*=\s*\{{.*?\}}', new_block, inj_content, flags=re.M | re.S)
        else:
            inj_content = inj_content.rstrip()
            inj_content += (",\n" if inj_content.endswith('}') else "\n" if inj_content else "") + new_block
            
        open(ef, 'w', encoding='utf-8').write(inj_content)

        print(t("msg_file_written", file=ef))
