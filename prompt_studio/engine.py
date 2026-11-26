"""Prompt Studio engine: a pure Python port of the app's "CORE ENGINE (no DOM)".

Source of truth: guyanonymous_prompt_studio.html (Guyanonymous' Prompt Studio),
the block between the CORE ENGINE and UI banners. For the same files, template,
options and seed, render() gives exactly the same text as the app. Parity is
checked by tests/test_engine.py against tests/vectors.json, which the app repo
generates with tools/make_vectors.mjs.

Standard library only, no WebUI imports. Python 3.10+.

Exactness notes (see docs/specs/ENGINE.md section 2):
- 32-bit maths in xmur3/mulberry32 are done modulo 2**32.
- JS trim() and regex \\s use their own whitespace set (JS_WS below), so every
  ported regex uses explicit character classes.
- Choice/line position keys match the JS strings character for character.
"""
from __future__ import annotations

import math
import os
import re
from dataclasses import dataclass, field

__all__ = [
    "Options", "Library", "Entry", "Result",
    "evaluate", "render", "finalize", "flat", "has_syntax",
    "xmur3", "mulberry32", "affix_seed", "parse", "norm_name", "js_trim",
    "MAX_DEPTH",
]

MAX_DEPTH = 30
_M32 = 0xFFFFFFFF

# JS whitespace (trim() and regex \s): ECMAScript WhiteSpace + LineTerminator.
JS_WS = ("\t\n\x0b\x0c\r   "
         "           "
         "    　﻿")
_WS = "[\t\n\x0b\x0c\r    -     　﻿]"
_NWS = "[^\t\n\x0b\x0c\r    -     　﻿]"
_DOT = "[^\n\r  ]"   # JS '.' without the s flag


def js_trim(s: str) -> str:
    """String.prototype.trim()."""
    return s.strip(JS_WS)


# --------------------------------------------------------------------------
# Options
# --------------------------------------------------------------------------
@dataclass
class Options:
    inline: bool = False       # {a|b} choices                       (JS opts.inline)
    weights: bool = False      # 3:: weights                         (JS opts.weights)
    vars: bool = True          # ${name=...}, ${name}, __file$name__, $$  (JS opts.vars)
    comments: bool = True      # '#' lines skipped                   (JS opts.comments)
    one_para: bool = True      # finalize                            (JS opts.onePara)
    tidy: bool = False         # finalize                            (JS opts.tidy)
    subfolders: bool = True
    mark_missing: bool = True  # True = JS markers (parity mode); False = WebUI mode

    _JS_NAMES = {"onePara": "one_para"}

    @classmethod
    def from_js(cls, d: dict, **extra) -> "Options":
        """Build from the app's option names (onePara, tidy, inline, ...)."""
        kw = {}
        for k, v in d.items():
            k = cls._JS_NAMES.get(k, k)
            if k in cls.__dataclass_fields__:
                kw[k] = bool(v)
        kw.update(extra)
        return cls(**kw)


# --------------------------------------------------------------------------
# Seeded randomness (exact ports)
# --------------------------------------------------------------------------
def _imul(a: int, b: int) -> int:
    return (a * b) & _M32


def xmur3(s: str) -> int:
    """xmur3 over the UTF-16 code units of s; returns an unsigned 32-bit int."""
    units = s.encode("utf-16-le", "surrogatepass")
    n = len(units) // 2
    h = (1779033703 ^ n) & _M32
    for k in range(n):
        c = units[2 * k] | (units[2 * k + 1] << 8)
        h = _imul(h ^ c, 3432918353)
        h = ((h << 13) | (h >> 19)) & _M32
    h = _imul(h ^ (h >> 16), 2246822507)
    h = _imul(h ^ (h >> 13), 3266489909)
    return (h ^ (h >> 16)) & _M32


def mulberry32(a: int):
    """Returns a function giving floats in [0, 1), like the JS closure."""
    state = [a & _M32]

    def rnd() -> float:
        a2 = (state[0] + 0x6D2B79F5) & _M32
        state[0] = a2
        t = _imul(a2 ^ (a2 >> 15), 1 | a2)
        t = ((t + _imul(t ^ (t >> 7), 61 | t)) & _M32) ^ t
        return ((t ^ (t >> 14)) & _M32) / 4294967296
    return rnd


