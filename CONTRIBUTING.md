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

Before a release, compare it with the last one on real trees:

```bash
python scripts/release_trials.py --old 0.12.1 --target ../my-repo \
  --expect scripts/release_trials.expected.yaml
```

It installs `--old` (a version on PyPI, or a wheel) and `--new` (a wheel, or by default one
built from `HEAD`) into a virtual environment each, and in each tree runs `skillchecker lint .`
with the tree's own config and with all six hosts, with `--format json` and `--format text`.
It compares the exit code, stdout and stderr, the JSON summary, and the findings by id,
fingerprint, path, line and message, then prints a table of the trees and a list of the
differences. Its trees are each directory under `tests/fixtures`; a `git archive` copy of
`HEAD`; a checkout of `HEAD` with a virtual environment in `.venv`, whose links lead out of the
tree (#292); and a folder of skills outside any Git checkout, linted as the root (#314). Add
each repository you know of that uses skillchecker with `--target`, and add a tree to the
script when a release misses a regression that none of them shows.

The run fails on a difference that `--expect` does not list. That file is a YAML list of
`{target: NAME, rule: ID}`, where `ID` is a rule id, or `exit`, `summary`, `stdout` or
`stderr`. Read each difference; for each one the changelog explains, add an entry, and fix the
rest. An entry that matches no difference fails the run too. The release pull request commits
the file as `scripts/release_trials.expected.yaml` and quotes the output under Tests.

## Commit messages

Say what changed, in the imperative: "Reject a BOM before the frontmatter", not "Fixed BOM
handling". Keep the subject short. Use the body to say why.

## Report a security problem

Do not open a public issue. See [SECURITY.md](SECURITY.md).
