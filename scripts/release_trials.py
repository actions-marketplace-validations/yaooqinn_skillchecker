"""Lint the same trees with two skillchecker versions and report each difference.

A release runs it before it is tagged: the last release against a wheel built from HEAD. Each
version is installed from PyPI or a wheel into a virtual environment of its own. In each tree it
runs `skillchecker lint .` with the tree's own config and with all six hosts, each with
`--format json` and with `--format text`, and compares the exit code, stdout and stderr, the
JSON summary, and the findings by id, fingerprint, path, line and message. The trees:

- fixtures/NAME: each directory under tests/fixtures, in a checkout of HEAD;
- archive: a `git archive` copy of HEAD, which is not a Git checkout;
- checkout: a checkout of HEAD with a virtual environment created in `.venv`, whose links lead
  out of the tree, and a config whose kinds each leave `.venv` out (0.11.0 reported those
  links, #292);
- skills-folder: the skills of tests/fixtures/repo copied to a directory outside any Git
  checkout and linted as the root, as an installed personal skills folder is, with a
  `host-roots` config (0.12.0 skipped the files beside each SKILL.md there, #314);
- each --target: a directory given on the command line, linted where it is.

A json difference is named by the rule of the finding that comes, goes or changes, or by
`summary`. In text, the lines of those findings and the summary line follow from the json
differences; any other change of stdout in either format, such as another order of the
findings both versions report, of keys, or another json layout, is a `stdout` difference.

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
SUMMARY_PREFIX = "skillchecker: "
VERSION = re.compile(r"\d+(\.\d+)*([a-z]+\d+)?")
SKILLS_FOLDER_SOURCE = Path("tests/fixtures/repo/.agents/skills")
BUILTIN_TREES = ("archive", "checkout", "skills-folder")  # and fixtures/NAME
# As in #292: a checkout whose config replaces the kinds and leaves its virtual environment out
# of each, with no top-level exclude. 0.11.0 reported the links in `.venv` there.
CHECKOUT_CONFIG = """\
version: 1
hosts: [spec]
kinds:
  skill: {globs: ["**/SKILL.md"], exclude: [".venv/**"]}
  skill-file: {globs: ["**/skills/*/**"], exclude: [".venv/**", "**/SKILL.md"]}