def _seed_str(seed) -> str:
    # JS String(seed); seeds are integers.
    if isinstance(seed, float) and seed.is_integer():
        seed = int(seed)
    return str(seed)


def _pick_index(seed, key: str, n: int) -> int:
    return min(n - 1, math.floor(mulberry32(xmur3(_seed_str(seed) + "|" + key))() * n))


def _pick_weighted(seed, key: str, cum: list) -> int:
    r = mulberry32(xmur3(_seed_str(seed) + "|" + key))() * cum[-1]
    for i, c in enumerate(cum):
        if r < c:
            return i
    return len(cum) - 1


def affix_seed(seed: int, tag: str) -> int:
    """Seed for prefix/suffix/negative fields: xmur3(f"{seed}|{tag}")."""
    return xmur3(f"{_seed_str(seed)}|{tag}")


# --------------------------------------------------------------------------
# Parsing
# --------------------------------------------------------------------------
_TAG_WITH_VAR = re.compile(r"__([A-Za-z0-9_\-./\\]+?)(?:\$([A-Za-z_][A-Za-z0-9_]*))?__")
_TAG_PLAIN = re.compile(r"__([A-Za-z0-9_\-./\\]+?)__")
_DEF_RE = re.compile(_WS + r"*([A-Za-z_][A-Za-z0-9_]*)" + _WS + r"*(?:=([\s\S]*))?")
_WEIGHT_OPT = re.compile(_WS + r"*([0-9]+(?:\.[0-9]+)?)" + _WS + r"*::" + _WS + "?")
_MULTI_HDR = re.compile(r"([0-9]+)(?:-([0-9]+))?\$\$(?:([^$|{}]*)\$\$)?")
_LINE_WEIGHT = re.compile(r"([0-9]+(?:\.[0-9]+)?)" + _WS + r"*::" + _WS + "*(" + _DOT + "*)")
_TXT_SUFFIX = re.compile(r"\.txt\Z", re.IGNORECASE | re.ASCII)


def _tag_re(opts: Options):
    return _TAG_WITH_VAR if opts.vars else _TAG_PLAIN


def norm_name(s: str) -> str:
    s = js_trim(s).replace("\\", "/")
    s = _TXT_SUFFIX.sub("", s, count=1)
    if s.startswith("./"):
        s = s[2:]
    elif s.startswith("/"):
        s = s[1:]
    return s.lower()


def _utf16_window(s: str, i: int, units: int) -> str:
    """s.slice(i, i + units) in UTF-16 code units (a split pair is dropped; harmless here)."""
    j, u, n = i, 0, len(s)
    while j < n:
        w = 2 if ord(s[j]) > 0xFFFF else 1
        if u + w > units:
            break
        u += w
        j += 1
    return s[i:j]


