"""A local 'GitLab' with the example template, packages and catalog published to it."""

from __future__ import annotations

import json
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

import pytest
import yaml

from aiforge import cli

from .githttp import GitServer

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"


def git(args: list[str], cwd: Path) -> str:
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=True).stdout


@dataclass
class Forge:
    server: GitServer
    work: Path
    tmp: Path
    capsys: pytest.CaptureFixture
    catalog_versions: int = 0

    def publish(self, repo: str, src: Path, tag: str, edit=None) -> str:
        """Publishes `src` (optionally changed by `edit(dir)`) as `repo` at `tag`; returns its URL."""
        bare = self.server.root / f"{repo}.git"
        wc = self.work / repo
        if not bare.exists():
            bare.parent.mkdir(parents=True, exist_ok=True)
            git(["init", "-q", "--bare", "-b", "main", str(bare)], self.tmp)
            wc.mkdir(parents=True)
            git(["init", "-q", "-b", "main"], wc)
            git(["remote", "add", "origin", str(bare)], wc)
        for item in wc.iterdir():
            if item.name != ".git":
                shutil.rmtree(item) if item.is_dir() else item.unlink()
        shutil.copytree(src, wc, dirs_exist_ok=True)
        if edit:
            edit(wc)
        git(["add", "-A"], wc)
        git(["commit", "-q", "--allow-empty", "-m", tag], wc)
        git(["tag", tag], wc)
        git(["push", "-q", "origin", "main", "--tags"], wc)
        return self.server.url(repo)

    def set_catalog(self, refs: dict[str, str]) -> None:
        """Publishes the example catalog, its URLs pointing at this server and the given refs."""
        data = yaml.safe_load((EXAMPLES / "catalog" / "catalog.yml").read_text())
        for entry in [*data["templates"], *data["packages"]]:
            kind = "templates" if entry in data["templates"] else "packages"
            entry["git"] = self.server.url(f"ai/{kind}/{entry['id']}")
            entry["ref"] = refs.get(entry["id"], entry["ref"])
        src = self.tmp / "catalog-src"
        src.mkdir(exist_ok=True)
        (src / "catalog.yml").write_text(yaml.safe_dump(data, sort_keys=False))
        self.catalog_versions += 1
        self.publish("ai/catalog", src, f"catalog-{self.catalog_versions}")

    def run(self, *args: str) -> tuple[int, object]:
        """Runs aiforge with --json (where it applies); returns the exit code and the parsed output."""
        self.capsys.readouterr()
        code = cli.run([*args])
        out = self.capsys.readouterr().out
        try:
            return code, json.loads(out)
        except json.JSONDecodeError:
            return code, out


@pytest.fixture
def forge(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture) -> Forge:
    server = GitServer(tmp_path / "served")
    f = Forge(server=server, work=tmp_path / "work", tmp=tmp_path, capsys=capsys)
    # No internet: anything that isn't the local server goes to a dead proxy.
    for k in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy"):
        monkeypatch.setenv(k, "http://127.0.0.1:9")
    monkeypatch.setenv("NO_PROXY", "127.0.0.1,localhost")
    monkeypatch.setenv("no_proxy", "127.0.0.1,localhost")
    for k, v in {"GIT_AUTHOR_NAME": "Test", "GIT_AUTHOR_EMAIL": "test@example.com",
                 "GIT_COMMITTER_NAME": "Test", "GIT_COMMITTER_EMAIL": "test@example.com"}.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(tmp_path / "gitconfig"))  # core.autocrlf as on any Windows machine
    (tmp_path / "gitconfig").write_text("[core]\n\tautocrlf = true\n[init]\n\tdefaultBranch = main\n")
    monkeypatch.setenv("AIFORGE_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("AIFORGE_ALLOW_INSECURE", "1")
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "claude"))
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    f.publish("ai/templates/basic", EXAMPLES / "templates" / "basic", "v1.0.0")
    f.publish("ai/packages/org-basics", EXAMPLES / "packages" / "org-basics", "v1.0.0")
    f.publish("ai/packages/data-tools", EXAMPLES / "packages" / "data-tools", "v1.0.0")
    f.set_catalog({})
    monkeypatch.setenv("AIFORGE_CATALOG", server.url("ai/catalog"))
    yield f
    server.stop()
