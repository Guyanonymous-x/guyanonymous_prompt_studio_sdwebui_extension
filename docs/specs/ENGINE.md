# Engine port and parity (spec, 2026-11-26)

Source of truth: the "CORE ENGINE (no DOM)" block of `Guyanonymous_prompt_studio\guyanonymous_prompt_studio.html`, lines ~600–1030 (from the `<script>` tag up to the `UI` banner comment). Read those lines, not the rest of the 220 KB file. User-facing syntax: `docs/GUIDE.md` section 3 in the app repo.

Goal: `prompt_studio/engine.py` gives **exactly** the same text as the JS engine for the same files, template, options and seed. The WebUI uses the image seed directly as the Studio seed.

## 1. Python API (stdlib only, Python 3.10+)

```python
@dataclass
class Options:
    inline: bool = False      # {a|b} choices          (JS opts.inline)
    weights: bool = False     # 3:: weights            (JS opts.weights)
    vars: bool = True         # ${name=…}, ${name}, __file$name__, $$  (JS opts.vars)
    comments: bool = True     # '#' lines skipped      (JS opts.comments)
    one_para: bool = True     # finalize               (JS opts.onePara)
    tidy: bool = False        # finalize               (JS opts.tidy)
    subfolders: bool = True
    mark_missing: bool = True # True = JS markers "[Missing: __x__]" etc (parity mode)
                              # False = WebUI mode, see section 4

class Library:
    def __init__(self, root, subfolders=True): ...
    def rescan(self): ...                     # index *.txt, key = norm_name(relative path)
    def resolve(self, name) -> Entry | None   # same rules as JS resolve(): exact key, else basename alias only if name has no '/'
    @classmethod
    def from_dict(cls, files: dict[str, str]) # in-memory library for tests (path -> text)

def evaluate(template, seed, lib, opts, overrides=None, forced=None) -> list   # node tree like JS evaluate()
def render(template, seed, lib, opts) -> Result      # Result(text, missing:set, issues:dict, vars:dict)
def finalize(text, opts) -> str
def has_syntax(text, opts) -> bool                   # any __name__, ${, or (inline) a {...}
def xmur3(s: str) -> int
def affix_seed(seed: int, tag: str) -> int           # xmur3(f"{seed}|{tag}"), tag in pre/suf/neg
```

Files: read as UTF-8, strip a leading BOM, decode errors -> empty entry with an error. Cache each entry by (mtime, size). Lines loaded lazily.

## 2. Exactness rules (where Python and JS differ)

- **32-bit maths:** port `xmur3`, `mulberry32` exactly. `Math.imul(a,b)` = low 32 bits of a*b as signed; `x >>> n` = unsigned shift of the 32-bit value; `| 0` = to signed 32-bit. Mask everywhere.
- **Floats:** JS numbers are IEEE doubles like Python floats. Keep the same order of operations (`r * n`, running sums left to right, `r -= w` loop in multi-pick).
- **Seed strings:** JS `seed + '|' + key` uses `String(seed)`. Seeds are integers, so `str(seed)` matches. Keep it an int, never a float.
- **Position keys** must match character for character: `${path}/${name}#${c}`, `${key}[${idx}]`, `${path}/{}#${c}`, `'$' + name`, `${path}/$${name}@${cu}`, `'|multi'`. Counters are per `evalNodes` call, as in JS.
- **`trim()`:** JS trims all Unicode whitespace including U+FEFF. Python `str.strip()` does not strip U+FEFF. Write `js_trim()` with the JS whitespace set (U+0009–000D, U+0020, U+00A0, U+1680, U+2000–200A, U+2028, U+2029, U+202F, U+205F, U+3000, U+FEFF).
- **Regex `\s`, `\d`, `.`:** JS `\s` = the set above; `\d` = `[0-9]`; `.` excludes `\n \r \u2028 \u2029`. Python's differ. Use explicit classes (or `re.ASCII` for digits) in every ported regex, including `finalize`.
- **`toLowerCase`:** names and variable names are ASCII only (tag regex `[A-Za-z0-9_\-./\\]`, var regex `[A-Za-z_][A-Za-z0-9_]*`), so `str.lower()` is safe for them.
- **Line split:** `raw.split(/\r?\n/)`. A lone `\r` stays inside a line.
- **Sorting:** alias table uses JS default sort of keys (UTF-16 code unit order). Python sorts by code point. They differ only for characters above U+FFFF; acceptable, but sort with a UTF-16 key to be exact.
- **parseFloat:** only applied to `\d+(\.\d+)?`, so `float()` matches.
- **Async:** the JS engine is async but its order is deterministic. Python is synchronous with the same order.

