# Contributing

Thank you for helping. Issues and pull requests are welcome.

## Set up

```bash
python -m venv .venv
.venv/bin/pip install -e ".[test]"
.venv/bin/python -m pytest -q
```

It needs Python 3.10 or later on Linux, macOS or Windows; on Windows the venv's programs are in
`.venv\Scripts` instead of `.venv/bin`. All tests must pass before you open a pull request.

## Add a host profile or a rule

Rules are data. Read these README sections first:

- [Add a host](README.md#add-a-host): a host profile is a directory under
  [`src/skillchecker/data/hosts`](src/skillchecker/data/hosts) with `profile.yaml` and one
  JSON Schema per file kind.
- [Add a repository rule](README.md#add-a-repository-rule): the rule format and the check
  types.

A new check type is code: one function in `CHECKS` in
[`engine.py`](src/skillchecker/engine.py) and its shape in
[`meta.schema.json`](src/skillchecker/data/meta.schema.json).

Every rule needs a `source`: a public URL to the document or code line the rule comes from.
Pin it to a version or a commit where you can. A rule without a public source is not
accepted. `python scripts/check_sources.py` requests the source URL of every shipped rule and
reports a dead one; a weekly workflow runs it.

Add a test for each rule you add or change. If the sample tree in `tests/fixtures/repo`
gives a different set of findings, update `tests/fixtures/repo.expected.json`, and each
`tests/fixtures/repo.output.<format>`: in `tests/fixtures`, run `skillchecker lint repo --hosts
spec,claude-code,codex,copilot,hermes,vscode --format <format> --fail-on never` into it.

## Fix a bug

Write the test first. Show that it fails for the reason in the bug report, then fix the code
and show that it passes.

## Changelog

A pull request that changes what a user can see writes its own entry under `## [Unreleased]`
in [CHANGELOG.md](CHANGELOG.md), and verifies it. The release only moves the entries; it adds
no claim of its own.

Write the entry under `Added`, `Changed`, `Fixed` or `Removed`. Where the change can change the
findings of an existing tree, their fingerprints, the exit code or the configs that load, also
write its upgrade effects under `### Upgrading from <last release>`, as one rule followed by
examples. The rule says:

- what changes, and for whom: which files, kinds, hosts, checks or config keys;
- which findings can come, go or change, by rule id, and whether a run that passed can fail or
  one that failed can pass;
- which fingerprints can move, the 16 hex digits or the `-N`, and what that does to a
  baseline entry.

Cases after "such as" are examples, and the entry says so; a bare list reads as complete. A
claim that something does not change, such as "no finding is added", is a claim too. For
example, the 0.13.0 entry for #319 first said "No finding is added"; the release found that
the `copilot` host now runs its other checks on the files that a plugin loads, so findings
come. It became:

> On such a file the host no longer reports its location finding and runs its other checks
> instead, as on a file in one of its roots. So findings go, and a baseline entry can be
> reported unused; findings come, and a run that 0.12.1 passed can fail.

Verify each claim in the same pull request: with a test, or with a
[release trials](#release-trials) run against the last release whose differences the entry
explains. Quote the test names or the output under Tests.

The release pull request moves the entries under the version, then may reorder them, group
them under headings, and update the compare links. It adds, rewords and drops no line of text.
Where its review finds a claim wrong or missing, fix the entry in a pull request of its own,
with its evidence, and merge it before the release; after the third review round, follow
[Release review](#release-review).

`scripts/check_changelog.py` checks the mechanical part on each pull request, and you can run
it before you push:

```bash
.venv/bin/python scripts/check_changelog.py --base origin/main
```

It fails a pull request that changes a file under `src/` but adds no line of text, new or
reworded, to `[Unreleased]`, and a pull request that changes the version in `pyproject.toml`,
a release, and changes a file under `src/`, changes the text of `CHANGELOG.md` beyond its
headings, blank lines and link definitions, or leaves a line of text under `[Unreleased]`.
Either keeps one `## [Unreleased]` heading. A change under `src/` that no user can see, such
as a comment, a refactor or the revert of an unreleased change, takes the `no-changelog` label
instead of an entry; the label does not exempt a release.

## Release trials

Before a release, lint the same trees with the last release and with `HEAD`, and read each
difference:

```bash
.venv/bin/python scripts/release_trials.py --old 0.12.1
```

It installs the last release from PyPI (or a wheel) and a wheel it builds from `HEAD` (or the
one `--new` names) into a virtual environment each, so it needs the network. In each tree it
runs `skillchecker lint .` with the tree's own config and with all six hosts, with
`--format json` and `--format text`, and compares the exit code, stdout, stderr, the JSON
summary, and the findings by id, fingerprint, path, line and message. It prints a table of the
trees, then the differences.

Its own trees:

- each directory under `tests/fixtures`;
- a `git archive` copy of `HEAD`;
- a checkout of `HEAD` with a virtual environment in `.venv`, whose links lead out of the
  tree, and a config that leaves `.venv` out of each kind (#292); it needs a system that can
  make symbolic links;
- a folder of skills outside any Git checkout, linted as the root (#314).

Add each repository you can lint that uses skillchecker, with `--target NAME=PATH`. When a
release misses a regression that no tree shows, add a tree that shows it to the script.

`scripts/corpus.py` clones the public repositories that `scripts/corpus.yaml` lists, each at
the commit the list pins, into a cache folder outside this repository (`--cache DIR`, by
default `skillchecker-corpus` in the user's cache folder), and writes a targets file with a
`NAME=PATH` line for each. A second run fetches only what is missing, and puts back a clone
that changed; a run that fails leaves no targets file. The list marks `slow: true` the
repositories whose trials take over a minute a case; only `--slow` adds them. Pass the file to
the trials with `--targets`:

```bash
.venv/bin/python scripts/corpus.py --out ../corpus-targets.txt
.venv/bin/python scripts/release_trials.py --old 0.12.1 --targets ../corpus-targets.txt
```

A difference fails the run unless `--expect` lists it. For each difference the changelog
explains, add an entry `{target: NAME, rule: ID}` to a YAML list, where `ID` is the rule id the
difference names, or `exit`, `summary`, `stdout` or `stderr`; fix the others. An entry for a
rule accepts every change of that rule's findings in that tree, with either config, a change of
their order included. An entry that matches no difference fails the run too. Run it again with
the list:

```bash
.venv/bin/python scripts/release_trials.py --old 0.12.1 --target NAME=PATH \
  --expect scripts/release_trials.expected.yaml
```

The release pull request commits the list as `scripts/release_trials.expected.yaml` and quotes
the output under Tests.

## Release review

The release pull request gets at most three review rounds. A round is one review of the branch
at one commit, by all its reviewers. After the third round, a new finding blocks the release
only if it is one of these:

- a regression: a case that the last release handles right and this one handles wrong. Show it
  with `scripts/release_trials.py` or with the last release's wheel.
- a crash, such as a traceback.
- a security problem.

Open an issue for each other finding, to fix in the next release, and list the issue in the
release pull request.

A feature that approximates another program, such as a port of its parser or a heuristic,
states its bound when it lands, in its changelog entry and its docs: where it reads like that
program, and where it may differ. A finding inside the stated bound does not block a release,
in any round.

When two rounds in a row find new edge cases of the same approximation, bound the claim
instead of fixing the next case: state in the entry and the docs where the feature may differ.

The release pull request states its review in its description, on two lines of their own:

```text
Review rounds: 3
Deferred findings: #401, #402
```

Write `Deferred findings: none` when there are none. On a release, CI fails the `changelog`
check without these lines, or with more than three rounds, and runs it again when you edit the
description. It cannot count the rounds: it reads the number you write. It reads the
description as text, not as rendered Markdown, and skips each `<!--` up to `-->` or the end,
in code too. To check a description before you push, save it to a file and pass the file to
`scripts/check_changelog.py` with `--pr-body`.

## Commit messages

Say what changed, in the imperative: "Reject a BOM before the frontmatter", not "Fixed BOM
handling". Keep the subject short. Use the body to say why.

## Report a security problem

Do not open a public issue. See [SECURITY.md](SECURITY.md).
