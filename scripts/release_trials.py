"""Lint the same trees with two skillchecker versions and report each difference.

A release runs it before it is tagged: the last release against a wheel built from HEAD. Each
version is installed from PyPI or a wheel into a virtual environment of its own. In each tree it
runs `skillchecker lint .` with the tree's own config and with all six hosts, each with
`--format json` and with `--format text`, and compares the exit code, stdout and stderr, the
JSON summary, and the findings by id, fingerprint, path, line and message. The trees:

- fixtures/NAME: each directory under tests/fixtures, in a checkout of HEAD;
- archive: a `git archive` copy of HEAD, which is not a Git checkout;
- checkout: a checkout of HEAD with a virtual environment created in `.venv`, whose links lead
  out of the tree (0.11.0 reported such links where 0.10.1 did not, #292);
- skills-folder: the skills of tests/fixtures/repo copied to a directory outside any Git
  checkout and linted as the root, as an installed personal skills folder is, with a
  `host-roots` config (0.12.0 skipped the files beside each SKILL.md there, #314);
- each --target: a directory given on the command line, linted where it is.

Every difference fails the run unless the --expect file lists it: a YAML or JSON list of
entries `{target: NAME, rule: ID}`, where ID is a rule id, or `exit`, `summary`, `stdout` or
`stderr` for a difference that is not in a finding. An entry that matches no difference fails
the run too. Exit 0 when nothing fails, 1 when a difference is not expected or an entry is
unused, 2 when a trial cannot be set up.

Installing from PyPI and building the wheel need the network. PYTHONPATH is cleared for every
command it runs, so neither version can import the other's code.

Usage: python scripts/release_trials.py --old VERSION|WHEEL [--new build|WHEEL]
       [--target [NAME=]PATH]... [--expect FILE]
"""
import argparse
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parent.parent
ALL_HOSTS = "spec,claude-code,codex,copilot,hermes,vscode"
CONFIGS = {"own": [], "all-hosts": ["--hosts", ALL_HOSTS]}
FORMATS = ("json", "text")
# Differences that are not in a finding, which an --expect entry names in place of a rule id.
NOT_A_FINDING = ("exit", "summary", "stdout", "stderr")
FINDING_KEY = ("id", "fingerprint", "path", "line", "message")
# A finding's line in the text format: `PATH[:LINE]: SEVERITY ID [HOST] MESSAGE` (emit.to_text).
TEXT_FINDING = re.compile(r": (?:error|warning|info) (?P<id>\S+) \[")
SUMMARY_PREFIX = "skillchecker: "
VERSION = re.compile(r"\d+(\.\d+)*([a-z]+\d+)?")
SKILLS_FOLDER_SOURCE = Path("tests/fixtures/repo/.agents/skills")
BUILTIN_TREES = ("archive", "checkout", "skills-folder")  # and fixtures/NAME
# As in #314: a personal skills folder that Copilot CLI reads, with the security pack, and a
# repository rule that reports a file beside a SKILL.md (references/setup.md).
SKILLS_FOLDER_CONFIG = """\
version: 1
hosts: [spec, copilot]
host-roots: {copilot: ["*/SKILL.md"]}
rule-packs: [security]
rules:
  - id: repo.no-home-path
    kinds: [skill, skill-file]
    severity: warning
    message: home directory path in the text
    source: https://github.com/yaooqinn/skillchecker#add-a-repository-rule
    check: {type: text-absent, pattern: "/(home|Users)/[^/\\\\s]+/"}
"""


@dataclass(frozen=True)
class Run:
    """What one `skillchecker lint` printed and returned."""
    exit: int
    stdout: str
    stderr: str


@dataclass(frozen=True)
class Difference:
    target: str
    config: str  # a key of CONFIGS
    format: str  # one of FORMATS
    rule: str  # the id of the finding that differs, or one of NOT_A_FINDING
    detail: str


@dataclass(frozen=True)
class Expected:
    target: str
    rule: str