"""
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


def _lines(text: str) -> list[str]:
    # split, not splitlines: a "\r" stays in its line, and a missing last newline shows.
    return text.split("\n")


def _without(lines: list, gone: Counter) -> list:
    """`lines` without the items of `gone`, each dropped as often as it counts."""
    left, out = Counter(gone), []
    for line in lines:
        if left[line] > 0:
            left[line] -= 1
        else:
            out.append(line)
    return out


def _changed_lines(old: str, new: str) -> str:
    """The lines only one of `old` and `new` has, `-` for old and `+` for new; or, when both
    have the same lines, that their order differs."""
    removed = Counter(_lines(old)) - Counter(_lines(new))
    added = Counter(_lines(new)) - Counter(_lines(old))
    lines = [f"- {line}" for line in removed.elements()] + [f"+ {line}" for line in added.elements()]
    return "\n".join(lines) or "the same lines in another order"


def _document(stdout: str) -> dict | None:
    """The json document on `stdout`, or None when it is not one this script reads: an object
    whose findings are objects with the FINDING_KEY fields, and whose summary holds counts of
    files by kind."""
    try:
        doc = json.loads(stdout)
    except ValueError:
        return None
    if not isinstance(doc, dict):
        return None
    findings, summary = doc.get("findings"), doc.get("summary")
    if not (isinstance(findings, list)
            and all(isinstance(f, dict) and all(k in f for k in FINDING_KEY) for f in findings)):
        return None
    if not (isinstance(summary, dict) and isinstance(summary.get("files"), dict)
            and all(isinstance(n, int) for n in summary["files"].values())):
        return None
    return doc


def _layout(doc: dict) -> str:
    """`doc` as skillchecker prints it (emit.to_json)."""
    return json.dumps(doc, indent=1) + "\n"


def _record(finding: dict) -> str:
    return json.dumps(finding, sort_keys=True)


def _where(finding: dict) -> str:
    path, line = finding["path"], finding["line"]
    where = path if line is None else f"{path}:{line}"
    return f"{where} {finding['fingerprint']} {finding['message']}"


@dataclass(frozen=True)
class JsonChange:
    """What the json runs of a case say changed: the findings only the old run reports and
    those only the new one reports, whole, and whether the summary changed."""
    old_only: list[dict]
    new_only: list[dict]
    summary_changed: bool


def _finding_differences(old_only: list[dict], new_only: list[dict]) -> list[tuple[str, str]]:
    """(rule id, detail) for each finding in `old_only` (lost, -) and `new_only` (new, +); a lost
    and a new one with the same FINDING_KEY fields are one finding whose other fields changed."""
    def by_key(findings: list[dict]) -> dict[tuple, list[dict]]:
        grouped: dict[tuple, list[dict]] = {}
        for f in sorted(findings, key=_record):
            grouped.setdefault(tuple(repr(f[k]) for k in FINDING_KEY), []).append(f)
        return grouped

    lost, new = by_key(old_only), by_key(new_only)
    out = []
    for key in sorted(lost.keys() | new.keys()):
        before, after = lost.get(key, []), new.get(key, [])
        for b, a in zip(before, after):
            fields = sorted(k for k in b.keys() | a.keys() if b.get(k, None) != a.get(k, None)
                            or (k in b) != (k in a))
            out.append((b["id"], f"~ {_where(b)}: {', '.join(fields)} changed"))
        out += [(f["id"], f"- {_where(f)}") for f in before[len(after):]]
        out += [(f["id"], f"+ {_where(f)}") for f in after[len(before):]]
    return out


def _key_orders(doc: dict) -> list[list[str]]:
    """The key order of each object whose order a reader might rely on: the document, the
    summary, its files, and the first finding (skillchecker writes all findings alike)."""
    objects = [doc, doc["summary"], doc["summary"]["files"]] + doc["findings"][:1]
    return [list(o) for o in objects]


def _same_order(old: list[str], new: list[str]) -> bool:
    return [k for k in old if k in new] == [k for k in new if k in old]


def _common_differences(old: Run, new: Run) -> list[tuple[str, str]]:
    out = []
    if old.exit != new.exit:
        out.append(("exit", f"{old.exit} -> {new.exit}"))
    if old.stderr != new.stderr:
        out.append(("stderr", _changed_lines(old.stderr, new.stderr)))
    return out


def _summary_change(old: dict, new: dict) -> str:
    """The fields of two json summaries that differ, a field of `files` as `files.KIND`."""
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


def compare_json(old: Run, new: Run) -> tuple[list[tuple[str, str]], JsonChange | None]:
    """(rule, detail) for each difference between two `--format json` runs, and what changed
    in their data; None in place of the change when either stdout is not a document."""
    out = _common_differences(old, new)
    old_doc, new_doc = _document(old.stdout), _document(new.stdout)
    if old_doc is None or new_doc is None:
        if old.stdout != new.stdout:
            out.append(("stdout", _changed_lines(old.stdout, new.stdout)))
        return out, None
    old_records = Counter(map(_record, old_doc["findings"]))
    new_records = Counter(map(_record, new_doc["findings"]))
    change = JsonChange([json.loads(r) for r in (old_records - new_records).elements()],
                        [json.loads(r) for r in (new_records - old_records).elements()],
                        old_doc["summary"] != new_doc["summary"])
    out += _finding_differences(change.old_only, change.new_only)
    if change.summary_changed:
        out.append(("summary", _summary_change(old_doc["summary"], new_doc["summary"])))
    rest = [k for k in sorted(old_doc.keys() | new_doc.keys())
            if k not in ("findings", "summary") and old_doc.get(k) != new_doc.get(k)]
    if rest:
        out.append(("stdout", f"{', '.join(rest)} changed"))
    # What the data changes above cannot explain: the order of the findings both report, the
    # order of keys, and the layout of the text.
    if (_without(list(map(_record, old_doc["findings"])), old_records - new_records)
            != _without(list(map(_record, new_doc["findings"])), new_records - old_records)):
        out.append(("stdout", "the findings both versions report are in another order"))
    if not all(map(_same_order, _key_orders(old_doc), _key_orders(new_doc))):
        out.append(("stdout", "keys in another order"))
    if (old.stdout == _layout(old_doc)) != (new.stdout == _layout(new_doc)) or (
            old.stdout != _layout(old_doc) and old.stdout != new.stdout):
        out.append(("stdout", "another layout, or one this script cannot tell from the data"))
    return out, change


def _text_line(finding: dict) -> str:
    """A finding's line in the text format (emit.to_text), for a message that needs no escape."""
    path, line = finding["path"], finding["line"]
    where = path if line is None else f"{path}:{line}"
    return f"{where}: {finding.get('severity')} {finding['id']} [{finding.get('host')}] " \
           f"{finding['message']}"


