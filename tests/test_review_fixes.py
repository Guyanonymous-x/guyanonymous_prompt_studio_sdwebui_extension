"""Stores, access rules, body limits and the queue run, with stand-ins for the WebUI.

The route tests need FastAPI (it ships with the WebUI) and are skipped without it.
"""
import contextlib
import importlib.util
import io
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from prompt_studio import folders, queue, routes, state  # noqa: E402

try:
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
except Exception:  # pragma: no cover - plain Python without FastAPI
    FastAPI = TestClient = None


def stand_ins(**modules):
    """Puts stand-in `modules.*` in place for one test."""
    fake = {}
    for name, attrs in modules.items():
        full = "modules" if name == "root" else f"modules.{name}"
        fake[full] = types.ModuleType(full)
        fake[full].__dict__.update(attrs)
    root = fake.setdefault("modules", types.ModuleType("modules"))
    for full, mod in fake.items():
        if full != "modules":
            setattr(root, full.split(".")[1], mod)
    return mock.patch.dict(sys.modules, fake)


def webui(share=False, ngrok=None, remote=False):
    return types.SimpleNamespace(opts=types.SimpleNamespace(data={"prompt_studio_allow_remote_folder_edit": remote}),
                                 cmd_opts=types.SimpleNamespace(share=share, ngrok=ngrok))


class Temp(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)


class AccessTest(unittest.TestCase):
    def allowed(self, client, header, **kw):
        ui = webui(**kw)
        with stand_ins(shared=vars(ui)):
            return routes.request_allowed(client, header)

    def test_share_and_ngrok_always_refused(self):
        for kw in (dict(share=True), dict(ngrok="token")):
            for remote in (False, True):
                self.assertFalse(self.allowed("127.0.0.1", "127.0.0.1:7860", remote=remote, **kw))

    def test_host_header(self):
        for header in ("127.0.0.1", "127.0.0.1:7860", "localhost:1", "[::1]", "[::1]:7860", "LocalHost"):
            self.assertTrue(self.allowed("127.0.0.1", header), header)
        for header in ("", "evil.example", "evil.example:7860", "127.0.0.1.evil.example", "localhost:x",
                       "[::1]evil", "192.168.1.5:7860"):
            self.assertFalse(self.allowed("127.0.0.1", header), header)
        self.assertFalse(self.allowed("192.168.1.9", "127.0.0.1"))
        self.assertTrue(self.allowed("192.168.1.9", "mypc:7860", remote=True))


class FolderStoreTest(Temp):
    def setUp(self):
        super().setUp()
        self.store = self.dir / "prompt_studio_folders.json"
        patcher = mock.patch.object(folders, "STORE", self.store)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_unreadable_is_kept(self):
        data = folders.add_user("mine", str(self.dir))
        text = self.store.read_text(encoding="utf-8")
        with mock.patch.object(Path, "read_bytes", side_effect=PermissionError("locked")):
            seen = folders.snapshot()
            self.assertEqual([f["id"] for f in seen["folders"]], [data["active"]])
            with self.assertRaises(folders.StoreError):
                folders.add_user("other", str(ROOT))
            folders.set_active("nothing")
        self.assertEqual(self.store.read_text(encoding="utf-8"), text)
        self.assertEqual(list(self.dir.glob("*.bad-*")), [])

    def test_bad_json_moved_aside_with_unique_names(self):
        for _ in range(3):
            self.store.write_text("{oops", encoding="utf-8")
            self.assertEqual(folders.snapshot()["folders"], [])
        self.assertEqual(len(list(self.dir.glob("prompt_studio_folders.bad-*.json"))), 3)


