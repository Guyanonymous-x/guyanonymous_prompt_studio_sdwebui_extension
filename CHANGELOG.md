# Guyanonymous' Prompt Studio for Forge Neo: Changelog

Newest version first. The extension carries its own version, which is separate from the standalone Prompt Studio app. The app page it shows is listed with each release.

## v1.0 (2026-11-26): first release

Shows Prompt Studio app v3.5.

**Prompt Studio wildcards panel** (txt2img and img2img)
- Resolves Prompt Studio templates at generation time. Each image gets its own picks from its seed, and the same seed gives the same prompt as the standalone app (checked against 1,512 test cases made by the app's own engine).
- Full syntax: `__file__` (subfolders, bare names), nesting, `# comments`, `{a|b}`, `{n-m$$sep$$…}`, `3::` weights, `${name=…}`, `${name}`, `__file$name__`, `$$`.
- Option boxes with the app's defaults, a wildcard seed mode, and "Mark missing wildcards".
- A switchable wildcard folder list. Your own folders can be added, and the Dynamic Prompts and Wildcards extension folders are found automatically. Folders are rescanned only when needed, so 150,000+ file libraries stay fast.
- PNG Info keeps the template, negative template, folder, options and any missing names.
- Leaves prompts untouched when the panel is off, or when a prompt has no Studio syntax.
- **Restore template from pasted PNG Info** puts an image's Studio template back in the prompt boxes.
- Warns when the Prompt matrix script would break `{a|b}` choices.

**Dynamic Prompts and Wildcards**
- While the panel is on, Dynamic Prompts is switched off for that generation only, so one resolver runs. The Studio also runs before the Wildcards extension.

**Prompt Studio tab**
- The Studio app inside Forge Neo, reading the WebUI's wildcard folders through read-only routes (this PC only; never with `--share`).
- **Send template** and **Send exact sample** to txt2img or img2img.
- Remembers your last folder choice. The tab fills the space under the WebUI header.
- The Studio's data (tabs, history, versions, projects, presets, options) is saved in the extension folder, with Export and Import.

**Queue**
- **Add to queue** (exact sample) and **Queue template**. The queue list can be viewed in brief or in full, with filter, move, remove, copy and Back to Studio.
- Uses Agent Scheduler when its Enqueue works. Otherwise it uses its own "Prompt Studio queue" script and says why.
