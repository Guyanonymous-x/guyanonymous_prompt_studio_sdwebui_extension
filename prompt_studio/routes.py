"""Read-only file routes for the Prompt Studio tab (docs/specs/BRIDGE.md section 1).

Only folders on the folder list are served, only .txt files inside them, and only to
this PC unless the Settings option allows other computers (never with --share or --ngrok).
"""
import json
import os
import threading
import time
from pathlib import Path

from prompt_studio import folders

EXT_DIR = Path(__file__).resolve().parent.parent
STUDIO_HTML = EXT_DIR / "studio" / "guyanonymous_prompt_studio.html"
LIST_TTL = 10.0
MAX_READ = 5 * 1024 * 1024               # one wildcard file
MAX_BODY = 1024 * 1024                   # a POST body
MAX_STATE_BODY = 50 * 1024 * 1024        # the Studio's saved data
LOCAL_NAMES = ("127.0.0.1", "localhost", "[::1]")

_list_cache = {}
_list_lock = threading.Lock()


def local_host_header(value):
    """True if a Host header names this PC (any port). Blocks DNS rebinding."""
    value = (value or "").strip().lower()
    if value.startswith("["):
        end = value.find("]") + 1
        name, rest = value[:end], value[end:]
    else:
        name, colon, port = value.partition(":")
        rest = colon + port
    return name in LOCAL_NAMES and (rest == "" or (rest[0] == ":" and rest[1:].isdigit()))


def request_allowed(client_host, host_header=""):
    from modules import shared

    if getattr(shared.cmd_opts, "share", False) or getattr(shared.cmd_opts, "ngrok", None):
        return False                     # tunnels arrive from a local address: nothing can be trusted
    if shared.opts.data.get("prompt_studio_allow_remote_folder_edit", False):
        return True
    return (client_host or "") in ("127.0.0.1", "::1", "localhost") and local_host_header(host_header)


def _folder(folder_id):
    data = folders.snapshot()
    for _label, f in folders.labels(data):
        if f["id"] == folder_id:
            return f
    return None


def _inside(root_real, path):
    """True if `path`, with every link followed, is `root_real` or inside it."""
    root_key = os.path.normcase(root_real)
    try:
        return os.path.commonpath([root_key, os.path.normcase(os.path.realpath(path))]) == root_key
    except (OSError, ValueError):        # another drive, or a path that cannot be resolved
        return False


def clear_list_cache():
    with _list_lock:
        _list_cache.clear()


def _walk_txt(root):
    root_abs = os.path.abspath(root)
    root_real = os.path.realpath(root_abs)
    out, seen, stack = [], {os.path.normcase(root_real)}, [(root_abs, "")]
    while stack:
        folder, rel = stack.pop()
        try:
            with os.scandir(folder) as entries:
                entries = list(entries)
        except OSError:
            continue
        for e in entries:
            name = rel + e.name
            try:
                if e.is_dir(follow_symlinks=False):      # junctions count as folders here
                    real = os.path.normcase(os.path.realpath(e.path))
                    if real not in seen and _inside(root_real, e.path):
                        seen.add(real)
                        stack.append((e.path, name + "/"))
                elif e.name.lower().endswith(".txt"):    # linked folders are not followed
                    if not e.is_symlink() or (e.is_file() and _inside(root_real, e.path)):
                        out.append(name)
            except OSError:
                continue
    out.sort()
    return out


def list_txt(root, fresh=False):
    key = (root, folders.refreshed())    # the accordion's refresh button starts a new count
    now = time.monotonic()
    with _list_lock:
        hit = _list_cache.get(key)
        if hit and not fresh and now - hit[0] < LIST_TTL:
            return hit[1]
    out = _walk_txt(root)
    with _list_lock:
        for old in [k for k in _list_cache if k[0] == root]:
            del _list_cache[old]
        _list_cache[key] = (time.monotonic(), out)
    return out


def safe_file(root, rel):
    """Real path of `rel` inside `root`, or None. No '..', no absolute paths, .txt only,
    and no link that leads out of the folder."""
    rel = (rel or "").replace("\\", "/")
    parts = [p for p in rel.split("/") if p not in ("", ".")]
    if not parts or any(p == ".." for p in parts) or ":" in rel or rel.startswith("/"):
        return None
    if not parts[-1].lower().endswith(".txt"):
        return None
    root_real = os.path.realpath(os.path.abspath(root))
    full = os.path.join(root_real, *parts)
    if not _inside(root_real, full):
        return None
    return os.path.realpath(full)


