from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

from aiforge import catalog
from aiforge.errors import AiforgeError

from .conftest import EXAMPLES, Forge, git


def read(p: Path) -> str:
    return p.read_text(encoding="utf-8")


def make(forge: Forge, *extra: str) -> Path:
    path = forge.tmp / "projects" / "sales-report"
    code, r = forge.run("new", str(path), "--template", "basic", "--data", "description=Analyses monthly sales data.",
                        *extra, "--json")
    assert code == 0, r
    return path


def test_catalog_lists_templates_marketplaces_and_their_plugins(forge: Forge):
    code, cat = forge.run("catalog", "--json")
    assert code == 0
    assert [t["id"] for t in cat["templates"]] == ["basic"]
    assert cat["templates"][0]["plugins"] == ["org-basics@org"]
    assert [m["id"] for m in cat["marketplaces"]] == ["org"]
    assert {p["id"]: p["default"] for p in cat["plugins"]} == {
        "org-basics@org": True, "data-tools@org": False, "release-checks@org": False}
    assert cat["stale"] is False and cat["warnings"] == []


def test_new_project_is_set_up_for_both_harnesses_and_committed(forge: Forge):
    path = make(forge)
    # The template's files, with the answers.
    assert "# sales-report" in read(path / "README.md")
    assert "Analyses monthly sales data." in read(path / ".apm" / "instructions" / "project.instructions.md")
    assert yaml.safe_load(read(path / ".copier-answers.yml"))["_commit"] == "v1.0.0"
    # The default plugin, as files for Claude Code and opencode.
    for f in [".claude/skills/hello/SKILL.md", ".claude/agents/reviewer.md", ".claude/commands/review.md",
              ".agents/skills/hello/SKILL.md", ".opencode/agents/reviewer.md", ".opencode/commands/review.md"]:
        assert (path / f).is_file(), f
    # Not as a Claude Code plugin (T3 Code's worktrees may not load those).
    assert not (path / ".agents" / "plugins").exists()
    assert "enabledPlugins" not in read(path / ".claude" / "settings.json") if (path / ".claude" / "settings.json").exists() else True
    # Instructions: the project's and the plugin's (.apm/instructions), in AGENTS.md; CLAUDE.md imports it.
    agents = read(path / "AGENTS.md")
    assert "Analyses monthly sales data." in agents and "Keep functions short." in agents
    assert "@AGENTS.md" in read(path / "CLAUDE.md")
    apm = yaml.safe_load(read(path / "apm.yml"))
    assert apm["targets"] == ["claude", "opencode"]
    assert [(d["path"], d["ref"], d["skills"]) for d in apm["dependencies"]["apm"]] == [
        ("plugins/org-basics", "v1.0.0", ["*"])]
    assert "* text=auto eol=lf" in read(path / ".gitattributes")
    # One commit, nothing left over.
    assert git(["log", "--oneline"], path).count("\n") == 1
    assert git(["status", "--porcelain"], path) == ""


def test_new_inside_another_repo_gets_its_own_repo(forge: Forge):
    outer = forge.tmp / "workspace"
    outer.mkdir()
    git(["init", "-q"], outer)
    (outer / "README.md").write_text("# workspace\n")
    git(["add", "-A"], outer)
    git(["commit", "-qm", "init"], outer)
    path = outer / "sales-report"
    code, r = forge.run("new", str(path), "--template", "basic", "--json")
    assert code == 0 and r["committed"], r
    assert (path / ".git").is_dir()
    assert git(["log", "--oneline"], path).count("\n") == 1
    assert git(["log", "--oneline"], outer).count("\n") == 1, "nothing was committed to the outer repo"


def test_new_refuses_a_folder_that_isnt_empty(forge: Forge, capsys):
    path = forge.tmp / "full"
    path.mkdir()
    (path / "x.txt").write_text("x")
    with pytest.raises(AiforgeError, match="isn't empty"):
        forge.run("new", str(path), "--template", "basic")