class _Parser:
    def __init__(self, src: str, inline: bool, opts: Options):
        self.src, self.inline, self.opts, self.i = src, inline, opts, 0
        self.tre = _tag_re(opts)

    def find_close(self, start: int) -> int:
        d, src = 0, self.src
        for j in range(start, len(src)):
            c = src[j]
            if c == "{":
                d += 1
            elif c == "}":
                d -= 1
                if d == 0:
                    return j
        return -1

    def weight_of(self, o: list):
        if not self.opts.weights or not o or o[0]["t"] != "text":
            return 1
        m = _WEIGHT_OPT.match(o[0]["v"])
        if not m:
            return 1
        o[0]["v"] = o[0]["v"][m.end():]
        if not o[0]["v"]:
            o.pop(0)
        return float(m.group(1))

    def seq(self, in_choice: bool) -> list:
        src, n, opts = self.src, len(self.src), self.opts
        out, buf, depth = [], [], 0

        def flush():
            if buf:
                out.append({"t": "text", "v": "".join(buf)})
                buf.clear()

        while self.i < n:
            i = self.i
            c = src[i]
            nxt = src[i + 1] if i + 1 < n else ""
            if c == "_" and nxt == "_":
                m = self.tre.match(src, i)
                if m:
                    flush()
                    bind = m.group(2) if opts.vars else None
                    out.append({"t": "wc", "name": norm_name(m.group(1)), "raw": m.group(0),
                                "bind": bind.lower() if bind else None})
                    self.i = m.end()
                    continue
            if opts.vars and c == "$":
                if nxt == "$":
                    buf.append("$")
                    self.i = i + 2
                    continue
                if nxt == "{":
                    close = self.find_close(i + 1)
                    m = _DEF_RE.fullmatch(src, i + 2, close) if close > 0 else None
                    if m:
                        at_line_start = i == 0 or src[i - 1] == "\n"
                        flush()
                        nm = m.group(1).lower()
                        raw = src[i:close + 1]
                        if m.group(2) is not None:
                            out.append({"t": "def", "name": nm, "raw": raw,
                                        "body": parse(m.group(2), self.inline, opts)})
                            self.i = close + 1
                            if at_line_start:
                                if self.i < n and src[self.i] == "\r":
                                    self.i += 1
                                if self.i < n and src[self.i] == "\n":
                                    self.i += 1
                        else:
                            out.append({"t": "use", "name": nm, "raw": raw})
                            self.i = close + 1
                        continue
            if self.inline and c == "{" and self.find_close(i) > 0:
                flush()
                self.i = i + 1
                multi = None
                hm = _MULTI_HDR.match(_utf16_window(src, self.i, 120))
                if hm:
                    x = float(hm.group(1))          # JS +"digits" is a double
                    y = float(hm.group(2)) if hm.group(2) is not None else x
                    multi = {"min": min(x, y), "max": max(x, y),
                             "sep": hm.group(3) if hm.group(3) is not None else ", "}
                    self.i += hm.end()
                options, weights = [], []
                while True:
                    o = self.seq(True)
                    weights.append(self.weight_of(o))
                    options.append(o)
                    if self.i < n and src[self.i] == "|":
                        self.i += 1
                        continue
                    break
                if self.i < n and src[self.i] == "}":
                    self.i += 1
                out.append({"t": "choice", "opts": options, "weights": weights, "multi": multi})
                continue
            if in_choice:
                # | splits options only outside ( ) and [ ] opened in this option's text
                if c == "(" or c == "[":
                    depth += 1
                elif (c == ")" or c == "]") and depth > 0:
                    depth -= 1
                elif c == "}" or (c == "|" and depth == 0):
                    break
            buf.append(c)
            self.i = i + 1
        flush()
        return out


def parse(src: str, inline: bool, opts: Options) -> list:
    """Template text -> node list (text, wc, def, use, choice)."""
    return _Parser(src, inline, opts).seq(False)


# --------------------------------------------------------------------------
# Library and entries
# --------------------------------------------------------------------------
_LINE_SPLIT = re.compile(r"\r?\n")


def _set_raw(text: str) -> str:
    return text[1:] if text.startswith("﻿") else text


class _Parsed:
    """An entry's lines for one (comments, weights) setting."""
    __slots__ = ("lines", "w", "act", "cum", "weighted", "asts")

    def __init__(self, raw: str, opts: Options):
        lines, w = [], []
        for l0 in _LINE_SPLIT.split(raw):
            line = js_trim(l0)
            if not line:
                continue
            if opts.comments and line.startswith("#"):
                continue
            wt = 1
            if opts.weights:
                m = _LINE_WEIGHT.fullmatch(line)
                if m:
                    wt = float(m.group(1))
                    line = js_trim(m.group(2))
                    if not line:
                        continue
            lines.append(line)
            w.append(wt)
        self.lines, self.w = lines, w
        self.act = [i for i in range(len(lines)) if w[i] > 0]
        self.weighted = any(w[i] != 1 for i in self.act)
        if self.weighted:
            t, cum = 0, []
            for i in self.act:
                t += w[i]
                cum.append(t)
            self.cum = cum
        else:
            self.cum = None
        self.asts = {}

    def ast(self, i: int, opts: Options) -> list:
        k = (i, opts.inline, opts.vars)
        a = self.asts.get(k)
        if a is None:
            a = self.asts[k] = parse(self.lines[i], opts.inline, opts)
        return a

    def pick(self, seed, key: str) -> int:
        if self.weighted:
            return self.act[_pick_weighted(seed, key, self.cum)]
        return self.act[_pick_index(seed, key, len(self.act))]


