"""The Studio queue's list: add, move, remove, persistence, next-for-tab (no WebUI needed)."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from prompt_studio.queue import MAX_RECORDS, QueueError, StudioQueue  # noqa: E402


class QueueTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "q.json"
        self.q = StudioQueue(self.path)

    def tearDown(self):
        self.tmp.cleanup()

    def add(self, prompt, target="txt2img", kind="exact", **extra):
        return self.q.add(dict(kind=kind, target=target, prompt=prompt, **extra))["id"]

    def order(self):
        return [x["prompt"] for x in self.q.snapshot()["items"]]

    def test_add_and_clean(self):
        item = self.q.add({"kind": "template", "prompt": "__a__", "negative": "n", "folder": "f",
                           "opts": {"vars": 1, "other": True}, "junk": 1})
        self.assertEqual((item["template"], item["negative_template"], item["seed"], item["status"], item["target"]),
                         ("__a__", "n", -1, "waiting", "txt2img"))
        self.assertEqual(item["opts"], {"vars": True})
        self.assertNotIn("junk", item)
        self.assertEqual(self.q.add({"kind": "exact", "prompt": "x", "seed": 7})["seed"], 7)

    def test_bad_requests(self):
        for body in (None, {}, {"kind": "x"}, {"kind": "exact", "target": "extras"},
                     {"kind": "exact", "prompt": 3}):
            with self.assertRaises(ValueError, msg=repr(body)):
                self.q.add(body)

    def test_move_remove_clear(self):
        a, b, c = self.add("a"), self.add("b"), self.add("c")
        self.q.move(c, 0)
        self.assertEqual(self.order(), ["c", "a", "b"])
        self.q.move(c, 99)
        self.assertEqual(self.order(), ["a", "b", "c"])
        self.q.remove(b)
        self.assertEqual(self.order(), ["a", "c"])
        with self.assertRaises(QueueError):
            self.q.remove(b)
        self.assertEqual(self.q.take_next("txt2img")["id"], a)
        with self.assertRaises(QueueError):
            self.q.remove(a)                      # running
        self.q.clear()
        self.assertEqual(self.order(), ["a"])

    def test_next_for_tab_and_finish(self):
        a = self.add("a", "img2img")
        b = self.add("b")
        c = self.add("c")
        self.assertEqual(self.q.take_next("txt2img")["id"], b)
        d = self.add("d")                         # added during the run
        self.q.finish(b)
        self.assertEqual(self.q.take_next("txt2img")["id"], c)
        self.q.finish(c, error="boom")
        self.assertEqual(self.q.take_next("txt2img")["id"], d)
        self.q.requeue(d)                         # interrupted
        self.assertEqual(self.q.waiting_count("txt2img"), 1)
        self.assertEqual(self.q.take_next("txt2img")["id"], d)
        self.q.finish(d, keep_done=True)
        self.assertIsNone(self.q.take_next("txt2img"))
        snap = self.q.snapshot()
        self.assertEqual([(x["id"], x["status"]) for x in snap["items"]], [(a, "waiting"), (c, "failed"), (d, "done")])
        self.assertEqual(snap["counts"], {"waiting": 1, "running": 0, "done": 1, "failed": 1})

    def test_persistence(self):
        self.add("a")
        self.add("b")
        self.q.take_next("txt2img")
        again = StudioQueue(self.path)
        self.assertEqual([(x["prompt"], x["status"]) for x in again.snapshot()["items"]],
                         [("a", "waiting"), ("b", "waiting")])

    def test_broken_file_is_kept(self):
        self.path.write_text("{oops", encoding="utf-8")
        self.assertEqual(self.q.snapshot()["items"], [])
        kept = list(self.path.parent.glob("q.json.broken-*"))
        self.assertEqual([p.read_text(encoding="utf-8") for p in kept], ["{oops"])

    def test_records(self):
        with self.assertRaises(ValueError):
            self.q.record({"kind": "exact"})
        for i in range(MAX_RECORDS + 3):
            self.q.record({"as_id": f"t{i}", "kind": "template", "template": "__a__", "seed": -1})
        records = StudioQueue(self.path).snapshot()["records"]
        self.assertEqual(len(records), MAX_RECORDS)
        self.assertNotIn("t0", records)
        self.assertEqual(records[f"t{MAX_RECORDS + 2}"]["template"], "__a__")
        json.loads(self.path.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