## 3. One change in BOTH engines (do it in the JS first, then port)

Inside a `{…}` choice, `|` currently splits options at any depth, so `{[cat|dog]|bird}` breaks WebUI alternation. New rule, in `parse()` → `seq(inChoice)`: keep a depth counter for `(` and `[` opened in the current option's text (not inside `__tags__` or `${…}`); break on `|` only at depth 0; closing `)` / `]` lower it, never below 0. `}` handling is unchanged. `<` is not counted (LoRA tags contain `[` `]` but no `|`, and `a < b` text must not swallow `|`). Add cases for: `{[cat|dog]|bird}`, `{(a|b)|c}`, `{x]|y}` (unbalanced closer), `{<lora:n:[1@0, 0.5@10]>|z}`.

This changes app behaviour slightly. It is app version v3.5 material; note it for the app's CHANGELOG (the lead or the docs helper writes the entry).

## 4. WebUI mode (`mark_missing=False`)

Parity mode reproduces the JS markers. WebUI mode differs only here:
- Missing file, empty file, circular file: output the **original tag text** (`n.raw`, for example `__name__` or `__file$v__`) instead of a marker, and record it in `Result.missing` / `issues`.
- Undefined or circular variable: output the original `${name}` text.
- `finalize` is applied only if `has_syntax()` was true for the input (callers also skip `render` entirely when false).

`tests/test_webui_mode.py` covers these.

## 5. Test vectors (app repo is the source)

- `tests/cases.json`: list of `{ "id", "files": {"path.txt": "text"}, "template", "opts": {...}, "seeds": [..] }`. Hand-written to cover every row of GUIDE section 3 plus: nesting, subfolder alias, comments, weights (lines and options, `0::`, `0.3::`), multi-pick incl. `{2$$__file__}` and min > pool size, variables used before definition, `__file$v__` reused, `$$`, circular files and variables, missing and empty, one_para / tidy on and off, CRLF files, BOM, lone `\r`, NBSP and U+FEFF around lines, non-ASCII line text, section 3's `|` cases. At least 20 seeds per case, including 0, 1, 4294967295.
- `tools/make_vectors.mjs` (Node 24): read the HTML, cut out the engine block between the `CORE ENGINE` banner and the `UI` banner, run it in `node:vm` with a small shim (the block itself defines `opts`, `S`, `onEntryLoaded`). For each case: fill `S.index` with `makeEntry(key, path, null, text)` (virtualText), call `rebuildAliases()`, set `opts`, then `finalize(flat(await evaluate(template, seed, new Map(), newIssues())))`. Write `tests/vectors.json` with every input and the expected text. No npm packages.
- The script must fail loudly if it can't find the banners, so a future app edit can't silently produce empty vectors.
- Extension side: `tests/test_engine.py` loads the copied `tests/vectors.json` and checks `render(...).text` in parity mode for every case and seed.

## 6. Done means

- `node tools/make_vectors.mjs` in the app repo writes `tests/vectors.json`; the HTML has the section 3 fix and still works when opened (quick manual check: sample panel renders, a `{[a|b]|c}` template rolls).
- In the extension, `python -m unittest` passes all vectors and the WebUI-mode tests.
- A short hand-over note in the shared notes folder: what was done, anything that could not be matched exactly, and how to regenerate vectors.
- Nothing committed unless the lead says.