def _changed_lines(old: str, new: str) -> str:
    """The lines only one of `old` and `new` has, `-` for old and `+` for new; or, when both
    have the same lines, that their order differs."""
    removed = Counter(old.splitlines()) - Counter(new.splitlines())
    added = Counter(new.splitlines()) - Counter(old.splitlines())
    lines = [f"- {line}" for line in removed.elements()] + [f"+ {line}" for line in added.elements()]
    return "\n".join(lines) or "the same lines in another order"


def _document(stdout: str) -> dict | None:
    try:
        doc = json.loads(stdout)
    except ValueError:
        return None
    return doc if isinstance(doc, dict) else None


def _where(finding: dict) -> str:
    path, line = finding.get("path"), finding.get("line")
    where = path if line is None else f"{path}:{line}"
    return f"{where} {finding.get('fingerprint')} {finding.get('message')}"


def _finding_differences(old: list[dict], new: list[dict]) -> list[tuple[str, str]]:
    """(rule id, detail) for each finding that only one version reports, by FINDING_KEY, and
    for each one both report whose other fields (severity, host, source) differ."""
    def by_key(findings: list[dict]) -> dict[tuple, list[str]]:
        grouped: dict[tuple, list[str]] = {}
        for f in findings:
            grouped.setdefault(tuple(f.get(k) for k in FINDING_KEY), []).append(
                json.dumps(f, sort_keys=True))
        return grouped

    old_keys, new_keys = by_key(old), by_key(new)
    out = []
    for key in sorted(old_keys.keys() | new_keys.keys(), key=repr):
        before, after = old_keys.get(key, []), new_keys.get(key, [])
        finding = json.loads((before or after)[0])
        for _ in range(len(before) - len(after)):
            out.append((key[0], f"- {_where(finding)}"))
        for _ in range(len(after) - len(before)):
            out.append((key[0], f"+ {_where(finding)}"))
        if before and after and set(before) != set(after):
            fields = sorted({k for b in before for a in after
                             for k, v in json.loads(b).items() if json.loads(a).get(k) != v})
            out.append((key[0], f"~ {_where(finding)}: {', '.join(fields)} changed"))
    return out


def _common_differences(old: Run, new: Run) -> list[tuple[str, str]]:
    out = []
    if old.exit != new.exit:
        out.append(("exit", f"{old.exit} -> {new.exit}"))
    if old.stderr != new.stderr:
        out.append(("stderr", _changed_lines(old.stderr, new.stderr)))
    return out


def _summary_change(old, new) -> str:
    """The fields of two json summaries that differ, a field of `files` as `files.KIND`."""
    if not (isinstance(old, dict) and isinstance(new, dict)):
        return f"{json.dumps(old)} -> {json.dumps(new)}"
    changes = []
    for key in sorted(old.keys() | new.keys()):
        before, after = old.get(key), new.get(key)
        if isinstance(before, dict) and isinstance(after, dict):
            changes += [f"{key}.{sub}: {before.get(sub)} -> {after.get(sub)}"
                        for sub in sorted(before.keys() | after.keys())
                        if before.get(sub) != after.get(sub)]
        elif before != after:
            changes.append(f"{key}: {json.dumps(before)} -> {json.dumps(after)}")
    return ", ".join(changes)


def compare_json(old: Run, new: Run) -> list[tuple[str, str]]:
    """(rule, detail) for each difference between two `--format json` runs."""
    out = _common_differences(old, new)
    old_doc, new_doc = _document(old.stdout), _document(new.stdout)
    if old_doc is None or new_doc is None:
        if old.stdout != new.stdout:
            out.append(("stdout", _changed_lines(old.stdout, new.stdout)))
        return out
    found = _finding_differences(old_doc.get("findings", []), new_doc.get("findings", []))
    if old_doc.get("summary") != new_doc.get("summary"):
        found.append(("summary", _summary_change(old_doc.get("summary"), new_doc.get("summary"))))
    rest = [k for k in sorted(old_doc.keys() | new_doc.keys())
            if k not in ("findings", "summary") and old_doc.get(k) != new_doc.get(k)]
    if rest:
        found.append(("stdout", f"{', '.join(rest)} changed"))
    if not found and old.stdout != new.stdout:
        found.append(("stdout", "the same findings and summary, in another order or layout"))
    return out + found