def test_a_fresh_clone_verifies_against_the_lock(forge: Forge):
    """What a teammate, CI, or T3 Code's worktree gets: on Windows (autocrlf) too."""
    path = make(forge)
    clone = forge.tmp / "clone"
    git(["clone", "-q", str(path), str(clone)], forge.tmp)
    from aiforge import tools

    out = tools.apm(["install", "--frozen", "--allow-insecure"], clone)
    assert "verified" in out.lower()
    assert git(["status", "--porcelain"], clone) == ""


def test_add_and_remove_a_plugin(forge: Forge):
    path = make(forge)
    code, r = forge.run("add", "data-tools@org", "--path", str(path), "--json")
    assert code == 0 and r["changes"] == ["added data-tools@org v1.0.0"]
    assert (path / ".claude/skills/query-data/SKILL.md").is_file()
    assert (path / ".agents/skills/query-data/SKILL.md").is_file()
    assert "warehouse" in json.loads(read(path / ".mcp.json"))["mcpServers"]
    oc = json.loads(read(path / "opencode.json"))
    assert oc["mcp"]["warehouse"]["headers"]["Authorization"] == "Bearer {env:WAREHOUSE_TOKEN}"

    code, r = forge.run("remove", "data-tools", "--path", str(path), "--json")
    assert code == 0 and r["changes"] == ["removed data-tools@org"]
    assert not (path / ".claude/skills/query-data").exists()
    assert not (path / ".agents/skills/query-data").exists()


def test_new_with_extra_plugins(forge: Forge):
    path = make(forge, "--plugin", "data-tools@org")
    deps = yaml.safe_load(read(path / "apm.yml"))["dependencies"]["apm"]
    assert len(deps) == 2
    assert (path / ".claude/skills/query-data/SKILL.md").is_file()


def test_update_brings_template_and_plugins_to_the_catalogs_versions(forge: Forge):
    path = make(forge)
    # The person edits the project's own instructions and commits.
    instr = path / ".apm" / "instructions" / "project.instructions.md"
    instr.write_text(read(instr) + "\nData is in data/sales/.\n", encoding="utf-8")
    git(["commit", "-qam", "my notes"], path)

    # New releases: the template's README, and the marketplace (a changed skill, a removed command).
    def readme_v11(d: Path) -> None:
        f = d / "README.md.jinja"
        f.write_text(read(f) + "\n## Getting help\n\nAsk in #ai.\n", encoding="utf-8")

    def marketplace_v11(d: Path) -> None:
        (d / "plugins" / "org-basics" / "commands" / "review.md").unlink()
        f = d / "plugins" / "org-basics" / "skills" / "hello" / "SKILL.md"
        f.write_text(read(f).replace("coding standards.", "coding standards (v1.1)."), encoding="utf-8")

    forge.publish("ai/templates/basic", EXAMPLES / "templates" / "basic", "v1.1.0", readme_v11)
    forge.publish("ai/marketplace", EXAMPLES / "marketplace", "v1.1.0", marketplace_v11)
    code, st = forge.run("status", "--path", str(path), "--json")
    assert code == 0 and st["up_to_date"] is True, "the catalog still says v1.0.0"

    forge.set_catalog({"basic": "v1.1.0", "org": "v1.1.0"})
    code, st = forge.run("status", "--path", str(path), "--json")
    assert code == 3 and st["template"]["outdated"] and st["plugins"][0]["latest"] == "v1.1.0"

    code, dry = forge.run("update", "--path", str(path), "--dry-run", "--json")
    assert code == 0 and dry["changes"] == ["template basic v1.0.0 -> v1.1.0", "plugin org-basics@org v1.0.0 -> v1.1.0"]
    assert git(["status", "--porcelain"], path) == "", "a dry run changes nothing"

    code, r = forge.run("update", "--path", str(path), "--json")
    assert code == 0, r
    assert "Ask in #ai." in read(path / "README.md")
    assert "(v1.1)" in read(path / ".claude/skills/hello/SKILL.md")
    assert not (path / ".claude/commands/review.md").exists()
    assert not (path / ".opencode/commands/review.md").exists()
    assert "Data is in data/sales/." in read(instr), "the project's own instructions are kept"
    assert "Data is in data/sales/." in read(path / "AGENTS.md")
    assert yaml.safe_load(read(path / ".copier-answers.yml"))["_commit"] == "v1.1.0"
    assert r["files"], "left uncommitted for review"
    git(["add", "-A"], path)
    git(["commit", "-qm", "update"], path)
    code, st = forge.run("status", "--path", str(path), "--json")
    assert code == 0 and st["up_to_date"]


