# Copilot CLI plugins: design

Status: proposed. Tracks issue #319. The pages below were read on 2026-12-14, from
[github/docs](https://github.com/github/docs) at `cdd66a4` and
[agentplugins/agent-plugins-spec](https://github.com/agentplugins/agent-plugins-spec) at
`a22c493`.

## Problem

The `copilot` host's location rules accept only project roots: `host.copilot.not-in-root`
takes `**/.github/skills/*/SKILL.md`, `**/.agents/skills/*/SKILL.md` and
`**/.claude/skills/*/SKILL.md`, and `host.copilot.agent-not-in-root` takes
`**/.github/agents/**` and `**/.claude/agents/**`. A Copilot CLI plugin installed from a
marketplace keeps its skills in `skills/<name>/SKILL.md` and its agents in
`agents/<name>.agent.md`, so linting it, or the marketplace repository it came from, warns
about every skill and agent that Copilot CLI loads. The only way out today is a hand-written
`host-roots` entry for each layout.

Only Claude Code plugins are modelled: `plugin-roots` and `plugin-skills: true` in the
`in-root` check, the `{claude-plugin: agents}` kind item and `skip-in-plugin`, all backed by
`engine.Plugins`, which knows one manifest location (`.claude-plugin/plugin.json`) and one
marketplace file (`.claude-plugin/marketplace.json`).

## Sources

A rule rests only on a public page. What the closed CLI does beyond its docs, as seen from its
binary or the prompts it sends, is not used: where the pages are silent, this note says "not
documented".

- GitHub Docs, under CC BY 4.0:
  - [GitHub Copilot CLI plugin reference](https://docs.github.com/en/copilot/reference/copilot-cli-reference/cli-plugin-reference)
    (the reference), sections "`plugin.json`", "`marketplace.json`", "File locations" and
    "Loading order and precedence".
  - [Creating a plugin for GitHub Copilot CLI](https://docs.github.com/en/copilot/how-tos/copilot-cli/customize-copilot/plugins-creating)
    (the how-to).
  - [Plugins for GitHub Copilot](https://docs.github.com/en/copilot/concepts/customizations/plugins)
    and [Plugin and marketplace reference](https://docs.github.com/en/copilot/reference/plugin-and-marketplace-reference)
    (the overviews).
  - [GitHub Copilot CLI command reference](https://docs.github.com/en/copilot/reference/copilot-cli-reference/cli-command-reference),
    "Skill locations" and "Custom agent locations".
- The [Agent Plugins specification](https://github.com/agentplugins/agent-plugins-spec)
  [1.0.0](https://github.com/agentplugins/agent-plugins-spec/blob/a22c4937fb463d79e4a9d361580aa56d2116a631/spec/1.0.0.md)
  and [1.1.0](https://github.com/agentplugins/agent-plugins-spec/blob/a22c4937fb463d79e4a9d361580aa56d2116a631/spec/1.1.0.md),
  which the reference links for `$schema` plugins. Its text is under CC BY 4.0, its schemas
  under Apache-2.0.

## What the docs say

### Two manifest formats

The reference, "`plugin.json`": "Copilot CLI supports both the legacy plugin manifest and the
Agent Plugins manifest. Copilot CLI recognizes the canonical `$schema` values for Agent Plugins
(Open Plugin Spec) v1.0.0 (`https://agent-plugins.org/schemas/1.0.0/plugin.schema.json`) and
v1.1.0 (`https://agent-plugins.org/schemas/1.1.0/plugin.schema.json`), opting a plugin into
Agent Plugins semantics. A manifest without one of these exact values uses the legacy format and
loads as before. If a plugin declares an Agent Plugins version that Copilot CLI doesn't support,
the CLI rejects the plugin instead of silently falling back to legacy mode. A rejected plugin
contributes no hooks, LSP servers, MCP servers, skills, commands, agents, rules, or extension
directories."

### Where the manifest is

The reference, "File locations", row "Plugin manifest": "Agent Plugins (v1.0.0 or v1.1.0):
`plugin.json` at the plugin root. A root manifest targeting Agent Plugins takes precedence over
`.plugin/plugin.json` and `.claude-plugin/plugin.json` per spec §5.1. Legacy plugins:
`.plugin/plugin.json`, `plugin.json`, `.github/plugin/plugin.json`, or
`.claude-plugin/plugin.json` (checked in this order)."

"`plugin.json`": "All plugins consist of a plugin directory containing a manifest file named
`plugin.json`."

### Legacy manifests

The reference, "Legacy manifest fields": the required field is `name`, "Kebab-case plugin name
(letters, numbers, and hyphens only). Maximum 64 characters." The component path fields "tell
the CLI where to find your plugin's components. All are optional. The CLI uses default
conventions if omitted.":

| Field | Type | Default | Description |
|---|---|---|---|
| `agents` | string \| string[] | `agents/` | "Path(s) to agent directories (`.agent.md` files)." |
| `skills` | string \| string[] | `skills/` | "Path(s) to skill directories (`SKILL.md` files)." |

The how-to's legacy example lists `"agents": "agents/"` and `"skills": ["skills/",
"extra-skills/"]`: paths from the plugin root, without `./`. Its steps: "Add an agent by
creating a `NAME.agent.md` file in an `agents` subdirectory", and "Add a skill by creating a
`skills/NAME` subdirectory of your plugin directory ... Then, within this subdirectory, create a
`SKILL.md` file".

"File locations", row "Agents": "Legacy plugins: `agents/` (default, overridable in
manifest)." Row "Skills": "... Legacy plugins: `skills/` (default, overridable in manifest),
falling back to a root `SKILL.md` when no `skills/` directory exists."

### Agent Plugins manifests

The reference, "Agent Plugins 1.0 manifest fields": the schema is closed; `$schema` and `name`
are required; "Unknown top-level fields are reported and ignored. Component path fields such as
`agents`, `skills`, `hooks`, `mcpServers`, and `lspServers` are not Agent Plugins 1.0 manifest
fields." A name must "Contain between 1 and 64 characters", "Contain only lowercase ASCII
letters, digits, hyphens, and periods", "Start and end with an alphanumeric character" and "Not
contain `--` or `..`".

"Components": "Skills in immediate subdirectories of `skills/` that contain a `SKILL.md` file.
... These locations are fixed and cannot be configured in `plugin.json`. Skills load only from
`skills/`—there is no root `SKILL.md` fallback". Copilot CLI reads custom agents from
`com.github.copilot/agents/`; the how-to: "In an Agent Plugins 1.0 plugin, create the file in
`com.github.copilot/agents/`."

The specification adds what makes a manifest fatal. 1.0.0 §5.2: "Any schema violation other
than an unknown top-level field or a non-object `extensions` field is fatal: the client MUST
reject the plugin and MUST NOT discover or execute any of its components." 1.1.0 §5.2 drops the
`extensions` exception and adds `displayName`, `privacyPolicyUrl` and `termsOfServiceUrl`
(strings). Both, §5.4: "The `author` object MAY contain only the `name`, `email`, and `url`
fields, each with a string value." §7.1: "Each immediate child directory containing a path
named exactly `SKILL.md` that resolves to a regular file is treated as one skill. Clients MUST
NOT recursively search deeper descendants". §4.1: "clients MUST reject package paths that
resolve outside" the plugin root.

### Marketplaces and installed plugins

The reference, "File locations", row "Marketplace manifest": "`marketplace.json`,
`.plugin/marketplace.json`, `.github/plugin/marketplace.json`, or
`.claude-plugin/marketplace.json` (checked in this order)". Row "Installed plugins":
"`~/.copilot/installed-plugins/MARKETPLACE/PLUGIN-NAME` (installed via a marketplace) and
`~/.copilot/installed-plugins/_direct/SOURCE-ID/` (installed directly)".

"`marketplace.json`": an entry's `source` is "the path to the plugin's directory, relative to the
root of the repository. It is not necessary to use `./` at the start of the path." An entry may
also list `agents` and `skills` ("Path(s) to agent directories", "Path(s) to skill
directories"), and `strict`: "When `true` (the default), plugins must conform to the full schema
and validation rules. When `false`, relaxed validation is used, allowing more flexibility". The
top-level `metadata` is "`{ description?, version?, pluginRoot? }`", with no more said about
`pluginRoot`.

The command reference lists "Plugin directories" among the skill locations and
"`<plugin>/agents/`" among the agent locations.

## Model

One plugin concept, with a plugin format per host. A plugin is a folder of the lint root that a
host loads as one package. Its format says:

1. which manifest files make a folder a plugin, and in which order the host checks them;
2. which of those manifests the host installs;
3. which marketplace files add plugins;
4. for a manifest, the folders whose own `SKILL.md` loads and the folders whose subfolders'
   `SKILL.md` loads;
5. for a manifest, the agent files it loads.

`engine.Plugins` keeps its walk and its caches (each folder looked at once, each manifest read
once per run) and takes a format. The Claude Code format is today's behaviour, unchanged. The
Copilot CLI format is new:

| | Legacy plugin | Agent Plugins plugin |
|---|---|---|
| Manifest | The first of `.plugin/plugin.json`, `plugin.json`, `.github/plugin/plugin.json`, `.claude-plugin/plugin.json` that is a regular file inside the root | A root `plugin.json` whose `$schema` is the 1.0.0 or 1.1.0 identifier; it comes before the others |
| Installed when | It is a JSON object whose `name` is a string of letters, digits and hyphens, 1 to 64 long | It passes the specification's manifest rules for its version |
| Skills | `<path>/*/SKILL.md` for each path of `skills`, else `skills/*/SKILL.md` | `skills/*/SKILL.md` |
| Root `SKILL.md` | Loads when there is no `skills` key and no `skills/` folder | Never |
| Agents | `<path>/*.agent.md` for each path of `agents`, else `agents/*.agent.md` | `com.github.copilot/agents/*.agent.md` |
| Marketplaces | Not read (see open question 1) | Not read |

A legacy component path is a string from the plugin root, with or without `./` and a trailing
`/`. It is normalized; one that is absolute, has a `..` name or a backslash, or resolves outside
the plugin through a link, is dropped, as is every `SKILL.md` or agent that resolves outside it.

The profile names the format in the `in-root` check: `plugin-skills: copilot` on
`host.copilot.not-in-root` accepts a `SKILL.md` that a Copilot CLI plugin loads, and the new
`plugin-agents: copilot` on `host.copilot.agent-not-in-root` accepts an agent it loads.
`plugin-skills: true` keeps meaning the Claude Code format, so user profiles that set it keep
working; the shipped `claude-code` profile may spell it `claude-code`. `{claude-plugin:
agents}` and `skip-in-plugin` stay Claude Code only: Copilot CLI documents no other rules for a
plugin's agents, so they get the `agent` kind's rules as any other agent.

A plugin inside the lint root is taken as installed, as a Claude Code plugin is: the tool cannot
tell what the user installed. No path pattern such as `installed-plugins/*/*/skills/*/SKILL.md`
is added: a plugin is recognised by its manifest, which an installed plugin keeps, and a pattern
would also accept a folder whose manifest Copilot CLI refuses.

A `host-roots` entry is matched before any plugin is looked at, so a config that lists a
plugin's folders by hand keeps working; it becomes redundant for documented layouts.

The rules only stop warning where a page says Copilot CLI loads the file. Where the pages are
silent, a skill or agent keeps the warning it gets in 0.12.1. Fingerprints do not change: an
`in-root` finding hashes a fixed anchor, not its message.

## Open questions

Each is a behaviour the docs leave open. The chosen option keeps the 0.12.1 warning for that
case; the other options would need a page, or a decision to follow observed behaviour.

1. **Marketplace entries.** How an entry's `skills` and `agents` combine with the plugin's own
   manifest, what `strict` changes, what `metadata.pluginRoot` does, and whether a source
   folder without any `plugin.json` installs, are not documented. Options: (a) marketplaces
   are not read, so only a plugin's own manifest counts (chosen); (b) read them as Claude Code
   does (entry appended to `plugin.json`); (c) the entry replaces `plugin.json`'s paths.
2. **A listed skill path that holds `SKILL.md` itself.** "Path(s) to skill directories" is read
   as folders of skill folders, as the default `skills/` is. Options: (a) only
   `<path>/*/SKILL.md` (chosen); (b) also `<path>/SKILL.md`, as Claude Code documents.
3. **Root `SKILL.md` with a `skills` key.** The fallback applies "when no `skills/` directory
   exists"; with a `skills` key that names other folders, not documented. Options: (a) no
   fallback when the key is present (chosen); (b) fallback whenever `skills/` is missing.
4. **Agents below the agents folder, and plain `.md` files.** The reference documents
   subfolders and `.md` for user and project agents, but says only "`.agent.md` files" for a
   plugin. Options: (a) only `<path>/*.agent.md` (chosen); (b) every `.agent.md` and `.md`
   below, as for project agents.
5. **An invalid first manifest.** "checked in this order" does not say whether the CLI goes on
   to the next location when the first file is not a valid manifest. Options: (a) the first
   file that exists decides (chosen); (b) the first valid one.
6. **A legacy name outside "letters, numbers, and hyphens", or over 64 characters.** Whether
   the CLI refuses the plugin is not documented. Options: (a) not a plugin (chosen); (b) a
   plugin whenever `name` is a non-empty string.
7. **A `$schema` for an unsupported Agent Plugins version.** "A manifest without one of these
   exact values uses the legacy format", but "If a plugin declares an Agent Plugins version
   that Copilot CLI doesn't support, the CLI rejects the plugin". Options: (a) a `$schema`
   under `https://agent-plugins.org/schemas/` that is not one of the two is rejected (chosen);
   (b) it is legacy.
8. **The Agent Plugins `$schema` in a legacy location** such as `.github/plugin/plugin.json`.
   Agent Plugins "requires the manifest at the plugin root". Options: (a) not a plugin
   (chosen); (b) a legacy plugin.
9. **A legacy path that leaves the plugin**, absolute, with `..`, or through a link. Options:
   (a) dropped (chosen), as the Agent Plugins specification and Claude Code require; (b)
   followed.
10. **A legacy `skills` or `agents` value of another type**, such as a number. Options: (a) it
    loads nothing (chosen); (b) the default folder loads.

## Not covered

- **Manifest checks.** The reference gives the legacy field table and the specification a
  schema, so `plugin.json` could get rules of its own (a missing or malformed `name`, an
  Agent Plugins field of the wrong type, which the CLI rejects). skillchecker has no kind for
  JSON files, and `plugin.json` is a common name outside plugins, so which files to check needs
  its own design. Tracked in #320.
- Hooks, MCP and LSP servers, commands, rules and extensions of a plugin.
- Plugins outside the lint root: those in `~/.copilot/installed-plugins` when a project is
  linted, `--plugin-dir`, `enabledPlugins` and marketplaces in `.github/copilot/settings.json`
  or user settings.
- Precedence: a plugin skill or agent with the name or ID of a project one "is silently
  ignored" (the reference, "Loading order and precedence"); no rule reports the shadowing.
- Whether a plugin is enabled, disabled, or blocked by policy.
- VS Code agent plugins: the `vscode` host documents its own format elsewhere.

## Delivery

1. This note.
2. The code, one pull request, test-first: the format split in `engine.Plugins`, the Copilot CLI
   format, `plugin-skills: copilot` and `plugin-agents: copilot` in the profile and meta schema,
   the README (`in-root`, the plugin model, Limitations) and CHANGELOG \[Unreleased\]
   "Upgrading from 0.12.1".
