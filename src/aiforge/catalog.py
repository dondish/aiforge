"""The catalog: the org's templates and marketplaces, and the version (git tag) of each that projects should have.

The plugins themselves are listed by each marketplace's `marketplace.json` (Claude Code's format), read at the
marketplace's tag: a plugin's version is its marketplace's tag.

The marketplaces Claude Code has on this machine (`~/.claude/plugins/known_marketplaces.json`) are offered too,
marked `local`: their plugins are installed from git at the commit Claude Code downloaded.
"""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
from dataclasses import asdict, dataclass, field
from pathlib import Path

import yaml

from .config import Config
from .errors import AiforgeError

CATALOG_FILE = "catalog.yml"
MARKETPLACE_FILES = (".claude-plugin/marketplace.json", "marketplace.json", ".github/plugin/marketplace.json")


@dataclass(frozen=True)
class Template:
    id: str
    git: str
    ref: str
    name: str = ""
    description: str = ""
    plugins: tuple[str, ...] = ()
    """Plugin ids (`plugin@marketplace`) the template recommends."""


@dataclass(frozen=True)
class Marketplace:
    id: str
    git: str
    ref: str
    """The tag projects use: it fixes the version of every plugin in the marketplace."""
    description: str = ""
    local: bool = False
    """Registered in Claude Code on this machine, not in the org catalog: `ref` is the commit Claude Code has."""


@dataclass(frozen=True)
class Plugin:
    name: str
    marketplace: str
    git: str
    """Where APM fetches it: the marketplace's repo, or the plugin's own repo."""
    path: str | None
    """The plugin's folder in that repo (None: the repo's root)."""
    ref: str
    description: str = ""
    version: str = ""
    """The version the marketplace states (informational: `ref` is what's installed)."""
    category: str = ""
    local: bool = False
    has_skills: bool | None = None
    """Whether it has skills (None: not known until fetched). Without skills, APM can only install a Claude Code
    plugin as a native plugin, which needs the folder trusted and may not load in git worktrees."""
    native_manifest: bool = False
    """It has `.claude-plugin/plugin.json`."""

    @property
    def id(self) -> str:
        return f"{self.name}@{self.marketplace}"


@dataclass
class Catalog:
    templates: list[Template]
    marketplaces: list[Marketplace]
    defaults: tuple[str, ...]
    source: str
    plugins: list[Plugin] = field(default_factory=list)
    stale: bool = False
    """True when the server couldn't be reached and the cached copy was used."""
    warnings: list[str] = field(default_factory=list)
    cache: Path | None = None

    def template(self, id: str) -> Template:
        for t in self.templates:
            if t.id == id:
                return t
        raise AiforgeError(f"no template {id!r} in the catalog (have: {', '.join(t.id for t in self.templates) or 'none'})")

    def plugin(self, id: str) -> Plugin:
        name, _, mkt = id.partition("@")
        found = [p for p in self.plugins if p.name == name and (not mkt or p.marketplace == mkt)]
        if len(found) == 1:
            return found[0]
        if len(found) > 1:
            raise AiforgeError(f"{id!r} is in more than one marketplace: use one of {', '.join(p.id for p in found)}")
        raise AiforgeError(f"no plugin {id!r} in the catalog's marketplaces (have: {', '.join(p.id for p in self.plugins) or 'none'})")

    def plugin_for(self, git: str, path: str | None) -> Plugin | None:
        for p in self.plugins:
            if same_repo(p.git, git) and _norm_path(p.path) == _norm_path(path):
                return p
        return None

    def template_for_url(self, url: str) -> Template | None:
        for t in self.templates:
            if same_repo(t.git, url):
                return t
        return None

    def to_dict(self) -> dict:
        return {
            "source": self.source,
            "stale": self.stale,
            "templates": [asdict(t) | {"plugins": list(t.plugins)} for t in self.templates],
            "marketplaces": [asdict(m) for m in self.marketplaces],
            "plugins": [{"id": p.id, "name": p.name, "marketplace": p.marketplace, "description": p.description,
                         "version": p.version, "category": p.category, "default": p.id in self.defaults,
                         "local": p.local}
                        for p in self.plugins],
            "defaults": list(self.defaults),
            "warnings": self.warnings,
        }


def same_repo(a: str, b: str) -> bool:
    def norm(u: str) -> str:
        u = u.strip().rstrip("/")
        return (u[:-4] if u.endswith(".git") else u).lower()

    return norm(a) == norm(b)


def _norm_path(p: str | None) -> str:
    p = (p or "").replace("\\", "/").strip().strip("/")
    while p.startswith("./"):
        p = p[2:]
    return "" if p == "." else p