def test_update_of_the_template_needs_a_clean_tree(forge: Forge):
    path = make(forge)
    forge.publish("ai/templates/basic", EXAMPLES / "templates" / "basic", "v1.1.0")
    forge.set_catalog({"basic": "v1.1.0"})
    (path / "notes.txt").write_text("wip")
    with pytest.raises(AiforgeError, match="uncommitted"):
        forge.run("update", "--path", str(path))


def test_init_sets_up_an_existing_repo_without_touching_its_files(forge: Forge):
    path = forge.tmp / "existing"
    path.mkdir()
    (path / "README.md").write_text("# My existing project\n")
    git(["init", "-q"], path)
    git(["add", "-A"], path)
    git(["commit", "-qm", "init"], path)
    code, r = forge.run("init", str(path), "--template", "basic", "--data", "description=Existing.", "--json")
    assert code == 0, r
    assert read(path / "README.md") == "# My existing project\n"
    assert (path / ".claude/skills/hello/SKILL.md").is_file()
    assert (path / ".copier-answers.yml").is_file()
    assert r["committed"] is False and r["files"]


def test_the_cached_catalog_is_used_when_the_server_is_down(forge: Forge):
    forge.run("catalog", "--json")
    forge.server.stop()
    code, cat = forge.run("catalog", "--json")
    assert code == 0 and cat["stale"] is True and [t["id"] for t in cat["templates"]] == ["basic"]


def test_install_skill(forge: Forge):
    code, r = forge.run("install-skill", "--json")
    assert code == 0
    skill = forge.tmp / "claude" / "skills" / "aiforge" / "SKILL.md"
    assert skill.is_file() and "name: aiforge" in read(skill)


def test_a_plugin_without_skills_is_installed_as_a_claude_code_plugin_with_a_warning(forge: Forge):
    path = make(forge)
    code, r = forge.run("add", "release-checks", "--path", str(path), "--json")
    assert code == 0, r
    assert any("no skills" in w for w in r["warnings"]), r["warnings"]
    assert "skills" not in yaml.safe_load(read(path / "apm.yml"))["dependencies"]["apm"][1]
    assert (path / ".opencode/agents/release-manager.md").is_file()
    assert "release-checks@" in read(path / ".claude/settings.json")


def test_catalog_validation():
    with pytest.raises(AiforgeError, match="unknown marketplace"):
        catalog.parse("templates: [{id: a, git: g, ref: r, plugins: [p@nope]}]", "c")
    with pytest.raises(AiforgeError, match="listed twice"):
        catalog.parse("marketplaces: [{id: a, git: g, ref: r}, {id: a, git: h, ref: r}]", "c")
    with pytest.raises(AiforgeError, match="`ref`"):
        catalog.parse("marketplaces: [{id: a, git: g}]", "c")
    with pytest.raises(AiforgeError, match="plugin@marketplace"):
        catalog.parse("defaults: [org-basics]", "c")
    assert catalog.same_repo("https://h/a/b.git", "https://h/a/b/")


