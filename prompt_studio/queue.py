"""The Studio queue (docs/specs/QUEUE.md section 3). No WebUI imports.

A thread-safe list of items saved to a JSON file so it survives a restart, plus the
"records" that remember the template behind each Agent Scheduler task.
"""
import json
import os
import sys
import threading
import time
import uuid
from pathlib import Path

from prompt_studio.folders import stamp

QUEUE_FILE = Path(__file__).resolve().parent.parent / "prompt_studio_queue.json"
KINDS = ("exact", "template")
TARGETS = ("txt2img", "img2img")
OPT_KEYS = ("inline", "weights", "vars", "comments", "one_para", "tidy")
TEXT_KEYS = ("prompt", "negative", "template", "negative_template", "folder")
MAX_RECORDS = 500


class QueueError(Exception):
    pass


def _clean(data):
    """The fields kept from a request body, checked and typed. Raises ValueError."""
    if not isinstance(data, dict):
        raise ValueError("Bad request.")
    kind = data.get("kind")
    if kind not in KINDS:
        raise ValueError("kind must be 'exact' or 'template'.")
    out = {"kind": kind, "target": data.get("target") or "txt2img"}
    if out["target"] not in TARGETS:
        raise ValueError("target must be 'txt2img' or 'img2img'.")
    for key in TEXT_KEYS:
        value = data.get(key)
        if value is not None and not isinstance(value, str):
            raise ValueError(f"{key} must be text.")
        out[key] = value or ""
    if kind == "template":
        out["template"] = out["template"] or out["prompt"]
        out["negative_template"] = out["negative_template"] or out["negative"]
        out["prompt"] = out["template"]
        out["negative"] = out["negative_template"]
    seed = data.get("seed")
    out["seed"] = seed if isinstance(seed, int) and not isinstance(seed, bool) else -1
    opts = data.get("opts") if isinstance(data.get("opts"), dict) else {}
    out["opts"] = {k: bool(opts[k]) for k in OPT_KEYS if k in opts}
    return out


def _valid(item):
    """A saved item that has everything the queue and the run script need."""
    return (isinstance(item, dict) and isinstance(item.get("id"), str) and bool(item["id"])
            and item.get("kind") in KINDS and item.get("target") in TARGETS
            and item.get("status") in ("waiting", "running", "done", "failed")
            and all(isinstance(item.get(k), str) for k in ("prompt", "negative"))
            and isinstance(item.get("seed"), int) and isinstance(item.get("opts"), dict))


