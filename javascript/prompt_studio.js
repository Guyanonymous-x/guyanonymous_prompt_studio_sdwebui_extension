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

    async function getJSON(url, options) {
        const r = await fetch(url, Object.assign({ cache: "no-store", credentials: "same-origin" }, options || {}));
        const ct = r.headers.get("content-type") || "";
        const body = ct.includes("json") ? await r.json() : await r.text();
        if (!r.ok) throw new Error((body && body.error) || String(body) || r.statusText);
        return body;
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
        if (tab === "img2img") { if (typeof switch_to_img2img === "function") switch_to_img2img(); }
        else if (typeof switch_to_txt2img === "function") switch_to_txt2img();
        await sleep(50);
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

    async function handle(m) {
        switch (m.type) {
            case "hello": {
                const f = await getJSON("/prompt-studio/folders");
                post({ type: "host", version: VERSION, folders: f.folders.map(x => ({ id: x.id, label: x.label })), active: f.active });
                return;
            }
            case "list": {
                const r = await getJSON("/prompt-studio/list?folder=" + encodeURIComponent(m.folder));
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
            case "send":
                await doSend(m);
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