def compare_text(old: Run, new: Run, change: JsonChange | None) -> list[tuple[str, str]]:
    """(rule, detail) for each difference between two `--format text` runs that `change`, from
    the json runs of the same case, does not explain. It explains the lines of the findings that
    come and go, and when the summary changed, one summary line in place of another; any other
    line that comes or goes, or does not come or go as `change` says, and any other order of
    the lines both runs print, is a `stdout` difference."""
    out = _common_differences(old, new)
    old_lines, new_lines = _lines(old.stdout), _lines(new.stdout)
    removed = Counter(old_lines) - Counter(new_lines)
    added = Counter(new_lines) - Counter(old_lines)
    gone, come = Counter(), Counter()
    if change is not None:
        gone, come = Counter(map(_text_line, change.old_only)), Counter(map(_text_line, change.new_only))
        gone, come = gone - come, come - gone  # a change that the text does not show
        summaries = ([line for line in removed if line.startswith(SUMMARY_PREFIX)],
                     [line for line in added if line.startswith(SUMMARY_PREFIX)])
        if change.summary_changed and all(len(s) == 1 for s in summaries):
            gone[summaries[0][0]] += 1
            come[summaries[1][0]] += 1
    lines = ([f"- {line}" for line in (removed - gone).elements()]
             + [f"+ {line}" for line in (added - come).elements()]
             + [f"still printed: {line}" for line in (gone - removed).elements()]
             + [f"not printed: {line}" for line in (come - added).elements()])
    if lines:
        out.append(("stdout", "\n".join(lines)))
    elif _without(old_lines, removed) != _without(new_lines, added):
        out.append(("stdout", "the lines both versions print are in another order"))
    return out


def compare(target: str, config: str, runs: dict[tuple[str, str], Run]) -> list[Difference]:
    """The differences between the old and the new version on one tree with one config.
    `runs` maps (version, format), version "old" or "new", to its run."""
    json_found, change = compare_json(runs["old", "json"], runs["new", "json"])
    text_found = compare_text(runs["old", "text"], runs["new", "text"], change)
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
        if Expected(entry["target"], entry["rule"]) in out:
            raise ValueError(f"{path}: entry {i + 1} repeats an earlier one: {entry!r}")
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
    if doc is None:
        return "-", "-"
    return str(len(doc["findings"])), str(sum(doc["summary"]["files"].values()))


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


def _env() -> dict[str, str]:
    # No PYTHONPATH, so that neither version imports other code; no Git variables that point
    # the Git commands here at another repository.
    env = {k: v for k, v in os.environ.items()
           if k not in ("PYTHONPATH", "GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE")}
    env["PYTHONIOENCODING"] = "utf-8"
    return env


def _decode(data: bytes) -> str:
    # No newline translation, and each byte that is not UTF-8 kept as an escape, so that two
    # outputs that differ in bytes differ as text.
    return data.decode("utf-8", "backslashreplace")


def _run(cmd: list) -> str:
    proc = subprocess.run([str(c) for c in cmd], env=_env(), capture_output=True)
    if proc.returncode != 0:
        raise RuntimeError(f"{' '.join(map(str, cmd))} exited {proc.returncode}:\n"
                           f"{_decode(proc.stdout)}{_decode(proc.stderr)}")
    return _decode(proc.stdout)


def _bin(venv: Path, name: str) -> Path:
    return venv / ("Scripts" if os.name == "nt" else "bin") / name


def _python(venv: Path | None, *args) -> list:
    """A command that runs a module with the Python of `venv` (this one's with None), isolated
    (-I) so that no module in the current directory shadows it."""
    return [sys.executable if venv is None else _bin(venv, "python"), "-I", *args]


def install(venv: Path, spec: str) -> Path:
    """A virtual environment at `venv` with `spec` installed; its skillchecker program."""
    _run(_python(None, "-m", "venv", venv))
    _run(_python(venv, "-m", "pip", "install", "--quiet", "--disable-pip-version-check", spec))
    program = _bin(venv, "skillchecker.exe" if os.name == "nt" else "skillchecker")
    if not program.is_file():
        raise RuntimeError(f"{spec} installs no skillchecker program")
    return program


def _extract(commit: str, dest: Path) -> None:
    data = subprocess.run(["git", "-C", REPO, "archive", "--format=tar", commit], env=_env(),
                          capture_output=True, check=True).stdout
    with tarfile.open(fileobj=io.BytesIO(data)) as tar:
        tar.extractall(dest, **({"filter": "data"} if hasattr(tarfile, "data_filter") else {}))