class Entry:
    """One wildcard file. Text is read lazily and cached by (mtime, size)."""

    def __init__(self, key: str, path: str, file: str | None = None, virtual_text: str | None = None):
        self.key, self.path, self.file, self.virtual_text = key, path, file, virtual_text
        self.raw: str | None = None
        self.error: str | None = None
        self._sig = None
        self._parsed: dict = {}

    def _read(self):
        if self.virtual_text is not None:
            if self.raw is None:
                self.raw, self.error = _set_raw(self.virtual_text), None
            return
        try:
            st = os.stat(self.file)
            sig = (st.st_mtime_ns, st.st_size)
        except OSError as err:
            if self._sig != "error":
                self.raw, self.error, self._sig, self._parsed = "", str(err), "error", {}
            return
        if sig == self._sig and self.raw is not None:
            return
        try:
            with open(self.file, "rb") as fh:
                data = fh.read()
            # The browser's File.text() drops one UTF-8 BOM; setRaw() drops one more U+FEFF.
            self.raw, self.error = _set_raw(data.decode("utf-8-sig")), None
        except (OSError, UnicodeDecodeError) as err:
            self.raw, self.error = "", str(err)
        self._sig, self._parsed = sig, {}

    def load(self, opts: Options) -> _Parsed:
        self._read()
        k = (opts.comments, opts.weights)
        p = self._parsed.get(k)
        if p is None:
            p = self._parsed[k] = _Parsed(self.raw, opts)
        return p


def _utf16_key(s: str):
    return s.encode("utf-16-be", "surrogatepass")


class Library:
    """A folder of *.txt wildcard files. Key = relative path without .txt, lower case."""

    def __init__(self, root=None, subfolders: bool = True):
        self.root = os.fspath(root) if root is not None else None
        self.subfolders = subfolders
        self.index: dict[str, Entry] = {}
        self.aliases: dict[str, str] = {}
        if self.root is not None:
            self.rescan()

    @classmethod
    def from_dict(cls, files: dict, subfolders: bool = True) -> "Library":
        """In-memory library (path -> text), indexed like the app's installIndex()."""
        lib = cls(None, subfolders)
        for path, text in files.items():
            path = path.replace("\\", "/")
            if not subfolders and "/" in path:
                continue
            key = _TXT_SUFFIX.sub("", path, count=1).lower()
            lib.index[key] = Entry(key, path, None, text)
        lib._rebuild_aliases()
        return lib

    def rescan(self):
        old = self.index
        self.index = {}
        if self.root and os.path.isdir(self.root):
            for rel, full in self._walk(self.root, ""):
                key = _TXT_SUFFIX.sub("", rel, count=1).lower()
                e = old.get(key)
                if e is None or e.file != full:
                    e = Entry(key, rel, full)
                self.index[key] = e
        self._rebuild_aliases()

    def _walk(self, folder: str, prefix: str):
        try:
            items = sorted(os.scandir(folder), key=lambda d: d.name)
        except OSError:
            return
        for d in items:
            try:
                if d.is_file():
                    if _TXT_SUFFIX.search(d.name):
                        yield prefix + d.name, d.path
                elif d.is_dir():
                    if self.subfolders and not d.name.startswith(".") and d.name.lower() != "node_modules":
                        yield from self._walk(d.path, prefix + d.name + "/")
            except OSError:
                continue

    def _rebuild_aliases(self):
        self.aliases = {}
        for k in sorted(self.index, key=_utf16_key):
            base = k.split("/")[-1]
            if base not in self.aliases:
                self.aliases[base] = k

    def resolve(self, name: str) -> Entry | None:
        if name in self.index:
            return self.index[name]
        k = self.aliases.get(name.split("/")[-1])
        return self.index.get(k) if ("/" not in name and k) else None


# --------------------------------------------------------------------------
# Evaluation
# --------------------------------------------------------------------------
def _new_issues() -> dict:
    return {"missing": set(), "empty": set(), "cyclic": set(),
            "undefined_vars": set(), "unused_vars": set(), "conflicts": set()}


def _scan_defs(nodes: list, defs: dict, issues):
    def add(name, body, src):
        if name not in defs:
            defs[name] = {"body": body, "src": src}
        elif issues is not None and (src == "def" or defs[name]["src"] != src):
            issues["conflicts"].add(name)

    for n in nodes:
        t = n["t"]
        if t == "def":
            add(n["name"], n["body"], "def")
            _scan_defs(n["body"], defs, issues)
        elif t == "wc" and n["bind"]:
            add(n["bind"], [{"t": "wc", "name": n["name"], "raw": n["raw"], "bind": None}], n["name"])
        elif t == "choice":
            for o in n["opts"]:
                _scan_defs(o, defs, issues)
    return defs


