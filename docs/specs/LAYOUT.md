# Extension layout and ownership (spec, 2026-11-26)

Repo: `Guyanonymous-Forge-Neo-Prompt_Studio` (own git repo, branch `main`). App repo: `Guyanonymous_prompt_studio`.
Design: `Guyanonymous_prompt_studio\docs\EXTENSION_ASSESSMENT.md`, section 7 wins over earlier sections.

```
Guyanonymous-Forge-Neo-Prompt_Studio/
  metadata.ini                      lead     name, Before = sd-dynamic-prompts, stable-diffusion-webui-wildcards
  scripts/prompt_studio.py          lead     AlwaysVisible Script: accordion, before_process (DP switch-off), process (resolve)
  scripts/prompt_studio_queue.py    queue    stage 3: selectable "Prompt Studio queue" script
  prompt_studio/__init__.py         lead
  prompt_studio/engine.py           engine   pure Python port of the app engine (no WebUI imports)
  prompt_studio/folders.py          lead     wildcard folder list (prompt_studio_folders.json)
  prompt_studio/integrations.py     lead     detects Dynamic Prompts, Wildcards, Agent Scheduler, Wildcard Composer
  prompt_studio/routes.py           lead     stage 2: /prompt-studio/* routes
  prompt_studio/queue.py            queue    stage 3
  javascript/prompt_studio.js       lead     WebUI-page script (one global: PromptStudio)
  studio/guyanonymous_prompt_studio.html   sync only, never edited here
  studio/studio_source.json         sync     app version + commit copied from
  tests/vectors.json                sync     copied from app repo, never edited here
  tests/test_engine.py              engine   runs vectors.json against engine.py (parity mode)
  tests/test_webui_mode.py          engine   WebUI-mode rules (unknown names left raw, no-syntax passthrough)
  tools/sync_from_studio.ps1        lead     copies HTML + vectors from the app repo
  docs/specs/*.md                   lead     these specs
  docs/TESTING.md                   lead     manual Forge Neo checklist
  README.md, CHANGELOG.md, LICENSE, .gitignore
```

App repo additions (engine helper):

```
Guyanonymous_prompt_studio/
  tests/cases.json          hand-written inputs (files, template, options, seeds)
  tests/vectors.json        generated: cases + expected output from the JS engine
  tools/make_vectors.mjs    Node script: extracts the engine block from the HTML, runs cases, writes vectors.json
```

## Conventions

- Python 3.10–3.13, standard library only. No pip installs, no `install.py`.
- Tests: `python -m unittest` from the repo root. No pytest.
- Names: Settings options, element ids and CSS classes start with `prompt_studio_`. Routes under `/prompt-studio/`. Browser storage keys start with `pstudio.`.
- Only `gr.Checkbox`, `gr.Dropdown`, `gr.Textbox`, `gr.Button`, `gr.HTML`, `gr.Markdown` and `modules.ui_components.InputAccordion` / `ToolButton` (works on Gradio 3.41 and 4.40).
- Never patch WebUI functions. Prompts change only in `process()`.
- Each helper edits only the files it owns above. Commit only your own files, only when the lead says.
- Hand-over notes go in the shared notes folder the lead names.
- House rules: close every shell when done, no Forge install or big downloads, one helper at a time unless parallel work is approved (it was for stages 1 and 2).
