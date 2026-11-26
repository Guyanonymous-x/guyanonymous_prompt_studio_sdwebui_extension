"""Prompt Studio wildcards: resolves Prompt Studio templates at generation time.

Design: docs/specs and the app repo's docs/EXTENSION_ASSESSMENT.md (section 7).
Ground rules (7.9): accordion off = nothing touched; a prompt without Studio
syntax is passed on byte for byte; unknown names stay as written.
"""
import html
import sys
import threading
import time
from pathlib import Path

EXT_DIR = Path(__file__).resolve().parent.parent
if str(EXT_DIR) not in sys.path:
    sys.path.insert(0, str(EXT_DIR))

import gradio as gr  # noqa: E402
from modules import script_callbacks, scripts, shared  # noqa: E402
from modules.ui_components import InputAccordion, ToolButton  # noqa: E402

from prompt_studio import folders, integrations  # noqa: E402
from prompt_studio.engine import Library, Options, affix_seed, has_syntax, render  # noqa: E402

TITLE = "Prompt Studio wildcards"
SEED_EACH = "Each image's own seed"
SEED_SAME = "Same seed for the whole batch"
OPTION_BOXES = (  # (Options field, label, default) - defaults match the standalone app
    ("inline", "Inline choices {a|b}", False),
    ("weights", "Weighted options 3::", False),
    ("vars", "Remember and reuse ${name}", True),
    ("comments", "Skip # comment lines", True),
    ("one_para", "Single paragraph", True),
    ("tidy", "Tidy spacing and commas", False),
)
MISSING_RESCAN_SECONDS = 60   # a name not found triggers at most one rescan per minute

_libs = {}
_libs_lock = threading.Lock()
_found = {}
_warned = set()


def _log(msg):
    print(f"[Prompt Studio] {msg}", file=sys.stderr)


def _warn_once(key, msg):
    if key not in _warned:
        _warned.add(key)
        _log(msg)


def refresh_state():
    """Detect other extensions and refresh the folder list."""
    global _found
    try:
        _found = integrations.detect()
    except Exception as e:  # never break the UI over detection
        _log(f"extension detection failed: {e}")
        _found = {}
    return folders.sync_auto(integrations.auto_folders(_found))


def get_library(path, subfolders=True, rescan=False, min_age=0.0):
    """A Library for `path`, scanned once and then only on demand (🔄, or a name not found).

    rescan=True builds a new Library and swaps it in (so a generation in another thread
    never sees a half-filled index), but only if the current one is older than min_age
    seconds. Returns (library, rescanned)."""
    key = (str(path), subfolders)
    with _libs_lock:
        lib, stamp = _libs.get(key, (None, 0.0))
    if lib is not None and not (rescan and time.monotonic() - stamp >= min_age):
        return lib, False
    fresh = Library(path, subfolders=subfolders)      # scan outside the lock
    with _libs_lock:
        _libs[key] = (fresh, time.monotonic())
    return fresh, True


def forget_libraries():
    with _libs_lock:
        _libs.clear()


def status_html(data):
    rows = []
    f = next((x for x in data["folders"] if x["id"] == data["active"]), None)
    if f:
        txt, other, capped = folders.count_files(f["path"])
        more = "+" if capped else ""
        extra = f", plus {other}{more} .yaml/.json files the Studio does not read" if other else ""
        rows.append(f"Folder: <code>{html.escape(f['path'])}</code> ({txt}{more} .txt files{extra}).")
    else:
        rows.append("<b>No usable wildcard folder.</b> Add one under Manage folders.")
    dp = _found.get("dynamic_prompts")
    if dp:
        rows.append("Dynamic Prompts is installed. While this accordion is on, Dynamic Prompts is switched off "
                    "for that generation only, so one resolver runs. Untick this accordion to use Dynamic Prompts.")
    if _found.get("wildcards"):
        rows.append("The Wildcards extension is installed. The Studio runs first; names it cannot find are left "
                    "as written, and Wildcards may fill them from its own folder.")
    if _found.get("agent_scheduler"):
        rows.append(f"Agent Scheduler found ({html.escape(_found['agent_scheduler']['fork'])}).")
    return "<div class='prompt_studio_status'>" + "<br>".join(rows) + "</div>"


def _choices(data):
    return [lab for lab, _f in folders.labels(data)]