def _git(args: list[str], cwd: Path | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace")


def _last_line(r: subprocess.CompletedProcess, fallback: str) -> str:
    text = (r.stderr or r.stdout or "").strip()
    return text.splitlines()[-1] if text else fallback


def _key(*parts: str) -> str:
    return hashlib.sha256("\n".join(parts).encode()).hexdigest()[:12]


def _fetch_catalog(cfg: Config) -> tuple[Path, bool, list[str]]:
    """Clones or refreshes the catalog repo (it moves); on failure falls back to the cached clone."""
    dest = cfg.home / "catalogs" / _key(cfg.catalog)
    ref = cfg.catalog_ref
    if (dest / ".git").is_dir():
        r = _git(["fetch", "--depth", "1", "origin", ref or "HEAD"], cwd=dest)
        if r.returncode == 0:
            r = _git(["reset", "--hard", "FETCH_HEAD"], cwd=dest)
            if r.returncode == 0:
                return dest, False, []
        return dest, True, [f"couldn't refresh the catalog from {cfg.catalog_url}; using the copy from the last "
                            f"refresh ({_last_line(r, 'git failed')})"]
    dest.parent.mkdir(parents=True, exist_ok=True)
    r = _git(["clone", "--depth", "1", *(["--branch", ref] if ref else []), cfg.catalog_url, str(dest)])
    if r.returncode != 0:
        raise AiforgeError(f"couldn't get the catalog from {cfg.catalog_url}: {_last_line(r, 'git clone failed')}")
    return dest, False, []


def fetch_at(home: Path, url: str, ref: str) -> Path:
    """A checkout of `url` at `ref` (a tag or commit: they don't move, so a cached one is reused as it is)."""
    dest = home / "repos" / _key(url, ref)
    if (dest / ".aiforge-complete").is_file():
        return dest
    if dest.exists():
        import shutil

        shutil.rmtree(dest, ignore_errors=True)
    dest.mkdir(parents=True)
    steps = [["init", "-q"], ["fetch", "-q", "--depth", "1", url, ref], ["checkout", "-q", "FETCH_HEAD"]]
    for step in steps:
        r = _git(step, cwd=dest)
        if r.returncode != 0:
            raise AiforgeError(f"couldn't get {url} at {ref}: {_last_line(r, 'git failed')}")
    (dest / ".aiforge-complete").write_text(ref, encoding="utf-8")
    return dest


def _str(entry: dict, key: str, where: str, required: bool = True) -> str:
    value = entry.get(key, "")
    if value is None:
        value = ""
    if not isinstance(value, str) or (required and not value.strip()):
        raise AiforgeError(f"{where}: `{key}` must be a non-empty string")
    return value.strip()


def _ids(value: object, where: str) -> tuple[str, ...]:
    value = value or []
    if not isinstance(value, list) or not all(isinstance(x, str) and "@" in x for x in value):
        raise AiforgeError(f"{where} must be a list of plugin ids (`plugin@marketplace`)")
    return tuple(value)


def parse(text: str, source: str) -> Catalog:
    data = yaml.safe_load(text) or {}
    if not isinstance(data, dict):
        raise AiforgeError(f"{source}: the catalog must be a mapping")
    if data.get("version", 1) != 1:
        raise AiforgeError(f"{source}: catalog version {data.get('version')!r} isn't supported (this aiforge reads version 1)")
    templates, marketplaces = [], []
    for i, e in enumerate(data.get("marketplaces") or []):
        where = f"{source}: marketplaces[{i}]"
        if not isinstance(e, dict):
            raise AiforgeError(f"{where} must be a mapping")
        m = Marketplace(id=_str(e, "id", where), git=_str(e, "git", where), ref=_str(e, "ref", where),
                        description=_str(e, "description", where, False))
        if any(x.id == m.id for x in marketplaces):
            raise AiforgeError(f"{where}: marketplace id {m.id!r} is listed twice")
        marketplaces.append(m)
    for i, e in enumerate(data.get("templates") or []):
        where = f"{source}: templates[{i}]"
        if not isinstance(e, dict):
            raise AiforgeError(f"{where} must be a mapping")
        t = Template(id=_str(e, "id", where), git=_str(e, "git", where), ref=_str(e, "ref", where),
                     name=_str(e, "name", where, False), description=_str(e, "description", where, False),
                     plugins=_ids(e.get("plugins"), f"{where}: `plugins`"))
        if any(x.id == t.id for x in templates):
            raise AiforgeError(f"{where}: template id {t.id!r} is listed twice")
        templates.append(t)
    defaults = _ids(data.get("defaults"), f"{source}: `defaults`")
    known = {m.id for m in marketplaces}
    for where, ids in [("defaults", defaults), *((f"template {t.id!r}", t.plugins) for t in templates)]:
        unknown = sorted({i.partition("@")[2] for i in ids} - known)
        if unknown:
            raise AiforgeError(f"{source}: {where} names unknown marketplace(s): {', '.join(unknown)}")
    return Catalog(templates=templates, marketplaces=marketplaces, defaults=defaults, source=source)


def _has_skills(root: Path, manifest: dict) -> bool:
    if manifest.get("skills"):
        return True
    for d in (root / "skills", root / ".apm" / "skills"):
        if d.is_dir() and any((s / "SKILL.md").is_file() for s in d.iterdir() if s.is_dir()):
            return True
    return (root / "SKILL.md").is_file()


def describe_folder(root: Path) -> tuple[bool, bool]:
    """(has skills, has a Claude Code plugin manifest) for a plugin's folder."""
    manifest_file = root / ".claude-plugin" / "plugin.json"
    manifest: dict = {}
    if manifest_file.is_file():
        try:
            manifest = json.loads(manifest_file.read_text(encoding="utf-8")) or {}
        except (OSError, ValueError):
            manifest = {}
    return _has_skills(root, manifest if isinstance(manifest, dict) else {}), manifest_file.is_file()


def _plugin(m: Marketplace, root: Path, entry: dict, plugin_root: str) -> Plugin | str:
    """The plugin an entry of `marketplace.json` describes, or why it can't be installed."""
    name = entry.get("name")
    if not isinstance(name, str) or not name.strip():
        return "an entry without a name"
    common = {"name": name.strip(), "marketplace": m.id, "description": str(entry.get("description") or ""),
              "version": str(entry.get("version") or ""), "category": str(entry.get("category") or "")}
    common["local"] = m.local
    src = entry.get("source")
    if isinstance(src, str):
        if not m.git or not m.ref:
            return f"{name}: the marketplace's own git repo or commit isn't known, so it can't be installed from git"
        rel = _norm_path(src if src.startswith(".") else f"{plugin_root}/{src}")
        folder = root / rel if rel else root
        if not folder.is_dir():
            return f"{name}: its folder {src!r} isn't in the marketplace repo"
        skills, native = describe_folder(folder)
        return Plugin(git=m.git, path=rel or None, ref=m.ref, has_skills=skills, native_manifest=native, **common)
    if isinstance(src, dict):
        kind = src.get("source")
        if kind == "github" and isinstance(src.get("repo"), str):
            url = f"https://github.com/{src['repo']}.git"
        elif kind in ("url", "git-subdir", "git") and isinstance(src.get("url"), str):
            url = src["url"]
        else:
            return f"{name}: source {kind!r} isn't supported (use a folder in the marketplace or a git repo)"
        ref = src.get("sha") or src.get("ref")
        if not isinstance(ref, str) or not ref.strip():
            return f"{name}: its source has no `ref` or `sha`, so its version isn't fixed"
        path = _norm_path(src.get("path")) or None
        return Plugin(git=url, path=path, ref=ref.strip(), **common)
    return f"{name}: no `source`"


def _read_marketplace(m: Marketplace, root: Path) -> tuple[list[Plugin], list[str]]:
    file = next((root / f for f in MARKETPLACE_FILES if (root / f).is_file()), None)
    if not file:
        return [], [f"marketplace {m.id!r} ({m.git} at {m.ref}) has no {MARKETPLACE_FILES[0]}"]
    try:
        data = json.loads(file.read_text(encoding="utf-8"))
    except ValueError as e:
        return [], [f"marketplace {m.id!r}: {file.name} isn't valid JSON ({e})"]
    plugin_root = _norm_path(((data.get("metadata") or {}).get("pluginRoot")) if isinstance(data, dict) else "")
    plugins, warnings = [], []
    for entry in (data.get("plugins") or []) if isinstance(data, dict) else []:
        p = _plugin(m, root, entry, plugin_root) if isinstance(entry, dict) else "an entry that isn't an object"
        if isinstance(p, str):
            warnings.append(f"marketplace {m.id!r}: skipped {p}")
        elif any(x.name == p.name for x in plugins):
            warnings.append(f"marketplace {m.id!r}: {p.name} is listed twice; using the first")
        else:
            plugins.append(p)
    return plugins, warnings


_SHA = re.compile(r"^[0-9a-f]{40}$")


def _without_credentials(url: str) -> str:
    """Drops `user:token@` from an https URL, so it isn't written into a project."""
    return re.sub(r"^(https?://)[^/@]+@", r"\1", url)


def _local_origin(location: Path, source: dict) -> tuple[str, str, str | None]:
    """(git URL, commit, why not) for a marketplace Claude Code downloaded to `location`."""
    if (location / ".git").exists():
        url = _git(["remote", "get-url", "origin"], cwd=location)
        head = _git(["rev-parse", "HEAD"], cwd=location)
        if url.returncode != 0 or head.returncode != 0:
            return "", "", "its folder is a git repo without an `origin` remote"
        if _git(["status", "--porcelain", "--untracked-files=no"], cwd=location).stdout.strip():
            return "", "", "its folder has uncommitted changes, which teammates couldn't get"
        return _without_credentials(url.stdout.strip()), head.stdout.strip(), None
    kind = source.get("source")
    if kind == "github" and isinstance(source.get("repo"), str):
        url = f"https://github.com/{source['repo']}.git"
    elif kind == "git" and isinstance(source.get("url"), str):
        url = _without_credentials(source["url"])
    else:
        return "", "", None
    marker = location / ".gcs-sha"
    sha = marker.read_text(encoding="utf-8").strip() if marker.is_file() else ""
    if _SHA.match(sha):
        return url, sha, None
    if isinstance(source.get("sha"), str) and _SHA.match(source["sha"]):
        return url, source["sha"], None
    return url, "", None


def _add_local_marketplaces(cfg: Config, cat: Catalog) -> None:
    file = cfg.claude_dir / "plugins" / "known_marketplaces.json"
    if not file.is_file():
        return
    try:
        known = json.loads(file.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        cat.warnings.append(f"couldn't read Claude Code's marketplaces ({file}): {e}")
        return
    if not isinstance(known, dict):
        return
    for name, info in known.items():
        if not isinstance(info, dict):
            continue
        if any(m.id == name for m in cat.marketplaces):
            cat.warnings.append(f"Claude Code's marketplace {name!r} has the same name as one in the catalog: "
                                "only the catalog's is offered")
            continue
        location = Path(str(info.get("installLocation") or ""))
        if not location.is_dir():
            cat.warnings.append(f"Claude Code's marketplace {name!r} isn't downloaded on this machine")
            continue
        url, commit, why = _local_origin(location, info.get("source") or {})
        if why:
            cat.warnings.append(f"only the plugins with their own git source are offered from Claude Code's "
                                f"marketplace {name!r}: {why}")
        m = Marketplace(id=name, git=url, ref=commit, local=True, description="Claude Code's, on this machine")
        # Plugins that can't be installed from git are left out quietly: it's not the org's marketplace to fix.
        plugins, _ = _read_marketplace(m, location)
        cat.marketplaces.append(m)
        cat.plugins.extend(plugins)


def load(cfg: Config) -> Catalog:
    dest, stale, warnings = _fetch_catalog(cfg)
    file = dest / CATALOG_FILE
    if not file.is_file():
        raise AiforgeError(f"the catalog repo {cfg.catalog_url} has no {CATALOG_FILE} at its root")
    cat = parse(file.read_text(encoding="utf-8"), cfg.catalog)
    cat.stale = stale
    cat.cache = cfg.home
    cat.warnings.extend(warnings)
    for m in cat.marketplaces:
        try:
            root = fetch_at(cfg.home, m.git, m.ref)
        except AiforgeError as e:
            cat.warnings.append(f"marketplace {m.id!r} is unavailable: {e}")
            continue
        plugins, w = _read_marketplace(m, root)
        cat.plugins.extend(plugins)
        cat.warnings.extend(w)
    if cfg.local_marketplaces:
        _add_local_marketplaces(cfg, cat)
    ids = {p.id for p in cat.plugins}
    named = [*cat.defaults, *(i for t in cat.templates for i in t.plugins)]
    missing = sorted({i for i in named if i not in ids and i.partition("@")[2] in {m.id for m in cat.marketplaces}})
    if missing:
        cat.warnings.append(f"the catalog names plugins its marketplaces don't have: {', '.join(missing)}")
    return cat


def complete(cat: Catalog, plugin: Plugin) -> Plugin:
    """Fills in `has_skills` for a plugin from its own repo (fetched at its ref)."""
    if plugin.has_skills is not None or cat.cache is None:
        return plugin
    root = fetch_at(cat.cache, plugin.git, plugin.ref)
    folder = root / plugin.path if plugin.path else root
    skills, native = describe_folder(folder)
    from dataclasses import replace

    return replace(plugin, has_skills=skills, native_manifest=native)
