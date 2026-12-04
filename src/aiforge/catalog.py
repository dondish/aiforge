"""The catalog: which templates and packages exist, and the version of each that projects should have."""

from __future__ import annotations

import hashlib
import subprocess
from dataclasses import asdict, dataclass, field
from pathlib import Path

import yaml

from .config import Config
from .errors import AiforgeError

CATALOG_FILE = "catalog.yml"


@dataclass(frozen=True)
class Template:
    id: str
    git: str
    ref: str
    name: str = ""
    description: str = ""
    packages: tuple[str, ...] = ()


@dataclass(frozen=True)
class Package:
    id: str
    git: str
    ref: str
    name: str = ""
    description: str = ""
    default: bool = False


@dataclass
class Catalog:
    templates: list[Template]
    packages: list[Package]
    source: str
    stale: bool = False
    """True when the server couldn't be reached and the cached copy was used."""
    warnings: list[str] = field(default_factory=list)

    def template(self, id: str) -> Template:
        for t in self.templates:
            if t.id == id:
                return t
        raise AiforgeError(f"no template {id!r} in the catalog (have: {', '.join(t.id for t in self.templates) or 'none'})")

    def package(self, id: str) -> Package:
        for p in self.packages:
            if p.id == id:
                return p
        raise AiforgeError(f"no package {id!r} in the catalog (have: {', '.join(p.id for p in self.packages) or 'none'})")

    def package_for_url(self, url: str) -> Package | None:
        for p in self.packages:
            if same_repo(p.git, url):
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
            "templates": [asdict(t) | {"packages": list(t.packages)} for t in self.templates],
            "packages": [asdict(p) for p in self.packages],
        }


def same_repo(a: str, b: str) -> bool:
    def norm(u: str) -> str:
        u = u.strip().rstrip("/")
        return (u[:-4] if u.endswith(".git") else u).lower()

    return norm(a) == norm(b)


def _git(args: list[str], cwd: Path | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)


def _fetch(cfg: Config) -> tuple[Path, bool, list[str]]:
    """Clones or refreshes the catalog repo; on failure falls back to the cached clone."""
    key = hashlib.sha256(cfg.catalog.encode()).hexdigest()[:12]
    dest = cfg.home / "catalogs" / key
    ref = cfg.catalog_ref
    warnings: list[str] = []
    if (dest / ".git").is_dir():
        r = _git(["fetch", "--depth", "1", "origin", ref or "HEAD"], cwd=dest)
        if r.returncode == 0:
            r = _git(["reset", "--hard", "FETCH_HEAD"], cwd=dest)
            if r.returncode == 0:
                return dest, False, warnings
        warnings.append(f"couldn't refresh the catalog from {cfg.catalog_url}; using the copy from the last refresh ({r.stderr.strip().splitlines()[-1] if r.stderr.strip() else 'git failed'})")
        return dest, True, warnings
    dest.parent.mkdir(parents=True, exist_ok=True)
    args = ["clone", "--depth", "1", *(["--branch", ref] if ref else []), cfg.catalog_url, str(dest)]
    r = _git(args)
    if r.returncode != 0:
        raise AiforgeError(f"couldn't get the catalog from {cfg.catalog_url}: {r.stderr.strip() or 'git clone failed'}")
    return dest, False, warnings


def _str(entry: dict, key: str, where: str, required: bool = True) -> str:
    value = entry.get(key, "")
    if value is None:
        value = ""
    if not isinstance(value, str) or (required and not value.strip()):
        raise AiforgeError(f"{where}: `{key}` must be a non-empty string")
    return value.strip()


def parse(text: str, source: str) -> Catalog:
    data = yaml.safe_load(text) or {}
    if not isinstance(data, dict):
        raise AiforgeError(f"{source}: the catalog must be a mapping")
    if data.get("version", 1) != 1:
        raise AiforgeError(f"{source}: catalog version {data.get('version')!r} isn't supported (this aiforge reads version 1)")
    templates, packages = [], []
    seen: set[str] = set()
    for i, e in enumerate(data.get("templates") or []):
        where = f"{source}: templates[{i}]"
        if not isinstance(e, dict):
            raise AiforgeError(f"{where} must be a mapping")
        pk = e.get("packages") or []
        if not isinstance(pk, list) or not all(isinstance(x, str) for x in pk):
            raise AiforgeError(f"{where}: `packages` must be a list of package ids")
        t = Template(id=_str(e, "id", where), git=_str(e, "git", where), ref=_str(e, "ref", where),
                     name=_str(e, "name", where, False), description=_str(e, "description", where, False), packages=tuple(pk))
        if ("t:" + t.id) in seen:
            raise AiforgeError(f"{where}: template id {t.id!r} is listed twice")
        seen.add("t:" + t.id)
        templates.append(t)
    for i, e in enumerate(data.get("packages") or []):
        where = f"{source}: packages[{i}]"
        if not isinstance(e, dict):
            raise AiforgeError(f"{where} must be a mapping")
        p = Package(id=_str(e, "id", where), git=_str(e, "git", where), ref=_str(e, "ref", where),
                    name=_str(e, "name", where, False), description=_str(e, "description", where, False),
                    default=bool(e.get("default", False)))
        if ("p:" + p.id) in seen:
            raise AiforgeError(f"{where}: package id {p.id!r} is listed twice")
        seen.add("p:" + p.id)
        packages.append(p)
    ids = {p.id for p in packages}
    for t in templates:
        missing = [x for x in t.packages if x not in ids]
        if missing:
            raise AiforgeError(f"{source}: template {t.id!r} recommends unknown package(s): {', '.join(missing)}")
    return Catalog(templates=templates, packages=packages, source=source)


def load(cfg: Config) -> Catalog:
    dest, stale, warnings = _fetch(cfg)
    file = dest / CATALOG_FILE
    if not file.is_file():
        raise AiforgeError(f"the catalog repo {cfg.catalog_url} has no {CATALOG_FILE} at its root")
    cat = parse(file.read_text(encoding="utf-8"), cfg.catalog)
    cat.stale = stale
    cat.warnings.extend(warnings)
    return cat
