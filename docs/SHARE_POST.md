# Guyanonymous' Prompt Studio for Forge Neo v1.0

**A Forge Neo extension for wildcard prompts: build them in Prompt Studio, generate them in Forge Neo.**

I built Prompt Studio as a single offline HTML file for my own wildcard workflow. This extension brings it into Forge Neo. It reads your wildcard folders from the WebUI, makes exactly the same picks as the Studio for the same seed, and can send prompts straight to txt2img or into a queue.

## What it does

- **Prompt Studio wildcards panel** in txt2img and img2img: paste a Studio template and every image gets its own picks from its seed. The same seed gives the same prompt as the standalone Studio
- Full Studio syntax: `__file__`, nested wildcards, `{a|b|c}`, pick-several `{2-3$$, $$a|b|c}`, `3::` weights, and reusable picks `${hero=__names__}` … `${hero}` or `__names$hero__`
- **Prompt Studio tab**: the whole Studio app inside Forge Neo, reading the WebUI's wildcard folders (fast with 150,000+ files)
- **Send template** (fresh picks per image) or **Send exact sample** (the prompt and seed you see) to txt2img or img2img
- **Queue**: add exact samples or templates and run them in one go. Uses Agent Scheduler when its Enqueue works, otherwise its own queue, and tells you which. View the list in brief or in full
- **Wildcard folders you can switch between**, including the Dynamic Prompts and Wildcards extension folders, found automatically
- **Plays well with Dynamic Prompts**: while the Studio panel is on, Dynamic Prompts is switched off for that generation only, so one resolver runs
- Your Studio tabs, history, versions, projects and presets are saved in the extension folder, so they survive a browser change. Export and import included
- PNG Info keeps the template, folder and options, so any image can be repeated
- Safe by default: read-only file access, this PC only, never through `--share`

## How to start

1. Forge Neo: **Extensions › Install from URL** › `https://github.com/Guyanonymous-x/guyanonymous_prompt_studio_sdwebui_extension`
2. Restart Forge Neo
3. Open the **Prompt Studio** tab, or tick the **Prompt Studio wildcards** panel in txt2img

The README covers everything, including the syntax differences from Dynamic Prompts.

## Good to know

- Made for Forge Neo. Also aimed at A1111, Forge and reForge, but not fully tested there
- The standalone Prompt Studio stays a separate, single offline HTML file: https://github.com/Guyanonymous-x/guyanonymous_prompt_studio

Free for non-commercial use. Feedback, bug reports and feature ideas welcome.

#StableDiffusion #ForgeNeo #Wildcards #PromptEngineering

---

**Short version (for a character limit):**

Guyanonymous' Prompt Studio for Forge Neo v1.0: build wildcard prompts in the Prompt Studio tab and generate them in Forge Neo. Same picks as the Studio for the same seed, send template or exact sample to txt2img, a queue (Agent Scheduler or its own), switchable wildcard folders, and it switches Dynamic Prompts off per generation so only one resolver runs. Install from URL.
