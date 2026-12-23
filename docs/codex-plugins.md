# Codex plugins: design

Status: implemented in the `codex` host profile
([`profile.yaml`](../src/skillchecker/data/hosts/codex/profile.yaml)) and `engine.Plugins`, as
the plugin format `codex`; the manifest checks of issue #359 in the profile's
`codex-plugin-manifest` kind and
[`plugin-manifest.schema.json`](../src/skillchecker/data/hosts/codex/plugin-manifest.schema.json).
Tracks issue #349. The OpenAI pages below were read on 2026-12-15, and the submission page's
field tables again on 2026-12-16; they carry no version, so each quote is given in full. The
Codex source lines are at the tag `rust-v0.166.0`, the version the profile pins.

## Problem

`host.codex.not-in-root` takes only the project roots `.agents/skills` and `.codex/skills`. A
Codex plugin keeps its skills in its own folder, such as `skills/<name>/SKILL.md` next to
`.codex-plugin/plugin.json`, so linting a plugin, or the repository that publishes it, warns
about every skill Codex loads from it. A file that fails a host's `in-root` rule gets no other
finding from that host, so none of the other `codex` rules check these skills. In 12 public
repositories linted with all six hosts, these were 201 findings in two of them
(obra/superpowers, 15 skills; wshobson/agents, 186 skills in 53 plugins), all of them false.

The `claude-code` and `copilot` hosts accept their plugins' skills through one model,
`engine.Plugins`, with a plugin format per host ([Copilot CLI plugins](copilot-plugins.md)).
Codex gets a format of its own in the same model.

## Sources

A rule rests on a public OpenAI page. The Codex source, which is open, is quoted where it agrees
with a page, and in the open questions where a page is silent; a behaviour seen only in the
source becomes no rule.

- [Package your plugin](https://developers.openai.com/plugins/build/plugins) (the packaging
  page), sections "Plugin creator output", "Create a plugin manually", "Marketplace metadata",
  "How local marketplaces work", "Plugin structure" and "Path rules".
- [Submit plugins](https://developers.openai.com/plugins/deploy/submission) (the submission
  page), sections "Codex format" and "Manifest fields".