def _outside_git(path: Path) -> bool:
    # As skillchecker tells a Git checkout: a `.git` entry in the folder or one above it.
    return not any((p / ".git").exists() for p in (path, *path.parents))


def build_wheel(work: Path, commit: str) -> str:
    source, wheels = work / "build-source", work / "wheels"
    _extract(commit, source)
    _run(_python(None, "-m", "venv", work / "build-venv"))
    _run(_python(work / "build-venv", "-m", "pip", "wheel", "--quiet", "--no-deps",
                 "--disable-pip-version-check", "--wheel-dir", wheels, source))
    built = list(wheels.glob("skillchecker-*.whl"))
    if len(built) != 1:
        raise RuntimeError(f"building {commit} gave {len(built)} skillchecker wheels, not one")
    return str(built[0])


def builtin_trees(work: Path, commit: str) -> dict[str, Path]:
    trees: dict[str, Path] = {}
    checkout = work / "checkout"
    _run(["git", "clone", "--quiet", "--no-checkout", REPO, checkout])
    _run(["git", "-C", checkout, "checkout", "--quiet", "--detach", commit])
    for fixture in sorted(p for p in (checkout / "tests/fixtures").iterdir() if p.is_dir()):
        trees[f"fixtures/{fixture.name}"] = fixture
    _extract(commit, work / "archive")
    trees["archive"] = work / "archive"
    _run(_python(None, "-m", "venv", "--without-pip", checkout / ".venv"))
    (checkout / ".skillchecker.yaml").write_text(CHECKOUT_CONFIG, encoding="utf-8")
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
                          cwd=tree, env=_env(), capture_output=True)
    return Run(proc.returncode, _decode(proc.stdout), _decode(proc.stderr))


def _spec(value: str) -> str:
    """A pip requirement for --old: a wheel's absolute path, or a version on PyPI."""
    if value.endswith(".whl"):
        return _wheel(value)
    if not VERSION.fullmatch(value):
        raise argparse.ArgumentTypeError(f"{value} is neither a version nor a .whl file")
    return f"skillchecker=={value}"


def _wheel(value: str) -> str:
    """A pip requirement for --new: 'build', or a wheel's absolute path."""
    if value == "build":
        return value
    if not (value.endswith(".whl") and Path(value).is_file()):
        raise argparse.ArgumentTypeError(f"{value}: no such wheel")
    return str(Path(value).resolve())


def _target(value: str) -> tuple[str, Path]:
    name, sep, path = value.partition("=")
    if not sep:
        name, path = Path(value).resolve().name, value
    if not name:
        raise argparse.ArgumentTypeError(f"{value}: no name; use NAME=PATH")
    if not Path(path).is_dir():
        raise argparse.ArgumentTypeError(f"{path}: not a directory")
    return name, Path(path).resolve()


def run_trials(work: Path, args: argparse.Namespace) -> tuple[list, list[Difference]]:
    """Set up both versions and the trees in `work`, and lint each tree with each version."""
    if not _outside_git(work):
        raise RuntimeError(f"{work} is in a Git checkout; set TMPDIR to a directory that is not")
    commit = _run(["git", "-C", REPO, "rev-parse", "HEAD"]).strip()
    specs = {"old": args.old, "new": build_wheel(work, commit) if args.new == "build" else args.new}
    programs = {version: install(work / version, spec) for version, spec in specs.items()}
    trees = builtin_trees(work, commit) | dict(args.target)
    for version, spec in specs.items():
        origin = "built from HEAD" if version == "new" and args.new == "build" else Path(spec).name
        print(f"{version}: {_run([programs[version], '--version']).strip()} ({origin})")
    print(f"HEAD: {commit}\n", flush=True)
    cases, differences = [], []
    for name, tree in trees.items():
        for config in CONFIGS:
            runs = {(version, fmt): lint(program, tree, config, fmt)
                    for version, program in programs.items() for fmt in FORMATS}
            cases.append((name, config, runs))
            differences += compare(name, config, runs)
    return cases, differences


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--old", type=_spec, required=True,
                        help="the version to compare with: a version on PyPI or a wheel")
    parser.add_argument("--new", type=_wheel, default="build",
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
    try:
        with tempfile.TemporaryDirectory(prefix="release-trials-") as tmp:
            cases, differences = run_trials(Path(tmp).resolve(), args)
    except (OSError, RuntimeError, subprocess.CalledProcessError, tarfile.TarError) as e:
        print(f"release_trials: {e}", file=sys.stderr)
        return 2
    text, code = report(cases, differences, expected)
    print(text)
    return code


if __name__ == "__main__":
    sys.exit(main())
