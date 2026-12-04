"""Where the catalog is and where aiforge keeps its cache: environment first, then the config file."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

import yaml

from .errors import AiforgeError


def _config_file() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / "aiforge" / "config.yml"


def _truthy(value: object) -> bool:
    return str(value).strip().lower() in ("1", "true", "yes", "on")


@dataclass(frozen=True)
class Config:
    catalog: str
    """The catalog repo's git URL, optionally with `#ref`."""
    home: Path
    """aiforge's cache (the catalog clone)."""
    allow_insecure: bool
    """Allow plain-http git URLs (tests, or a GitLab without TLS)."""
    local_marketplaces: bool = True
    """Also offer the plugins of the marketplaces Claude Code has on this machine."""
    claude_dir: Path = Path.home() / ".claude"

    @property
    def catalog_url(self) -> str:
        return self.catalog.split("#", 1)[0]

    @property
    def catalog_ref(self) -> str | None:
        _, _, ref = self.catalog.partition("#")
        return ref or None


def load() -> Config:
    file: dict = {}
    path = _config_file()
    if path.is_file():
        file = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        if not isinstance(file, dict):
            raise AiforgeError(f"{path} isn't a mapping of settings")
    catalog = os.environ.get("AIFORGE_CATALOG") or file.get("catalog")
    if not catalog:
        raise AiforgeError(
            f"no catalog configured: set AIFORGE_CATALOG to the catalog repo's git URL, or `catalog:` in {path}"
        )
    home = Path(os.environ.get("AIFORGE_HOME") or file.get("home") or Path.home() / ".cache" / "aiforge")
    insecure = os.environ.get("AIFORGE_ALLOW_INSECURE")
    local = os.environ.get("AIFORGE_LOCAL_MARKETPLACES")
    return Config(
        catalog=str(catalog),
        home=home,
        allow_insecure=_truthy(insecure) if insecure is not None else _truthy(file.get("allow_insecure", False)),
        local_marketplaces=_truthy(local) if local is not None else _truthy(file.get("local_marketplaces", True)),
        claude_dir=claude_dir(),
    )


def claude_dir() -> Path:
    """Claude Code's configuration folder."""
    return Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
