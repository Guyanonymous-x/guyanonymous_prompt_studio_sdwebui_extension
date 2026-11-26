# Studio tab state saved in the extension folder (spec, 2026-11-26)

Goal (Guy): in the Forge Neo Studio tab, the app's own data is saved in the extension folder, not only in the browser. That covers tabs, the draft, history, favourites, versions, projects, model presets and profiles, output options, layout and collapsed cards. It then survives a browser change or cleared site data, and is backed up with the extension folder. The standalone file is unchanged and keeps using browser storage only.

## 1. Server (`prompt_studio/state.py` + routes)

- The file `prompt_studio_state.json` in the extension folder holds `{"version": 1, "saved": <iso time>, "data": {key: value}}`. Add it to `.gitignore`. Write atomically (temp file plus `os.replace`) under a lock. Keep the previous file as `prompt_studio_state.bak.json` on each write.
- Routes, with BRIDGE section 1 safety rules (this PC only unless allowed):

| Route | Does |
|---|---|
| `GET /prompt-studio/state` | returns `{"data": {...}, "saved"}` |
| `POST /prompt-studio/state` `{"set": {k: v}, "delete": [k]}` | merges into `data` and saves; returns `{"saved"}` |

- Keys must match `^(wps\.|kv:)[A-Za-z0-9_.:\-]{1,200}$`, and anything else is refused. The whole file is limited to 50 MB, and over that the request is refused with a clear message. A corrupt file is renamed to `.bad-<time>.json` and treated as empty, never overwritten silently.

## 2. Bridge (page script `javascript/prompt_studio.js`)

- `state_get` → `GET` → reply `state_get:ok {data}`.
- `state_set {set, delete}` → `POST` → reply `state_set:ok {saved}`.
- Errors → `error {message}`.

## 3. App (`guyanonymous_prompt_studio.html`, host mode only)

What is mirrored:
- every localStorage key starting `wps.`;
- every IndexedDB key starting `kv:` (the `kv` helper's store: versions and such).

Folder handles (the `KINDS` ids in IndexedDB) are browser objects and are never mirrored.

On start in host mode, after the `host` handshake:
1. Send `state_get`.
2. If the server has **no** data but the browser does: upload everything (first-time move), toast "Studio data now saved in the extension folder".
3. If the server has data and it differs from the browser: write the server's values into localStorage and IndexedDB, delete local `wps.` / `kv:` keys the server doesn't have, then **reload the iframe once**, so every value read at start-up comes from the saved state. Guard it with a `sessionStorage` flag so it can never loop.
4. If they're equal: carry on.

While running:
- Wrap `lsSet` and the `kv.set` / `idbSet('kv:…')` path (and any removals) so each change is also queued.
- Push the queue with `state_set` at most every 2 s (debounced), and immediately on `pagehide` / `visibilitychange` to hidden.
- If the WebUI does not answer, keep the browser copy and retry. Show a small non-blocking note "Not saved to the extension folder yet" until it succeeds.

The server copy is the truth in host mode, and the last write wins. Two browser tabs open at once: no live sync, the last writer wins, and that is acceptable.

## 4. UI

- In the WebUI card, one line: "Your Studio data is saved in the extension folder", plus the time of the last save.
- Two buttons:
  - **Export data**: downloads the whole state as JSON.
  - **Import data…**: replaces the saved state after a confirm, then reloads.

## 5. Done means

- Unit tests for `state.py`: merge, delete, key filter, size limit, corrupt-file handling.
- In Guy's real Forge Neo tab:
  - change a template, save a project and a version, reload: everything is back;
  - clear the iframe origin's localStorage and IndexedDB `kv:` keys, reload: everything is restored from the extension folder;
  - the standalone file opened alone behaves as before.
