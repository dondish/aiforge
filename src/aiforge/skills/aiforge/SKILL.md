---
name: aiforge
description: Start a new project from the org's templates, or add, remove or update the org's plugins (skills, agents, commands, hooks, instructions, MCP servers from the org's marketplaces) in the current project. Use when someone wants to start, scaffold or set up a project, add org tools or plugins to a project, or check whether its setup is up to date.
---

# aiforge

The `aiforge` command creates and maintains projects from the org's catalog: project templates, and the plugins in
the org's marketplaces. It writes the setup for Claude Code and opencode (also used by T3 Code). Run every command with `--json` and read its
result; show the person the parts that matter in plain words.

## Starting a new project

1. **Read the catalog:** `aiforge catalog --no-local --json`. It lists templates (with the plugins each recommends),
   the org's marketplaces, and their plugins, named `plugin@marketplace` (`default: true` ones go into every
   project). If `stale` is true, say the catalog couldn't be refreshed and may be out of date; mention any
   `warnings`. When the person needs something the org's plugins don't cover, search all marketplaces, including the
   ones their Claude Code has on this machine: `aiforge catalog --search "<words>" --json`. Plugins with
   `local: true` come from those: say so when you propose one, since aiforge can't keep it up to date for the team and
   teammates need access to its git repo.
2. **Talk first.** Ask what the project is for, what data or systems it works with, and which tools the person
   expects to need, until the right template and plugins are clear. One or two questions at a time. Don't list the
   whole catalog unless asked.
3. **Propose:** the template and why; the plugins (the template's recommended ones, the defaults, and any others
   that fit) and why each; where the project will go (a new, empty folder: it gets its own git repo, so if the
   current folder is already a project's repo, propose a folder next to it rather than inside it, and ask if
   unsure); and the template's answers you'll give,
   such as `project_name` and `description` (write a real description: it becomes the project's instructions).
4. **Wait for a clear yes.** Change the plan if they ask. Nothing is created before they agree.
5. **Create it:**
   `aiforge new <path> --template <id> --plugin <plugin@marketplace> … --data project_name=<name> --data description=<text> --json`
6. **Report** from the result: where it is, the template and plugins, whether it was committed, and any warnings.
   Tell them to open the new folder in their agent (or T3 Code) to start working, and that `AGENTS.md` is generated:
   their own instructions for the project go in `.apm/instructions/project.instructions.md`.

## In an existing project

- **Set up a repo that has no aiforge setup** (no `apm.yml`): agree on the template and plugins as above, then
  `aiforge init . [--template <id>] [--plugin <plugin@marketplace> …] --json`. The template only adds files that don't exist yet.
  Nothing is committed: show the changed files and let them review.
- **Add or remove plugins:** `aiforge add <plugin@marketplace> … --json`, `aiforge remove <plugin@marketplace> … --json`.
- **Check for updates:** `aiforge status --json` (exit code 3 means updates are available).
- **Update:** `aiforge update --dry-run --json` first and show what would change; after a yes, `aiforge update --json`.
  The project must have no uncommitted changes when the template changes. If the result warns about conflicts, help
  resolve the `<<<<<<<` markers.

## When something fails

`aiforge` prints one line starting with `aiforge:` and exits with 1. Explain it plainly. If no catalog is configured,
the person needs `AIFORGE_CATALOG` set to the catalog repo's git URL (or `catalog:` in
`~/.config/aiforge/config.yml`); ask them for the URL rather than guessing.

## Rules

- Never create, overwrite or commit anything before the person agrees.
- Don't edit `apm.yml`, `AGENTS.md`, `CLAUDE.md` or the generated `.claude/`, `.opencode/`, `.agents/` files by hand:
  use `aiforge`. The project's own instructions live in `.apm/instructions/`; run `apm compile` after editing them.