def _choose_pool(n: dict):
    ws = n["weights"]
    idxs = [i for i, w in enumerate(ws) if w > 0]
    if not idxs:
        return list(range(len(n["opts"]))), None
    cum = None
    if any(ws[i] != 1 for i in idxs):
        t, cum = 0, []
        for i in idxs:
            t += ws[i]
            cum.append(t)
    return idxs, cum


def _single_wc(n: dict):
    o = n["opts"]
    if len(o) == 1 and len(o[0]) == 1 and o[0][0]["t"] == "wc" and not o[0][0].get("bind"):
        return o[0][0]
    return None


class _Ctx:
    __slots__ = ("seed", "overrides", "forced", "issues", "defs", "vars", "vstack",
                 "used", "lib", "opts", "loaded")

    def with_seed(self, seed):
        if seed == self.seed:
            return self
        c = _Ctx()
        for s in _Ctx.__slots__:
            setattr(c, s, getattr(self, s))
        c.seed = seed
        return c

    def load(self, e: Entry) -> _Parsed:
        p = self.loaded.get(id(e))
        if p is None:
            p = self.loaded[id(e)] = e.load(self.opts)
        return p


def _miss(ctx: _Ctx, marker: str, raw: str) -> dict:
    return {"k": "miss", "v": marker if ctx.opts.mark_missing else raw}


def _eval_var(name: str, ctx: _Ctx, depth: int, stack: list, raw: str | None = None):
    if name in ctx.vars:
        return ctx.vars[name]
    d = ctx.defs.get(name)
    if d is None:
        return None
    if name in ctx.vstack:
        ctx.issues["cyclic"].add("$" + name)
        return {"name": name, "seed": ctx.seed,
                "kids": [_miss(ctx, f"[Circular: ${name}]", raw or "${" + name + "}")]}
    ctx.vstack.append(name)
    key = "$" + name
    seed = ctx.overrides[key] if key in ctx.overrides else ctx.seed
    kids = _eval_nodes(d["body"], key, ctx.with_seed(seed), depth + 1, stack)
    ctx.vstack.pop()
    v = {"name": name, "seed": seed, "kids": kids}
    ctx.vars[name] = v
    return v


