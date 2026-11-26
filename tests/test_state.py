"""The saved Studio data: merge, delete, key filter, size limit, corrupt file (no WebUI needed)."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from prompt_studio.state import StateError, StateStore  # noqa: E402


class StateTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.path = self.dir / "prompt_studio_state.json"
        self.s = StateStore(self.path)

    def tearDown(self):
        self.tmp.cleanup()

    def test_empty(self):
        self.assertEqual(self.s.load(), {"data": {}, "saved": ""})
        self.assertFalse(self.path.exists())

    def test_merge_delete_backup(self):
        saved = self.s.update({"wps.opts": {"a": 1}, "kv:tabs": [1, "é"]})
        self.assertTrue(saved)
        self.s.update({"wps.opts": {"a": 2}, "wps.tree": False}, ["kv:tabs", "kv:none"])
        self.assertEqual(StateStore(self.path).load()["data"], {"wps.opts": {"a": 2}, "wps.tree": False})
        bak = json.loads((self.dir / "prompt_studio_state.bak.json").read_text(encoding="utf-8"))
        self.assertEqual(bak["data"]["wps.opts"], {"a": 1})
        self.assertEqual(json.loads(self.path.read_text(encoding="utf-8"))["version"], 1)
        self.assertFalse(Path(str(self.path) + ".tmp").exists())

    def test_key_filter(self):
        self.s.update({"wps.a": 1})
        for key in ("other", "wps.", "kv:", "wps.a b", "wps.a/..", "xwps.a", "wps.a\n", "wps." + "x" * 201):
            with self.assertRaises(ValueError, msg=repr(key)):
                self.s.update({"wps.good": 1, key: 2})
            with self.assertRaises(ValueError, msg=repr(key)):
                self.s.update({}, [key])
        self.assertEqual(self.s.load()["data"], {"wps.a": 1})
        for body in (([], []), ({}, "wps.a"), ({"wps.a": float("nan")}, [])):
            with self.assertRaises(ValueError):
                self.s.update(*body)

    def test_size_limit(self):
        s = StateStore(self.path, max_bytes=2 * 1024 * 1024)
        s.update({"wps.a": "small"})
        with self.assertRaisesRegex(StateError, "larger than 2 MB"):
            s.update({"wps.b": "x" * (3 * 1024 * 1024)})
        self.assertEqual(s.load()["data"], {"wps.a": "small"})

    def test_corrupt_file_is_kept(self):
        for i, text in enumerate(("{oops", '{"data": 5}', "[1]")):
            self.path.write_text(text, encoding="utf-8")
            self.assertEqual(self.s.load()["data"], {})
            self.assertFalse(self.path.exists())
            kept = [p.read_text(encoding="utf-8") for p in self.dir.glob("prompt_studio_state.bad-*.json")]
            self.assertEqual(len(kept), i + 1)
            self.assertIn(text, kept)
        self.s.update({"wps.a": 1})
        self.assertEqual(self.s.load()["data"], {"wps.a": 1})


if __name__ == "__main__":
    unittest.main()