def register(app):
    from fastapi import Request
    from fastapi.concurrency import run_in_threadpool
    from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse

    no_cache = {"Cache-Control": "no-store"}

    def denied():
        return JSONResponse({"error": "Prompt Studio only answers requests from this PC "
                                      "(see Settings > Prompt Studio)."}, status_code=403)

    def allowed(request):
        client = getattr(getattr(request, "client", None), "host", "")
        return request_allowed(client, request.headers.get("host", ""))

    def refuse(message, status):
        return JSONResponse({"error": message}, status_code=status)

    async def read_json(request, limit):
        """(body, None) or (None, refusal). The size is checked before anything is read."""
        # JSON only: another web site cannot send this type without the browser asking first
        if "application/json" not in request.headers.get("content-type", ""):
            return None, refuse("Send JSON.", 415)
        length = request.headers.get("content-length", "")
        if not length.isdigit():
            return None, refuse("The request has no length.", 411)
        if int(length) > limit:
            return None, refuse("The request is too large.", 413)
        raw = await request.body()
        if len(raw) > limit:
            return None, refuse("The request is too large.", 413)
        try:
            body = await run_in_threadpool(json.loads, raw)
        except (ValueError, RecursionError):
            return None, refuse("Bad request.", 400)
        if not isinstance(body, dict):
            return None, refuse("Bad request.", 400)
        return body, None

    @app.get("/prompt-studio/app")
    def studio_app(request: Request):
        if not allowed(request):
            return denied()
        if not STUDIO_HTML.is_file():
            return PlainTextResponse("The Studio page is missing. Run tools/sync_from_studio.ps1 in the "
                                     "extension folder.", status_code=404)
        return HTMLResponse(STUDIO_HTML.read_text(encoding="utf-8"), headers=no_cache)

    @app.get("/prompt-studio/folders")
    def studio_folders(request: Request):
        if not allowed(request):
            return denied()
        data = folders.snapshot()
        return JSONResponse({"active": data["active"],
                             "folders": [{"id": f["id"], "label": lab, "path": f["path"]}
                                         for lab, f in folders.labels(data)]}, headers=no_cache)

    @app.get("/prompt-studio/list")
    def studio_list(request: Request, folder: str, fresh: bool = False):
        if not allowed(request):
            return denied()
        f = _folder(folder)
        if not f:
            return JSONResponse({"error": "Unknown folder."}, status_code=404)
        return JSONResponse({"folder": folder, "files": list_txt(f["path"], fresh)}, headers=no_cache)

    @app.get("/prompt-studio/read")
    def studio_read(request: Request, folder: str, path: str):
        if not allowed(request):
            return denied()
        f = _folder(folder)
        full = safe_file(f["path"], path) if f else None
        if not full or not os.path.isfile(full):
            return JSONResponse({"error": "File not found."}, status_code=404)
        with open(full, "rb") as fh:
            raw = fh.read(MAX_READ + 1)
        if len(raw) > MAX_READ:
            return refuse("That file is larger than 5 MB, so it is not read.", 413)
        return PlainTextResponse(raw.decode("utf-8", errors="replace"), headers=no_cache)

    @app.post("/prompt-studio/active")
    async def studio_active(request: Request):
        if not allowed(request):
            return denied()
        body, refusal = await read_json(request, MAX_BODY)
        if refusal:
            return refusal
        try:
            data = await run_in_threadpool(folders.set_active, str(body.get("id", "")))
        except (ValueError, folders.StoreError) as e:
            return refuse(str(e) or "Bad request.", 400)
        return JSONResponse({"active": data["active"]})

    # ---- stage 3: the generation queue (docs/specs/QUEUE.md) ----

    @app.get("/prompt-studio/queue")
    def studio_queue(request: Request):
        if not allowed(request):
            return denied()
        from modules import shared
        from prompt_studio import integrations
        from prompt_studio.queue import QueueError, store
        try:
            data = store.snapshot()
        except QueueError as e:
            return JSONResponse({"error": str(e)}, status_code=500)
        scheduler = integrations.detect().get("agent_scheduler")
        data["system_setting"] = shared.opts.data.get("prompt_studio_queue_system", "Auto")
        data["agent_scheduler"] = {"fork": scheduler["fork"]} if scheduler else None
        return JSONResponse(data, headers=no_cache)

    def queue_post(path, action):
        async def handler(request: Request):
            if not allowed(request):
                return denied()
            from prompt_studio.queue import QueueError, store
            body, refusal = await read_json(request, MAX_BODY)
            if refusal:
                return refusal
            try:
                result = await run_in_threadpool(action, store, body)
            except (ValueError, QueueError) as e:
                return refuse(str(e) or "Bad request.", 400)
            return JSONResponse(result or {"ok": True})

        app.add_api_route(path, handler, methods=["POST"])

    queue_post("/prompt-studio/queue/add", lambda s, b: {"item": s.add(b)})
    queue_post("/prompt-studio/queue/remove", lambda s, b: s.remove(str(b.get("id", ""))))
    queue_post("/prompt-studio/queue/move", lambda s, b: s.move(str(b.get("id", "")), b.get("to")))
    queue_post("/prompt-studio/queue/clear", lambda s, b: s.clear())
    queue_post("/prompt-studio/queue/record", lambda s, b: s.record(b))

    # ---- the Studio tab's saved data (docs/specs/STATE.md) ----

    @app.get("/prompt-studio/state")
    def studio_state(request: Request):
        if not allowed(request):
            return denied()
        from prompt_studio.state import StateError, store
        try:
            return JSONResponse(store.load(), headers=no_cache)
        except StateError as e:
            return JSONResponse({"error": str(e)}, status_code=500)

    @app.post("/prompt-studio/state")
    async def studio_state_save(request: Request):
        if not allowed(request):
            return denied()
        from prompt_studio.state import StateError, store
        body, refusal = await read_json(request, MAX_STATE_BODY)
        if refusal:
            return refusal
        try:
            saved = await run_in_threadpool(store.update, body.get("set"), body.get("delete"))
        except (ValueError, StateError) as e:
            return refuse(str(e) or "Bad request.", 400)
        return JSONResponse({"saved": saved})