def _eval_nodes(nodes: list, path: str, ctx: _Ctx, depth: int, stack: list) -> list:
    out, counts = [], {}
    lib = ctx.lib
    for n in nodes:
        t = n["t"]
        if t == "text":
            out.append({"k": "text", "v": n["v"]})
            continue
        if t == "def":
            if n["name"] not in ctx.defs:
                ctx.defs[n["name"]] = {"body": n["body"], "src": "def"}
            v = _eval_var(n["name"], ctx, depth, stack, n.get("raw"))
            out.append({"k": "def", "name": n["name"], "key": "$" + n["name"], "seed": v["seed"], "kids": v["kids"]})
            continue
        if t == "use" or (t == "wc" and n["bind"]):
            name = n["name"] if t == "use" else n["bind"]
            if t == "wc" and name not in ctx.defs:
                ctx.defs[name] = {"body": [{"t": "wc", "name": n["name"], "raw": n["raw"], "bind": None}], "src": n["name"]}
            v = _eval_var(name, ctx, depth, stack, n.get("raw") if t == "use" else None)
            if v is None:
                ctx.issues["undefined_vars"].add(name)
                out.append(_miss(ctx, f"[Undefined: ${name}]", n.get("raw") or "${" + name + "}"))
                continue
            ctx.used.add(name)
            ck = "$" + name
            cu = counts[ck] = counts.get(ck, 0) + 1
            out.append({"k": "use", "name": name, "via": n["name"] if t == "wc" else None, "key": ck,
                        "pos": f"{path}/${name}@{cu}", "seed": v["seed"], "kids": v["kids"]})
            continue
        if t == "wc":
            nm = n["name"]
            c = counts[nm] = counts.get(nm, 0) + 1
            key = f"{path}/{nm}#{c}"
            e = lib.resolve(nm)
            if e is None:
                ctx.issues["missing"].add(nm)
                out.append(_miss(ctx, f"[Missing: __{nm}__]", n["raw"]))
                continue
            if depth >= MAX_DEPTH or e.key in stack:
                ctx.issues["cyclic"].add(e.key)
                out.append(_miss(ctx, f"[Circular: __{nm}__]", n["raw"]))
                continue
            p = ctx.load(e)
            if not p.act:
                ctx.issues["empty"].add(e.key)
                out.append(_miss(ctx, f"[Empty: __{nm}__]", n["raw"]))
                continue
            seed = ctx.overrides[key] if key in ctx.overrides else ctx.seed
            fk = ctx.forced.get(key) if ctx.forced else None
            if isinstance(fk, dict):        # chosen line remembered by its text
                fi, ft = fk.get("i"), fk.get("t")
                if ft is not None:
                    if isinstance(fi, int) and 0 <= fi < len(p.lines) and p.lines[fi] == ft:
                        fk = fi
                    else:
                        fk = p.lines.index(ft) if ft in p.lines else -1
                else:
                    fk = fi
            is_forced = fk is not None and 0 <= fk < len(p.lines)
            idx = fk if is_forced else p.pick(seed, key)
            kids = _eval_nodes(p.ast(idx, ctx.opts), f"{key}[{idx}]", ctx.with_seed(seed), depth + 1, stack + [e.key])
            out.append({"k": "wc", "name": nm, "entry": e, "idx": idx, "key": key, "kids": kids,
                        "seed": seed, "forced": is_forced})
            continue
        # inline choice, optionally weighted, optionally "pick several"
        c = counts["{}"] = counts.get("{}", 0) + 1
        key = f"{path}/{{}}#{c}"
        seed = ctx.overrides[key] if key in ctx.overrides else ctx.seed
        cctx = ctx.with_seed(seed)
        multi = n["multi"]
        if multi:
            single = _single_wc(n)
            fe = fp = None
            if single:
                e = lib.resolve(single["name"])
                if e is None:
                    ctx.issues["missing"].add(single["name"])
                    out.append(_miss(ctx, f"[Missing: __{single['name']}__]", single["raw"]))
                    continue
                if depth >= MAX_DEPTH or e.key in stack:
                    ctx.issues["cyclic"].add(e.key)
                    out.append(_miss(ctx, f"[Circular: __{single['name']}__]", single["raw"]))
                    continue
                fe, fp = e, ctx.load(e)
                pool = [(i, fp.w[i]) for i in fp.act]
            else:
                ws = n["weights"]
                pool = [(i, ws[i] if ws[i] > 0 else 1) for i in _choose_pool(n)[0]]
            rnd = mulberry32(xmur3(_seed_str(seed) + "|" + key + "|multi"))
            k = min(multi["min"] + math.floor(rnd() * (multi["max"] - multi["min"] + 1)), len(pool))
            avail, chosen = list(pool), []
            while len(chosen) < k and avail:
                total = 0
                for _, w in avail:
                    total += w
                r = rnd() * total
                j = 0
                while j < len(avail) - 1:
                    if r < avail[j][1]:
                        break
                    r -= avail[j][1]
                    j += 1
                chosen.append(avail.pop(j)[0])
            chosen.sort()
            kids = []
            for ti, i in enumerate(chosen):
                if ti:
                    kids.append({"k": "text", "v": multi["sep"]})
                if fe is not None:
                    kids.extend(_eval_nodes(fp.ast(i, ctx.opts), f"{key}[{i}]", cctx, depth + 1, stack + [fe.key]))
                else:
                    kids.extend(_eval_nodes(n["opts"][i], f"{key}[{i}]", cctx, depth + 1, stack))
            out.append({"k": "choice", "key": key, "idx": chosen[0] if chosen else 0, "n": len(pool),
                        "multi": True, "picked": chosen, "kids": kids, "seed": seed})
            continue
        idxs, cum = _choose_pool(n)
        idx = idxs[_pick_weighted(seed, key, cum) if cum else _pick_index(seed, key, len(idxs))]
        kids = _eval_nodes(n["opts"][idx], f"{key}[{idx}]", cctx, depth + 1, stack)
        out.append({"k": "choice", "key": key, "idx": idx, "n": len(n["opts"]), "kids": kids, "seed": seed})
    return out