def compare_text(old: Run, new: Run, finding_ids: set[str],
                 summary_changed: bool) -> list[tuple[str, str]]:
    """(rule, detail) for each difference between two `--format text` runs that the json runs
    of the same tree and config do not explain: a finding line whose rule id is in
    `finding_ids` (rules with a difference in json) and, when `summary_changed`, the summary
    line, are explained."""
    out = _common_differences(old, new)
    removed = Counter(old.stdout.splitlines()) - Counter(new.stdout.splitlines())
    added = Counter(new.stdout.splitlines()) - Counter(old.stdout.splitlines())

    def explained(line: str) -> bool:
        if line.startswith(SUMMARY_PREFIX):
            return summary_changed
        match = TEXT_FINDING.search(line)
        return match is not None and match["id"] in finding_ids

    lines = ([f"- {line}" for line in removed.elements() if not explained(line)]
             + [f"+ {line}" for line in added.elements() if not explained(line)])
    if lines:
        out.append(("stdout", "\n".join(lines)))
    elif not removed and not added and old.stdout != new.stdout:
        out.append(("stdout", "the same lines in another order"))
    return out


def compare(target: str, config: str, runs: dict[tuple[str, str], Run]) -> list[Difference]:
    """The differences between the old and the new version on one tree with one config.
    `runs` maps (version, format), version "old" or "new", to its run."""
    json_found = compare_json(runs["old", "json"], runs["new", "json"])
    ids = {rule for rule, _ in json_found if rule not in NOT_A_FINDING}
    summary_changed = any(rule == "summary" for rule, _ in json_found)
    text_found = compare_text(runs["old", "text"], runs["new", "text"], ids, summary_changed)
    return ([Difference(target, config, "json", rule, detail) for rule, detail in json_found]
            + [Difference(target, config, "text", rule, detail) for rule, detail in text_found])


def load_expected(path: Path) -> list[Expected]:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise ValueError(f"{path}: expected a list of {{target, rule}} entries")
    out = []
    for i, entry in enumerate(raw):
        if (not isinstance(entry, dict) or set(entry) != {"target", "rule"}
                or not all(isinstance(v, str) and v for v in entry.values())):
            raise ValueError(f"{path}: entry {i + 1} is not {{target: NAME, rule: ID}}: {entry!r}")
        out.append(Expected(entry["target"], entry["rule"]))
    return out


def judge(differences: list[Difference],
          expected: list[Expected]) -> tuple[list[Difference], list[Expected]]:
    """The differences no entry of `expected` lists, and the entries that list none."""
    listed = {(e.target, e.rule) for e in expected}
    seen = {(d.target, d.rule) for d in differences}
    return ([d for d in differences if (d.target, d.rule) not in listed],
            [e for e in expected if (e.target, e.rule) not in seen])


def _counts(run: Run) -> tuple[str, str]:
    """The number of findings and of files checked that a json run reports, or '-'."""
    doc = _document(run.stdout)
    summary = doc.get("summary") if doc else None
    if not isinstance(summary, dict):
        return "-", "-"
    return str(summary.get("findings", "-")), str(sum(summary.get("files", {}).values()))


def _change(old: str, new: str) -> str:
    return old if old == new else f"{old} -> {new}"