class StudioQueue:
    def __init__(self, path=QUEUE_FILE):
        self.path = Path(path)
        self._lock = threading.RLock()
        self._items = None
        self._records = {}

    # ---- storage ----

    def _load(self):
        if self._items is not None:
            return
        items, records = [], {}
        try:
            raw = self.path.read_bytes()
        except FileNotFoundError:
            raw = None
        except OSError as e:                 # not the same as empty: try again later, never save over it
            raise QueueError(f"The queue file cannot be read: {e}") from e
        if raw is not None:
            try:
                data = json.loads(raw.decode("utf-8"))
                if not isinstance(data, dict) or not isinstance(data.get("items", []), list) \
                        or not isinstance(data.get("records", {}), dict):
                    raise ValueError("not a queue file")
                found = data.get("items", [])
                items = [x for x in found if _valid(x)]
                records = {k: v for k, v in data.get("records", {}).items() if isinstance(v, dict)}
                if len(items) != len(found):
                    print(f"[Prompt Studio] dropped {len(found) - len(items)} damaged queue item(s)",
                          file=sys.stderr)
            except ValueError as e:
                # keep the broken file for the user, then start empty
                try:
                    os.replace(self.path, f"{self.path}.broken-{stamp()}")
                except OSError as e2:
                    raise QueueError(f"The queue file is damaged and cannot be set aside: {e2}") from e
        for item in items:
            if item.get("status") == "running":      # the WebUI stopped while this one ran
                item["status"] = "waiting"
        self._items, self._records = items, records

    def _save(self):
        tmp = Path(str(self.path) + ".tmp")
        try:
            tmp.write_text(json.dumps({"items": self._items, "records": self._records}, ensure_ascii=False, indent=1),
                           encoding="utf-8")
            os.replace(tmp, self.path)
        except OSError as e:
            raise QueueError(f"The queue file cannot be saved: {e}") from e

    def _find(self, item_id):
        for i, item in enumerate(self._items):
            if item["id"] == item_id:
                return i
        return None

    # ---- reading ----

    def snapshot(self):
        with self._lock:
            try:
                self._load()
                items = [dict(x) for x in self._items]
                records = {k: dict(v) for k, v in self._records.items()}
            except QueueError as e:          # unreadable: empty for this call only
                print(f"[Prompt Studio] {e}", file=sys.stderr)
                items, records = [], {}
        counts = {s: 0 for s in ("waiting", "running", "done", "failed")}
        for item in items:
            counts[item.get("status", "waiting")] = counts.get(item.get("status", "waiting"), 0) + 1
        return {"items": items, "counts": counts, "records": records}

    def waiting_count(self, target):
        with self._lock:
            try:
                self._load()
            except QueueError:
                return 0
            return sum(1 for x in self._items if x["target"] == target and x["status"] == "waiting")

    # ---- changes ----

    def add(self, data):
        item = _clean(data)
        item.update(id=uuid.uuid4().hex[:12], status="waiting", added=int(time.time() * 1000), error="")
        with self._lock:
            self._load()
            self._items.append(item)
            try:
                self._save()
            except QueueError:
                self._items.pop()            # the caller is told it failed, so it must not run later
                raise
        return dict(item)

    def remove(self, item_id):
        with self._lock:
            self._load()
            i = self._find(item_id)
            if i is None:
                raise QueueError("That item is no longer in the queue.")
            if self._items[i]["status"] == "running":
                raise QueueError("That item is running. Use Interrupt to stop it.")
            del self._items[i]
            self._save()

    def move(self, item_id, to):
        """Move an item so that it ends up at position `to` (0-based, clamped)."""
        if not isinstance(to, int) or isinstance(to, bool):
            raise ValueError("to must be a number.")
        with self._lock:
            self._load()
            i = self._find(item_id)
            if i is None:
                raise QueueError("That item is no longer in the queue.")
            item = self._items.pop(i)
            self._items.insert(max(0, min(to, len(self._items))), item)
            self._save()

    def clear(self):
        """Removes every item except one that is running now."""
        with self._lock:
            self._load()
            self._items = [x for x in self._items if x["status"] == "running"]
            self._save()

    # ---- the run script ----

    def take_next(self, target):
        """Marks the next waiting item for this tab as running and returns it, or None."""
        with self._lock:
            self._load()
            for item in self._items:
                if item["target"] == target and item["status"] == "waiting":
                    item["status"] = "running"
                    self._save()
                    return dict(item)
        return None

    def finish(self, item_id, error="", keep_done=False):
        """A run item ended: failed (with its error), or done (removed unless keep_done)."""
        with self._lock:
            self._load()
            i = self._find(item_id)
            if i is None:
                return
            if error:
                self._items[i].update(status="failed", error=str(error)[:500])
            elif keep_done:
                self._items[i].update(status="done", error="")
            else:
                del self._items[i]
            self._save()

    def requeue(self, item_id):
        """Back to waiting (the run was interrupted)."""
        with self._lock:
            self._load()
            i = self._find(item_id)
            if i is not None:
                self._items[i].update(status="waiting", error="")
                self._save()

    # ---- Agent Scheduler records ----

    def record(self, data):
        as_id = data.get("as_id") if isinstance(data, dict) else None
        if not isinstance(as_id, str) or not as_id or len(as_id) > 200:
            raise ValueError("as_id is missing.")
        item = _clean(data)
        item["added"] = int(time.time() * 1000)
        with self._lock:
            self._load()
            self._records.pop(as_id, None)
            self._records[as_id] = item
            for old in list(self._records)[:-MAX_RECORDS]:
                del self._records[old]
            self._save()


store = StudioQueue()