class Tree(list):
    """evaluate() result: the node list, plus .vars (name -> var node) and .issues."""
    vars: dict
    issues: dict


def evaluate(template: str, seed: int, lib: Library, opts: Options, overrides=None, forced=None,
             issues: dict | None = None) -> Tree:
    """Port of JS evaluate(): returns the node tree for one sample."""
    if issues is None:
        issues = _new_issues()
    ast = parse(template, opts.inline, opts)
    ctx = _Ctx()
    ctx.seed, ctx.overrides, ctx.forced = seed, dict(overrides or {}), forced or None
    ctx.issues, ctx.defs, ctx.vars, ctx.vstack, ctx.used = issues, _scan_defs(ast, {}, issues), {}, [], set()
    ctx.lib, ctx.opts, ctx.loaded = lib, opts, {}
    tree = Tree(_eval_nodes(ast, "", ctx, 0, []))
    for nm in ctx.vars:
        if nm not in ctx.used:
            issues["unused_vars"].add(nm)
    tree.vars, tree.issues = ctx.vars, issues
    return tree


def flat(nodes: list) -> str:
    parts = []
    for n in nodes:
        k = n["k"]
        if k == "def":
            continue
        if k == "text" or k == "miss":
            parts.append(n["v"])
        else:
            parts.append(flat(n["kids"]))
    return "".join(parts)


# --------------------------------------------------------------------------
# finalize / has_syntax / render
# --------------------------------------------------------------------------
_RE_NL_RUN = re.compile(r"[\r\n]+")
_RE_SPTAB = re.compile(r"[ \t]+")
_RE_CRLF = re.compile(r"\r\n?")
_RE_T1 = re.compile(_WS + r"+([,;.!?])")
_RE_T2 = re.compile(r"([,;])(?:" + _WS + r"*[,;])+")
_RE_T3 = re.compile(r"\A" + _WS + r"*[,;]" + _WS + "*")
_RE_T4 = re.compile(_WS + r"*[,;]" + _WS + r"*\Z")
_RE_T5 = re.compile(r"([,;])(?=" + _NWS + ")")


def finalize(text: str, opts: Options) -> str:
    t = text
    if opts.one_para:
        t = _RE_SPTAB.sub(" ", _RE_NL_RUN.sub(" ", t))
    else:
        t = "\n".join(js_trim(_RE_SPTAB.sub(" ", line)) for line in _RE_CRLF.sub("\n", t).split("\n"))
    if opts.tidy:
        t = _RE_T1.sub(r"\1", t)
        t = _RE_T2.sub(r"\1", t)
        t = _RE_T3.sub("", t, count=1)
        t = _RE_T4.sub("", t, count=1)
        t = _RE_T5.sub(r"\1 ", t)
    return js_trim(t)


def _has_inline_choice(text: str) -> bool:
    i = text.find("{")
    while i >= 0:
        d = 0
        for j in range(i, len(text)):
            c = text[j]
            if c == "{":
                d += 1
            elif c == "}":
                d -= 1
                if d == 0:
                    return True
        i = text.find("{", i + 1)
    return False


def has_syntax(text: str, opts: Options) -> bool:
    """True if the text has anything the engine would change: __name__, ${, or (inline) {...}."""
    if not text:
        return False
    if _tag_re(opts).search(text):
        return True
    if opts.vars and "${" in text:
        return True
    return bool(opts.inline and _has_inline_choice(text))


@dataclass
class Result:
    text: str
    missing: set = field(default_factory=set)
    issues: dict = field(default_factory=dict)
    vars: dict = field(default_factory=dict)


def render(template: str, seed: int, lib: Library, opts: Options, overrides=None, forced=None) -> Result:
    """One finished prompt. Parity mode (mark_missing=True) equals the app's
    finalize(flat(evaluate(...))). WebUI mode leaves unknown names as typed and
    returns text without syntax unchanged (no finalize, no $$ -> $), as callers do."""
    if not opts.mark_missing and not has_syntax(template, opts):
        return Result(text=template, issues=_new_issues())
    tree = evaluate(template, seed, lib, opts, overrides, forced)
    text = finalize(flat(tree), opts)
    issues = tree.issues
    return Result(text=text, missing=set(issues["missing"]), issues=issues,
                  vars={k: flat(v["kids"]) for k, v in tree.vars.items()})
