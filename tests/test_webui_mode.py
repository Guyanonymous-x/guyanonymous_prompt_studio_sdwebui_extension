"""WebUI mode (mark_missing=False): unknown names stay as typed, text without syntax passes through.

Also covers the folder Library (real files: BOM, CRLF, bad UTF-8, hidden folders, cache by mtime/size).
"""
import os
import shutil
import tempfile
import unittest

from tests._load import load_engine

E = load_engine()

FILES = {
    "colors.txt": "red\ngreen\nblue",
    "names.txt": "Ada\nBo",
    "empty.txt": "# nothing here\n\n",
    "a.txt": "A __b__",
    "b.txt": "B __a__",
    "loop.txt": "x __loop__",
}


def webui(**kw):
    return E.Options(mark_missing=False, **kw)


def parity(**kw):
    return E.Options(mark_missing=True, **kw)


class TestWebUIMode(unittest.TestCase):
    def setUp(self):
        self.lib = E.Library.from_dict(FILES)

    def r(self, template, opts=None, seed=7):
        return E.render(template, seed, self.lib, opts or webui())

    def test_missing_file_left_as_typed(self):
        res = self.r("a __nope__ and __dir/Other__ here")
        self.assertEqual(res.text, "a __nope__ and __dir/Other__ here")
        self.assertEqual(res.missing, {"nope", "dir/other"})
        self.assertEqual(self.r("a __nope__", parity()).text, "a [Missing: __nope__]")

    def test_missing_bound_file_keeps_binding_text(self):
        res = self.r("__ghost$g__ and ${g}")
        self.assertEqual(res.text, "__ghost$g__ and __ghost$g__")
        self.assertIn("ghost", res.missing)

    def test_empty_file_left_as_typed(self):
        res = self.r("[__empty__]")
        self.assertEqual(res.text, "[__empty__]")
        self.assertIn("empty", res.issues["empty"])

    def test_circular_file_left_as_typed(self):
        res = self.r("__loop__")
        self.assertEqual(res.text, "x __loop__")
        self.assertIn("loop", res.issues["cyclic"])
        self.assertIn(self.r("__a__").text, ("A B __a__",))

    def test_multi_pick_missing_left_as_typed(self):
        self.assertEqual(self.r("{2$$__nope__}", webui(inline=True)).text, "__nope__")

    def test_undefined_variable_left_as_typed(self):
        res = self.r("${nobody} and ${ Spaced } here")
        self.assertEqual(res.text, "${nobody} and ${ Spaced } here")
        self.assertEqual(res.issues["undefined_vars"], {"nobody", "spaced"})

    def test_circular_variable_left_as_typed(self):
        res = self.r("${a=x ${b}}${b=y ${a}}${a}")
        self.assertEqual(res.text, "x y ${a}")
        self.assertIn("$a", res.issues["cyclic"])
        self.assertEqual(self.r("${a=x ${b}}${b=y ${a}}${a}", parity()).text, "x y [Circular: $a]")

    def test_known_names_same_as_parity(self):
        tpl = "${h=__names__}${h} likes __colors__ {and|or} __names$n__ ${n}"
        for seed in (0, 1, 2, 3, 4294967295):
            self.assertEqual(self.r(tpl, webui(inline=True), seed).text,
                             self.r(tpl, parity(inline=True), seed).text)

    def test_no_syntax_passthrough(self):
        for text in ("a  photo,\n\n  of a cat ,", "price $$5", "{a|b} without inline", "[x|y] (z:1.2)", ""):
            self.assertFalse(E.has_syntax(text, webui()), text)
            self.assertEqual(self.r(text).text, text)

    def test_syntax_detection(self):
        self.assertTrue(E.has_syntax("a __colors__", webui()))
        self.assertTrue(E.has_syntax("${x}", webui()))
        self.assertFalse(E.has_syntax("${x}", webui(vars=False)))
        self.assertTrue(E.has_syntax("{a|b}", webui(inline=True)))
        self.assertFalse(E.has_syntax("{a|b", webui(inline=True)))
        self.assertFalse(E.has_syntax("__a b__", webui()))

    def test_finalize_applies_when_syntax_present(self):
        self.assertEqual(self.r("  __colors__ \n\n  car  ", seed=0).text.count("  "), 0)

    def test_webui_alternation_survives_choices(self):
        # The section 3 '|' depth rule: [a|b] and (a|b) stay whole inside {...}.
        seen = {self.r("{[cat|dog]|bird}", webui(inline=True), s).text for s in range(40)}
        self.assertEqual(seen, {"[cat|dog]", "bird"})


class TestFolderLibrary(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="pstudio_test_")
        self.write("Colors.TXT", b"\xef\xbb\xbfred\r\ngreen\r\n")
        self.write("people/hair.txt", b"long\nshort")
        self.write(".hidden/secret.txt", b"secret")
        self.write("node_modules/junk.txt", b"junk")
        self.write("bad.txt", b"ok\n\xff\xfe broken")
        self.write("notes.md", b"not a wildcard")

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def write(self, rel, data):
        p = os.path.join(self.dir, *rel.split("/"))
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "wb") as fh:
            fh.write(data)
        return p

    def test_index_and_read(self):
        lib = E.Library(self.dir)
        self.assertEqual(sorted(lib.index), ["bad", "colors", "people/hair"])
        texts = {E.render("__colors__ __hair__", s, lib, parity()).text for s in range(30)}
        self.assertTrue(texts <= {"red long", "red short", "green long", "green short"}, texts)
        self.assertEqual(len(texts), 4)

    def test_subfolders_off(self):
        lib = E.Library(self.dir, subfolders=False)
        self.assertEqual(sorted(lib.index), ["bad", "colors"])

    def test_bad_utf8_is_empty_with_error(self):
        lib = E.Library(self.dir)
        self.assertEqual(E.render("__bad__", 1, lib, parity()).text, "[Empty: __bad__]")
        self.assertIsNotNone(lib.resolve("bad").error)

    def test_reload_on_change(self):
        lib = E.Library(self.dir)
        self.assertEqual(E.render("__hair__", 3, lib, parity()).text in ("long", "short"), True)
        p = self.write("people/hair.txt", b"only braids now")
        st = os.stat(p)
        os.utime(p, ns=(st.st_atime_ns, st.st_mtime_ns + 5_000_000_000))
        self.assertEqual(E.render("__hair__", 3, lib, parity()).text, "only braids now")


if __name__ == "__main__":
    unittest.main()
