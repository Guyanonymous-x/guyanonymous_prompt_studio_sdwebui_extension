"""Read-only file routes for the Prompt Studio tab (docs/specs/BRIDGE.md section 1).

Only folders on the folder list are served, only .txt files inside them, and only to
this PC unless the Settings option allows other computers (never with --share).
"""
import os
import threading
import time
from pathlib import Path

from prompt_studio import folders

EXT_DIR = Path(__file__).resolve().parent.parent
STUDIO_HTML = EXT_DIR / "studio" / "guyanonymous_prompt_studio.html"
LIST_TTL = 60.0

_list_cache = {}
_list_lock = threading.Lock()


def request_allowed(host):
    from modules import shared

    if getattr(shared.cmd_opts, "share", False) or getattr(shared.cmd_opts, "ngrok", None):
        return bool(shared.opts.data.get("prompt_studio_allow_remote_folder_edit", False))
    if shared.opts.data.get("prompt_studio_allow_remote_folder_edit", False):
        return True
    return (host or "") in ("127.0.0.1", "::1", "localhost")


def _folder(folder_id):
    data = folders.snapshot()
    for _label, f in folders.labels(data):
        if f["id"] == folder_id:
            return f
    return None


def list_txt(root):
    now = time.monotonic()
    with _list_lock:
        hit = _list_cache.get(root)
        if hit and now - hit[0] < LIST_TTL:
            return hit[1]
    out = []
    root_abs = os.path.abspath(root)
    for dirpath, _dirs, files in os.walk(root_abs):
        rel_dir = os.path.relpath(dirpath, root_abs)
        for name in files:
            if name.lower().endswith(".txt"):
                rel = name if rel_dir == "." else os.path.join(rel_dir, name)
                out.append(rel.replace("\\", "/"))
    out.sort()
    with _list_lock:
        _list_cache[root] = (time.monotonic(), out)
    return out


def safe_file(root, rel):
    """Absolute path of `rel` inside `root`, or None. No '..', no absolute paths, .txt only."""
    rel = (rel or "").replace("\\", "/")
    parts = [p for p in rel.split("/") if p not in ("", ".")]
    if not parts or any(p == ".." for p in parts) or ":" in rel or rel.startswith("/"):
        return None
    if not parts[-1].lower().endswith(".txt"):
        return None
    root_abs = os.path.abspath(root)
    full = os.path.abspath(os.path.join(root_abs, *parts))
    if os.path.commonpath([root_abs, full]) != root_abs:
        return None
    return full


def register(app):
    from fastapi import Request
    from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse

    no_cache = {"Cache-Control": "no-store"}

    def denied():
        return JSONResponse({"error": "Prompt Studio only answers requests from this PC "
                                      "(see Settings > Prompt Studio)."}, status_code=403)

    def host_of(request):
        return getattr(getattr(request, "client", None), "host", "")

    @app.get("/prompt-studio/app")
    def studio_app(request: Request):
        if not request_allowed(host_of(request)):
            return denied()
        if not STUDIO_HTML.is_file():
            return PlainTextResponse("The Studio page is missing. Run tools/sync_from_studio.ps1 in the "
                                     "extension folder.", status_code=404)
        return HTMLResponse(STUDIO_HTML.read_text(encoding="utf-8"), headers=no_cache)

    @app.get("/prompt-studio/folders")
    def studio_folders(request: Request):
        if not request_allowed(host_of(request)):
            return denied()
        data = folders.snapshot()
        return JSONResponse({"active": data["active"],
                             "folders": [{"id": f["id"], "label": lab, "path": f["path"]}
                                         for lab, f in folders.labels(data)]}, headers=no_cache)

    @app.get("/prompt-studio/list")
    def studio_list(request: Request, folder: str):
        if not request_allowed(host_of(request)):
            return denied()
        f = _folder(folder)
        if not f:
            return JSONResponse({"error": "Unknown folder."}, status_code=404)
        return JSONResponse({"folder": folder, "files": list_txt(f["path"])}, headers=no_cache)

    @app.get("/prompt-studio/read")
    def studio_read(request: Request, folder: str, path: str):
        if not request_allowed(host_of(request)):
            return denied()
        f = _folder(folder)
        full = safe_file(f["path"], path) if f else None
        if not full or not os.path.isfile(full):
            return JSONResponse({"error": "File not found."}, status_code=404)
        with open(full, "rb") as fh:
            raw = fh.read()
        return PlainTextResponse(raw.decode("utf-8", errors="replace"), headers=no_cache)

    @app.post("/prompt-studio/active")
    async def studio_active(request: Request):
        if not request_allowed(host_of(request)):
            return denied()
        try:
            body = await request.json()
            data = folders.set_active(str(body.get("id", "")))
        except (ValueError, AttributeError, folders.StoreError) as e:
            return JSONResponse({"error": str(e) or "Bad request."}, status_code=400)
        return JSONResponse({"active": data["active"]})
