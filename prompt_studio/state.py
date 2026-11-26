"""The Studio tab's own data, saved in the extension folder (docs/specs/STATE.md section 1).

No WebUI imports. The file holds {"version": 1, "saved": <iso time>, "data": {key: value}}.
"""
import json
import os
import re
import shutil
import threading
import time
from pathlib import Path

STATE_FILE = Path(__file__).resolve().parent.parent / "prompt_studio_state.json"
KEY_RE = re.compile(r"(wps\.|kv:)[A-Za-z0-9_.:\-]{1,200}")
MAX_BYTES = 50 * 1024 * 1024


class StateError(Exception):
    pass


def _check_key(key):
    if not isinstance(key, str) or not KEY_RE.fullmatch(key):
        raise ValueError(f"Not a Studio data key: {str(key)[:80]!r}")


class StateStore:
    def __init__(self, path=STATE_FILE, max_bytes=MAX_BYTES):
        self.path = Path(path)
        self.max_bytes = max_bytes
        self._lock = threading.RLock()

    def _sibling(self, tag):
        return self.path.with_name(f"{self.path.stem}.{tag}{self.path.suffix}")

    def load(self):
        """{"data": {...}, "saved": time or ""}. A corrupt file is renamed, never overwritten."""
        with self._lock:
            try:
                raw = self.path.read_bytes()
            except FileNotFoundError:
                return {"data": {}, "saved": ""}
            except OSError as e:                      # unreadable is not empty: refuse to go on
                raise StateError(f"The saved Studio data cannot be read: {e}") from e
            try:
                doc = json.loads(raw.decode("utf-8"))
                data = doc["data"]
                if not isinstance(data, dict):
                    raise ValueError("data is not a table")
            except (ValueError, KeyError, TypeError):
                bad = self._sibling("bad-" + time.strftime("%Y%m%d-%H%M%S"))
                n = 1
                while bad.exists():
                    n += 1
                    bad = self._sibling(f"bad-{time.strftime('%Y%m%d-%H%M%S')}-{n}")
                try:
                    os.replace(self.path, bad)
                except OSError as e:
                    raise StateError(f"The saved Studio data is damaged and cannot be set aside: {e}") from e
                return {"data": {}, "saved": ""}
            return {"data": data, "saved": str(doc.get("saved", ""))}

    def update(self, to_set=None, to_delete=None):
        """Merges the changes and saves. Returns the save time. Nothing changes if anything is refused."""
        to_set = {} if to_set is None else to_set
        to_delete = [] if to_delete is None else to_delete
        if not isinstance(to_set, dict) or not isinstance(to_delete, list):
            raise ValueError("Bad request.")
        for key in list(to_set) + to_delete:
            _check_key(key)
        with self._lock:
            data = self.load()["data"]
            for key in to_delete:
                data.pop(key, None)
            data.update(to_set)
            saved = time.strftime("%Y-%m-%dT%H:%M:%S")
            try:
                raw = json.dumps({"version": 1, "saved": saved, "data": data}, ensure_ascii=False,
                                 allow_nan=False).encode("utf-8")
            except (ValueError, UnicodeError) as e:
                raise ValueError(f"The data cannot be saved: {e}") from e
            if len(raw) > self.max_bytes:
                raise StateError(f"The Studio data would be larger than {self.max_bytes // (1024 * 1024)} MB, so "
                                 "it was not saved. Delete old versions, history or projects.")
            tmp = Path(str(self.path) + ".tmp")
            try:
                tmp.write_bytes(raw)
                if self.path.exists():
                    shutil.copyfile(self.path, self._sibling("bak"))
                os.replace(tmp, self.path)
            except OSError as e:
                raise StateError(f"The Studio data cannot be saved: {e}") from e
            return saved


store = StateStore()
