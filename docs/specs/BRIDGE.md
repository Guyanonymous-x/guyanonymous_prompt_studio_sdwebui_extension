# Stage 2 bridge: Studio tab ↔ WebUI (spec, 2026-11-26)

The Studio tab shows the **unchanged single HTML file** in an iframe. The page keeps its content-security rule (`default-src 'none'`), so it never makes a request. It talks to the WebUI page around it with `postMessage`, and the extension's `javascript/prompt_studio.js` in the WebUI page does the requests and fills txt2img/img2img. Design: assessment sections 2, 3a and 7.2.

## 1. Server routes (lead: `prompt_studio/routes.py`, registered with `script_callbacks.on_app_started`)

| Route | Returns |
|---|---|
| `GET /prompt-studio/app` | the synced copy `studio/guyanonymous_prompt_studio.html` (`text/html; charset=utf-8`, no-cache) |
| `GET /prompt-studio/folders` | `{"active": id, "folders": [{"id", "label", "path"}]}`, usable folders only |
| `GET /prompt-studio/list?folder=<id>` | `{"folder": id, "files": ["people/hair.txt", ...]}`: relative paths with `/`, `.txt` only, subfolders included, sorted |
| `GET /prompt-studio/read?folder=<id>&path=<rel>` | the file as `text/plain; charset=utf-8` |
| `POST /prompt-studio/active` body `{"id"}` | `{"active": id}`, sets the shared active folder |

Safety: only folders on the list; `path` must resolve inside the folder (realpath check, no `..`, `.txt` only); read-only. Requests from other computers are refused unless the Settings option `prompt_studio_allow_remote_folder_edit` is on (and always refused with `--share`), same rule as the accordion.

## 2. Messages (all objects carry `ps: 1`; replies carry the request's `id`)

The iframe only accepts messages from `window.parent` with the same origin; the WebUI page only accepts them from the Studio iframe's `contentWindow`.

| From → to | `type` | Fields | Reply |
|---|---|---|---|
| iframe → page | `hello` | `version` (app version string) | `host` |
| page → iframe | `host` | `version` (extension), `folders` [{id,label}], `active` | none |
| iframe → page | `list` | `id`, `folder` | `list:ok` {`files`} or `error` {`message`} |
| iframe → page | `read` | `id`, `folder`, `path` | `read:ok` {`text`} or `error` |
| iframe → page | `active` | `id`, `folder` | `active:ok` or `error` |
| iframe → page | `send` | `id`, `target` (`txt2img`/`img2img`), `mode` (`template`/`exact`), `prompt`, `negative`, `seed` (int, exact only), `opts` {inline, weights, vars, comments, one_para, tidy}, `folder` | `send:ok` or `error` |
| iframe → page | `enqueue` | stage 3, same fields as `send` | stage 3 |

What the page does on `send` (lead):
- `template`: put `prompt` and `negative` into the target's boxes, **tick** the Prompt Studio accordion, set its six option boxes to `opts`, set its folder to `folder`, leave the seed box alone, switch to the target tab.
- `exact`: put `prompt`, `negative` and `seed` in, **untick** the accordion, switch to the target tab.
- Every value is set with the events Gradio needs (`input`, then `change`).

## 3. Host mode in the app HTML (helper: app repo only)

- **Detect:** if `window.parent !== window`, post `hello` to the parent, and if a `host` message arrives within ~1.5 s, switch host mode on. Otherwise nothing changes. The standalone file must behave exactly as before.
- **WebUI folder source:** in host mode, the wildcard source offers the host's folders, with the active one preselected and a picker to switch (which sends `active`). Loading a folder sends `list` once, then fills `S.index` with entries whose `src` is `{ text: () => rpc('read', …) }`. The existing `loadEntry` / `readEntryText` already accept an object with `text()`, so files load lazily, only when used. Show list progress for very large folders (158,000+ files). The file viewer is read-only in host mode (no Save, because the routes are read-only).
- **Send buttons:** a **WebUI** card, shown only in host mode, with a target choice (txt2img / img2img) and buttons **Send template** and **Send exact sample**. Add the same two to the Sample panel's right-click menu.
  - Template: `prompt` = the template with prefix and suffix around it (`[prefix, template, suffix]` joined by a space, empty ones dropped); `negative` = the negative template; `opts` = the current six syntax switches.
  - Exact: `prompt` = the text shown in "Exactly what gets saved"; `negative` = the resolved negative; `seed` = the current sample seed.
  - Show a short toast with the result (`send:ok` / error).
- **Stage 3 placeholder:** an **Add to queue** button, hidden until the host says it supports a queue (later field `host.queue`).
- **Unchanged:**
  - the content-security rule;
  - the existing storage keys (`wps.*`) and IndexedDB name, which are already prefixed, and renaming them would lose people's data;
  - folder pickers, which stay available for local folders;
  - everything else.
- **Version:** title, header badge and JSON export name say **v3.5**. The CHANGELOG `v3.5 (in progress)` section gets an **Added** line for host mode. README, guide and share post are updated at release, not now.
- **Check:** open the file on its own (no host): it works as v3.4 did. A test harness page (`tests/host_harness.html`, not shipped) embeds the app in an iframe, answers `hello` with a fake host serving two small in-memory folders, and logs `send` messages. Use it to check host mode in the browser pane.