def test_reading_a_marketplace(tmp_path: Path):
    root = tmp_path / "m"
    (root / ".claude-plugin").mkdir(parents=True)
    (root / "plugins" / "a" / "skills" / "s").mkdir(parents=True)
    (root / "plugins" / "a" / "skills" / "s" / "SKILL.md").write_text("x")
    (root / "b").mkdir()
    (root / ".claude-plugin" / "marketplace.json").write_text(json.dumps({"name": "m", "metadata": {"pluginRoot": "./plugins"}, "plugins": [
        {"name": "a", "source": "a", "description": "A"},
        {"name": "b", "source": "./b"},
        {"name": "ext", "source": {"source": "git-subdir", "url": "https://h/x/y.git", "path": "p/q", "ref": "v2"}},
        {"name": "floating", "source": {"source": "url", "url": "https://h/x/z.git"}},
        {"name": "npm", "source": {"source": "npm", "package": "@x/y"}},
        {"name": "missing", "source": "./nope"},
    ]}))
    m = catalog.Marketplace(id="m", git="https://h/m.git", ref="v1")
    plugins, warnings = catalog._read_marketplace(m, root)
    got = {p.name: (p.git, p.path, p.ref, p.has_skills) for p in plugins}
    assert got == {"a": ("https://h/m.git", "plugins/a", "v1", True), "b": ("https://h/m.git", "b", "v1", False),
                   "ext": ("https://h/x/y.git", "p/q", "v2", None)}
    assert len(warnings) == 3 and any("version isn't fixed" in w for w in warnings)


def test_claude_codes_own_marketplaces_are_offered_too(forge: Forge):
    # A marketplace Claude Code cloned with git (a team's), and one it downloaded as files (like the official one).
    url = forge.publish("ai/team-marketplace", EXAMPLES / "marketplace", "v1.0.0")
    plugins = forge.tmp / "claude" / "plugins"
    team = plugins / "marketplaces" / "team"
    team.parent.mkdir(parents=True)
    git(["clone", "-q", url, str(team)], forge.tmp)
    commit = git(["rev-parse", "HEAD"], team).strip()
    files = plugins / "marketplaces" / "files"
    shutil.copytree(EXAMPLES / "marketplace", files)
    (files / ".gcs-sha").write_text("a" * 40)
    (plugins / "known_marketplaces.json").write_text(json.dumps({
        "team": {"source": {"source": "git", "url": url}, "installLocation": str(team)},
        "files": {"source": {"source": "github", "repo": "acme/plugins"}, "installLocation": str(files)},
        "org": {"source": {"source": "git", "url": url}, "installLocation": str(team)},
        "gone": {"source": {"source": "github", "repo": "x/y"}, "installLocation": str(plugins / "nope")},
    }))
    code, cat = forge.run("catalog", "--json")
    assert code == 0
    by_id = {p["id"]: p for p in cat["plugins"]}
    assert by_id["data-tools@team"]["local"] and not by_id["data-tools@org"]["local"]
    assert "hello" not in by_id
    files_mkt = next(m for m in cat["marketplaces"] if m["id"] == "files")
    assert files_mkt["git"] == "https://github.com/acme/plugins.git" and files_mkt["ref"] == "a" * 40
    assert any("same name as one in the catalog" in w for w in cat["warnings"])
    assert any("isn't downloaded" in w for w in cat["warnings"])
    code, only_org = forge.run("catalog", "--no-local", "--json")
    assert [m["id"] for m in only_org["marketplaces"]] == ["org"]
    code, found = forge.run("catalog", "--search", "warehouse", "--json")
    assert sorted(p["id"] for p in found["plugins"]) == ["data-tools@files", "data-tools@org", "data-tools@team"]

    # A team plugin goes into a project from the team's git repo, at the commit Claude Code has.
    path = make(forge, "--plugin", "data-tools@team")
    dep = yaml.safe_load(read(path / "apm.yml"))["dependencies"]["apm"][1]
    assert (dep["path"], dep["ref"]) == ("plugins/data-tools", commit) and catalog.same_repo(dep["git"], url)
    assert (path / ".claude/skills/query-data/SKILL.md").is_file()


def test_credentials_in_a_remote_url_are_not_written_into_projects():
    assert catalog._without_credentials("https://me:glpat-123@gitlab.internal/a/b.git") == "https://gitlab.internal/a/b.git"
    assert catalog._without_credentials("git@gitlab.internal:a/b.git") == "git@gitlab.internal:a/b.git"
