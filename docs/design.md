# Design

## Who does what

| Piece | Owns | Tool |
|---|---|---|
| **Catalog** (a GitLab repo, `catalog.yml`) | Which templates and packages exist, their current versions, which packages a template recommends | — |
| **Template** (a GitLab repo per template) | The project's own files: README, `.gitignore`, `.gitattributes`, the project's instructions (`.apm/instructions/project.instructions.md`), the first `apm.yml` | Copier |
| **Packages** (a GitLab repo per package) | Org skills, agents, commands, instructions, MCP servers | APM |
| **aiforge CLI** | Reading the catalog; creating, extending and updating projects by driving Copier and APM; installing its skill | Python |
| **aiforge skill** | The conversation: what the project is for, which template and packages, then running the CLI | Claude Code, opencode, T3 Code |

A project's `AGENTS.md` and `CLAUDE.md` are generated (`apm compile`) from the packages' instructions plus the
project's own `.apm/instructions/`. People edit the latter, not `AGENTS.md`.

## Catalog

`catalog.yml` at the root of the catalog repo:

```yaml
version: 1
templates:
  - id: basic
    name: Basic project
    description: Any project. README, instructions, the org basics.
    git: https://gitlab.internal/ai/templates/basic.git
    ref: v1.0.0                     # the version new and updated projects get
    packages: [org-basics]          # recommended with this template
packages:
  - id: org-basics
    name: Org basics
    description: Org coding standards, the reviewer agent, the docs MCP server.
    git: https://gitlab.internal/ai/packages/org-basics.git
    ref: v1.1.0
    default: true                   # suggested for every project
```

Releasing a new version of a template or package = tagging it, then changing its `ref` here (a merge request on the
catalog repo). Projects pick it up on their next `aiforge update`.

## CLI

Configured by `AIFORGE_CATALOG` (the catalog's git URL, optionally `#ref`), or `catalog:` in
`~/.config/aiforge/config.yml`. The catalog is cloned into `~/.cache/aiforge` and refreshed on each use; when the
server can't be reached, the cached copy is used with a warning.

| Command | Does |
|---|---|
| `aiforge catalog [--json]` | Lists templates and packages |
| `aiforge new PATH --template ID [--package ID…] [--data KEY=VALUE…]` | Copier copy (at the catalog's ref) → `apm.yml` with the template's recommended, the default and the chosen packages → `apm install` + `apm compile` → `git init` and a first commit |
| `aiforge init [--template ID] [--package ID…]` | Same for an existing repo: the template only adds files that don't exist yet; nothing is committed |
| `aiforge add ID…` / `aiforge remove ID…` | Adds or removes packages, reinstalls, recompiles |
| `aiforge update [--dry-run]` | Template to the catalog's ref (`copier update`, a 3-way merge), packages to the catalog's refs, reinstall, recompile. Nothing is committed: a person or the CI job reviews and commits |
| `aiforge status [--json]` | Template and package versions against the catalog |
| `aiforge install-skill` | Copies the aiforge skill to `~/.claude/skills/` (Claude Code; opencode and T3 read it there too) |

Every command that changes a project prints what it changed; `--json` gives the skill a machine-readable result.

### Rules for generated projects

- Everything generated is committed, except `apm_modules/` (T3 Code runs threads in worktrees, which only have
  committed files).
- `.gitattributes`: `* text=auto eol=lf`, or APM's hashes break on Windows checkouts.
- `apm.yml` has `targets: [claude, opencode]`.
- The template lists `apm.yml` in `_skip_if_exists`: after creation, aiforge and APM own it, and `copier update`
  leaves it alone.

## The skill

One skill, `aiforge`, for starting a project and for adding or updating the org setup in the current one:

1. Read the catalog (`aiforge catalog --json`).
2. Ask what the project is for, until a template and packages are clear; propose them, with why.
3. Show exactly what will be created (path, template, packages, answers) and wait for a yes.
4. Run `aiforge new` / `init` / `add` / `update`, and report what changed.

## Later

- Creating the GitLab project and pushing (`glab`, with the person's own token).
- A CI template that runs `aiforge update` on a schedule and opens a merge request.
- A server with the catalog as JSON and a web page, if reading from GitLab isn't enough.
- Offline install bundle: aiforge, Copier and APM as wheels for `uv`/`pip`.
