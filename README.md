# Guyanonymous' Prompt Studio for Forge Neo

A Forge Neo extension (also aimed at A1111, Forge and reForge) for templates made with [Guyanonymous' Prompt Studio](https://github.com/Guyanonymous-x/guyanonymous_prompt_studio).

**Status: in development (stage 1).** Not released yet.

## Stage 1: Prompt Studio wildcards

An accordion in txt2img and img2img. Paste a Prompt Studio template into the prompt box, tick the accordion, and generate. Every image gets its own picks from its seed, and the same seed gives the same prompt as the standalone Studio.

- **Syntax:** `__file__`, `{a|b}`, `{2-3$$, $$a|b|c}`, `3::` weights, `${name=…}`, `${name}`, `__file$name__`. See the app's guide.
- **Wildcard folders:** switch between your own folders and the folders of Dynamic Prompts and the Wildcards extension, which are found automatically.
- **Dynamic Prompts:** while the accordion is on, Dynamic Prompts is switched off for that generation only, so one resolver runs. Untick the accordion to use Dynamic Prompts. The two read some syntax differently (for example, `${name=…}` is picked once in the Studio but re-picked at each use in Dynamic Prompts).
- **Nothing changes** when the accordion is off, or when a prompt has no Studio syntax.

Later stages: a Prompt Studio tab with Send to txt2img, and a generation queue (using Agent Scheduler when it is installed).

## License

Guyanonymous' Prompt Studio Non-Commercial License. See `LICENSE`.
