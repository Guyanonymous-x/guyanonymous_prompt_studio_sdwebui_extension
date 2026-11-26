# Stage 3: generation queue (spec, 2026-11-26)

Design: app repo `docs/EXTENSION_ASSESSMENT.md` sections 7.3, 7.7 and 7.7a. Bridge rules: `docs/specs/BRIDGE.md`. Guy's setup has Agent Scheduler (bluelovers fork) installed and on. It must also work with no queue extension.

## 1. Which queue (7.7)

- Server: `integrations.detect()["agent_scheduler"]` (already written) says if Agent Scheduler is installed and enabled.
- Page script (`javascript/prompt_studio.js`): Agent Scheduler is usable if `#txt2img_enqueue` exists and `GET /agent-scheduler/v1/queue?limit=1` answers 200.
- Settings option `prompt_studio_queue_system`: `Auto` (default), `Agent Scheduler`, `Studio queue`. Auto uses Agent Scheduler when usable, else the Studio queue. A fixed choice that is not usable falls back to the Studio queue and says why.
- The `host` message gains `queue: {system: "agent-scheduler" | "studio", note}`. The app shows the queue buttons when `queue` is present.

## 2. Adding (app → page `enqueue` message, fields as `send` plus `kind`: `exact` | `template`)

- **Add to queue** = the exact sample (prompt, negative, seed). **Queue template** = template, opts, folder (seed left to the WebUI, so each run gets fresh picks). Both buttons are in the WebUI card and the Sample panel's right-click menu.
- **With Agent Scheduler** (page script):
  1. Remember the target tab's prompt, negative, seed and the Studio accordion's state.
  2. Fill in exactly as `send` does for that kind.
  3. Click `#<tab>_enqueue`.
  4. Wait for a new pending task in `/agent-scheduler/v1/queue`.
  5. Name it `Studio: <first 40 chars>` via Agent Scheduler's task update route (`PUT /agent-scheduler/v1/task/{id}`, body `{"name": ...}`; check the route in the installed extension's `agent_scheduler/api.py`).
  6. `POST /prompt-studio/queue/record` `{as_id, kind, template, negative_template, seed, opts, folder}` so the full view can show the template.
  7. Restore what was remembered in step 1. Reply `enqueue:ok`.
- **Studio queue:** `POST /prompt-studio/queue/add` with the item. Reply `enqueue:ok`.

## 3. Studio queue (server)

- `prompt_studio/queue.py`: a thread-safe list of items `{id, kind, target, prompt, negative, template, negative_template, seed, opts, folder, status: waiting|running|done|failed, added, error}`. Saved to `prompt_studio_queue.json` in the extension folder (add it to `.gitignore`), so it survives a restart. Done items are removed after the run, unless "Keep finished items" is on (Settings, default off).
- Routes, same safety rules as BRIDGE section 1:

| Route | Does |
|---|---|
| `GET /prompt-studio/queue` | items + counts |
| `POST /prompt-studio/queue/add` | add an item |
| `POST /prompt-studio/queue/remove` `{id}` | remove an item |
| `POST /prompt-studio/queue/move` `{id, to}` | move an item to position `to` |
| `POST /prompt-studio/queue/clear` | remove all items |
| `POST /prompt-studio/queue/record` | store Agent Scheduler task records (`as_id` → template info) |

- `scripts/prompt_studio_queue.py`: a selectable Script titled **"Prompt Studio queue"** (txt2img and img2img). `run(p)` takes the **next waiting item for this tab** from the server list each time round, so items added during a run are picked up. Base it on the built-in `scripts/prompts_from_file.py` (copy `p`, call `process_images`, collect images and infotexts, return one `Processed`).
  - Per item, set prompt, negative and seed. For `exact`, switch the Studio accordion's `enabled` argument **off** in the copy's `script_args`. For `template`, switch it **on** and set its folder label and option arguments. The order is `[enabled, folder, inline, weights, vars, comments, one_para, tidy, seed_mode, mark]`; find the Studio script with `integrations.find_script(p, "prompt_studio.py")`.
  - `state.job_count` grows as items are added. Interrupt stops the loop and leaves the remaining items waiting. A failed item is marked `failed` with its error, and the run goes on.
- Running it: the queue card has **Run queue**. It switches to the target tab, selects the "Prompt Studio queue" script in the Script drop-down and clicks Generate. A short note explains that the WebUI's current settings (model, sampler, size and so on) are used.

## 4. Viewing (7.7a): page `queue:get` → `queue:ok {system, items, counts}`; also `queue:remove`, `queue:move`, `queue:clear`

- The page script merges the sources:
  - **Studio queue:** the items from `/prompt-studio/queue`.
  - **Agent Scheduler:** pending and running tasks from `/agent-scheduler/v1/queue`, mapped to the same shape. Prompt, negative and seed come from the task's `params` (find the right keys in a real task). Template info comes from the Studio's records by `as_id`, and tasks without a record are marked "added outside the Studio".
- Remove and move go to Agent Scheduler's own routes for its tasks, and to the Studio routes for Studio items.
- **App queue card:**
  - Header: "Queue: Agent Scheduler (bluelovers), 3 waiting, 1 running", or "Queue: Studio queue", with the note when falling back.
  - **Brief rows:** position, status, kind, prompt on one line (ellipsis), seed, folder. Above them a filter box and counts. Refresh every 3 s while the card is open and expanded.
  - **Row actions:** Full, Copy, Remove, Up, Down, Back to Studio. Back to Studio puts an exact item's text in the editor, or a template with its seed.
  - **Full view** (in place): prompt, negative, template and negative template, seed, kind, folder, options. For templates, a **preview** made with the app's own engine and the item's seed (none when the seed is random, -1). For Agent Scheduler tasks, the main saved settings (model, sampler, steps, size, CFG) where `params` has them. Copy prompt, Copy all.
  - **Show all in full** and **Save list as .txt** (items one after another, blank line between).

## 5. Done means

- `python -m unittest` passes, with new tests for `queue.py` (add, move, remove, persistence, next-for-tab).
- In Guy's running Forge Neo, checked through the API and the browser pane:
  - (a) Agent Scheduler path: Add to queue and Queue template each create a named task, the Studio list shows both in brief and full, the user's prompt is restored, and removing one works.
  - (b) Studio queue path (Settings option forced to Studio queue): add 2 items, Run queue makes 2 images with the right prompts and seeds; an item added during the run is picked up; Interrupt leaves the rest waiting.
  - (c) The standalone app is unchanged when opened on its own.
- Use small images (256×256, 4 steps). Forge Neo runs with `--api`.
