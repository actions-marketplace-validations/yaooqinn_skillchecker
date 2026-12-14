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

## Commit messages

Say what changed, in the imperative: "Reject a BOM before the frontmatter", not "Fixed BOM
handling". Keep the subject short. Use the body to say why.

## Report a security problem

Do not open a public issue. See [SECURITY.md](SECURITY.md).
