# Testing in Forge Neo (stage 1)

Automatic: `python -m unittest` in the extension folder (engine parity and WebUI-mode rules).

Manual, in a real Forge Neo. Tick each item. Compare against a run with the extension **not installed** where it says so.

## Resolver
- [ ] The accordion "Prompt Studio wildcards" shows in txt2img and img2img, closed and off.
- [ ] A template like `A photo of __hair__ in __place__` with the accordion on gives a resolved prompt. With the same seed in the standalone app (same folder, same option boxes), the prompt is the same.
- [ ] Batch size 4: each image gets its own picks. "Same seed for the whole batch" gives the same picks to all.
- [ ] PNG Info shows `Studio template`, `Studio folder`, `Studio options`.
- [ ] An unknown `__nothere__` stays as written (and is listed in `Studio missing`). "Mark missing wildcards" shows `[Missing: __nothere__]` instead.
- [ ] Negative prompt with a wildcard is resolved.
- [ ] Hires. fix on: the Hires. prompt gets the same picks.

## Folder list
- [ ] The extension's own folder is listed. Dynamic Prompts and Wildcards folders are listed when those are installed.
- [ ] Add a folder, switch to it, and the status line shows its file count. Remove it again.
- [ ] Hide a found folder, then 🔄: it stays hidden. Disable that extension and restart: its folder drops out.

## Dynamic Prompts and Wildcards
- [ ] Dynamic Prompts installed and ticked, Studio on: the Studio resolves, PNG Info says `Studio note: Dynamic Prompts off for this image`, and Dynamic Prompts' own settings are still ticked afterwards.
- [ ] Studio off: Dynamic Prompts works exactly as before.
- [ ] Wildcards extension installed: the Studio runs first (no console warning about order).

## Built-ins (design 7.9), with the accordion off and on
- [ ] Accordion off: the same seed and settings give the same image and infotext as without the extension installed.
- [ ] Accordion on, prompt with no Studio syntax: same image and infotext as with it off (apart from nothing).
- [ ] `(word:1.2)`, `[a:b:0.5]`, `[a|b]`, `AND`, `BREAK`, `<lora:...>` pass through unchanged.
- [ ] Styles with `{prompt}` still work, and a style containing `__file__` is resolved.
- [ ] X/Y/Z plot with Prompt S/R and with a Seed axis works.
- [ ] Prompts from file or textbox: Studio templates in its lines are resolved.
- [ ] Paste from PNG Info (↙): the resolved prompt comes back, and the accordion does not switch on.
- [ ] API call without Studio settings: nothing changes.
- [ ] Repeat the "Accordion off" item on A1111 or reForge (Gradio 3.41).