class QueueStoreTest(Temp):
    def setUp(self):
        super().setUp()
        self.path = self.dir / "q.json"

    def test_unreadable_is_never_saved_over(self):
        queue.StudioQueue(self.path).add({"kind": "exact", "prompt": "keep"})
        text = self.path.read_text(encoding="utf-8")
        q = queue.StudioQueue(self.path)
        with mock.patch.object(Path, "read_bytes", side_effect=PermissionError("locked")), \
                contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(q.snapshot()["items"], [])
            self.assertEqual(q.waiting_count("txt2img"), 0)
            with self.assertRaises(queue.QueueError):
                q.add({"kind": "exact", "prompt": "new"})
        self.assertEqual(self.path.read_text(encoding="utf-8"), text)
        self.assertEqual([x["prompt"] for x in q.snapshot()["items"]], ["keep"])

    def test_damaged_items_are_dropped(self):
        good = queue.StudioQueue(self.path).add({"kind": "exact", "prompt": "ok"})
        import json
        doc = json.loads(self.path.read_text(encoding="utf-8"))
        doc["items"] += [{"id": "x"}, {**good, "id": "y", "seed": "1"}, 5]
        self.path.write_text(json.dumps(doc), encoding="utf-8")
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            items = queue.StudioQueue(self.path).snapshot()["items"]
        self.assertEqual([x["id"] for x in items], [good["id"]])
        self.assertIn("dropped 3", err.getvalue())

    def test_failed_save_rolls_back(self):
        q = queue.StudioQueue(self.path)
        with mock.patch.object(Path, "write_text", side_effect=OSError("full")):
            with self.assertRaises(queue.QueueError):
                q.add({"kind": "exact", "prompt": "a"})
        self.assertEqual(q.snapshot()["items"], [])


@unittest.skipIf(FastAPI is None, "FastAPI is not installed")
class RouteTest(Temp):
    def setUp(self):
        super().setUp()
        ui = webui()
        patches = [stand_ins(shared=vars(ui)),
                   mock.patch.object(queue, "store", queue.StudioQueue(self.dir / "q.json")),
                   mock.patch.object(state, "store", state.StateStore(self.dir / "s.json")),
                   mock.patch.object(folders, "STORE", self.dir / "f.json")]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        folders.add_user("here", str(self.dir))
        self.folder = folders.snapshot()["active"]
        app = FastAPI()
        routes.register(app)
        try:
            self.c = TestClient(app, base_url="http://127.0.0.1:7860", client=("127.0.0.1", 5000))
        except TypeError:
            self.skipTest("this TestClient cannot set the client address")

    def test_rebinding_refused_everywhere(self):
        paths = ["app", "folders", "list?folder=x", "read?folder=x&path=a.txt", "queue", "state"]
        for path in paths:
            r = self.c.get("/prompt-studio/" + path, headers={"host": "evil.example"})
            self.assertEqual(r.status_code, 403, path)
        for path in ("active", "queue/add", "queue/remove", "queue/move", "queue/clear", "queue/record", "state"):
            r = self.c.post("/prompt-studio/" + path, json={}, headers={"host": "evil.example"})
            self.assertEqual(r.status_code, 403, path)

    def test_post_rules(self):
        for path, limit in (("active", routes.MAX_BODY), ("queue/add", routes.MAX_BODY),
                            ("state", routes.MAX_STATE_BODY)):
            url = "/prompt-studio/" + path
            self.assertEqual(self.c.post(url, content="{}", headers={"content-type": "text/plain"}).status_code, 415)
            big = self.c.post(url, content="{}", headers={"content-type": "application/json",
                                                          "content-length": str(limit + 1)})
            self.assertEqual(big.status_code, 413, path)
            self.assertEqual(self.c.post(url, content="[1]", headers={"content-type": "application/json"}).status_code,
                             400)
        self.assertEqual(self.c.post("/prompt-studio/active", json={"id": self.folder}).json(),
                         {"active": self.folder})
        self.assertEqual(self.c.post("/prompt-studio/queue/add", json={"kind": "exact"}).status_code, 200)
        big = {"set": {"wps.a": "x" * (2 * 1024 * 1024)}}
        self.assertEqual(self.c.post("/prompt-studio/state", json=big).status_code, 200)

    def test_read_limit_and_fresh_list(self):
        (self.dir / "a.txt").write_text("x\n", encoding="utf-8")
        url = f"/prompt-studio/list?folder={self.folder}"
        self.assertEqual(self.c.get(url).json()["files"], ["a.txt"])
        (self.dir / "b.txt").write_bytes(b"x" * (routes.MAX_READ + 1))
        self.assertEqual(self.c.get(url).json()["files"], ["a.txt"])
        self.assertEqual(self.c.get(url + "&fresh=1").json()["files"], ["a.txt", "b.txt"])
        read = f"/prompt-studio/read?folder={self.folder}&path="
        self.assertEqual(self.c.get(read + "a.txt").status_code, 200)
        self.assertEqual(self.c.get(read + "b.txt").status_code, 413)


