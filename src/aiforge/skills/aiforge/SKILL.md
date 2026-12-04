---
name: aiforge
description: Start a new project from the org's templates, or add, remove or update the org's AI setup (skills, agents, commands, instructions, MCP servers) in the current project. Use when someone wants to start, scaffold or set up a project, add org tools or packages to a project, or check whether its setup is up to date.
---

# aiforge

The `aiforge` command creates and maintains projects from the org's catalog of templates and agent packages. It
writes the setup for Claude Code and opencode (also used by T3 Code). Run every command with `--json` and read its
result; show the person the parts that matter in plain words.

## Starting a new project

1. **Read the catalog:** `aiforge catalog --json`. It lists templates (with the packages each recommends) and
   packages (`default: true` ones go into every project). If `stale` is true, say the catalog couldn't be refreshed
   and may be out of date.
2. **Talk first.** Ask what the project is for, what data or systems it works with, and which tools the person
   expects to need, until the right template and packages are clear. One or two questions at a time. Don't list the
   whole catalog unless asked.
3. **Propose:** the template and why; the packages (the template's recommended ones, the defaults, and any others
   that fit) and why each; where the project will go (a new, empty folder: it gets its own git repo, so if the
   current folder is already a project's repo, propose a folder next to it rather than inside it, and ask if
   unsure); and the template's answers you'll give,
   such as `project_name` and `description` (write a real description: it becomes the project's instructions).
4. **Wait for a clear yes.** Change the plan if they ask. Nothing is created before they agree.
5. **Create it:**
   `aiforge new <path> --template <id> --package <id> … --data project_name=<name> --data description=<text> --json`
6. **Report** from the result: where it is, the template and packages, whether it was committed, and any warnings.
   Tell them to open the new folder in their agent (or T3 Code) to start working, and that `AGENTS.md` is generated:
   their own instructions for the project go in `.apm/instructions/project.instructions.md`.

## In an existing project

- **Set up a repo that has no aiforge setup** (no `apm.yml`): agree on the template and packages as above, then
  `aiforge init . [--template <id>] [--package <id> …] --json`. The template only adds files that don't exist yet.
  Nothing is committed: show the changed files and let them review.
- **Add or remove packages:** `aiforge add <id> … --json`, `aiforge remove <id> … --json`.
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