def report(cases: list[tuple[str, str, dict[tuple[str, str], Run]]], differences: list[Difference],
           expected: list[Expected]) -> tuple[str, int]:
    """The table of cases and the list of differences, and the exit code."""
    unexpected, unused = judge(differences, expected)
    rows = [("tree", "config", "exit", "files", "findings", "result")]
    for target, config, runs in cases:
        old_findings, old_files = _counts(runs["old", "json"])
        new_findings, new_files = _counts(runs["new", "json"])
        mine = [d for d in differences if (d.target, d.config) == (target, config)]
        bad = [d for d in mine if d in unexpected]
        result = ("alike" if not mine else
                  f"{len(mine)} differences, {len(bad)} not expected" if bad else
                  f"{len(mine)} differences, expected")
        rows.append((target, config, _change(str(runs["old", "json"].exit),
                                             str(runs["new", "json"].exit)),
                     _change(old_files, new_files), _change(old_findings, new_findings), result))
    widths = [max(len(row[i]) for row in rows) for i in range(len(rows[0]))]
    lines = ["  ".join(cell.ljust(w) for cell, w in zip(row, widths)).rstrip() for row in rows]
    if differences:
        lines += ["", "Differences:"]
        for d in differences:
            mark = "NOT EXPECTED" if d in unexpected else "expected"
            detail = d.detail.replace("\n", "\n    ")
            lines.append(f"{d.target} [{d.config}, {d.format}] {d.rule} ({mark}):\n    {detail}")
    for e in unused:
        lines.append(f"expected but not seen: target {e.target}, rule {e.rule}")
    lines += ["", f"{len(cases)} cases, {len(differences)} differences, {len(unexpected)} not "
                  f"expected, {len(unused)} expected entries unused"]
    return "\n".join(lines), 1 if unexpected or unused else 0


# Everything below runs commands: the tests cover the comparison above.

def _env() -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    env["PYTHONIOENCODING"] = "utf-8"
    return env


def _run(cmd: list, cwd: Path | None = None) -> str:
    proc = subprocess.run([str(c) for c in cmd], cwd=cwd, env=_env(), capture_output=True,
                          text=True, encoding="utf-8", errors="replace")
    if proc.returncode != 0:
        raise RuntimeError(f"{' '.join(map(str, cmd))} exited {proc.returncode}:\n"
                           f"{proc.stdout}{proc.stderr}")
    return proc.stdout


def _bin(venv: Path, name: str) -> Path:
    return venv / ("Scripts" if os.name == "nt" else "bin") / name


def install(venv: Path, spec: str) -> Path:
    """A virtual environment at `venv` with `spec` installed; its skillchecker program."""
    _run([sys.executable, "-m", "venv", venv])
    _run([_bin(venv, "python"), "-m", "pip", "install", "--quiet", "--disable-pip-version-check",
          spec])
    return _bin(venv, "skillchecker")


def _extract(commit: str, dest: Path) -> None:
    data = subprocess.run(["git", "-C", REPO, "archive", "--format=tar", commit], env=_env(),
                          capture_output=True, check=True).stdout
    with tarfile.open(fileobj=io.BytesIO(data)) as tar:
        tar.extractall(dest, **({"filter": "data"} if hasattr(tarfile, "data_filter") else {}))


def _outside_git(path: Path) -> bool:
    return subprocess.run(["git", "-C", path, "rev-parse", "--is-inside-work-tree"], env=_env(),
                          capture_output=True).returncode != 0


def build_wheel(work: Path, commit: str) -> str:
    source, wheels = work / "build-source", work / "wheels"
    _extract(commit, source)
    _run([sys.executable, "-m", "venv", work / "build-venv"])
    _run([_bin(work / "build-venv", "python"), "-m", "pip", "wheel", "--quiet", "--no-deps",
          "--disable-pip-version-check", "--wheel-dir", wheels, source])
    (wheel,) = wheels.glob("skillchecker-*.whl")
    return str(wheel)


def builtin_trees(work: Path, commit: str) -> dict[str, Path]:
    trees: dict[str, Path] = {}
    checkout = work / "checkout"
    _run(["git", "clone", "--quiet", "--no-checkout", REPO, checkout])
    _run(["git", "-C", checkout, "checkout", "--quiet", "--detach", commit])
    for fixture in sorted(p for p in (checkout / "tests/fixtures").iterdir() if p.is_dir()):
        trees[f"fixtures/{fixture.name}"] = fixture
    _extract(commit, work / "archive")
    trees["archive"] = work / "archive"
    _run([sys.executable, "-m", "venv", "--without-pip", checkout / ".venv"])
    trees["checkout"] = checkout
    # Named `skills` as an installed personal skills folder is (~/.copilot/skills): before 0.12.0,
    # outside a Git checkout, the `skill-file` glob `**/skills/*/**` matched through that name.
    skills = work / "personal" / "skills"
    shutil.copytree(checkout / SKILLS_FOLDER_SOURCE, skills, symlinks=True)
    (skills / ".skillchecker.yaml").write_text(SKILLS_FOLDER_CONFIG, encoding="utf-8")
    trees["skills-folder"] = skills
    return trees


