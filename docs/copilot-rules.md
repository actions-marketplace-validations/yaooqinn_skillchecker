# Copilot rules for skills, instructions files and AGENTS.md: sources

Status: implemented in the `copilot` host profile
([`profile.yaml`](../src/skillchecker/data/hosts/copilot/profile.yaml)). Tracks issue #296.
The pages below were read on 2026-12-13.

The `copilot` host checks GitHub Copilot CLI. This note collects what GitHub's public sources
say about the fields of a `SKILL.md`, about `*.instructions.md` files and about `AGENTS.md`,
and which of it the host checks. A constraint becomes a rule only when a public page states it.
What the closed CLI does beyond its docs, as seen from its binary or the prompts it sends, is
not used: where a source below is silent, this note says "not documented".

## Sources

- The GitHub Docs, whose text is under CC BY 4.0 ([github/docs](https://github.com/github/docs)).
  Quotes below are from these pages:
  - [CLI command reference](https://docs.github.com/en/copilot/reference/copilot-cli-reference/cli-command-reference)
    (the reference): "Skill frontmatter fields", "Custom instructions locations" and
    "Custom instructions imports".
  - [Adding agent skills for GitHub Copilot CLI](https://docs.github.com/en/copilot/how-tos/copilot-cli/customize-copilot/add-skills)
    (the skills how-to).
  - [Adding custom instructions for GitHub Copilot CLI](https://docs.github.com/en/copilot/how-tos/copilot-cli/customize-copilot/add-custom-instructions)
    (the CLI instructions how-to).
  - [Adding repository custom instructions for GitHub Copilot](https://docs.github.com/en/copilot/how-tos/copilot-on-github/customize-copilot/add-custom-instructions/add-repository-instructions)
    (the repository instructions how-to, for the cloud agent and code review).
  - [Using custom instructions to unlock the power of Copilot code review](https://docs.github.com/en/copilot/tutorials/customize-code-review)
    (the code review tutorial).
- The Copilot CLI changelog, [`changelog.md`](https://github.com/github/copilot-cli/blob/ec33a3025ed18084949a1efb16dd63517bec88be/changelog.md)
  of github/copilot-cli at `ec33a30`. The CLI is closed source under its own license, so its
  entries are cited by line and stated in our words, not quoted. They qualify a doc statement
  where the CLI does something else; no rule rests on the changelog alone.

No public source or schema of the CLI's parser was found: github/copilot-cli holds the
changelog, an install script and a container folder, and the public SDK repositories, such as
github/copilot-sdk-java, pass skill directories to the CLI (`setSkillDirectories`) without a
parser of their own for these files.

## SKILL.md fields

The reference's table, "Skill frontmatter fields":

| Field | Type | Required | Quote |
|---|---|---|---|
| `name` | string | Yes | "Must start with a letter or number and contain only letters, numbers, hyphens, underscores, dots, colons, and spaces. Max 64 characters." |
| `description` | string | Yes | "What the skill does and when to use it. Max 1024 characters." |
| `argument-hint` | string | No | "Freeform hint describing expected arguments, shown in the skill picker" |
| `allowed-tools` | string or string[] | No | "Comma-separated list or YAML array of tools that are automatically allowed when the skill is active." |
| `user-invocable` | boolean | No | "Default: `true`." |
| `disable-model-invocation` | boolean | No | "Default: `false`." |

Rules, all warnings:

| Rule | Checks |
|---|---|
| `host.copilot.required-field` | `name` and `description` are present and strings. |
| `host.copilot.name-format` | `name` matches `\A[A-Za-z0-9][A-Za-z0-9 _.:-]*\Z`. |
| `host.copilot.name-max-length` | `name` has at most 64 characters. |
| `host.copilot.description-max-length` | `description` has at most 1,024 characters. |
| `host.copilot.field-value` | The other four fields have the table's types. |

Why these choices:

- **Warnings, not errors.** No page says what the CLI does with a skill that breaks one of
  these constraints: whether it drops the skill, cuts a value, or loads it as written is not
  documented. The changelog says that since 0.0.410 a missing `name` or `description` has a
  fallback (line 5776), so a skill without one still loads.
- **ASCII letters and digits.** "letters, numbers" does not say which alphabet. The changelog
  says 1.0.70 reports a skill name that is empty or not ASCII as invalid (line 3947), so the
  pattern takes ASCII only. "spaces" is read as the space character, U+0020.
- **Characters** are counted as Unicode code points. The reference does not say how it counts
  them (not documented).
- **No lowercase rule.** The skills how-to says the name "must be lowercase, using hyphens for
  spaces", but the reference allows uppercase and spaces, and the changelog says names can hold
  uppercase letters since 0.0.396 (line 5978). The reference is the more specific page; the
  how-to's wording is taken as advice.
- **No directory rule.** The skills how-to says the name "Typically ... matches the name of the
  skill's directory", which is not a constraint.
- **No unknown-key rule.** Neither page says what happens to a field outside the table; the
  skills how-to also names `license` ("A description of the license that applies to this
  skill"), which the table leaves out. The changelog says the CLI stopped warning about
  unknown fields in 1.0.3 (line 5509). So no field is reported for its name, and `license` has
  no type check.
- **YAML.** Which YAML the CLI reads is not documented; the host reads the header as every
  other `pyyaml` host does.
- **Size.** The changelog mentions a token limit for skills (1.0.32, line 5015) without a
  number; the docs give none (not documented).

## `*.instructions.md` files

Where Copilot reads them:

- The CLI instructions how-to, "Types of custom instructions": `.github/instructions/**/*.instructions.md`
  are "Modular repository instructions, discovered in the standard locations but not
  intermediate directories", where the standard locations are "the repository root, the
  current working directory, intermediate directories between them, and any directories
  nested in the path of a file it is working on". It also reads
  `$HOME/.copilot/instructions/**/*.instructions.md` and the "Directories listed in
  `COPILOT_CUSTOM_INSTRUCTIONS_DIRS`".
- The repository instructions how-to: "one or more `NAME.instructions.md` files within or below
  the `.github/instructions` directory in the repository".

Fields, from both how-tos:

- `applyTo`: "create a frontmatter block containing the `applyTo` keyword. Use glob syntax to
  specify what files or directories the instructions apply to", and "You can specify multiple
  patterns by separating them with commas." The CLI how-to, "How multiple instruction files
  interact": "Path-specific instructions are included only when their `applyTo` value matches
  a file that Copilot CLI is working with."
- `excludeAgent`: "Optionally, to prevent the file from being used by either Copilot cloud
  agent or Copilot code review, add the `excludeAgent` keyword to the frontmatter block. Use
  either `"code-review"` or `"cloud-agent"`." The CLI how-to adds: "Path-specific instruction
  files with `excludeAgent: "cloud-agent"` are also ignored by Copilot CLI."

Rules:

| Rule | Severity | Checks |
|---|---|---|
| `host.copilot.instructions-not-in-root` | warning | The file is in a `.github/instructions` folder, at any depth below it, in any folder of the checkout (the CLI's working directory can be any folder). |
| `host.copilot.instructions-apply-to` | warning | The frontmatter has `applyTo`; a file without frontmatter gets the warning too. |
| `host.copilot.instructions-exclude-agent` | warning | `excludeAgent`, when present, is `code-review` or `cloud-agent`. |
| `host.copilot.instructions-cli-excluded` | info | `excludeAgent` is `cloud-agent`, so the CLI does not read the file. |

Which YAML Copilot reads is not documented. The host reads an instructions header as text, each
scalar as written, as the `vscode` host does: the docs describe the values as text, and a header
that both hosts check then parses, or fails, alike for both.

Left out:

- **The type of `applyTo`.** The docs show only a string. The changelog says the CLI also takes
  a list since 1.0.6 (line 5400), so a list is not reported, and a string is not either.
- **An empty `applyTo`, or one whose globs match no file.** What Copilot does with one is not
  documented.
- **A list in `excludeAgent`.** The docs name one value at a time; a comma-separated list such as
  `code-review, cloud-agent` gets the `instructions-exclude-agent` warning. The changelog says
  the CLI reads a value with commas or spaces around it (1.0.120, line 364); how it reads it,
  and whether the cloud agent or code review do, is not documented.
- **Other fields**, such as the `name` and `description` that VS Code reads: not documented for
  Copilot, so not reported.
- **Size.** The code review tutorial advises: "Limit any single instruction file to a maximum of
  about 1,000 lines. Beyond this, the quality of responses may deteriorate." That is advice for
  code review, which the `copilot` host does not model, with no hard limit, so it is no rule.
  Older versions of the code review page said that code review reads only the first 4,000
  characters of an instructions file; the current pages do not say so.
- **Claude rules.** The reference says the CLI reads `.claude/rules/**/*.md` "the same way it
  reads `.github/instructions/**/*.instructions.md` files", scoped by `paths` or `applyTo`. The
  default `instructions` kind excludes `.claude/rules`, and no kind covers those files.

## AGENTS.md

Where Copilot reads it:

- The CLI instructions how-to: "Agent instructions, discovered in the standard locations." The
  reference's table lists it "In Git root and cwd".
- The repository instructions how-to: "You can create one or more `AGENTS.md` files, stored
  anywhere within the repository. When Copilot is working, the nearest `AGENTS.md` file in the
  directory tree will take precedence."

No page gives `AGENTS.md` a frontmatter, a field, a size limit, or a place where Copilot does
not read it, so the `copilot` host has no `AGENTS.md` rule. The code review tutorial's advice
of about 1,000 lines covers it too ("Copilot code review supports several types of instruction
files", `AGENTS.md` among them), and is left out for the reason above.

`@` imports are not checked. The CLI instructions how-to says: "In `.github/copilot-instructions.md`,
`AGENTS.md`, or `CLAUDE.md`, use `@` followed by a relative path to include another file",
"Referenced files must remain within the repository, or within the custom instructions
directory for local instructions. Absolute paths and paths beginning with `~/` are not
loaded.", and "File references are not expanded in `GEMINI.md` or `*.instructions.md` files."
The reference says imports are supported "in `AGENTS.md`, `CLAUDE.md`, and
`.github/copilot-instructions.md`", and: "Paths can be relative to the instruction file's
directory or absolute. Imports are resolved recursively, up to a depth limit, with cycle and
size guards." The two pages disagree on absolute paths, the how-to does not say what a
relative path is relative to, and neither gives the depth or size limit, so a check could not
say which imports load.

## User-level locations

Copilot CLI also loads files from folders outside the repository (#326). The pages below were
read on 2026-12-14.

Skills:

- The reference, "Skill locations": `~/.copilot/skills/`, scope Personal, "Personal skills for
  all projects."; `~/.agents/skills/`, scope Personal, "Agent skills shared across all
  projects."; `COPILOT_SKILLS_DIRS`, scope Custom, "Additional directories (comma-separated).";
  `--add-dir <path>`: "`.github/skills/`, `.agents/skills/`, and `.claude/skills/` under
  directories added with `--add-dir`, `/add-dir`, or the SDK's `additionalDirectories`."
- The skills how-to: "For **personal skills**, shared across projects, create a
  `~/.copilot/skills` or `~/.agents/skills` directory in your local home directory."
- The [configuration directory reference](https://docs.github.com/en/copilot/reference/copilot-cli-reference/cli-config-dir-reference)
  (the config directory page), `skills/`: "Each skill lives in a subdirectory containing a
  `SKILL.md` file", with the example `~/.copilot/skills/my-skill/SKILL.md`.

Custom agents:

- The reference, "Custom agent locations": priority 1, scope User, `~/.copilot/agents/`;
  priority 4, Added root, "`.github/agents/` and `.claude/agents/` under a directory added with
  `--add-dir`, `/add-dir`, or the SDK's `additionalDirectories`."
- The config directory page, `agents/`: "Store personal custom agent definitions here as
  `.agent.md` files."
- [Creating and using custom agents for GitHub Copilot CLI](https://docs.github.com/en/copilot/how-tos/copilot-cli/customize-copilot/create-custom-agents-for-cli):
  "If the file is in a subdirectory of `agents`, the subdirectory name is included in the ID".

Instructions files, from the CLI instructions how-to, "Types of custom instructions":
`$HOME/.copilot/instructions/**/*.instructions.md`, "Modular user-level instructions."; the
"Directories listed in `COPILOT_CUSTOM_INSTRUCTIONS_DIRS`", "Additional `AGENTS.md` and
`*.instructions.md` files. Separate multiple directories with commas."; and "If you set the
`COPILOT_HOME` environment variable, Copilot CLI uses that directory instead of
`$HOME/.copilot` for both user-level instruction locations."

`COPILOT_HOME`, from the config directory page: "`COPILOT_HOME` replaces the entire
`~/.copilot` path." It also says: "Previous XDG-based configuration locations are migrated to
`~/.copilot` at startup when `COPILOT_HOME` isn't set", so `XDG_CONFIG_HOME` names no location.
The changelog says that with `COPILOT_HOME` set, the CLI no longer loads skills from
`~/.agents/skills` (1.0.66,
[`changelog.md` line 4209](https://github.com/github/copilot-cli/blob/d5fdf0503f778adbf486b404eb5916debf4544b8/changelog.md#L4209)
at `d5fdf05`).

### How a lint run knows a folder is one

skillchecker does not read the home folder or the environment while it lints, so a run gives
the same findings on every machine. The config says which folder of the lint root is which
location, with `user-dirs`: each key is a location as the docs write it, and its value lists
the folders of the lint root that are that location, as globs that match a whole folder path
below the root (`.` is the root itself):

```yaml
user-dirs:
  "~/.copilot/skills": ["."]             # the lint root is a copy of ~/.copilot/skills
  "$COPILOT_SKILLS_DIRS": [team, vendor] # two entries of COPILOT_SKILLS_DIRS
```

A key is one of the locations below, or a folder above one: `~` for a copy of a home folder,
and `~/.copilot` for a copy of `~/.copilot` or of the folder `COPILOT_HOME` names. Any other key
is a config error, which lists the known locations. Each `in-root` rule of the `copilot`
profile lists the locations its files load from, under `user-roots`, with globs from each:

| Location | Rule | Glob from the location |
|---|---|---|
| `~/.copilot/skills`, `~/.agents/skills`, `$COPILOT_SKILLS_DIRS` | `host.copilot.not-in-root` | `*/SKILL.md` |
| `~/.copilot/agents` | `host.copilot.agent-not-in-root` | `**` |
| `~/.copilot/instructions`, `$COPILOT_CUSTOM_INSTRUCTIONS_DIRS` | `host.copilot.instructions-not-in-root` | `**/*.instructions.md` |

A file there gets no location warning, and the host's other rules check it, as for a file in a
project folder. Why this shape:

- **The user states a fact about the tree, the profile states what the host loads there.** A
  `host-roots` glob says both at once, so each user had to copy the host's layout. With
  `user-dirs`, a layout lives in one place, next to its source, and a later host profile can
  list its own `user-roots` for the same key, such as `~`.
- **Keys are the docs' own names**, so a misspelt one is a config error, not a silent no-op.
- **From the lint root only.** A `host-roots` glob also matches from each folder above the root
  up to the Git root. A user location is a folder of the lint root, so its globs match the path
  from the root alone: otherwise linting the folder `skills` of a checkout as a copy of
  `~/.copilot/skills` would take `skills/SKILL.md` for a skill, since it matches `*/SKILL.md`
  from the checkout's root.
- **No location below one.** A key such as `~/.copilot/skills/my-skill` is a config error: no
  doc names it. Lint the folder that holds the skill as `~/.copilot/skills`.
- **`COPILOT_SKILLS_DIRS` entries** get the layout the docs give personal skills folders,
  `<name>/SKILL.md`: the reference lists them in the same table as "Additional directories" and
  gives no other layout. Whether the CLI also loads a `SKILL.md` directly in an entry, or one
  folder deeper, is not documented; such a file keeps the location warning, as one nested deeper
  in `.github/skills` does.
- **`COPILOT_CUSTOM_INSTRUCTIONS_DIRS` entries** take a `*.instructions.md` at any depth: the
  how-to names the files and gives no folder layout, so no depth is known not to load.
- **Keys only add locations.** The project roots, such as `.agents/skills` and
  `.claude/skills`, match in any folder of the lint root, as when Copilot CLI runs in that
  folder, so in a copy of a home folder they are accepted whatever `user-dirs` says. That holds
  for `.agents/skills` also for a user who sets `COPILOT_HOME`, which stops the CLI loading
  `~/.agents/skills`: to check only what such a user's CLI loads from its home, lint the folder
  `COPILOT_HOME` names as the root, with the key `~/.copilot`.
- **`--add-dir` needs no key.** The CLI loads skills and agents from the same folder names in an
  added folder as in a project, which the `in-root` rules already accept: lint the added folder
  as the root.
- **`host-roots` keeps working**, for layouts no doc names, and a file either key accepts is
  loaded.

Left out:

- `~/.claude/skills` as a user location: no Copilot page names it. In a copy of a home folder,
  its skills still match the project root `.claude/skills` (see "Keys only add locations").
- A plain `*.md` agent in `~/.copilot/agents`: the agents how-to says one works
  (`agents/security-auditor.md`), but the default `agent` kind takes a plain `*.md` only under
  `.github/agents` or `.claude/agents`, so no kind covers it.
- `~/.copilot/copilot-instructions.md` and an `AGENTS.md` in a `COPILOT_CUSTOM_INSTRUCTIONS_DIRS`
  entry: the `copilot` host has no rule for those files.
- Folders added with `copilot skill add <directory>` or the `skillDirectories` setting
  ("Additional directories to search for custom skill definitions"): the docs do not say they
  are read as `COPILOT_SKILLS_DIRS` entries are.

## Not covered

- Copilot in the cloud agent and code review as hosts of their own: they read the same files
  from the repository, but their skill and instructions behaviour is documented only where the
  pages above say so.
- The user-level files listed under "Left out" above.
- `.github/copilot-instructions.md`, `CLAUDE.md`, `GEMINI.md` and Claude rules: no kind covers
  them.
