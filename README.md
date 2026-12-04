# aiforge

Starts and maintains AI-ready projects for the org: one conversation with your agent sets up a project with the
org's templates, skills, agents, commands, instructions, MCP servers and plugins, for Claude Code and opencode
(also inside T3 Code), offline, from our GitLab.

Status: first version of the CLI and skill, tested against a local git server. See [docs/design.md](docs/design.md)
and [docs/apm-evaluation.md](docs/apm-evaluation.md).

## Use

```bash
uv tool install .                      # aiforge, with its pinned Copier and APM
export AIFORGE_CATALOG=https://gitlab.internal/ai/catalog.git
aiforge install-skill                  # the `aiforge` skill, for Claude Code, opencode and T3 Code
```

Then ask your agent to start a project ("I want to start a project that…"): the skill asks what it's for, proposes a
template and packages, and creates it once you agree. Or directly:

```bash
aiforge catalog
aiforge new ../sales-report --template basic --package data-tools --data "description=Analyses monthly sales."
aiforge status                         # in a project: versions against the catalog (exit 3: updates available)
aiforge update --dry-run && aiforge update
aiforge add data-tools / aiforge remove data-tools
aiforge init . --template basic        # an existing repo
```

`examples/` has a template, two packages and a catalog; the tests publish them to a local git server.

## Develop

```bash
uv sync
uv run pytest
```

## Pieces

- **Catalog:** a GitLab repo listing project templates and agent packages.
- **Templates:** [Copier](https://copier.readthedocs.io/) templates (questions with defaults; `copier update` brings
  template changes into existing projects).
- **Agent packages:** [APM](https://github.com/microsoft/apm) packages in GitLab repos, installed into each project
  for both harnesses and pinned in `apm.lock.yaml`.
- **The `new-project` skill:** talks with the person first, proposes a template and packages from the catalog, and
  once they agree creates the project (and its GitLab repo). Run inside an existing repo, it adds or updates the setup.
- **Keeping projects current:** a scheduled CI job runs the template and package updates and opens a merge request.
- **Server (optional):** serves the catalog and a skills index; not needed while the skill can read the catalog from
  GitLab.

## Rules every generated project follows

- Everything generated is committed (T3 Code runs each thread in a git worktree, which only has committed files).
- `.gitattributes` with `* text=auto eol=lf`.
- `apm.yml` pins `targets: [claude, opencode]`.
