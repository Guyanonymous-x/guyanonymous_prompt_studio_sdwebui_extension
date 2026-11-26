"""Finds other extensions by what is inside them, not by folder name (design 7.8).

Every detection lives here, so a new extension or fork is one small addition.
"""
from pathlib import Path


def _fork(remote):
    r = (remote or "").lower()
    for owner in ("bluelovers", "cataclisma", "sipheragi", "abzaloff", "adieyal"):
        if f"/{owner}/" in r or r.startswith(owner):
            return owner
    return "unknown"


def _remote(ext, path):
    """Git remote URL. Forge Neo fills ext.remote lazily, so read .git/config when it is not set yet."""
    remote = getattr(ext, "remote", None)
    if remote:
        return remote
    try:
        text = (path / ".git" / "config").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    in_origin = False
    for line in text.splitlines():
        s = line.strip()
        if s.startswith("["):
            in_origin = s.replace(" ", "") in ('[remote"origin"]',)
        elif in_origin and s.startswith("url"):
            return s.split("=", 1)[1].strip()
    return None


def _folder(path):
    try:
        return str(Path(path).expanduser().resolve())
    except OSError:
        return str(path)


def detect():
    """Returns {key: info or None}. info = {"name", "path", "remote", "fork", "folder"?}."""
    from modules import extensions, shared

    out = {"dynamic_prompts": None, "wildcards": None, "agent_scheduler": None, "wildcard_composer": None}
    for ext in extensions.active():
        p = Path(ext.path)
        info = {"name": ext.name, "path": str(p), "remote": _remote(ext, p)}
        info["fork"] = _fork(info["remote"])
        scripts_dir = p / "scripts"
        if (p / "sd_dynamic_prompts").is_dir() or (scripts_dir / "dynamic_prompting.py").is_file():
            info["folder"] = _folder(getattr(shared.opts, "wildcard_dir", None) or p / "wildcards")
            out["dynamic_prompts"] = info
        elif (p / "agent_scheduler").is_dir() or (scripts_dir / "task_scheduler.py").is_file():
            out["agent_scheduler"] = info
        elif (scripts_dir / "wildcard_composer.py").is_file():
            out["wildcard_composer"] = info
        elif (scripts_dir / "wildcards.py").is_file() and _is_basic_wildcards(scripts_dir / "wildcards.py"):
            info["folder"] = _folder(getattr(shared.cmd_opts, "wildcards_dir", None) or p / "wildcards")
            out["wildcards"] = info
    return out


def _is_basic_wildcards(path):
    try:
        return "WildcardsScript" in path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False


def auto_folders(found):
    """Folder-list entries for folders.sync_auto()."""
    out = []
    if found.get("dynamic_prompts"):
        out.append({"source": "dynamic-prompts", "label": "Dynamic Prompts", "path": found["dynamic_prompts"]["folder"]})
    if found.get("wildcards"):
        out.append({"source": "wildcards", "label": "Wildcards extension", "path": found["wildcards"]["folder"]})
    return out


def find_script(p, filename):
    """The active always-on script instance whose file is `filename`, or None."""
    runner = getattr(p, "scripts", None)
    for s in getattr(runner, "alwayson_scripts", None) or []:
        if Path(getattr(s, "filename", "") or "").name == filename:
            return s
    return None


def switch_off_dynamic_prompts(p):
    """Design 7.5 step 1: Dynamic Prompts off for this generation only.

    Returns "off" (we switched it off), "was-off", "absent" or "unsafe" (could not
    be done safely, caller warns).
    """
    s = find_script(p, "dynamic_prompting.py")
    if s is None or s.args_from is None:
        return "absent"
    args = list(p.script_args)
    i = s.args_from
    if i >= len(args) or not isinstance(args[i], bool):
        return "unsafe"
    if not args[i]:
        return "was-off"
    args[i] = False
    p.script_args = type(p.script_args)(args) if isinstance(p.script_args, (list, tuple)) else args
    return "off"


def runs_before(p, filename_a, filename_b):
    """True if script file a's process() runs before script file b's."""
    runner = getattr(p, "scripts", None)
    try:
        order = [Path(getattr(s, "filename", "")).name for s in runner.ordered_scripts("process")]
    except Exception:
        order = [Path(getattr(s, "filename", "")).name for s in getattr(runner, "alwayson_scripts", [])]
    if filename_a in order and filename_b in order:
        return order.index(filename_a) < order.index(filename_b)
    return None
