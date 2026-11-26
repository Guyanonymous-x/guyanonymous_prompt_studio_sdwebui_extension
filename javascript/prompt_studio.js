// Prompt Studio for Forge Neo: answers the Studio tab's iframe (docs/specs/BRIDGE.md).
// One global name: PromptStudio.
(function () {
    "use strict";
    const VERSION = "0.2.0";
    const OPT_KEYS = ["inline", "weights", "vars", "comments", "one_para", "tidy"];

    function app() { return typeof gradioApp === "function" ? gradioApp() : document; }
    function frame() { return app().querySelector("#prompt_studio_frame"); }
    function el(id) { return app().querySelector("#" + id); }

    function post(msg) {
        const f = frame();
        if (!f || !f.contentWindow) return;
        f.contentWindow.postMessage(Object.assign({ ps: 1 }, msg), location.origin);
    }

    const TIMEOUT = 30000, LIST_TIMEOUT = 15 * 60000;

    async function getJSON(url, options, ms) {
        const stop = new AbortController();
        const timer = setTimeout(() => stop.abort(), ms || TIMEOUT);       // covers reading the reply too
        try {
            const r = await fetch(url, Object.assign({ cache: "no-store", credentials: "same-origin" },
                options || {}, { signal: stop.signal }));
            const ct = r.headers.get("content-type") || "";
            const body = ct.includes("json") ? await r.json() : await r.text();
            if (!r.ok) throw new Error((body && body.error) || String(body) || r.statusText);
            return body;
        } catch (e) {
            if (stop.signal.aborted) throw new Error("The WebUI did not answer in time (" + url.split("?")[0] + ").");
            throw e;
        } finally {
            clearTimeout(timer);
        }
    }

    // One at a time: send, enqueue and run share the tabs' boxes, so a restore can never undo a later send.
    // Every wait inside has a limit, so the chain always moves on.
    let chain = Promise.resolve();
    function inTurn(work) {
        const run = chain.then(work);
        chain = run.catch(() => {});
        return run;
    }

    function fire(node) {
        if (typeof updateInput === "function") updateInput(node);
        else node.dispatchEvent(new Event("input", { bubbles: true }));
        node.dispatchEvent(new Event("change", { bubbles: true }));
    }

    function setText(id, value) {
        const box = el(id);
        const t = box && box.querySelector("textarea, input");
        if (!t) throw new Error("Could not find " + id);
        t.value = value == null ? "" : String(value);
        fire(t);
    }

    function setCheckbox(id, checked) {
        const box = el(id);
        const input = box && (box.matches("input") ? box : box.querySelector("input[type=checkbox]"));
        if (!input) throw new Error("Could not find " + id);
        if (input.checked !== !!checked) input.click();
    }

    function sleep(ms) { return new Promise(r => setTimeout(r, ms)); }

    async function doSend(m) {
        const tab = m.target === "img2img" ? "img2img" : "txt2img";
        if (m.mode === "template" && m.folder) {
            await getJSON("/prompt-studio/active", {
                method: "POST", headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ id: m.folder }),
            });
        }
        switchTab(tab);
        await sleep(50);
        fillBoxes(m, tab);
    }

    function switchTab(tab) {
        if (tab === "img2img") { if (typeof switch_to_img2img === "function") switch_to_img2img(); }
        else if (typeof switch_to_txt2img === "function") switch_to_txt2img();
    }

    /** As `send`, without leaving the Studio tab (used when enqueueing). */
    async function fill(m, tab) {
        if (m.mode === "template" && m.folder) {
            await getJSON("/prompt-studio/active", {
                method: "POST", headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ id: m.folder }),
            });
        }
        fillBoxes(m, tab);
    }

    function fillBoxes(m, tab) {
        setText(tab + "_prompt", m.prompt);
        setText(tab + "_neg_prompt", m.negative || "");
        const accordion = "prompt_studio_" + tab + "-checkbox";
        if (m.mode === "template") {
            setCheckbox(accordion, true);
            const opts = m.opts || {};
            for (const k of OPT_KEYS) if (k in opts) setCheckbox("prompt_studio_" + tab + "_" + k, opts[k]);
            const refresh = el("prompt_studio_" + tab + "_refresh");     // makes the folder drop-down show the active folder
            if (refresh) refresh.click();
        } else {
            setCheckbox(accordion, false);
            if (Number.isInteger(m.seed)) setText(tab + "_seed", m.seed);
        }
    }

    // ---- stage 3: the generation queue (docs/specs/QUEUE.md) ----

    const AS = "/agent-scheduler/v1";
    const QUEUE_SCRIPT = "Prompt Studio queue";

    function postJSON(url, body, method) {
        return getJSON(url, {
            method: method || "POST", headers: { "Content-Type": "application/json" },
            body: JSON.stringify(body || {}),
        });
    }

    class AsEnqueueFailed extends Error {
        constructor() { super("Agent Scheduler's Enqueue added no task."); }
    }
    let asBroken = false;      // set when Agent Scheduler's Enqueue adds no task; reset by reloading the page

    async function waitFor(check, ms, what) {
        const end = Date.now() + ms;
        for (;;) {
            let timer;
            const late = new Promise((_res, rej) => {                       // a check that hangs is cut off too
                timer = setTimeout(() => rej(new Error(what)), Math.max(1000, end - Date.now()));
            });
            const v = await Promise.race([check(), late]).finally(() => clearTimeout(timer));
            if (v) return v;
            if (Date.now() > end) throw new Error(what);
            await sleep(150);
        }
    }

    /** Which queue is in use right now, with the server's list. */
    async function queueState() {
        const studio = await getJSON("/prompt-studio/queue");
        let usable = false, why = "";
        if (asBroken) why = "Agent Scheduler's Enqueue did not add a task on this install";
        else if (!studio.agent_scheduler) why = "Agent Scheduler is not installed or is switched off";
        else if (!el("txt2img_enqueue")) why = "Agent Scheduler's Enqueue button is not on this page";
        else {
            try { await getJSON(AS + "/queue?limit=1"); usable = true; }
            catch (e) { why = "Agent Scheduler's queue does not answer"; }
        }
        const choice = studio.system_setting || "Auto";
        const system = usable && choice !== "Studio queue" ? "agent-scheduler" : "studio";
        let note = "";
        if (system === "studio" && choice === "Agent Scheduler") note = why + ", so the Studio queue is used.";
        else if (system === "studio" && choice === "Auto" && studio.agent_scheduler) note = why + ", so the Studio queue is used.";
        const fork = (studio.agent_scheduler && studio.agent_scheduler.fork) || "";
        return { studio, usable, system, note, fork: fork === "unknown" ? "" : fork };
    }

    async function asTaskIds() {
        const [q, h] = await Promise.all([
            getJSON(AS + "/queue?limit=1000"),
            getJSON(AS + "/history?limit=50").catch(() => ({ tasks: [] })),
        ]);
        const ids = (q.pending_tasks || []).map(t => t.id).concat((h.tasks || []).map(t => t.id));
        if (q.current_task_id) ids.push(q.current_task_id);
        return ids;
    }

    function textBox(id) {
        const box = el(id);
        return box && box.querySelector("textarea, input");
    }

    function checkbox(id) {
        const box = el(id);
        return box && (box.matches("input") ? box : box.querySelector("input[type=checkbox]"));
    }

    /** What the user had in the target tab, so it can be put back after enqueueing. */
    async function remember(tab) {
        const prefix = "prompt_studio_" + tab;
        const texts = [tab + "_prompt", tab + "_neg_prompt", tab + "_seed"]
            .map(id => [id, textBox(id) && textBox(id).value]).filter(x => x[1] != null);
        const checks = [prefix + "-checkbox"].concat(OPT_KEYS.map(k => prefix + "_" + k))
            .map(id => [id, checkbox(id) && checkbox(id).checked]).filter(x => x[1] != null);
        const folder = (await getJSON("/prompt-studio/folders")).active;
        return { prefix, texts, checks, folder };
    }

    async function restore(before) {
        const failed = [];
        for (const [id, value] of before.texts) try { setText(id, value); } catch (e) { failed.push(id); }
        for (const [id, value] of before.checks) try { setCheckbox(id, value); } catch (e) { failed.push(id); }
        if (before.folder) {
            await postJSON("/prompt-studio/active", { id: before.folder });
            const refresh = el(before.prefix + "_refresh");
            if (refresh) refresh.click();
        }
        if (failed.length) console.warn("[Prompt Studio] could not restore", failed);
    }

    function queueRecord(m, tab) {
        const template = m.mode === "template";
        return {
            kind: template ? "template" : "exact", target: tab,
            prompt: m.prompt || "", negative: m.negative || "",
            template: template ? m.prompt || "" : "", negative_template: template ? m.negative || "" : "",
            seed: !template && Number.isInteger(m.seed) ? m.seed : -1,
            opts: template ? m.opts || {} : {}, folder: template ? m.folder || "" : "",
        };
    }

    async function enqueueScheduler(m, tab, item) {
        const button = el(tab + "_enqueue");
        if (!button) throw new Error("Agent Scheduler has no Enqueue button for " + tab + ".");
        const before = await remember(tab);
        try {
            await fill(m, tab);
            if (m.mode === "template" && m.folder) {
                // wait until the accordion's folder drop-down shows the item's folder
                const f = await getJSON("/prompt-studio/folders");
                const label = (f.folders.find(x => x.id === m.folder) || {}).label;
                const input = () => el("prompt_studio_" + tab + "_folder").querySelector("input");
                if (label) await waitFor(() => input() && input().value === label, 10000,
                    "The WebUI did not switch the Studio's folder.");
            }
            await sleep(400);                       // let Gradio take the new values in
            const known = new Set(await asTaskIds());
            button.click();
            const added = async () => (await asTaskIds()).find(x => !known.has(x));
            let id;
            try {
                id = await waitFor(() => added().catch(() => null), 20000, "no task");
            } catch (e) {
                id = await added();                 // one more look; if the list cannot be read, that error stands
                if (!id) throw new AsEnqueueFailed();
            }
            // the task exists now: nothing after this may fail the enqueue (it would be added twice)
            try {
                const text = String(m.prompt || "").replace(/\s+/g, " ").trim().slice(0, 40);
                await postJSON(AS + "/task/" + encodeURIComponent(id), { name: "Studio: " + text }, "PUT");
            } catch (e) { console.warn("[Prompt Studio] the task could not be named:", e); }
            try { await postJSON("/prompt-studio/queue/record", Object.assign({ as_id: id }, item)); }
            catch (e) { console.warn("[Prompt Studio] the task's template could not be recorded:", e); }
        } finally {
            try { await restore(before); }
            catch (e) { console.warn("[Prompt Studio] could not restore the tab:", e); }
        }
    }

    function doEnqueue(m) {
        return inTurn(async () => {
            const tab = m.target === "img2img" ? "img2img" : "txt2img";
            const state = await queueState();
            const item = queueRecord(Object.assign({}, m, { mode: m.kind || m.mode }), tab);
            if (state.system === "agent-scheduler") {
                try {
                    await enqueueScheduler(Object.assign({}, m, { mode: item.kind }), tab, item);
                    return state.system;
                } catch (e) {
                    if (!(e instanceof AsEnqueueFailed)) throw e;
                    // Agent Scheduler's Enqueue is broken on some installs: use the Studio queue
                    // for this item and every later one until the page is reloaded.
                    asBroken = true;
                    console.warn("[Prompt Studio] Agent Scheduler's Enqueue added no task; using the Studio queue.");
                }
            }
            await postJSON("/prompt-studio/queue/add", item);
            return "studio";
        });
    }

    function mainSettings(params) {
        const out = {};
        const keys = { model: "checkpoint", sampler: "sampler_name", scheduler: "scheduler", steps: "steps",
                       width: "width", height: "height", cfg: "cfg_scale" };
        for (const [name, key] of Object.entries(keys)) {
            const v = params[key];
            if (v != null && v !== "") out[name] = v;
        }
        return out;
    }

    function schedulerItem(task, record, running) {
        const p = task.params || {};
        const seed = Number.isInteger(p.seed) ? p.seed : -1;
        return {
            id: task.id, source: "agent-scheduler", name: task.name || "",
            kind: record ? record.kind : "outside", target: task.type || "",
            status: running ? "running" : task.status === "pending" ? "waiting" : task.status,
            prompt: p.prompt || "", negative: p.negative_prompt || "", seed,
            template: record ? record.template : "", negative_template: record ? record.negative_template : "",
            opts: record ? record.opts : {}, folder: record ? record.folder : "",
            added: task.created_at || (record && record.added) || null, error: "",
            settings: mainSettings(p),
        };
    }

    async function queueList() {
        const state = await queueState();
        const records = state.studio.records || {};
        let items = [], paused = false, error = "";
        if (state.usable) {
            try {
                const q = await getJSON(AS + "/queue?limit=1000");
                paused = !!q.paused;
                const tasks = q.pending_tasks || [];
                const current = q.current_task_id;
                if (current && !tasks.some(t => t.id === current)) {
                    try {
                        const r = await getJSON(AS + "/task/" + encodeURIComponent(current));
                        const task = r && r.data;
                        if (task) tasks.unshift(task);
                    } catch (e) { /* a plain Generate run, not a scheduler task */ }
                }
                items = tasks.map(t => schedulerItem(t, records[t.id], t.id === current));
            } catch (e) { error = "Agent Scheduler's list could not be read: " + e.message; }
        }
        for (const x of state.studio.items) items.push(Object.assign({}, x, { source: "studio" }));
        const counts = { waiting: 0, running: 0, done: 0, failed: 0 };
        for (const x of items) counts[x.status] = (counts[x.status] || 0) + 1;
        return {
            system: state.system, note: [state.note, error].filter(Boolean).join(" "),
            fork: state.fork, paused, items, counts,
        };
    }

    async function queueRemove(m) {
        if (m.source === "agent-scheduler") {
            const r = await getJSON(AS + "/task/" + encodeURIComponent(m.item), { method: "DELETE" });
            if (r && r.success === false) throw new Error(r.message);
        } else await postJSON("/prompt-studio/queue/remove", { id: m.item });
    }

    /** Up or down by one place among the items of the same queue (and the same status, waiting). */
    async function queueMove(m) {
        const up = m.dir === "up";
        const all = (await queueList()).items.filter(x => x.source === (m.source || "studio"));
        const list = m.source === "agent-scheduler" ? all.filter(x => x.status === "waiting") : all;
        const i = list.findIndex(x => x.id === m.item);
        if (i < 0) throw new Error("That item can no longer be moved.");
        const j = up ? i - 1 : i + 1;
        if (j < 0 || j >= list.length) return;
        if (m.source === "agent-scheduler") {
            // the scheduler's move puts the first task just before the second
            const [first, second] = up ? [list[i].id, list[j].id] : [list[j].id, list[i].id];
            const r = await postJSON(AS + "/task/" + encodeURIComponent(first) + "/move/" + encodeURIComponent(second));
            if (r && r.success === false) throw new Error(r.message);
        } else await postJSON("/prompt-studio/queue/move", { id: m.item, to: j });
    }

    function queueClearAll(m) {
        return m.source === "agent-scheduler" ? postJSON(AS + "/queue/clear") : postJSON("/prompt-studio/queue/clear");
    }

    /** A tab's Script drop-down (Gradio 4 or 3): pick `name`; returns the previous choice. */
    async function selectScript(tab, name) {
        const box = () => app().querySelector("#" + tab + "_script_container #script_list")
            || app().querySelector("#" + tab + "_script_container [id$='script_list']");
        const input = box() && box().querySelector("input");
        if (!input) throw new Error("Could not find the Script drop-down in " + tab + ".");
        const previous = input.value;
        if (previous === name) return previous;
        input.focus();
        input.dispatchEvent(new FocusEvent("focus"));
        const option = await waitFor(() => Array.from(box().querySelectorAll("ul li"))
            .find(li => (li.getAttribute("data-value") || li.textContent.trim()) === name
                || li.getAttribute("aria-label") === name), 5000,
            "\"" + name + "\" is not in the Script drop-down.");
        option.dispatchEvent(new MouseEvent("mousedown", { bubbles: true, cancelable: true }));
        input.blur();
        await waitFor(() => input.value === name, 5000, "Could not select \"" + name + "\".");
        return previous;
    }

    async function queueRun(m) {
        const tab = m.target === "img2img" ? "img2img" : "txt2img";
        const studio = await getJSON("/prompt-studio/queue");
        if (!studio.items.some(x => x.target === tab && x.status === "waiting"))
            throw new Error("The Studio queue has no waiting items for " + tab + ".");
        const generate = el(tab + "_generate");
        if (!generate) throw new Error("Could not find the Generate button.");
        const interrupt = el(tab + "_interrupt");
        if (interrupt && getComputedStyle(interrupt).display !== "none")
            throw new Error("The WebUI is generating. Run the queue when it has finished.");
        switchTab(tab);
        await sleep(100);
        const previous = await selectScript(tab, QUEUE_SCRIPT);
        await sleep(600);                           // the choice has to reach Gradio before Generate
        generate.click();
        await sleep(2000);                          // Generate has read its inputs; give the user's script back
        if (previous && previous !== QUEUE_SCRIPT) await selectScript(tab, previous);
    }

    async function handle(m) {
        switch (m.type) {
            case "hello": {
                const f = await getJSON("/prompt-studio/folders");
                const msg = { type: "host", version: VERSION, folders: f.folders.map(x => ({ id: x.id, label: x.label })), active: f.active };
                post(msg);          // at once: the app only waits about 1.5 s for it
                // the queue check can be slower (Agent Scheduler), so it follows in a second `host`
                try { const q = await queueState(); post(Object.assign({}, msg, { queue: { system: q.system, note: q.note } })); }
                catch (e) { console.warn("[Prompt Studio] queue unavailable:", e); }
                return;
            }
            case "enqueue": {
                const system = await doEnqueue(m);
                post({ type: "enqueue:ok", id: m.id, system });
                return;
            }
            case "queue:get": {
                const r = await queueList();
                post(Object.assign({ type: "queue:ok", id: m.id }, r));
                return;
            }
            case "queue:remove": await queueRemove(m); post({ type: "queue:remove:ok", id: m.id }); return;
            case "queue:move": await queueMove(m); post({ type: "queue:move:ok", id: m.id }); return;
            case "queue:clear": await queueClearAll(m); post({ type: "queue:clear:ok", id: m.id }); return;
            case "queue:run": await inTurn(() => queueRun(m)); post({ type: "queue:run:ok", id: m.id }); return;
            case "list": {
                const r = await getJSON("/prompt-studio/list?folder=" + encodeURIComponent(m.folder)
                    + (m.fresh ? "&fresh=1" : ""), null, LIST_TIMEOUT);
                post({ type: "list:ok", id: m.id, files: r.files });
                return;
            }
            case "read": {
                const text = await getJSON("/prompt-studio/read?folder=" + encodeURIComponent(m.folder) + "&path=" + encodeURIComponent(m.path));
                post({ type: "read:ok", id: m.id, text: String(text) });
                return;
            }
            case "active": {
                await getJSON("/prompt-studio/active", {
                    method: "POST", headers: { "Content-Type": "application/json" },
                    body: JSON.stringify({ id: m.folder }),
                });
                post({ type: "active:ok", id: m.id });
                return;
            }
            case "state_get": {                        // the Studio's saved data (docs/specs/STATE.md)
                const r = await getJSON("/prompt-studio/state");
                post({ type: "state_get:ok", id: m.id, data: r.data, saved: r.saved });
                return;
            }
            case "state_set": {
                const body = JSON.stringify({ set: m.set || {}, delete: m.delete || [] });
                const r = await getJSON("/prompt-studio/state", {
                    method: "POST", headers: { "Content-Type": "application/json" }, body,
                    keepalive: body.length < 20000,    // small saves finish even if the page is closing
                });
                post({ type: "state_set:ok", id: m.id, saved: r.saved });
                return;
            }
            case "send":
                await inTurn(() => doSend(m));
                post({ type: "send:ok", id: m.id });
                return;
            default:
                if (m.id != null) post({ type: "error", id: m.id, message: "Not supported yet: " + m.type });
        }
    }

    window.addEventListener("message", (event) => {
        const f = frame();
        const m = event.data;
        if (!f || event.source !== f.contentWindow || event.origin !== location.origin) return;
        if (!m || m.ps !== 1 || typeof m.type !== "string") return;
        handle(m).catch(err => post({ type: "error", id: m.id, message: String((err && err.message) || err) }));
    });

    window.PromptStudio = { version: VERSION };
})();
