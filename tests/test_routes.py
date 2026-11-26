"""Path safety and listing for the Studio tab's file routes (no WebUI needed)."""
import os
import subprocess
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

    def _outside(self):
        out = tempfile.TemporaryDirectory()
        self.addCleanup(out.cleanup)
        with open(os.path.join(out.name, "secret.txt"), "w", encoding="utf-8") as fh:
            fh.write("s\n")
        return out.name

    def _link(self, target, name, folder=False):
        try:
            os.symlink(target, os.path.join(self.root, name), target_is_directory=folder)
        except (OSError, NotImplementedError):
            self.skipTest("symlinks cannot be created here")

    def test_linked_file(self):
        out = self._outside()
        self._link(os.path.join(out, "secret.txt"), "leak.txt")
        self._link(os.path.join(self.root, "place.txt"), "alias.txt")
        self.assertIsNone(safe_file(self.root, "leak.txt"))
        self.assertIsNotNone(safe_file(self.root, "alias.txt"))
        self.assertEqual(list_txt(self.root, fresh=True), ["alias.txt", "people/hair.txt", "place.txt"])

    def test_linked_folder(self):
        self._link(self._outside(), "away", folder=True)
        self.assertIsNone(safe_file(self.root, "away/secret.txt"))
        self.assertEqual(list_txt(self.root, fresh=True), ["people/hair.txt", "place.txt"])

    @unittest.skipUnless(os.name == "nt", "junctions are a Windows thing")
    def test_junction(self):
        out = self._outside()
        link = os.path.join(self.root, "junction")
        if subprocess.run(["cmd", "/c", "mklink", "/J", link, out], capture_output=True).returncode:
            self.skipTest("a junction cannot be created here")
        try:
            self.assertIsNone(safe_file(self.root, "junction/secret.txt"))
            self.assertEqual(list_txt(self.root, fresh=True), ["people/hair.txt", "place.txt"])
        finally:
            os.rmdir(link)                   # removes the link only, before the folder is cleaned up

    def test_list(self):
        self.assertEqual(list_txt(self.root), ["people/hair.txt", "place.txt"])


if __name__ == "__main__":
    unittest.main()
