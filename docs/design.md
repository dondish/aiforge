# Design

## Who does what

| Piece | Owns | Tool |
|---|---|---|
| **Catalog** (a GitLab repo, `catalog.yml`) | Which templates and marketplaces exist and the version (tag) of each, which plugins a template recommends, the default plugins | — |
| **Template** (a GitLab repo per template) | The project's own files: README, `.gitignore`, `.gitattributes`, the project's instructions (`.apm/instructions/project.instructions.md`), the first `apm.yml` | Copier |
| **Marketplace** (a GitLab repo per marketplace) | A Claude Code plugin marketplace (`.claude-plugin/marketplace.json`): plugins with skills, agents, commands, hooks, MCP servers, and APM instructions | APM installs them |
| **aiforge CLI** | Reading the catalog and marketplaces; creating, extending and updating projects by driving Copier and APM; installing its skill | Python |
| **aiforge skill** | The conversation: what the project is for, which template and plugins, then running the CLI | Claude Code, opencode, T3 Code |

A project's `AGENTS.md` and `CLAUDE.md` are generated (`apm compile`) from the plugins' instructions plus the
project's own `.apm/instructions/`. People edit the latter, not `AGENTS.md`.

## Catalog

`catalog.yml` at the root of the catalog repo:

```yaml
version: 1
marketplaces:
  - id: org
    description: The org's plugins.
    git: https://gitlab.internal/ai/marketplace.git
    ref: v1.4.0                     # the tag projects use: the version of every plugin in it
templates:
  - id: basic
    name: Basic project
    description: Any project. README, instructions, the org basics.
    git: https://gitlab.internal/ai/templates/basic.git
    ref: v1.0.0
    plugins: [org-basics@org]       # recommended with this template
defaults: [org-basics@org]          # suggested for every project
```

The plugins aren't listed here: aiforge reads each marketplace's `marketplace.json` at the catalog's tag. Plugins are
named `plugin@marketplace`, as in Claude Code.

Releasing = tagging the template or marketplace repo, then changing its `ref` here (a merge request on the catalog
repo). Projects pick it up on their next `aiforge update`.

## Marketplaces

A marketplace is a Claude Code marketplace repo, so Claude Code users can also add it directly. aiforge supports:

- **Plugins in the marketplace repo** (`"source": "./plugins/x"`, or a name under `metadata.pluginRoot`): installed
  from the marketplace repo at the marketplace's tag.
- **Plugins in their own repos** (`url`, `git-subdir` or `github` sources): installed from that repo at the `sha` or
  `ref` the entry gives. An entry without one is skipped with a warning: its version wouldn't be fixed.
- Other sources (npm and so on) are skipped with a warning.

### Claude Code's own marketplaces

aiforge also offers the plugins of the marketplaces Claude Code has on the machine
(`~/.claude/plugins/known_marketplaces.json`, `CLAUDE_CONFIG_DIR` respected), marked `local`. Turn it off with
`local_marketplaces: false` in `~/.config/aiforge/config.yml` or `AIFORGE_LOCAL_MARKETPLACES=0`.

- **Where from:** the marketplace's git repo and the commit Claude Code downloaded: the folder's `origin` and `HEAD`
  when it's a git clone (a folder with uncommitted changes is refused), or the source's GitHub repo and `.gcs-sha`
  when Claude Code downloaded files. Plugins with their own git source work as for the catalog's marketplaces;
  anything that can't be installed from git is left out quietly.
- **Credentials** in a remote URL (`https://user:token@…`) are dropped before anything is written into a project.
- **A name clash** with a catalog marketplace: the catalog's wins.
- **Updates:** `aiforge status` and `update` follow the commit Claude Code has on the machine running them; on a
  machine without that marketplace, aiforge warns it can't update the plugin (it still installs: `apm.yml` has the git
  URL and commit).
- `aiforge catalog --search WORDS` finds plugins across all of them; `--no-local` lists only the catalog's.

### How a plugin gets into a project

aiforge adds it to `apm.yml` as a git dependency on its folder, with every skill selected:

```yaml
- git: https://gitlab.internal/ai/marketplace.git
  path: plugins/data-tools
  ref: v1.4.0
  skills: ['*']
```

Selecting the skills makes APM write the plugin's files into the project for both harnesses: skills, agents and
commands to `.claude/`, `.agents/` and `.opencode/`, MCP servers to `.mcp.json` and `opencode.json`, hooks to
`.claude/settings.json`, and its `.apm/instructions/` to `AGENTS.md`. All of it is committed, so a fresh clone or a T3
Code worktree has it.

Not APM's own marketplace dependencies (`{name: x, marketplace: org}`): with those, APM registers each plugin as a
Claude Code plugin (a `.agents/plugins/` marketplace enabled in `.claude/settings.json`), which Claude Code loads only
once the folder is trusted, and which APM warns may not load in git worktrees, which is how T3 Code runs threads.
APM also refuses `http://` marketplaces.

**A plugin without skills** can't be selected that way, so APM registers it as a Claude Code plugin (opencode still
gets its agents and commands as files). aiforge warns when it adds one. Rule for the org marketplace: every plugin has
at least one skill.

**Always-on instructions:** Claude Code plugins have none; a plugin can carry `.apm/instructions/*.instructions.md`,
which APM adds to `AGENTS.md` and Claude Code ignores.

## CLI

Configured by `AIFORGE_CATALOG` (the catalog's git URL, optionally `#ref`), or `catalog:` in
`~/.config/aiforge/config.yml`. The catalog is cloned into `~/.cache/aiforge` and refreshed on each use; when the
server can't be reached, the cached copy is used with a warning. Marketplaces are fetched at their tag once and kept.

| Command | Does |
|---|---|
| `aiforge catalog [--search WORDS] [--no-local] [--json]` | Lists templates, marketplaces and their plugins, including Claude Code's own marketplaces on this machine |
| `aiforge new PATH --template ID [--plugin P@M…] [--data KEY=VALUE…]` | Copier copy (at the catalog's ref) → `apm.yml` with the template's recommended, the default and the chosen plugins → `apm install` + `apm compile` → its own `git init` and a first commit |
| `aiforge init [--template ID] [--plugin P@M…]` | Same for an existing repo: the template only adds files that don't exist yet; nothing is committed |
| `aiforge add P@M…` / `aiforge remove P@M…` | Adds or removes plugins, reinstalls, recompiles (the name alone works when one marketplace has it) |
| `aiforge update [--dry-run]` | Template to the catalog's ref (`copier update`, a 3-way merge), plugins to their marketplace's tag, reinstall, recompile. Nothing is committed: a person or the CI job reviews and commits |
| `aiforge status [--json]` | Template and plugin versions against the catalog |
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
2. Ask what the project is for, until a template and plugins are clear; propose them, with why.
3. Show exactly what will be created (path, template, plugins, answers) and wait for a yes.
4. Run `aiforge new` / `init` / `add` / `update`, and report what changed.

## Later

- Creating the GitLab project and pushing (`glab`, with the person's own token).
- A CI template that runs `aiforge update` on a schedule and opens a merge request.
- A CI check for the marketplace repo: every plugin has a skill, `marketplace.json` is valid, external sources are
  pinned.
- A server with the catalog as JSON and a web page, if reading from GitLab isn't enough.
- Offline install bundle: aiforge, Copier and APM as wheels for `uv`/`pip`.
