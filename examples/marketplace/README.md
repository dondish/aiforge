# The org marketplace

A Claude Code plugin marketplace (`.claude-plugin/marketplace.json`). aiforge installs its plugins into projects for
Claude Code and opencode with APM; Claude Code users can also add it directly (`/plugin marketplace add`).

- **Releasing:** tag the repo (`v1.4.0`) and set that tag as the marketplace's `ref` in the catalog. The tag is the
  version of every plugin here.
- **Give every plugin at least one skill.** APM writes a plugin with skills into the project as files for both
  harnesses. A plugin without skills can only be registered as a Claude Code plugin, which Claude Code loads only
  once the folder is trusted and which may not load in git worktrees (T3 Code). `release-checks` is an example.
- **Always-on instructions** (Claude Code plugins have none): put them in the plugin's `.apm/instructions/`. APM adds
  them to the project's `AGENTS.md`; Claude Code ignores the folder.