def _local_request(request):
    """Folder edits only from this PC unless the setting allows more (design 3a, 7.4)."""
    if getattr(shared.cmd_opts, "share", False) or getattr(shared.cmd_opts, "ngrok", None):
        return False                     # tunnels arrive from a local address, so the host check can't be trusted
    if shared.opts.data.get("prompt_studio_allow_remote_folder_edit", False):
        return True
    if not getattr(shared.cmd_opts, "listen", False):
        return True
    host = getattr(getattr(request, "client", None), "host", "") or ""
    return host in ("127.0.0.1", "::1", "localhost")


def _folder_updates(data, note=""):
    return (gr.update(choices=_choices(data), value=folders.active_label(data)),
            gr.update(value=(f"<p><b>{html.escape(note)}</b></p>" if note else "") + status_html(data)))


class PromptStudioScript(scripts.Script):
    def title(self):
        return TITLE

    def show(self, is_img2img):
        return scripts.AlwaysVisible

    def ui(self, is_img2img):
        tab = "img2img" if is_img2img else "txt2img"
        data = refresh_state()
        with InputAccordion(False, label=TITLE, elem_id=f"prompt_studio_{tab}") as enabled:
            with gr.Row():
                # allow_custom_value: the choices change at run time (gr.update), which Gradio's
                # server-side check would otherwise reject on Generate
                folder = gr.Dropdown(label="Active wildcard folder", choices=_choices(data),
                                     value=folders.active_label(data), allow_custom_value=True,
                                     elem_id=f"prompt_studio_{tab}_folder")
                refresh = ToolButton("\U0001f504", elem_id=f"prompt_studio_{tab}_refresh")
            with gr.Row():
                boxes = [gr.Checkbox(label=lab, value=val, elem_id=f"prompt_studio_{tab}_{key}")
                         for key, lab, val in OPTION_BOXES]
            with gr.Row():
                seed_mode = gr.Dropdown(label="Wildcard seed", choices=[SEED_EACH, SEED_SAME], value=SEED_EACH,
                                        elem_id=f"prompt_studio_{tab}_seed_mode")
                mark = gr.Checkbox(label="Mark missing wildcards (for checking)", value=False,
                                   elem_id=f"prompt_studio_{tab}_mark")
            status = gr.HTML(status_html(data), elem_id=f"prompt_studio_{tab}_status")
            # "Restore template" puts the Studio template of the last pasted PNG Info back in the
            # prompt box (the paste itself never switches the panel on).
            restore = gr.Button("Restore template from pasted PNG Info", elem_id=f"prompt_studio_{tab}_restore")
            with gr.Accordion("Manage folders", open=False):
                with gr.Row():
                    new_label = gr.Textbox(label="Label", elem_id=f"prompt_studio_{tab}_new_label")
                    new_path = gr.Textbox(label="Folder path", elem_id=f"prompt_studio_{tab}_new_path")
                with gr.Row():
                    add = gr.Button("Add folder", elem_id=f"prompt_studio_{tab}_add")
                    remove = gr.Button("Remove (yours) or hide (found) the active folder",
                                       elem_id=f"prompt_studio_{tab}_remove")

        def do_refresh():
            forget_libraries()           # next generation scans the folder again
            return _folder_updates(refresh_state())

        def do_select(label, request: gr.Request):
            data = folders.snapshot()
            f = folders.by_label(data, label)
            if f and _local_request(request):
                try:
                    data = folders.set_active(f["id"])
                except folders.StoreError as e:
                    return gr.update(value=f"<p><b>{html.escape(str(e))}</b></p>" + status_html(data))
            return gr.update(value=status_html(data))

        def do_add(label, path, request: gr.Request):
            if not _local_request(request):
                return (*_folder_updates(folders.snapshot(), "Folders can only be added from this PC."), label, path)
            try:
                data = folders.add_user(label, path)
            except (ValueError, folders.StoreError) as e:
                return (*_folder_updates(folders.snapshot(), str(e)), label, path)
            return (*_folder_updates(data, "Folder added."), "", "")

        def do_remove(label, request: gr.Request):
            if not _local_request(request):
                return _folder_updates(folders.snapshot(), "Folders can only be changed from this PC.")
            data = folders.snapshot()
            f = folders.by_label(data, label)
            if not f:
                return _folder_updates(data, "That folder is no longer in the list; the list was refreshed.")
            try:
                data = folders.remove_or_hide(f["id"])
            except folders.StoreError as e:
                return _folder_updates(folders.snapshot(), str(e))
            return _folder_updates(data)

        prompt_box = getattr(self, "_ps_prompt_box", None)
        negative_box = getattr(self, "_ps_negative_box", None)
        if prompt_box is not None:
            has_negative = negative_box is not None

            def do_restore():
                template, negative = _last_pasted.get("template", ""), _last_pasted.get("negative", "")
                if not template:
                    out = [gr.update(), gr.update(),
                           gr.update(value="<p><b>Paste an image's PNG Info first (the ↙ button); "
                                           "it has no Studio template yet.</b></p>" + status_html(folders.snapshot()))]
                else:
                    out = [template, True,
                           gr.update(value="<p><b>Template restored and the panel switched on.</b></p>"
                                           + status_html(folders.snapshot()))]
                if has_negative:
                    out.insert(1, negative if (template and negative) else gr.update())
                return tuple(out)

            outputs = [prompt_box] + ([negative_box] if has_negative else []) + [enabled, status]
            restore.click(fn=do_restore, inputs=[], outputs=outputs)
        else:
            restore.visible = False

        refresh.click(fn=do_refresh, inputs=[], outputs=[folder, status])
        folder.change(fn=do_select, inputs=[folder], outputs=[status])
        add.click(fn=do_add, inputs=[new_label, new_path], outputs=[folder, status, new_label, new_path])
        remove.click(fn=do_remove, inputs=[folder], outputs=[folder, status])

        return [enabled, folder, *boxes, seed_mode, mark]

    def after_component(self, component, **kwargs):
        """Remember this tab's prompt boxes (built before the panel) for Restore template."""
        tab = "img2img" if self.is_img2img else "txt2img"
        elem_id = kwargs.get("elem_id")
        if elem_id == f"{tab}_prompt":
            self._ps_prompt_box = component
        elif elem_id == f"{tab}_neg_prompt":
            self._ps_negative_box = component

    # ---- generation ----

    def before_process(self, p, enabled, *args):
        if not enabled:
            return
        inline = bool(args[1]) if len(args) > 1 else False
        if inline and self._selected_script_title(p) == "prompt matrix":
            p._prompt_studio_matrix = True
            _warn_once("matrix", "Prompt matrix splits the prompt at every | before Prompt Studio runs, "
                                 "so {a|b} inline choices are broken. Use __file__ wildcards with it instead.")
        result = integrations.switch_off_dynamic_prompts(p)
        p._prompt_studio_dp = result
        if result == "unsafe":
            _log("Dynamic Prompts is on and could not be switched off safely for this generation. "
                 "Untick Dynamic Prompts, or untick Prompt Studio, so only one resolver runs.")

    @staticmethod
    def _selected_script_title(p):
        """Title of the script chosen in the Script drop-down, lower case, or ''."""
        try:
            idx = int(p.script_args[0])
            selectable = p.scripts.selectable_scripts
            if 0 < idx <= len(selectable):
                return selectable[idx - 1].title().strip().lower()
        except Exception:
            pass
        return ""

    def process(self, p, enabled, folder_label, inline, weights, vars_, comments, one_para, tidy,
                seed_mode, mark):
        if not enabled:
            return
        try:
            self._resolve(p, folder_label, inline, weights, vars_, comments, one_para, tidy, seed_mode, mark)
        except Exception as e:  # never abort a generation: leave the prompts as they were
            _log(f"could not resolve the prompts, left unchanged: {type(e).__name__}: {e}")

    def _resolve(self, p, folder_label, inline, weights, vars_, comments, one_para, tidy, seed_mode, mark):
        data = folders.snapshot()
        f = folders.by_label(data, folder_label)
        if not f:
            f = folders.active_folder(data)
            if f:
                _log(f"folder '{folder_label}' is no longer in the list; using '{f['label']}'")
        if not f:
            _log("no usable wildcard folder; prompts left unchanged")
            return
        opts = Options(inline=bool(inline), weights=bool(weights), vars=bool(vars_), comments=bool(comments),
                       one_para=bool(one_para), tidy=bool(tidy), mark_missing=bool(mark))
        lib, _ = get_library(f["path"])

        if integrations.runs_before(p, "wildcards.py", "prompt_studio.py"):
            _warn_once("order", "The Wildcards extension runs before Prompt Studio here; set the order in "
                                "Settings so Prompt Studio runs first, or results will not match the Studio.")

        seeds = list(getattr(p, "all_seeds", None) or [p.seed])
        missing = set()

        def seed_for(i):
            s = seeds[0] if seed_mode == SEED_SAME else seeds[min(i, len(seeds) - 1)]
            return int(s)

        def resolve_list(attr, negative):
            values = getattr(p, attr, None)
            if not values:
                return None, None
            out = []
            for i, text in enumerate(values):
                if not text or not has_syntax(text, opts):
                    out.append(text)
                    continue
                seed = seed_for(i)
                if negative:
                    seed = affix_seed(seed, "neg")
                res = render(text, seed, lib, opts)
                missing.update(res.missing)
                out.append(res.text)
            return values, out

        targets = [("all_prompts", False), ("all_negative_prompts", True)]
        if getattr(p, "enable_hr", False):            # leftover Hires. prompts are ignored when Hires. fix is off
            targets += [("all_hr_prompts", False), ("all_hr_negative_prompts", True)]
        def resolve_all():
            changes_ = {}
            for attr, negative in targets:
                before, after = resolve_list(attr, negative)
                if after is not None and after != list(before):
                    changes_[attr] = (before, after)
            return changes_

        changes = resolve_all()
        if missing:      # maybe new files since the last scan: rescan once (rate-limited) and try again
            lib, rescanned = get_library(f["path"], rescan=True, min_age=MISSING_RESCAN_SECONDS)
            if rescanned:
                missing.clear()
                changes = resolve_all()

        if not changes:
            return
        for attr, (_before, after) in changes.items():   # assign only after everything resolved
            setattr(p, attr, after)
        if "all_prompts" in changes and hasattr(p, "main_prompt"):
            p.main_prompt = changes["all_prompts"][1][0]
        if "all_negative_prompts" in changes and hasattr(p, "main_negative_prompt"):
            p.main_negative_prompt = changes["all_negative_prompts"][1][0]

        params = p.extra_generation_params
        params["Studio resolver"] = "Prompt Studio"
        if "all_prompts" in changes:
            params["Studio template"] = changes["all_prompts"][0][0]
        if "all_negative_prompts" in changes:
            params["Studio negative template"] = changes["all_negative_prompts"][0][0]
        params["Studio folder"] = f"{f['label']}: {f['path']}"
        params["Studio options"] = ",".join(k for (k, _l, _d), v in
                                            zip(OPTION_BOXES, (inline, weights, vars_, comments, one_para, tidy)) if v)
        if seed_mode == SEED_SAME:
            params["Studio seed"] = "same for batch"
        notes = []
        if getattr(p, "_prompt_studio_dp", None) == "off":
            notes.append("Dynamic Prompts off for this image")
        if getattr(p, "_prompt_studio_matrix", False):
            notes.append("Prompt matrix split {a|b} choices")
        if notes:
            params["Studio note"] = "; ".join(notes)
        if missing:
            params["Studio missing"] = ", ".join(sorted(missing))[:300]
            _log("not found in the active folder, left as written: " + ", ".join(sorted(missing)))


