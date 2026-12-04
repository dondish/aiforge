"""The `aiforge` command."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
from importlib import resources
from pathlib import Path

from . import __version__, catalog, config, project
from .errors import AiforgeError


def _data(pairs: list[str]) -> dict:
    out = {}
    for p in pairs:
        key, sep, value = p.partition("=")
        if not sep or not key:
            raise AiforgeError(f"--data takes KEY=VALUE, got {p!r}")
        out[key] = value
    return out


def _print_result(r: project.Result) -> None:
    print(f"{r.action}: {r.path}")
    for c in r.changes:
        print(f"  - {c}")
    if not r.changes:
        print("  nothing to change")
    if r.files:
        print(f"  {len(r.files)} file(s) changed" + (" and committed" if r.committed else ", not committed"))
    for w in r.warnings:
        print(f"  warning: {w}")


def _print_catalog(cat: catalog.Catalog) -> None:
    print(f"Catalog: {cat.source}" + (" (cached copy: the server couldn't be reached)" if cat.stale else ""))
    print("\nTemplates:")
    for t in cat.templates:
        rec = f" (recommends: {', '.join(t.plugins)})" if t.plugins else ""
        print(f"  {t.id:<24} {t.ref:<10} {t.description or t.name}{rec}")
    for m in cat.marketplaces:
        plugins = [x for x in cat.plugins if x.marketplace == m.id]
        if m.local and not plugins:
            continue
        where = f"Claude Code's marketplace {m.id} (this machine), at {m.ref[:12] or '?'}" if m.local else \
            f"Marketplace {m.id} at {m.ref}" + (f": {m.description}" if m.description else "")
        print(f"\n{where}")
        for p in plugins:
            desc = p.description if len(p.description) <= 100 else p.description[:97] + "..."
            print(f"  {p.id:<24} {desc}{' [default]' if p.id in cat.defaults else ''}")
    for w in cat.warnings:
        print(f"\nwarning: {w}")


def _filter(cat: catalog.Catalog, search: str | None, local: bool) -> catalog.Catalog:
    """Only the plugins matching `search` (words in the id, description or category), and no local ones if not
    `local`."""
    words = (search or "").lower().split()

    def keep(p: catalog.Plugin) -> bool:
        if p.local and not local:
            return False
        text = f"{p.id} {p.description} {p.category}".lower()
        return all(w in text for w in words)

    cat.plugins = [p for p in cat.plugins if keep(p)]
    if not local:
        cat.marketplaces = [m for m in cat.marketplaces if not m.local]
    return cat


def _print_status(s: project.Status) -> None:
    print(f"Project: {s.path}")
    if s.template:
        t = s.template
        print(f"  template {t['id'] or t['source']}: {t['current']}" + (f" -> {t['latest']} available" if t["outdated"] else " (current)"))
    for p in s.plugins:
        print(f"  plugin {p['id'] or p['git']}: {p['current']}" + (f" -> {p['latest']} available" if p["outdated"] else " (current)" if p["id"] else ""))
    print("  up to date" if s.up_to_date else "  updates available: run `aiforge update`")
    for w in s.warnings:
        print(f"  warning: {w}")


def _skills_dir() -> Path:
    return config.claude_dir() / "skills"


def install_skill() -> list[str]:
    src = resources.files("aiforge") / "skills"
    dest_root = _skills_dir()
    installed = []
    for skill in src.iterdir():
        if not skill.is_dir():
            continue
        dest = dest_root / skill.name
        if dest.exists():
            shutil.rmtree(dest)
        with resources.as_file(skill) as p:
            shutil.copytree(p, dest)
        installed.append(str(dest))
    return installed


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="aiforge", description="Start and maintain AI-ready projects from the org's catalog.")
    ap.add_argument("--version", action="version", version=f"aiforge {__version__}")
    sub = ap.add_subparsers(dest="cmd", required=True)

    def with_json(p: argparse.ArgumentParser) -> argparse.ArgumentParser:
        p.add_argument("--json", action="store_true", help="print the result as JSON")
        return p

    p = with_json(sub.add_parser("catalog", help="list the templates, marketplaces and plugins"))
    p.add_argument("--search", "-s", help="only plugins whose id, description or category has all these words")
    p.add_argument("--no-local", action="store_true",
                   help="leave out the marketplaces Claude Code has on this machine")

    p = with_json(sub.add_parser("new", help="create a project from a template"))
    p.add_argument("path")
    p.add_argument("--template", "-t", required=True)
    p.add_argument("--plugin", "-p", action="append", default=[], help="a plugin to add, plugin@marketplace (repeatable)")
    p.add_argument("--data", "-d", action="append", default=[], help="a template answer, KEY=VALUE (repeatable)")
    p.add_argument("--no-commit", action="store_true", help="leave the files uncommitted")

    p = with_json(sub.add_parser("init", help="set up an existing folder or repo"))
    p.add_argument("path", nargs="?", default=".")
    p.add_argument("--template", "-t")
    p.add_argument("--plugin", "-p", action="append", default=[])
    p.add_argument("--data", "-d", action="append", default=[])

    for name, helptext in (("add", "add plugins to the project"), ("remove", "remove plugins from the project")):
        p = with_json(sub.add_parser(name, help=helptext))
        p.add_argument("plugins", nargs="+", help="plugin@marketplace (or the name alone if only one marketplace has it)")
        p.add_argument("--path", default=".")

    p = with_json(sub.add_parser("update", help="bring the template and plugins to the catalog's versions"))
    p.add_argument("--path", default=".")
    p.add_argument("--dry-run", action="store_true")

    p = with_json(sub.add_parser("status", help="compare the project's versions with the catalog"))
    p.add_argument("--path", default=".")

    with_json(sub.add_parser("install-skill", help="install the aiforge skill for Claude Code, opencode and T3 Code"))
    return ap


def run(argv: list[str]) -> int:
    args = build_parser().parse_args(argv)
    as_json = getattr(args, "json", False)

    def out(obj, printer) -> None:
        if as_json:
            print(json.dumps(obj.to_dict() if hasattr(obj, "to_dict") else obj, indent=2))
        else:
            printer(obj)

    if args.cmd == "install-skill":
        dirs = install_skill()
        out({"installed": dirs}, lambda o: print("Installed the skill:\n" + "\n".join(f"  {d}" for d in o["installed"])))
        return 0

    cfg = config.load()
    cat = catalog.load(cfg)
    if args.cmd == "catalog":
        out(_filter(cat, args.search, not args.no_local), _print_catalog)
        return 0
    if args.cmd == "new":
        r = project.new(cfg, cat, Path(args.path).resolve(), args.template, args.plugin, _data(args.data),
                        commit=not args.no_commit)
    elif args.cmd == "init":
        r = project.init(cfg, cat, Path(args.path).resolve(), args.template, args.plugin, _data(args.data))
    elif args.cmd == "add":
        r = project.add(cfg, cat, Path(args.path).resolve(), args.plugins)
    elif args.cmd == "remove":
        r = project.remove(cfg, cat, Path(args.path).resolve(), args.plugins)
    elif args.cmd == "update":
        r = project.update(cfg, cat, Path(args.path).resolve(), dry_run=args.dry_run)
    elif args.cmd == "status":
        s = project.status(cat, Path(args.path).resolve())
        out(s, _print_status)
        return 0 if s.up_to_date else 3
    else:  # pragma: no cover - argparse rejects unknown commands
        return 2
    out(r, _print_result)
    return 0


def main(argv: list[str] | None = None) -> None:
    for stream in (sys.stdout, sys.stderr):  # descriptions aren't always ASCII; Windows consoles default to cp1252
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    try:
        sys.exit(run(sys.argv[1:] if argv is None else argv))
    except AiforgeError as e:
        print(f"aiforge: {e}", file=sys.stderr)
        sys.exit(1)
    except KeyboardInterrupt:
        sys.exit(130)
