"""Path safety and listing for the Studio tab's file routes (no WebUI needed)."""
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from prompt_studio.routes import list_txt, safe_file  # noqa: E402


class RoutesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        os.makedirs(os.path.join(self.root, "people"))
        for rel in ("people/hair.txt", "place.txt", "notes.md"):
            with open(os.path.join(self.root, rel), "w", encoding="utf-8") as fh:
                fh.write("x\n")

    def tearDown(self):
        self.tmp.cleanup()

    def test_allowed(self):
        for rel in ("people/hair.txt", "people\\hair.txt", "place.txt", "./place.txt", "place.TXT"):
            self.assertIsNotNone(safe_file(self.root, rel), rel)

    def test_refused(self):
        for rel in ("../outside.txt", "..\\outside.txt", "people/../../x.txt", "people/../place.txt",
                    "C:/x.txt", "/etc/x.txt", "\\\\server\\share\\x.txt", "notes.md", "a.py", "", "/"):
            self.assertIsNone(safe_file(self.root, rel), rel)

    def test_list(self):
        self.assertEqual(list_txt(self.root), ["people/hair.txt", "place.txt"])


if __name__ == "__main__":
    unittest.main()