class RunScriptTest(Temp):
    """scripts/prompt_studio_queue.py with a stand-in WebUI."""

    def setUp(self):
        super().setUp()
        self.state = types.SimpleNamespace(interrupted=False, skipped=False, stopping_generation=False,
                                           job="", job_count=0)
        self.hooks = []

        class Processed:
            def __init__(self, p, images, seed=-1, info="", **kw):
                self.images, self.info, self.kw = images, info, kw

        def process_images(p):
            hook = self.hooks.pop(0) if self.hooks else (lambda: None)
            saved = hook()                       # None: image saved; False: not saved; []: no image
            image = types.SimpleNamespace(already_saved_as=None if saved is False else "x.png")
            r = Processed(p, [] if saved == [] else [image])
            r.all_prompts = r.all_negative_prompts = r.all_seeds = r.all_subseeds = r.infotexts = [p.prompt]
            return r

        self.q = queue.StudioQueue(self.dir / "q.json")
        patches = [stand_ins(shared=dict(opts=types.SimpleNamespace(data={}), state=self.state),
                             scripts=dict(Script=object), errors=dict(report=lambda *a, **k: None),
                             processing=dict(Processed=Processed, process_images=process_images),
                             extensions=dict(active=lambda: [])),
                   mock.patch.dict(sys.modules, {"gradio": types.ModuleType("gradio")}),
                   mock.patch.object(queue, "store", self.q)]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        spec = importlib.util.spec_from_file_location("ps_queue_script", ROOT / "scripts" / "prompt_studio_queue.py")
        self.mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.mod)
        self.mod._set_accordion = lambda p, item: None
        self.ids = [self.q.add({"kind": "exact", "prompt": name})["id"] for name in ("a", "b", "c")]

    def run_queue(self, *hooks):
        self.hooks = list(hooks)
        p = types.SimpleNamespace(prompt="", negative_prompt="", seed=-1, n_iter=1, batch_size=1, subseed=-1,
                                  override_settings={}, extra_generation_params={})
        with contextlib.redirect_stderr(io.StringIO()):
            self.mod.PromptStudioQueueScript().run(p)
        return [(x["prompt"], x["status"]) for x in self.q.snapshot()["items"]]

    def flag(self, name, result=None, error=None):
        def hook():
            setattr(self.state, name, True)
            if error:
                raise error
            return result
        return hook

    def test_interrupt_unfinished_waits(self):
        self.assertEqual(self.run_queue(lambda: None, self.flag("interrupted", False)),
                         [("b", "waiting"), ("c", "waiting")])

    def test_interrupt_without_image_waits(self):
        self.assertEqual(self.run_queue(self.flag("interrupted", [])),
                         [("a", "waiting"), ("b", "waiting"), ("c", "waiting")])

    def test_interrupt_after_finish_is_done(self):
        self.assertEqual(self.run_queue(self.flag("interrupted")), [("b", "waiting"), ("c", "waiting")])

    def test_interrupt_exception_waits(self):
        left = self.run_queue(self.flag("interrupted", error=RuntimeError("stopped")))
        self.assertEqual(left, [("a", "waiting"), ("b", "waiting"), ("c", "waiting")])

    def test_error_fails_and_goes_on(self):
        def boom():
            raise ValueError("boom")
        self.assertEqual(self.run_queue(boom), [("a", "failed")])

    def test_skip_removes(self):
        self.assertEqual(self.run_queue(self.flag("skipped", False), self.flag("skipped", [])), [])

    def test_stop_after_current(self):
        self.assertEqual(self.run_queue(self.flag("stopping_generation")), [("b", "waiting"), ("c", "waiting")])


if __name__ == "__main__":
    unittest.main()