def lint(program: Path, tree: Path, config: str, fmt: str) -> Run:
    proc = subprocess.run([str(program), "lint", ".", "--format", fmt, *CONFIGS[config]],
                          cwd=tree, env=_env(), capture_output=True, text=True,
                          encoding="utf-8", errors="replace")
    return Run(proc.returncode, proc.stdout, proc.stderr)


def _spec(value: str) -> str:
    """A pip requirement for --old or --new: a wheel's absolute path, or a version on PyPI."""
    if value.endswith(".whl"):
        if not Path(value).is_file():
            raise argparse.ArgumentTypeError(f"{value}: no such wheel")
        return str(Path(value).resolve())
    if not VERSION.fullmatch(value):
        raise argparse.ArgumentTypeError(f"{value} is neither a version nor a .whl file")
    return f"skillchecker=={value}"


def _new(value: str) -> str:
    return value if value == "build" else _spec(value)


def _target(value: str) -> tuple[str, Path]:
    name, sep, path = value.partition("=")
    if not sep:
        name, path = Path(value).resolve().name, value
    if not Path(path).is_dir():
        raise argparse.ArgumentTypeError(f"{path}: not a directory")
    return name, Path(path).resolve()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--old", type=_spec, required=True,
                        help="the version to compare with: a version on PyPI or a wheel")
    parser.add_argument("--new", type=_new, default="build",
                        help="a wheel, or 'build' to build one from HEAD (default)")
    parser.add_argument("--target", type=_target, action="append", default=[],
                        metavar="[NAME=]PATH", help="one more tree to lint (repeatable)")
    parser.add_argument("--expect", type=Path,
                        help="a YAML or JSON list of {target, rule}: the expected differences")
    args = parser.parse_args(argv)
    names = [name for name, _ in args.target]
    for name in names:
        if name in BUILTIN_TREES or name.startswith("fixtures/") or names.count(name) > 1:
            parser.error(f"--target {name}: the name of another tree; use NAME=PATH")
    try:
        expected = load_expected(args.expect) if args.expect else []
    except (OSError, ValueError, yaml.YAMLError) as e:
        parser.error(str(e))
    with tempfile.TemporaryDirectory(prefix="release-trials-") as tmp:
        work = Path(tmp).resolve()
        if not _outside_git(work):
            print(f"release_trials: {work} is in a Git checkout; set TMPDIR to a directory that "
                  "is not", file=sys.stderr)
            return 2
        try:
            commit = _run(["git", "-C", REPO, "rev-parse", "HEAD"]).strip()
            new = build_wheel(work, commit) if args.new == "build" else args.new
            specs = {"old": args.old, "new": new}
            programs = {version: install(work / version, spec) for version, spec in specs.items()}
            trees = builtin_trees(work, commit)
            versions = {version: _run([program, "--version"]).strip()
                        for version, program in programs.items()}
        except (RuntimeError, subprocess.CalledProcessError) as e:
            print(f"release_trials: {e}", file=sys.stderr)
            return 2
        for name, path in args.target:
            trees[name] = path
        for version, spec in specs.items():
            origin = "built from HEAD" if version == "new" and args.new == "build" else Path(spec).name
            print(f"{version}: {versions[version]} ({origin})")
        print(f"HEAD: {commit}")
        print()
        cases, differences = [], []
        for name, tree in trees.items():
            for config in CONFIGS:
                runs = {(version, fmt): lint(program, tree, config, fmt)
                        for version, program in programs.items() for fmt in FORMATS}
                cases.append((name, config, runs))
                differences += compare(name, config, runs)
    text, code = report(cases, differences, expected)
    print(text)
    return code


if __name__ == "__main__":
    sys.exit(main())