- [Build skills](https://developers.openai.com/plugins/build/skills), "Package the skill".
- [Plugins](https://developers.openai.com/codex/plugins) (the overview).
- The Agent Plugins specification
  [1.0.0](https://github.com/agentplugins/agent-plugins-spec/blob/a22c4937fb463d79e4a9d361580aa56d2116a631/spec/1.0.0.md),
  whose `$schema` the packaging page asks a portable manifest to declare.

## What the docs say

### Two manifests

The packaging page: "For a portable Agent Plugins package, add `plugin.json` at the plugin root
and declare the Agent Plugins schema." "Existing `.codex-plugin/plugin.json` files remain
supported as a compatibility fallback." Under "Plugin structure": "A portable plugin has a
`plugin.json` manifest at its root. [...] A separate `.codex-plugin/plugin.json` is optional and
serves as a compatibility fallback when that object is absent", the object being
`extensions.com.openai`, and "When you add a Codex overlay, keep only its `plugin.json` inside
`.codex-plugin/`". Under "Plugin creator output": "Only `.codex-plugin/plugin.json` is always
created. [...] It also declares `skills: "./skills/"`; add your skill folders there before
testing a skills-based plugin." The page's portable examples declare
`"$schema": "https://agent-plugins.org/schemas/1.0.0/plugin.schema.json"`, and the submission
page's field table: "`$schema` | Required for Agent Plugins; omit for Codex | Required for the
portable format: https://agent-plugins.org/schemas/1.0.0/plugin.schema.json. Omit it from a
standalone Codex compatibility manifest."

"The root `plugin.json` is the portable entry point. OpenAI also accepts legacy and
Claude-compatible manifests, but new packages should use this format." The page puts a legacy
package's manifest at `.codex-plugin/plugin.json` ("Legacy packages can declare `hooks`
directly in `.codex-plugin/plugin.json`"), but no page says where a Claude-compatible one is
(open question 3).

### Where skills load from

A portable plugin, the packaging page: "Portable packages discover skills from the root
`skills/` directory, so the manifest doesn't need a `skills` field", and "Add a skill under
`skills/<skill-name>/SKILL.md`." The submission page: "Portable packages always discover skills
in `skills/` and MCP servers in `mcp.json`." It goes on that a `skills` or `mcpServers`
declaration in the inline extension or the compatibility overlay cannot replace, disable or add
to those components: "Those declarations apply only to packages without a recognized portable
root manifest."

A compatibility manifest, the submission page's field table: "`skills` | For Codex packages
with skills | Codex only: a relative directory path or array of paths containing skills, such as
`"./skills/"`." The packaging page, "Path rules": "Keep paths in `extensions.com.openai` or a
compatibility manifest relative to the plugin root and start them with `./`." Build skills:
"Each skill lives in its own directory and requires a `SKILL.md` file", and "Point the plugin
manifest at the skills directory" with `"skills": "./skills/"`.

The Codex source agrees: a plugin's skill roots are its manifest's `skills` paths, else
`skills/`
([`loader.rs#L1113-L1141`](https://github.com/openai/codex/blob/rust-v0.166.0/codex-rs/core-plugins/src/loader.rs#L1113-L1141)),
and they are added to the host's skill roots
([`host_roots.rs#L88-L93`](https://github.com/openai/codex/blob/rust-v0.166.0/codex-rs/ext/skills/src/host_roots.rs#L88-L93));
a `skills` path that does not start with `./`, is `./` itself, or has a `..` name is ignored,
by a check of its text, not of where a link leads
([`manifest.rs#L607-L658`](https://github.com/openai/codex/blob/rust-v0.166.0/codex-rs/core-plugins/src/manifest.rs#L607-L658)).

### The manifest

The submission page, "`name` | Required | Required stable identifier, at most 64 characters."
`version`, `description`, `author` and `interface` are "Required for Codex", and `$schema` is to
be omitted from "a standalone Codex compatibility manifest". The table "distinguishes
package-format requirements from submission requirements", but it sits on the submission page,
and no page says what Codex does when it loads a manifest that breaks one of them, or one that
is not JSON (open question 4). Build skills, "Package the skill", shows a compatibility manifest
with `name`, `version`, `description`, `skills` and `apps` only. For a portable manifest, the
specification, section 5.2: "Any schema violation other than an unknown top-level field or a
non-object `extensions` field is fatal: the client MUST reject the plugin and MUST NOT discover
or execute any of its components."

### Marketplaces and installed plugins

The packaging page, "How local marketplaces work": marketplace files are read from
"`$REPO_ROOT/.agents/plugins/marketplace.json`", "`$REPO_ROOT/.claude-plugin/marketplace.json`"
and "`~/.agents/plugins/marketplace.json`", and "ChatGPT installs plugins into
`~/.codex/plugins/cache/$MARKETPLACE_NAME/$PLUGIN_NAME/$VERSION/`. [...] ChatGPT loads the
installed copy from that cache path rather than directly from the marketplace entry." A local
entry points `source.path`, or a plain string `source`, at a plugin folder. Under "Create and
test a plugin locally with an MCP server": "The plugin still needs a local folder and manifest".
The overview: "In Codex CLI, enter `/plugins` to open the plugin browser. Install a plugin from a
configured marketplace, then start a new session before using its bundled skills or tools."

## Model

The plugin format `codex` in `engine.PLUGIN_FORMATS`, beside `claude-code` and `copilot`:

| | Compatibility plugin | Portable plugin |
|---|---|---|
| Manifest | `.codex-plugin/plugin.json`, when the root `plugin.json` does not target Agent Plugins | A root `plugin.json` whose `$schema` targets Agent Plugins; it comes first |
| Installed when | It is a JSON object that breaks neither the `schema` nor the `name` rule of [Manifest checks](#manifest-checks): without `$schema`, with a string `name` of 1 to 64 characters, whatever its listing and review metadata (open question 4), and resolves inside the plugin | Its `$schema` is the 1.0.0 identifier and it passes the specification's 1.0.0 manifest rules |
| Skills | `<path>/<name>/SKILL.md` for each path of `skills`, a string or a list of strings, that starts with `./` and names a folder inside the plugin | `skills/<name>/SKILL.md`; a `skills` key, in either manifest, adds nothing |
| Without a `skills` key | No skill (open question 1) | As above |
| A skill folder whose name starts with `.` | Not loaded (open question 5) | Not loaded |
| Marketplaces | Not read (open question 2) | Not read |

A plugin inside the lint root is taken as installed, as for the other formats: the tool cannot
tell what the user installed, and an installed copy in the cache keeps its manifest. A folder is
recognised by its manifest only, so a marketplace entry adds no plugin. As for Copilot CLI, the
root `plugin.json` decides first: one that cannot be read as JSON, or that targets an Agent
Plugins version other than 1.0.0, is no plugin, and no `.codex-plugin/plugin.json` stands in for
it (open question 6). A manifest that repeats a key is read as one that cannot be read as JSON
(open question 7). A `skills` path is normalized; one that is `./` itself, starts with
`.//`, has a `..` name or a backslash, names a drive after `./` (`./C:skills`, which is no path
from the plugin root on Windows), or resolves outside the plugin through a link, lists
nothing, and so does a
`skills` value that is neither a string nor a list of strings, a list with one non-string item
included: the field is "a relative directory path or array of paths", and the source ignores
any other value too
([`manifest.rs#L134-L140`](https://github.com/openai/codex/blob/rust-v0.166.0/codex-rs/core-plugins/src/manifest.rs#L134-L140)
and [`#L581-L605`](https://github.com/openai/codex/blob/rust-v0.166.0/codex-rs/core-plugins/src/manifest.rs#L581-L605)).
A `SKILL.md` that
resolves outside its plugin, or reaches it through a folder that does, does not load. The
folder `.codex-plugin/` holds a `plugin.json` at its own root, but is part of the plugin above
it, not a plugin of its own.

The portable manifest's install check is the one the `copilot` host makes of an Agent Plugins
1.0.0 manifest (the `host.copilot.plugin-manifest-rejected` rules of
[`plugin-manifest.schema.json`](../src/skillchecker/data/hosts/copilot/plugin-manifest.schema.json)):
both carry out the specification's section 5.2, so one schema holds it.

The profile names the format in the `in-root` check: `plugin-skills: codex` on
`host.codex.not-in-root`. A skill a Codex plugin loads gets no location finding and is checked
by the other `codex` rules, as a skill in `.agents/skills` is. A `host-roots` entry is matched
before any plugin is looked at, so a config that lists a plugin's folders by hand keeps working.
The finding's fingerprint does not change: an `in-root` finding hashes a fixed anchor, not its
message.

The rules stop warning only where a page says Codex loads the file. Where the pages are silent,
a skill keeps the warning it gets in 0.15.0, with one exception: a compatibility manifest's
listing and review metadata does not decide whether its skills load (open question 4).

## Manifest checks

Issue #359. The source is the submission page's "Manifest fields", read on 2026-12-16: "The
requirement column distinguishes package-format requirements from submission requirements.
Review details are optional in the ZIP; required materials must be present before submitting."

**Which file.** The `codex-plugin-manifest` kind, `{codex-plugin: manifest}`, is the one file
per plugin folder that the model above reads as its manifest: a root `plugin.json` that targets
Agent Plugins or cannot be read as JSON, else `.codex-plugin/plugin.json`. The field rules
check a `.codex-plugin/plugin.json` only (the profile's `codex-compatibility-manifest` entry);
any other file of the kind, such as a root `plugin.json`, gets only the `json` and
`duplicate-key` rules (question 7). A
compatibility manifest beside a portable one gets no finding, though OpenAI reads its settings
when the portable one has no `extensions.com.openai` ("If it is absent, OpenAI reads those
settings from `.codex-plugin/plugin.json`"): Codex does not read it as the plugin's manifest.
Nor does one whose `$schema` targets Agent Plugins, which the model reads as an Agent Plugins
manifest outside the plugin root, as for Copilot CLI: its plugin loads no skill, as before, and
the `schema` rule does not report it. Nor do the field rules report any manifest whose `$schema`
targets Agent Plugins, such as the root `plugin.json` of a lint root that is a `.codex-plugin`
folder, which is at `.codex-plugin/plugin.json` from the checkout's root. A manifest that
repeats a key is the plugin's manifest wherever it would be one if it were not JSON, as the
model reads no part of it, `$schema` included: it gets the `duplicate-key` warning
(question 7).

**One schema.** [`plugin-manifest.schema.json`](../src/skillchecker/data/hosts/codex/plugin-manifest.schema.json)
holds the rules, and `engine.Plugins` installs a compatibility plugin only when its manifest
breaks neither the `schema` nor the `name` rule, so a finding and whether the plugin's skills
load cannot disagree. It replaces the code that checked `$schema` and `name` for the model, and
loads the same plugins. A portable manifest's Agent Plugins rules are the `copilot` host's
schema, which the model already uses; this schema checks nothing else of it.

**Levels.** No page says what Codex does with a manifest that breaks the tables, so every rule
is a warning:

| Rule (`host.codex.plugin-manifest-`) | Finds | Source (the submission page unless named) |
|---|---|---|
| `json` | A manifest that is not a JSON object | "Codex format": "Save this complete manifest as .codex-plugin/plugin.json", an object; for a root `plugin.json`, the specification's section 5.2: "The manifest MUST be JSON and MUST contain a top-level object" |
| `schema` | A compatibility manifest with `$schema`; its plugin loads no skill here | `$schema`, "Required for Agent Plugins; omit for Codex": "Omit it from a standalone Codex compatibility manifest." |
| `name` | No `name`, or one that is not a string of 1 to 64 characters; its plugin loads no skill here | `name`, "Required": "Required stable identifier, at most 64 characters." An empty name is taken as none |
| `required-field` | A field missing that the tables require in the Codex format: `version`, `description`, `author`, `author.name` and `interface`; in `interface`, `displayName`, `shortDescription`, `longDescription`, `developerName`, `category`, `capabilities`, `composerIcon` and `logo`; in a review test case, `description` and `prompt` | "Required for Codex" (`version`, `description`, `author`, `interface`, `capabilities`, `composerIcon`, `logo`), "the Codex format requires `author.name`", "Required" (the other listing fields, and a case's `description` and `prompt`) |
| `field-value` | A value of another type, form or length than the tables give, below | The tables' value and type columns, "Icons", "Translate listing text", and the packaging page's "Path rules" |
| `duplicate-key` | A manifest, a JSON object, that repeats a key in any object of it; its plugin loads no skill here. A root `plugin.json` gets it too. A JSON array that holds such an object gets the `json` warning only, and also loads no skill | RFC 8259, section 4: "When the names within an object are not unique, the behavior of software that receives such an object is unpredictable." No OpenAI page gives a rule (question 7) |

The value checks, each as the tables give it:

- Package identity, a table with no type column: `description` a string of "at most 4000
  characters"; `author` an object ("Publisher object with name, optional email, and optional
  HTTPS `url`"), its `name`, `email` and `url` strings of "at most 120 characters for the name,
  320 for email, and 2048 for the URL", the `url` HTTPS; `homepage` "Optional HTTPS project
  homepage, at most 2048 characters"; `keywords` an array ("Array of discovery terms");
  `extensions` an object ("Settings grouped by namespace"); `skills` "a relative directory path
  or array of paths", and `mcpServers`, each path starting with `./`. The table gives
  `mcpServers` the one value `"./.mcp.json"`; only its form is checked, not the file it names.
  `version` ("Release version, such as 1.0.0"), `repository` and `license` get no value check,
  as no type or form is given.
- Listing metadata, by its Type column: `interface` an object ("Presentation object"); its
  text fields strings, `capabilities` an array of strings, `defaultPrompt` "String or array of
  strings"; the four listing URLs HTTPS; `brandColor` and `brandColorDark` "in #RRGGBB format";
  `composerIcon`, `composerIconDark`, `logo` and `logoDark` a "relative path", starting with
  `./` ("Icons": "Use ./-prefixed paths relative to the plugin root").
- Onboarding, review and publication, under `extensions.com.openai` ("In both formats, put
  these objects directly under `extensions.com.openai`"): `onboardingSkill` a "Relative path to
  a packaged skill's SKILL.md", starting with `./` and ending in `SKILL.md`; `review.test_cases`
  an object or null ("Omitting `test_cases`, or setting it to null, preserves existing
  cases"), its `positive` and `negative` arrays of objects, each case's fields of the types its
  table gives; `review.demo_recording_url` and `commerce_description` strings and
  `review.commerce` a boolean, each also null ("For the scalar review fields and
  `release_notes`, omission or null preserves saved values"); `publication.countries` an array
  of "uppercase country codes", checked as uppercase letters; `publication.release_notes` a
  string or null; `publication.translations` "Object or null", with "non-empty locale keys",
  each locale an object whose `subtitle` and `description` are "String or null".
- Translated text, which "Translations are validated during import": a `subtitle` "a single
  line of up to 30 characters" and a `description` "up to 4000 characters", each with "more than
  whitespace"; "tabs and other unsupported control characters are rejected", of which only a
  tab, and in a subtitle a line break, is checked, as the page names no other.

A path is checked for its `./` start only, not that it stays inside the plugin: `./../x` passes
here, though as a `skills` path it lists nothing (above); `onboardingSkill` must also end in
`SKILL.md`. An HTTPS URL is checked for its scheme only, `https://` in any case, not that the
rest is a URL.

Left out, as the page gives them for submission or review only: the listing limits ("The
limits here are for public submission; a package upload can accept longer draft text"), such
as `displayName` "at most 30 characters", at most 20 `capabilities` and three `defaultPrompt`
entries; at most 25 keywords ("when submitting"); a lowercase `name` ("for packages you plan
to submit"); a semantic `version` ("for submission and updates"); the four listing URLs as
required ("Required for MCP review") and without "embedded credentials", which the page asks
for "an attached MCP app that needs public review"; the review cases' counts, "Keep positive
descriptions within 4000 characters", and `tools_triggered` and `expected_behavior` ("required
for positive cases at submission"), and `demo_recording_url` as required. Not checked either,
as no schema can tell: that a country code is "recognized", that a color has "at least 2:1
contrast", that an icon is an image of the formats and sizes "Icons" gives, that translated text
uses "supported text characters", that `category` is a "category title from the dashboard",
that plugin-level `review.test_cases` "requires exactly one server and can't be combined with
per-server case declarations", which takes the MCP configuration, and that `onboardingSkill`
"must refer to an included skill". Nor that the starter prompts are "unique and omit app
@mentions", which reads as guidance for the listing beside its limits.
The page does not say where "ZIP metadata rejects `test_credentials` and
`reviewer_instructions`", so they are not reported. A field outside the tables, such as
`hooks`, `apps` or `screenshots`, gets no finding, nor does the value of `id`, which the tables
give no type: the page does not say the tables are closed.

## Open questions

Each is a behaviour the pages leave open. The chosen option keeps the 0.15.0 warning, except in
question 4; the other would need a page, or a decision to follow the source.

1. **A compatibility manifest without `skills`.** The field table gives `skills` "For Codex
   packages with skills" and no default. Options: (a) no skill loads (chosen); (b) `skills/`
   loads, as the source does when no valid path is left, a `skills` key whose every path is
   dropped included
   ([`loader.rs#L1118-L1122`](https://github.com/openai/codex/blob/rust-v0.166.0/codex-rs/core-plugins/src/loader.rs#L1118-L1122),
   `default_skill_roots`). The source also adds a folder of skills migrated from commands
   (`#L1123-L1128`), which no page describes.
2. **Marketplace entries.** Whether a marketplace entry makes a folder without a manifest a
   plugin, or changes what a plugin's manifest loads, is not documented; "The plugin still
   needs a local folder and manifest". Options: (a) marketplaces are not read (chosen); (b) an
   entry's `source.path` adds a plugin.
3. **Claude-compatible manifests.** "OpenAI also accepts legacy and Claude-compatible
   manifests" names no file for a Claude-compatible one. Options: (a) only
   `.codex-plugin/plugin.json` and a portable root `plugin.json` are manifests (chosen); (b)
   `.claude-plugin/plugin.json` too.
4. **The fields of a compatibility manifest.** No page says what Codex does with a
   `.codex-plugin/plugin.json` that is not JSON, or whose fields break the field tables of
   "Upload and submit your plugin". Those tables give the format's requirements, and the page
   says it "distinguishes package-format requirements from submission requirements": they call
   `version`, `description`, `author` and `interface` "Required for Codex", and give value
   forms and limits for listing text, links, icons, review cases and publication settings. No
   page says that a break stops Codex from loading the plugin's skills, and Build skills shows
   a manifest without `author` and `interface`; the plugin creator's, which Codex tests with,
   is not shown. Options: (a) only what tells the
   loader which plugin it is installs it: a JSON object without `$schema` (the table: "Omit
   it", and a `$schema` is what marks the portable format) with a string `name` of at most 64
   characters, the "Required stable identifier"; the listing and review metadata, missing or
   not, is not looked at (chosen); (b) any object that the source can read as its manifest
   type, which names a plugin without `name` after its folder
   ([`manifest.rs#L296-L299`](https://github.com/openai/codex/blob/rust-v0.166.0/codex-rs/core-plugins/src/manifest.rs#L296-L299))
   and reads the other fields as optional
   ([`#L48-L58`](https://github.com/openai/codex/blob/rust-v0.166.0/codex-rs/core-plugins/src/manifest.rs#L48-L58));
   (c) only one that meets every requirement of the tables. Option (a) is the one place where
   the model goes past the pages. Where a field is missing it follows the source, so that a
   manifest such as `{"name": "demo", "skills": "./skills/"}` loads; where a field has another
   JSON type, some, such as a number `version`, stop the source from reading the manifest
   ([`manifest.rs#L267-L276`](https://github.com/openai/codex/blob/rust-v0.166.0/codex-rs/core-plugins/src/manifest.rs#L267-L276)),
   and loading it is this model's choice. Option (c) would
   keep the warning on skills that the source loads, such as those of wshobson/agents, whose
   manifests have no `interface.capabilities`, and on any plugin with one slip in its listing
   text, the false positive this model removes. That metadata is checked by the manifest
   rules instead ([Manifest checks](#manifest-checks)), whose findings do not change where
   skills load.
5. **Skill depth and hidden folders.** The pages show `skills/<skill-name>/SKILL.md` and say
   "a relative directory path [...] containing skills". Options: (a) only a `SKILL.md` one folder
   below a listed path, in a folder whose name does not start with `.` (chosen); (b) as the
   source scans a compatibility plugin's roots: every `SKILL.md` below them, up to its depth
   limit, outside hidden folders
   ([`loader.rs#L1085-L1088`](https://github.com/openai/codex/blob/rust-v0.166.0/codex-rs/core-plugins/src/loader.rs#L1085-L1088),
   [`discovery.rs#L142-L155`](https://github.com/openai/codex/blob/rust-v0.166.0/codex-rs/ext/skills/src/loader/discovery.rs#L142-L155)).
   A portable plugin's skills are one folder below `skills/` in both (the specification,
   section 7.1).
6. **A root `plugin.json` that cannot be read, or targets another Agent Plugins version.** The
   pages show only the 1.0.0 `$schema` and do not say whether Codex then falls back to
   `.codex-plugin/plugin.json`. Options: (a) no plugin (chosen); (b) the compatibility manifest
   decides.
7. **A manifest that repeats a key** (#358), at any depth, such as two `skills` keys. RFC 8259,
   section 4: "The names within an object SHOULD be unique", and when they are not, "Many
   implementations report the last name/value pair only. Other implementations report an error
   or fail to parse the object". No OpenAI page gives a rule. Options: (a) it is read as a
   manifest that cannot be read as JSON, so the plugin loads no skill, whichever value a reader
   keeps (chosen); (b) the last value counts. The source reads a compatibility manifest into a
   struct (`serde_json::from_str::<RawPluginManifest>`,
   [`manifest.rs#L267-L276`](https://github.com/openai/codex/blob/rust-v0.166.0/codex-rs/core-plugins/src/manifest.rs#L267-L276)),
   and serde's derived reader raises an error when a struct "received more than one of the same
   field" ([`duplicate_field`](https://docs.rs/serde/1/serde/de/trait.Error.html#method.duplicate_field)),
   so it agrees with (a) for a repeated field of `RawPluginManifest`
   ([`#L48-L73`](https://github.com/openai/codex/blob/rust-v0.166.0/codex-rs/core-plugins/src/manifest.rs#L48-L73))
   or of an object it reads into a struct, such as `interface`. It differs where the key is one
   the struct does not read, which serde ignores, or sits inside `extensions`, a JSON value:
   there the source may load the plugin, and its skills keep their location warning here.

## Not covered

- Plugins outside the lint root: the cache, `~/.codex/plugins` and personal marketplaces.
- Whether a plugin is enabled in `config.toml` (`[plugins."my-plugin@local-repo"]`).
- Checks of a Codex marketplace file, hooks or apps (MCP servers, in a plugin's `.mcp.json`,
  `mcp.json` or the file a compatibility manifest names: [docs/mcp-config.md](mcp-config.md));
  of a portable manifest's
  `extensions.com.openai`, and of a compatibility manifest beside a portable one, whose settings
  OpenAI reads when that object is absent ([Manifest checks](#manifest-checks)).
- Whether `extensions.com.openai.onboardingSkill` names an included skill.
