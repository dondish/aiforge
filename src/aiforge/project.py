"""Creating, extending and updating a project: Copier for the template, APM for the marketplaces' plugins."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from pathlib import Path

import yaml

from . import tools
from .catalog import Catalog, Plugin, _norm_path, complete, same_repo
from .config import Config
from .errors import AiforgeError

TARGETS = ["claude", "opencode"]
GITATTRIBUTES_LINE = "* text=auto eol=lf"
APM_FILE = "apm.yml"
ANSWERS_FILE = ".copier-answers.yml"
COMMIT_MESSAGE = "Set up the project with aiforge"


@dataclass
class Result:
    path: str
    action: str
    template: str | None = None
    plugins: list[str] = field(default_factory=list)
    changes: list[str] = field(default_factory=list)
    """What changed, in words (versions, plugins)."""
    files: list[str] = field(default_factory=list)
    """`git status --porcelain` lines afterwards."""
    committed: bool = False
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


# --- apm.yml -----------------------------------------------------------------------------------------------------


def _read_apm(path: Path) -> dict:
    file = path / APM_FILE
    if not file.is_file():
        raise AiforgeError(f"{path} has no {APM_FILE}: run `aiforge init` there first")
    data = yaml.safe_load(file.read_text(encoding="utf-8")) or {}
    if not isinstance(data, dict):
        raise AiforgeError(f"{file} isn't a mapping")
    return data


def _write_apm(path: Path, data: dict) -> None:
    text = yaml.safe_dump(data, sort_keys=False, allow_unicode=True, default_flow_style=False)
    (path / APM_FILE).write_text("# The org plugins in this project. Managed by aiforge: use `aiforge add/remove/update`.\n" + text,
                                 encoding="utf-8", newline="\n")


def _deps(data: dict) -> list:
    deps = data.setdefault("dependencies", {}) or {}
    data["dependencies"] = deps
    apm_deps = deps.get("apm")
    if apm_deps is None:
        apm_deps = []
        deps["apm"] = apm_deps
    if not isinstance(apm_deps, list):
        raise AiforgeError(f"{APM_FILE}: dependencies.apm must be a list")
    return apm_deps


def _dep_url(entry: object) -> str | None:
    if isinstance(entry, dict) and isinstance(entry.get("git"), str):
        return entry["git"]
    if isinstance(entry, str):
        return entry.split("#", 1)[0]
    return None


def _dep_path(entry: object) -> str | None:
    if isinstance(entry, dict) and isinstance(entry.get("path"), str):
        return entry["path"]
    return None


def _dep_ref(entry: object) -> str | None:
    if isinstance(entry, dict):
        return entry.get("ref")
    if isinstance(entry, str) and "#" in entry:
        return entry.split("#", 1)[1]
    return None


def _entry(plugin: Plugin, cfg: Config) -> dict:
    e: dict = {"git": plugin.git}
    if plugin.path:
        e["path"] = plugin.path
    e["ref"] = plugin.ref
    if plugin.has_skills:
        # Selecting the skills makes APM write the plugin's files into the project (.claude/, .opencode/, ...)
        # instead of registering it as a Claude Code plugin, which T3 Code's worktrees may not load.
        e["skills"] = ["*"]
    if cfg.allow_insecure and plugin.git.startswith("http://"):
        e["allow_insecure"] = True
    return e


def _matches(entry: object, plugin: Plugin) -> bool:
    url = _dep_url(entry)
    return bool(url) and same_repo(url, plugin.git) and _norm_path(_dep_path(entry)) == _norm_path(plugin.path)


def _native_warning(plugin: Plugin) -> str | None:
    if plugin.native_manifest and not plugin.has_skills:
        return (f"{plugin.id} has no skills, so for Claude Code it's installed as a Claude Code plugin rather than as "
                "files: Claude Code asks to trust the folder first, and it may not load in git worktrees (T3 Code)")
    return None


def _ensure_project_files(path: Path, name: str) -> None:
    """The rules every project follows, whatever its template did."""
    ga = path / ".gitattributes"
    lines = ga.read_text(encoding="utf-8").splitlines() if ga.is_file() else []
    if GITATTRIBUTES_LINE not in (line.strip() for line in lines):
        ga.write_text("\n".join([GITATTRIBUTES_LINE, *lines]) + "\n", encoding="utf-8", newline="\n")
    file = path / APM_FILE
    data = _read_apm(path) if file.is_file() else {"name": name, "version": "0.1.0"}
    data.setdefault("name", name)
    data.setdefault("version", "0.1.0")
    targets = data.get("targets") or []
    data["targets"] = list(dict.fromkeys([*targets, *TARGETS]))
    data.pop("target", None)
    _deps(data)
    _write_apm(path, data)


def _set_plugins(path: Path, cfg: Config, add: list[Plugin], remove: list[Plugin] = (),
                 warnings: list[str] | None = None) -> list[str]:
    data = _read_apm(path)
    deps = _deps(data)
    changes = []
    for plugin in remove:
        before = len(deps)
        deps[:] = [d for d in deps if not _matches(d, plugin)]
        if len(deps) != before:
            changes.append(f"removed {plugin.id}")
    for plugin in add:
        if any(_matches(d, plugin) for d in deps):
            continue
        deps.append(_entry(plugin, cfg))
        changes.append(f"added {plugin.id} {plugin.ref}")
        w = _native_warning(plugin)
        if w and warnings is not None:
            warnings.append(w)
    _write_apm(path, data)
    return changes


def _install(path: Path, cfg: Config, prune: bool = False) -> None:
    if prune:
        tools.apm(["prune"], path)
    install = ["install", *(["--allow-insecure"] if cfg.allow_insecure else [])]
    tools.apm(install, path)
    tools.apm(["compile"], path)
    # Once AGENTS.md carries the instructions, an install retires the .claude/rules/ copies the first one wrote:
    # run it again so apm.lock.yaml records the final files (a fresh clone's `apm install --frozen` checks them).
    tools.apm(install, path)


def _resolve(cat: Catalog, ids: list[str], suggested: list[str] = (), warnings: list[str] | None = None) -> list[Plugin]:
    """The plugins for `ids` (which must exist) and `suggested` (the catalog's defaults and the template's: skipped
    with a warning when a marketplace doesn't have them)."""
    out: dict[str, Plugin] = {}
    for i in suggested:
        try:
            p = cat.plugin(i)
        except AiforgeError as e:
            if warnings is not None:
                warnings.append(f"skipped {i}: {e}")
            continue
        out.setdefault(p.id, p)
    for i in ids:
        p = cat.plugin(i)
        out.setdefault(p.id, p)
    return [complete(cat, p) for p in out.values()]


def _commit(path: Path, result: Result) -> None:
    tools.git(["add", "-A"], path)
    r = tools.git(["commit", "-q", "-m", COMMIT_MESSAGE], path, check=False)
    if r.returncode == 0:
        result.committed = True
    else:
        result.warnings.append(f"not committed: {(r.stderr or r.stdout).strip().splitlines()[-1] if (r.stderr or r.stdout).strip() else 'git commit failed'}")


# --- commands ----------------------------------------------------------------------------------------------------


def new(cfg: Config, cat: Catalog, path: Path, template_id: str, plugin_ids: list[str], data: dict,
        commit: bool = True) -> Result:
    if path.exists() and any(path.iterdir()):
        raise AiforgeError(f"{path} already exists and isn't empty: use `aiforge init` to set up an existing folder")
    t = cat.template(template_id)
    result = Result(path=str(path), action="new", template=f"{t.id} {t.ref}", warnings=list(cat.warnings))
    plugins = _resolve(cat, plugin_ids, [*t.plugins, *cat.defaults], result.warnings)
    data = {"project_name": path.name, **data}
    path.mkdir(parents=True, exist_ok=True)
    tools.copier_copy(t.git, path, data, t.ref)
    _ensure_project_files(path, str(data["project_name"]))
    result.plugins = [p.id for p in plugins]
    result.changes = [f"template {t.id} {t.ref}", *_set_plugins(path, cfg, plugins, warnings=result.warnings)]
    # The folder was empty, so it has no repo of its own: always start one, even inside another repo's tree
    # (otherwise the setup would be committed to that outer repo).
    tools.git(["init", "-q", "-b", "main"], path)
    _install(path, cfg)
    if commit:
        _commit(path, result)
    result.files = tools.changed_files(path)
    return result


def init(cfg: Config, cat: Catalog, path: Path, template_id: str | None, plugin_ids: list[str], data: dict) -> Result:
    if not path.is_dir():
        raise AiforgeError(f"{path} isn't a folder: use `aiforge new` to start a project")
    result = Result(path=str(path), action="init", warnings=list(cat.warnings))
    suggested = list(cat.defaults)
    if template_id:
        t = cat.template(template_id)
        suggested = [*t.plugins, *suggested]
        tools.copier_copy(t.git, path, {"project_name": path.name, **data}, t.ref, only_missing=True)
        result.template = f"{t.id} {t.ref}"
        result.changes.append(f"template {t.id} {t.ref} (only files that didn't exist)")
    plugins = _resolve(cat, plugin_ids, suggested, result.warnings)
    _ensure_project_files(path, path.name)
    result.plugins = [p.id for p in plugins]
    result.changes += _set_plugins(path, cfg, plugins, warnings=result.warnings)
    if not tools.is_repo(path):
        tools.git(["init", "-q", "-b", "main"], path)
    _install(path, cfg)
    result.files = tools.changed_files(path)
    return result


def add(cfg: Config, cat: Catalog, path: Path, plugin_ids: list[str]) -> Result:
    plugins = _resolve(cat, plugin_ids)
    result = Result(path=str(path), action="add", plugins=[p.id for p in plugins], warnings=list(cat.warnings))
    _ensure_project_files(path, path.name)
    result.changes = _set_plugins(path, cfg, plugins, warnings=result.warnings)
    if not result.changes:
        result.warnings.append("those plugins were already in the project")
    _install(path, cfg)
    result.files = tools.changed_files(path)
    return result


def remove(cfg: Config, cat: Catalog, path: Path, plugin_ids: list[str]) -> Result:
    plugins = [cat.plugin(i) for i in dict.fromkeys(plugin_ids)]
    result = Result(path=str(path), action="remove", plugins=[p.id for p in plugins], warnings=list(cat.warnings))
    result.changes = _set_plugins(path, cfg, [], plugins)
    if not result.changes:
        result.warnings.append("none of those plugins were in the project")
    _install(path, cfg, prune=True)
    result.files = tools.changed_files(path)
    return result


@dataclass
class Status:
    path: str
    template: dict | None
    plugins: list[dict]
    up_to_date: bool
    warnings: list[str]

    def to_dict(self) -> dict:
        return asdict(self)


def status(cat: Catalog, path: Path) -> Status:
    warnings = list(cat.warnings)
    template = None
    answers = path / ANSWERS_FILE
    if answers.is_file():
        a = yaml.safe_load(answers.read_text(encoding="utf-8")) or {}
        src, commit = a.get("_src_path"), a.get("_commit")
        t = cat.template_for_url(src) if src else None
        template = {"id": t.id if t else None, "source": src, "current": commit, "latest": t.ref if t else None,
                    "outdated": bool(t and commit != t.ref)}
        if not t:
            warnings.append(f"the template {src} isn't in the catalog")
    plugins = []
    for d in _deps(_read_apm(path)):
        url, sub, ref = _dep_url(d), _dep_path(d), _dep_ref(d)
        p = cat.plugin_for(url, sub) if url else None
        plugins.append({"id": p.id if p else None, "git": url, "path": sub, "current": ref,
                        "latest": p.ref if p else None, "outdated": bool(p and ref != p.ref)})
        if not p:
            where = f"{url}" + (f" ({sub})" if sub else "")
            warnings.append(f"{where} isn't a plugin in the catalog's marketplaces, so it isn't updated")
    up_to_date = not (template and template["outdated"]) and not any(p["outdated"] for p in plugins)
    return Status(path=str(path), template=template, plugins=plugins, up_to_date=up_to_date, warnings=warnings)


def update(cfg: Config, cat: Catalog, path: Path, dry_run: bool = False) -> Result:
    st = status(cat, path)
    result = Result(path=str(path), action="update (dry run)" if dry_run else "update", warnings=st.warnings)
    t = st.template
    if t and t["outdated"]:
        result.template = f"{t['id']} {t['latest']}"
        result.changes.append(f"template {t['id']} {t['current']} -> {t['latest']}")
    stale = [p for p in st.plugins if p["outdated"]]
    result.changes += [f"plugin {p['id']} {p['current']} -> {p['latest']}" for p in stale]
    result.plugins = [p["id"] for p in stale]
    if dry_run or not result.changes:
        result.files = tools.changed_files(path)
        return result
    if t and t["outdated"]:
        if tools.changed_files(path):
            raise AiforgeError("the project has uncommitted changes: commit or stash them before updating the template")
        tools.copier_update(path, t["latest"])
        conflicts = [line[3:] for line in tools.changed_files(path) if _has_conflict(path / line[3:].strip('"'))]
        if conflicts:
            result.warnings.append("the template update conflicts with local edits in: " + ", ".join(conflicts)
                                   + " (look for <<<<<<< markers)")
    if stale:
        data = _read_apm(path)
        deps = _deps(data)
        for i, d in enumerate(deps):
            url = _dep_url(d)
            p = cat.plugin_for(url, _dep_path(d)) if url else None
            if p and _dep_ref(d) != p.ref:
                p = complete(cat, p)
                deps[i] = _entry(p, cfg)
                w = _native_warning(p)
                if w:
                    result.warnings.append(w)
        _write_apm(path, data)
    _install(path, cfg)
    result.files = tools.changed_files(path)
    return result


def _has_conflict(file: Path) -> bool:
    try:
        return file.is_file() and "<<<<<<< " in file.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False
