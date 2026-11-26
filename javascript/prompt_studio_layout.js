// Prompt Studio for Forge Neo: makes the Studio tab's iframe fill the space left under the
// WebUI header, so only the app's own panels scroll (not the whole page).
(function () {
    "use strict";
    const MIN_HEIGHT = 420;
    const BOTTOM_GAP = 8;

    function frame() {
        const root = typeof gradioApp === "function" ? gradioApp() : document;
        return root.querySelector("#prompt_studio_frame");
    }

    function fit() {
        const f = frame();
        if (!f || f.offsetParent === null) return;            // tab not visible
        const top = f.getBoundingClientRect().top + window.scrollY;
        const h = Math.max(MIN_HEIGHT, Math.floor(window.innerHeight - top - BOTTOM_GAP));
        if (f.style.height !== h + "px") {
            f.style.height = h + "px";
            f.style.minHeight = "0";
        }
    }

    let queued = false;
    function schedule() {
        if (queued) return;
        queued = true;
        requestAnimationFrame(() => { queued = false; fit(); });
    }

    window.addEventListener("resize", schedule);
    if (typeof onUiTabChange === "function") onUiTabChange(() => setTimeout(schedule, 50));
    if (typeof onUiLoaded === "function") onUiLoaded(() => {
        schedule();
        if (typeof ResizeObserver === "function") {
            const header = (typeof gradioApp === "function" ? gradioApp() : document).querySelector("#quicksettings");
            const ro = new ResizeObserver(schedule);
            ro.observe(document.body);
            if (header) ro.observe(header);
        }
    });
    document.addEventListener("click", () => setTimeout(schedule, 60), true);   // tab buttons, accordions above
})();