def on_ui_settings():
    section = ("prompt_studio", "Prompt Studio")
    shared.opts.add_option("prompt_studio_allow_remote_folder_edit", shared.OptionInfo(
        False, "Allow adding and removing wildcard folders from other computers (with --listen)", section=section))
    shared.opts.add_option("prompt_studio_queue_system", shared.OptionInfo(
        "Auto", "Queue used by the Studio tab (Auto: Agent Scheduler when it works, else the Studio queue)",
        gr.Dropdown, {"choices": ["Auto", "Agent Scheduler", "Studio queue"]}, section=section))
    shared.opts.add_option("prompt_studio_queue_keep_done", shared.OptionInfo(
        False, "Keep finished items in the Studio queue", section=section))


script_callbacks.on_ui_settings(on_ui_settings)


# The Studio fields of the last PNG Info pasted with the ↙ button (any tab); empty when the
# pasted info had none, so an older paste never lingers.
_last_pasted = {}


def on_infotext_pasted(_infotext, params):
    _last_pasted["template"] = str(params.get("Studio template", "") or "")
    _last_pasted["negative"] = str(params.get("Studio negative template", "") or "")


script_callbacks.on_infotext_pasted(on_infotext_pasted)


# ---- stage 2: the Prompt Studio tab (docs/specs/BRIDGE.md) ----

def on_ui_tabs():
    with gr.Blocks(analytics_enabled=False) as tab:
        gr.HTML('<iframe id="prompt_studio_frame" src="/prompt-studio/app" title="Prompt Studio" '
                'style="width:100%;height:calc(100vh - 150px);min-height:600px;border:0;"></iframe>',
                elem_id="prompt_studio_tab_html")
    return [(tab, "Prompt Studio", "prompt_studio_tab")]


def on_app_started(_demo, app):
    from prompt_studio import routes
    routes.register(app)


script_callbacks.on_ui_tabs(on_ui_tabs)
script_callbacks.on_app_started(on_app_started)
