"""The "Prompt Studio queue" script: runs the Studio queue's waiting items for this tab.

Spec: docs/specs/QUEUE.md section 3. Based on the built-in scripts/prompts_from_file.py.
The WebUI's current settings (model, sampler, size and so on) are used; each item only
sets the prompts, the seed (exact samples) and the Studio accordion.
"""
import copy
import sys
from pathlib import Path

EXT_DIR = Path(__file__).resolve().parent.parent
if str(EXT_DIR) not in sys.path:
    sys.path.insert(0, str(EXT_DIR))

import gradio as gr  # noqa: E402
from modules import errors, scripts, shared  # noqa: E402
from modules.processing import Processed, process_images  # noqa: E402
from modules.shared import state  # noqa: E402

from prompt_studio import folders, integrations  # noqa: E402
from prompt_studio.queue import OPT_KEYS, store  # noqa: E402

TITLE = "Prompt Studio queue"
STUDIO_SCRIPT = "prompt_studio.py"


def _log(msg):
    print(f"[Prompt Studio] {msg}", file=sys.stderr)


def _set_accordion(p, item):
    """Script arguments for this item: accordion off for an exact sample, on (with its folder
    and syntax options) for a template. Order: enabled, folder, six options, seed mode, mark."""
    script = integrations.find_script(p, STUDIO_SCRIPT)
    if script is None or script.args_from is None:
        if item["kind"] == "template":
            raise RuntimeError("The Prompt Studio wildcards script is not active, so the template "
                               "cannot be filled.")
        return
    args = list(p.script_args)
    base = script.args_from
    if item["kind"] == "exact":
        args[base] = False
    else:
        args[base] = True
        data = folders.snapshot()
        for label, folder in folders.labels(data):
            if folder["id"] == item.get("folder"):
                args[base + 1] = label
                break
        else:
            if item.get("folder"):
                raise RuntimeError("The item's wildcard folder is no longer in the folder list.")
        for offset, key in enumerate(OPT_KEYS):
            if key in item.get("opts", {}):
                args[base + 2 + offset] = item["opts"][key]
    p.script_args = tuple(args) if isinstance(p.script_args, tuple) else args


class PromptStudioQueueScript(scripts.Script):
    def title(self):
        return TITLE

    def show(self, is_img2img):
        return True

    def ui(self, is_img2img):
        gr.Markdown("Press **Generate** to run the waiting items of the Prompt Studio queue for this tab. "
                    "The current settings (model, sampler, size and so on) are used. Items added while it "
                    "runs are picked up; **Interrupt** leaves the rest waiting.")
        return []

    def run(self, p, *_args):
        target = "img2img" if getattr(self, "is_img2img", False) else "txt2img"
        p.do_not_save_grid = True
        images, prompts, negatives, seeds, subseeds, infotexts = [], [], [], [], [], []
        done = failed = 0
        state.job_count = max(1, store.waiting_count(target) * p.n_iter)

        while not (state.interrupted or getattr(state, "stopping_generation", False)):
            item = store.take_next(target)
            if item is None:
                break
            keep = bool(shared.opts.data.get("prompt_studio_queue_keep_done", False))
            total = done + failed + 1 + store.waiting_count(target)
            state.job_count = total * p.n_iter
            state.job = f"Studio queue item {done + failed + 1} of {total}"
            try:
                q = copy.copy(p)
                q.override_settings = dict(p.override_settings or {})
                q.extra_generation_params = dict(p.extra_generation_params or {})
                q.prompt = item["prompt"]
                q.negative_prompt = item["negative"]
                if item["kind"] == "exact":
                    q.seed = item["seed"]
                _set_accordion(q, item)
                proc = process_images(q)
            except Exception as e:  # one bad item must not stop the run
                errors.report("[Prompt Studio] a queue item failed", exc_info=True)
                store.finish(item["id"], error=f"{type(e).__name__}: {e}")
                failed += 1
                continue

            images += proc.images
            prompts += proc.all_prompts
            negatives += proc.all_negative_prompts
            seeds += proc.all_seeds
            subseeds += proc.all_subseeds
            infotexts += proc.infotexts

            if state.interrupted:                    # not finished: it waits for the next run
                store.requeue(item["id"])
                break
            if not proc.images:
                store.finish(item["id"], error="No image was made. See the WebUI console.")
                failed += 1
                continue
            store.finish(item["id"], keep_done=keep)
            done += 1

        left = store.waiting_count(target)
        summary = f"Studio queue: {done} done, {failed} failed, {left} still waiting."
        _log(summary)
        if not images:
            return Processed(p, [], p.seed, summary)
        return Processed(p, images, seeds[0], infotexts[0], subseed=subseeds[0], all_prompts=prompts,
                         all_negative_prompts=negatives, all_seeds=seeds, all_subseeds=subseeds,
                         infotexts=infotexts, comments=summary)
