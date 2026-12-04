# APM evaluation

Can [APM](https://github.com/microsoft/apm) (Microsoft's Agent Package Manager, MIT) be aiforge's package layer:
install org skills, agents, commands, instructions and MCP servers into projects for Claude Code and opencode (also
inside T3 Code), offline, from our GitLab, and keep them updated?

**Verdict: yes.** Tested 2026-12-04 with `apm-cli` 0.39.4 on Windows, against a local smart-HTTP git server standing in
for GitLab, with the internet blocked through a dead proxy.

## Setup tested

- Package repo `ai/org-basics` (APM layout): `.apm/skills/hello/SKILL.md`, `.apm/agents/reviewer.agent.md`,
  `.apm/prompts/review.prompt.md`, `.apm/instructions/style.instructions.md`, and an `apm.yml` declaring an HTTP MCP
  server with a `${ORGDOCS_TOKEN}` header. Tagged `v1.0.0`, later `v1.1.0`.
- Project `apm.yml`:

  ```yaml
  name: test-project
  version: 0.1.0
  targets: [claude, opencode]
  dependencies:
    apm:
      - git: https://gitlab.internal/ai/org-basics.git   # tested over http://127.0.0.1 with allow_insecure
        ref: v1.0.0
    mcp:
      - name: fetch
        registry: false
        transport: stdio
        command: uvx
        args: ["mcp-server-fetch"]
  ```

## Results

| Check | Result |
|---|---|
| Install from our own git host, internet blocked | Works, ~4 s. `apm install` then `apm compile`. |
| Claude Code files | `.claude/skills/hello/`, `.claude/agents/reviewer.md`, `.claude/commands/review.md`, `.mcp.json` (both servers), `CLAUDE.md` = `@AGENTS.md` |
| opencode files | `.agents/skills/hello/` (opencode reads `.agents/skills`), `.opencode/agents/`, `.opencode/commands/`, `opencode.json` `mcp` with `{env:ORGDOCS_TOKEN}`, `AGENTS.md` |
| Instructions | `apm compile` writes `AGENTS.md` (+ `CLAUDE.md` importing it). On the first install a `**` instruction also went to `.claude/rules/`; the next install retired it as a duplicate of `AGENTS.md`. |
| MCP server from a package | Configured for both harnesses; APM warns when a referenced variable isn't set. |
| Seeing updates | `apm outdated` lists newer tags from the git host. |
| Updating | Change `ref` in `apm.yml`, `apm install`: changed files rewritten, removed ones deleted from both harnesses ("3 stale files cleaned"), lock updated. (`apm update` re-resolves ranges/branches; it refused our plain-HTTP test host and has no flag for it: not an issue over HTTPS.) |
| Someone edited a generated file | Kept, not overwritten, with a message (move it aside, or `apm export-patch` to send the edit upstream). |
| Fresh clone (teammate, CI, T3 worktree) | Generated files are committed, so the harnesses work without running APM. `apm install --frozen` verifies them against the lock. **Needs LF line endings** (below). |
| Internet use | Package content only from the git URL given. Built-in: a daily APM version check (GitHub releases, 2 s timeout, fails silently; off with `PROXY_REGISTRY_ONLY=1`); the MCP registry only for registry-named MCP servers (we use inline ones); policy discovery from the remote's org (skipped when unknown, or `APM_POLICY_DISABLE=1`). No telemetry found in the source. |

## Things aiforge must do

1. **`.gitattributes` with `* text=auto eol=lf`.** Windows' `core.autocrlf=true` checks generated files out with
   CRLF; their hashes then don't match `apm.lock.yaml`, and a fresh clone's install fails with "no trustworthy local
   deployment baseline". With LF everywhere, a fresh clone verifies cleanly.
2. **Pin `targets: [claude, opencode]`** in every project's `apm.yml`: a new repo has no harness folders to detect and
   `apm install` would fail with "No harness detected".
3. **Package repos need a `group/repo` path** (GitLab's shape is fine); exact tags (`ref: v1.2.0`) for reproducible
   installs, a `#^1.2.0` range where projects should follow minor releases.
4. **Run `apm compile` after `apm install`** (install doesn't regenerate `AGENTS.md` / `CLAUDE.md`).
5. **Commit everything APM generates** except `apm_modules/` (APM adds it to `.gitignore`), so T3's per-thread
   worktrees have it.
6. **GitLab auth:** `GITLAB_HOST` / `APM_GITLAB_HOSTS` for our host, token in `GITLAB_APM_PAT` (read_repository), or
   git's credential helper.
7. **Installing APM offline:** a Python ≥ 3.11 package (`apm-cli`, many dependencies); ship it as a wheel bundle / uv
   tool in the offline package, or `irm`/`curl` installers pointed at a mirror (`APM_PYPI_INDEX_URL`).

## Still to check

- Inside Claude Code, opencode and T3 for real: skills listed, agents and commands usable, MCP servers started.
- opencode 2.x config: APM wrote the 1.x `mcp` layout (servers directly under `mcp`); the docs say it uses
  `mcp.servers` when that object already exists. Seed new projects' `opencode.json` with `{"mcp": {"servers": {}}}`
  if our opencode is 2.x.
- Over real HTTPS GitLab with a token, nested groups (`ai/packages/org-basics`), and `apm update` with a range.
- ~~Claude Code plugins / marketplaces~~: tested, see below.

## Claude Code plugins and marketplaces (tested offline, APM 0.39.4)

| Check | Result |
|---|---|
| Reads Claude Code's `.claude-plugin/marketplace.json` | Yes (also `marketplace.json`, `.github/plugin/marketplace.json`). A project's `apm.yml` can declare `marketplaces:` and depend on `{name, marketplace, version}`. |
| A marketplace dependency, for Claude Code | Registered as a Claude Code plugin: copied to `.agents/plugins/`, enabled in `.claude/settings.json`; needs the folder trusted first, and APM warns it may not load in git worktrees. opencode gets files. |
| `http://` marketplace | Refused ("Use HTTPS"); local folders and SSH work. |
| A plugin as a git dependency on its folder, `skills: ['*']` | Everything as files for both harnesses: skills, agents, commands, MCP servers (`.mcp.json`, `opencode.json`), hooks (`.claude/settings.json`). Works over `http://` with `allow_insecure`. This is what aiforge uses. |
| The same with a plugin that has no skills | `skills: ['*']` fails ("matched no available skills"); without it, a Claude Code plugin again. An `apm.yml` in the plugin doesn't change that. |
| `.apm/instructions/` inside a Claude Code plugin | Picked up: in `AGENTS.md` after `apm compile`. |
