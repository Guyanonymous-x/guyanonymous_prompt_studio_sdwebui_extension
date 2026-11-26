# Guyanonymous' Prompt Studio for Forge Neo

A Forge Neo extension for templates made with [Guyanonymous' Prompt Studio](https://github.com/Guyanonymous-x/guyanonymous_prompt_studio). It adds three things to the WebUI:

- a **Prompt Studio wildcards** panel in txt2img and img2img, which fills in wildcards from your folders;
- a **Prompt Studio tab**, which runs the Studio app inside the WebUI and can send prompts to txt2img or img2img;
- a **queue** for the exact samples and templates you want to generate.

**Contents:** [Requirements](#requirements) · [Install](#install) · [Prompt Studio wildcards panel](#prompt-studio-wildcards-panel) · [Prompt Studio tab](#prompt-studio-tab) · [The queue](#the-queue) · [Dynamic Prompts and the Wildcards extension](#dynamic-prompts-and-the-wildcards-extension) · [Safety](#safety) · [Files the extension writes](#files-the-extension-writes) · [Troubleshooting](#troubleshooting) · [License](#license)

## Requirements

- **Forge Neo.** The extension is written for Forge Neo.
- It is also aimed at A1111, Forge and reForge. Those have not been fully tested.
- A desktop browser for the Prompt Studio tab. Use Microsoft Edge or Google Chrome.
- Optional: Agent Scheduler, for the queue. Dynamic Prompts and the Wildcards extension are optional too.

## Install

1. In Forge Neo, open **Extensions** and choose **Install from URL**.
2. Enter `https://github.com/Guyanonymous-x/guyanonymous_prompt_studio_sdwebui_extension` and install.
3. Restart Forge Neo. The extension does not show until the WebUI restarts.

## Prompt Studio wildcards panel

The panel is in txt2img and img2img, below the generation settings. It is closed and off by default. Open it and tick it on to use the Studio's syntax in the prompt box.

Paste a Studio template into the prompt. Each image in a batch gets its own picks from its seed. The same seed gives the same prompt as the standalone Studio, with the same files and option boxes.

### Syntax summary

| You write | What happens |
|---|---|
| `__file__` | A random line from `file.txt` in the active folder. |
| `__people/hair__` | The same, with a subfolder path. |
| `__hair__` | A bare name also works when the file is in a subfolder and the name is unique. |
| `{a\|b\|c}` | A random choice (turn on **Inline choices**). |
| `{2-3$$, $$a\|b\|c}` | Picks 2 to 3 different options. |
| `3:: text` | A weight (turn on **Weighted options**). `0::` switches a line off. |
| `${name=__a__}` | Picks once and remembers the value as `name`. Prints nothing. |
| `${name}` | Prints the remembered value. |
| `__file$name__` | Picks from `file`, remembers it as `name` and prints it. |
| `$$` | A literal dollar sign. |
| `# comment` | A line starting with `#` is skipped in a wildcard file. |

A `|` inside `(…)` or `[…]` does not split the options of a `{…}` choice. So `{[cat|dog]|bird}` has two options.

### Folder list and managing folders

- **Active wildcard folder** picks the folder the panel reads. The status line shows how many files it found.
- **🔄** rescans the active folder.
- **Label** and **Folder path**, then **Add folder**, add your own folder to the list.
- **Remove (yours) or hide (found) the active folder** removes a folder you added. For a folder found automatically, it hides the folder.

Found folders are listed automatically when Dynamic Prompts or the Wildcards extension is installed. See below.

### Option boxes

These match the standalone app. Defaults are the same too.

| Box | Default | What it does |
|---|---|---|
| Inline choices `{a\|b}` | off | Turns `{a\|b}` choices on. |
| Weighted options `3::` | off | Turns `3::` weights on. |
| Remember and reuse `${name}` | on | Turns the variable syntax on. Turn it off if your prompt needs a literal `${`. |
| Skip `#` comment lines | on | Skips comment lines in wildcard files. |
| Single paragraph | on | Joins the result into one paragraph. |
| Tidy spacing and commas | off | Tidies spaces and commas in the result. |

**Wildcard seed** sets how seeds are used. **Each image's own seed** (the default) gives each image its own picks. **Same seed for the whole batch** gives every image the same picks.

**Mark missing wildcards (for checking)** shows `[Missing: __name__]` in place of a wildcard that was not found. Without it, a missing wildcard stays as you wrote it.

### PNG Info

The generated image keeps these fields in its info:

- `Studio template` and `Studio negative template`, the template you wrote;
- `Studio folder`, the folder label and path used;
- `Studio options`, the option boxes that were on;
- `Studio seed`, when the batch uses one seed for all images;
- `Studio missing`, the names that were not found;
- `Studio note`, for example when Dynamic Prompts was switched off for the image.

**Restore template from pasted PNG Info.** Paste an image's PNG Info with the ↙ button as usual (the panel stays off). Then open the panel and press **Restore template from pasted PNG Info**: the Studio template and negative template go back into the prompt boxes and the panel is switched on, so new images get fresh picks.

**Prompt matrix.** The built-in Prompt matrix script splits the prompt at every `|` before the Studio runs, so `{a|b}` inline choices don't survive it. The Studio warns in the console and in PNG Info; use `__file__` wildcards with Prompt matrix.

## Prompt Studio tab

The **Prompt Studio** tab shows the Studio app inside the WebUI. It is the same file as the standalone app. The app works the same way, with a few extra things in host mode.

- **WebUI folders.** The tab lists the wildcard folders from the extension's list. It reads them only. Pick a folder to load its files.
- **Browser folders.** The folder picker in the app still works for a folder on your own computer. A folder you pick in the browser is not the same as a WebUI folder. Use the WebUI folder list for the folders the WebUI reads.
- **Send template** sends the template to the txt2img or img2img prompt box. The Studio panel is switched on, so each image gets its own picks.
- **Send exact sample** sends the sample you see, with its seed and negative prompt. The panel is switched off for that send, so nothing is picked again. The image matches the sample.
- Choose **txt2img** or **img2img** as the target in the WebUI card. Prefix, suffix and negative prompt are sent as the Studio shows them.
- The same buttons are in the sample's right-click menu.

**Your data is saved in the extension folder.** In the tab, your tabs, draft, history, favourites, versions, projects, presets, model profiles, options and layout are saved to `prompt_studio_state.json` in the extension folder, as well as in the browser. The WebUI card shows the time of the last save.

- **Export data** downloads all of it as a JSON file.
- **Import data…** replaces the saved data with a file you have exported, after a confirm.

The standalone app, opened on its own, keeps using browser storage only.

## The queue

Use the queue to generate several samples or templates in a row.

- **Add to queue** adds the exact sample (its prompt, negative prompt and seed).
- **Queue template** adds the template with fresh picks. Each run picks again, using the seed the WebUI gives it.
- **Run queue** starts the waiting items. It switches to the target tab, selects the **Prompt Studio queue** script and presses Generate. Each item makes one image. The WebUI's current settings (model, sampler, size and so on) are used.

### Which queue is used

The setting **Queue used by the Studio tab** (Settings > Prompt Studio) has three choices.

- **Auto** (the default): uses Agent Scheduler when it is installed and its Enqueue button works. Otherwise it uses the Studio queue.
- **Agent Scheduler**: uses Agent Scheduler. If it does not work, the Studio queue is used instead.
- **Studio queue**: always uses the Studio queue.

The queue card says which queue is used and why. For example: "Queue: Studio queue (Agent Scheduler found, but its Enqueue button is missing)".

**Keep finished items in the Studio queue** (Settings > Prompt Studio, off by default) keeps finished items in the list after they run. Otherwise they are removed.

### The list, in brief and in full

The queue card lists the items.

- **Brief** rows show the position, status, kind, prompt on one line, seed and folder. A filter box searches the full text, and counts show the waiting and running items.
- **Full** opens one item. It shows the full prompt, negative prompt, template, seed, folder and options. For a template it shows a preview of the prompt it will give with its seed.
- Row actions are **Full**, **Copy**, **Remove**, **Up**, **Down** and **Back to Studio**. Back to Studio puts the item back in the editor.
- **Show all in full** opens every row. **Save list as .txt** writes the list to a text file.

## Dynamic Prompts and the Wildcards extension

Dynamic Prompts and the basic Wildcards extension also change prompts. If you have them installed, they may clash with the Studio.

- **One resolver per generation.** While the Studio panel is on, Dynamic Prompts is switched off for that generation only. Its own settings are not changed, so it works as before when the panel is off.
- The Studio is set to run before the Wildcards extension. Names the Studio cannot find are left as written, so the Wildcards extension can still fill them.
- Images made with the Studio note `Studio note: Dynamic Prompts off for this image` in their info.
- Folders from Dynamic Prompts and the Wildcards extension are added to the folder list automatically.

The two read some syntax differently. Check which one a template is written for.

| Syntax | Prompt Studio | Dynamic Prompts |
|---|---|---|
| `${name=…}` then `${name}` | Picked once. Every use prints the same value. | Picked again at each use, unless written `${name=!…}`. |
| `3::` on a line in a `.txt` file | A weight. `0::` switches the line off. | Not a weight. The `3:: ` is printed as text. |
| `__file$name__` | Picks, remembers and prints. | Not its syntax. It looks for a file called `file$name`. |
| Bare `__name__` for a file in a subfolder | Found by name in any subfolder. | Needs the path, for example `__folder/name__`. |

## Safety

- **This PC only, by default.** The extension's web routes accept requests from this computer only.
- **Other computers.** Setting **Allow adding and removing wildcard folders from other computers (with --listen)** lets other computers change the folder list. It is off by default.
- **Never with `--share`.** With `--share` or `--ngrok`, the extension does not allow other computers to change the folder list, even if the setting is on.
- **Read-only file routes.** The routes that read files only list and read `.txt` files in folders on the list. They never write to your wildcard folders. Only the extension folder files are written.

## Files the extension writes

These files are in the extension folder. They are listed in `.gitignore`.

- `prompt_studio_folders.json`: your folder list, and which folders you have hidden.
- `prompt_studio_queue.json`: the Studio queue, so it survives a restart.
- `prompt_studio_state.json`: your Studio data in the tab (see above).
- `prompt_studio_state.bak.json`: the previous copy of the saved data. It is replaced on each save.

If the saved data file is damaged, it is renamed to a `.bad-…` file and treated as empty. It is not overwritten.

## Troubleshooting

- **The panel is not visible.** It is in txt2img and img2img, below the generation settings. Scroll down past the settings.
- **A wildcard is red or missing.** The active folder has no file with that name. Check the folder in the folder list, and that the file is a `.txt` file. The status line shows how many files were found.
- **Agent Scheduler is not used.** Check the queue setting. The queue card gives the reason, for example that the Enqueue button is missing. Agent Scheduler is used only when it works, and otherwise the Studio queue is used.
- **A folder chosen with the browser picker is not in the WebUI list.** The browser picker only sees folders on the computer running the browser. Add the folder under **Folder path** in the panel to use it in the WebUI.

## License

Guyanonymous' Prompt Studio Non-Commercial License. See [LICENSE](LICENSE).

The Studio app and its guide are at [github.com/Guyanonymous-x/guyanonymous_prompt_studio](https://github.com/Guyanonymous-x/guyanonymous_prompt_studio).
