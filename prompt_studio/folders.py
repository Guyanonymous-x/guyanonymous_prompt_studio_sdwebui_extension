"""The list of wildcard folders the user can switch between (design 7.4).

Stored in prompt_studio_folders.json in the extension folder. Folders found
automatically (this extension's own folder, Dynamic Prompts, Wildcards) are
refreshed at every start and can be hidden but not deleted. User folders can
be added and removed.
"""
import copy
import json
import os
import threading
import time
import uuid
from pathlib import Path

EXT_DIR = Path(__file__).resolve().parent.parent
STORE = EXT_DIR / "prompt_studio_folders.json"
DEFAULT_DIR = EXT_DIR / "wildcards"
_lock = threading.Lock()

# preferred active folder when none is set yet
_PREFERENCE = ("dynamic-prompts", "wildcards", "default")


class StoreError(Exception):
    """The folder list could not be saved (read-only folder, file locked)."""


_last_good = {"folders": [], "active": None}
_refreshed = 0


def refreshed():
    """Goes up each time the folder list is refreshed (the accordion's refresh button)."""
    return _refreshed


def stamp():
    """A unique file name part: date, time and milliseconds."""
    now = time.time()
    return time.strftime("%Y%m%d-%H%M%S", time.localtime(now)) + f"-{int(now * 1000) % 1000:03d}"


def _backup_bad_store():
    """Moves a file that is not valid JSON aside. False if that could not be done."""
    target = STORE.with_name(f"{STORE.stem}.bad-{stamp()}.json")
    n = 1
    while target.exists():
        n += 1
        target = STORE.with_name(f"{STORE.stem}.bad-{stamp()}-{n}.json")
    try:
        STORE.replace(target)
    except OSError:
        return False
    return True


def _load():
    """The folder list. If the file cannot be read, the last good copy, marked so it is never saved over."""
    global _last_good
    try:
        raw = STORE.read_bytes()
    except FileNotFoundError:
        return {"folders": [], "active": None}
    except OSError:
        return dict(copy.deepcopy(_last_good), unreadable=True)
    try:
        data = json.loads(raw.decode("utf-8"))
        if not isinstance(data, dict) or not isinstance(data.get("folders", []), list):
            raise ValueError("not a folder list")
    except ValueError:
        if not _backup_bad_store():      # keep the user's list for recovery instead of overwriting it
            return {"folders": [], "active": None, "unreadable": True}
        return {"folders": [], "active": None}
    folders_ = [f for f in data.get("folders", [])
                if isinstance(f, dict) and isinstance(f.get("id"), str) and isinstance(f.get("path"), str)]
    for f in folders_:
        f.setdefault("label", f["id"])
        f.setdefault("source", "user")
    out = {"folders": folders_, "active": data.get("active")}
    _last_good = copy.deepcopy(out)
    return out


def _save(data):
    global _last_good
    if data.get("unreadable"):
        raise StoreError("The folder list cannot be read right now, so it was not saved over.")
    tmp = STORE.with_suffix(".tmp")
    try:
        tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
        os.replace(tmp, STORE)
    except OSError as e:
        raise StoreError(f"Could not save the folder list ({e}).") from e
    _last_good = copy.deepcopy(data)


def _usable(f):
    return not f.get("hidden") and not f.get("missing")


def _fix_active(data):
    usable = [f for f in data["folders"] if _usable(f)]
    if any(f["id"] == data["active"] for f in usable):
        return
    for src in _PREFERENCE:
        pick = next((f for f in usable if f.get("source") == src), None)
        if pick:
            data["active"] = pick["id"]
            return
    data["active"] = usable[0]["id"] if usable else None


def sync_auto(found):
    """found: list of {"source", "label", "path"} from integrations.detect()."""
    try:
        DEFAULT_DIR.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass
    auto = [{"source": "default", "label": "Prompt Studio (extension folder)", "path": str(DEFAULT_DIR)}] + list(found)
    global _refreshed
    with _lock:
        _refreshed += 1
        data = _load()
        by_source = {f.get("source"): f for f in data["folders"] if f.get("source") != "user"}
        seen = set()
        for a in auto:
            seen.add(a["source"])
            cur = by_source.get(a["source"])
            if cur:
                cur["path"] = a["path"]
                cur["missing"] = False
            else:
                data["folders"].append({"id": a["source"], "label": a["label"], "path": a["path"],
                                        "source": a["source"], "hidden": False, "missing": False})
        for f in data["folders"]:
            if f.get("source") != "user" and f.get("source") not in seen:
                f["missing"] = True          # extension removed or disabled; kept so its label returns
            elif f.get("source") == "user":
                f["missing"] = not os.path.isdir(f["path"])
        _fix_active(data)
        try:
            _save(data)
        except StoreError:
            pass                     # still usable this session; the UI must build anyway
        return data


def snapshot():
    with _lock:
        data = _load()
        _fix_active(data)
        return data


def labels(data):
    """Unique display labels for usable folders, in list order."""
    out, used = [], set()
    for f in data["folders"]:
        if not _usable(f):
            continue
        lab = f["label"]
        if lab in used:
            lab = f"{lab} ({f['id']})"
        used.add(lab)
        out.append((lab, f))
    return out


def by_label(data, label):
    """The usable folder shown as `label`, or None (no silent fallback)."""
    for lab, f in labels(data):
        if lab == label:
            return f
    return None


def active_folder(data):
    return next((f for f in data["folders"] if f["id"] == data["active"] and _usable(f)), None)


def active_label(data):
    for lab, f in labels(data):
        if f["id"] == data["active"]:
            return lab
    return None


def set_active(folder_id):
    with _lock:
        data = _load()
        if any(f["id"] == folder_id and _usable(f) for f in data["folders"]):
            data["active"] = folder_id
            _save(data)
        return data


def add_user(label, path):
    path = os.path.abspath(os.path.expanduser((path or "").strip().strip('"')))
    if not os.path.isdir(path):
        raise ValueError(f"Not a folder: {path}")
    label = (label or "").strip() or os.path.basename(path) or path
    with _lock:
        data = _load()
        for f in data["folders"]:
            if os.path.normcase(f["path"]) == os.path.normcase(path):
                f["hidden"] = False
                f["missing"] = False
                data["active"] = f["id"]
                _save(data)
                return data
        fid = "user-" + uuid.uuid4().hex[:8]
        data["folders"].append({"id": fid, "label": label, "path": path, "source": "user",
                                "hidden": False, "missing": False})
        data["active"] = fid
        _save(data)
        return data


def remove_or_hide(folder_id):
    with _lock:
        data = _load()
        for f in list(data["folders"]):
            if f["id"] != folder_id:
                continue
            if f.get("source") == "user":
                data["folders"].remove(f)
            else:
                f["hidden"] = True
        _fix_active(data)
        _save(data)
        return data


_counts = {}
COUNT_TTL = 60.0


def count_files(path, limit=20000):
    """(txt, other_wildcard_formats, capped) counts for the status line, cached for a minute."""
    now = time.monotonic()
    hit = _counts.get(path)
    if hit and now - hit[0] < COUNT_TTL:
        return hit[1]
    txt = other = seen = 0
    capped = False
    for _root, _dirs, files in os.walk(path, followlinks=False):
        for name in files:
            low = name.lower()
            if low.endswith(".txt"):
                txt += 1
            elif low.endswith((".yaml", ".yml", ".json")):
                other += 1
            seen += 1
        if seen >= limit:
            capped = True
            break
    result = (txt, other, capped)
    _counts[path] = (now, result)
    return result
