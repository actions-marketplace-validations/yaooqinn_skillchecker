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
- each --target: a directory given on the command line, linted where it is, and each line
  [NAME=]PATH of the --targets file, such as the one scripts/corpus.py writes for the public
  repositories it clones.

A json difference is named by the rule of the finding that comes, goes or changes, or by
`summary`. Such a difference covers the findings of that rule wherever they are printed, and in
text, the summary line when the json summary changed; once those are left out of both runs,
any other change of stdout in either format, such as another order of the other findings or of
their keys, or another json layout, is a `stdout` difference.

Every difference fails the run unless the --expect file lists it: a YAML or JSON list of
entries `{target: NAME, rule: ID}`, where ID is a rule id, or `exit`, `summary`, `stdout` or
`stderr` for a difference that is not in a finding. An entry that matches no difference fails
the run too. Exit 0 when nothing fails, 1 when a difference is not expected or an entry is
unused, 2 when a trial cannot be set up.

Installing from PyPI and building the wheel need the network. PYTHONPATH is cleared for every
command it runs, so neither version can import the other's code.

Usage: python scripts/release_trials.py --old VERSION|WHEEL [--new build|WHEEL]
       [--target [NAME=]PATH]... [--targets FILE] [--expect FILE]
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
FINDING_KEY = ("id", "fingerprint", "path", "line", "message")
SUMMARY_PREFIX = "skillchecker: "
RUNNER_COMMAND = re.compile(r"##(?=\[|vso\[)")  # as emit._RUNNER_COMMAND
VERSION = re.compile(r"[0-9]+(\.[0-9]+)*((a|b|rc)[0-9]+)?(\.post[0-9]+)?(\.dev[0-9]+)?")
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
    """What one `skillchecker lint` printed and returned. Bytes that are not UTF-8 are kept as
    surrogate escapes, so two outputs differ as text exactly when they differ as bytes."""
    exit: int
    stdout: str
    stderr: str


@dataclass(frozen=True)
class Difference:
    target: str
    config: str  # a key of CONFIGS
    format: str  # one of FORMATS
    rule: str  # the id of the finding that differs, or exit, summary, stdout or stderr
    detail: str


@dataclass(frozen=True)
class Expected:
    target: str
    rule: str


def _decode(data: bytes) -> str:
    return data.decode("utf-8", "surrogateescape")


def _shown(text: str) -> str:
    """`text` printable: a byte that is not UTF-8 (a surrogate escape) as \\xNN, any other lone
    surrogate, which json can hold, as \\uNNNN."""
    return "".join(f"\\x{ord(c) - 0xdc00:02x}" if "\udc80" <= c <= "\udcff"
                   else f"\\u{ord(c):04x}" if "\ud800" <= c <= "\udfff" else c for c in text)


def _newline(text: str) -> str:
    """CRLF when every line of `text` ends so (as on Windows), else LF."""
    return "\r\n" if "\r\n" in text and text.count("\r\n") == text.count("\n") else "\n"


def _lines(text: str) -> list[str]:
    # split, not splitlines: a stray "\r" stays in its line, and a missing last newline shows.
    return text.split(_newline(text))


def _lf(text: str) -> str:
    return text.replace("\r\n", "\n") if _newline(text) == "\r\n" else text


def _changed_lines(old: list[str], new: list[str]) -> str:
    """The lines only one of `old` and `new` has, `-` for old and `+` for new; or, when both
    have the same lines, that their order differs."""
    removed, added = Counter(old) - Counter(new), Counter(new) - Counter(old)
    lines = ([f"- {line}" for line in removed.elements()]
             + [f"+ {line}" for line in added.elements()])
    return "\n".join(lines) or "the same lines in another order"


def _is_int(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _document(stdout: str) -> dict | None:
    """The json document on `stdout`, or None when it is not one this script reads: an object
    whose findings are objects with the FINDING_KEY fields, and whose summary holds counts."""
    try:
        doc = json.loads(stdout)
    except ValueError:
        return None
    if not isinstance(doc, dict):
        return None
    findings, summary = doc.get("findings"), doc.get("summary")
    if not (isinstance(findings, list) and all(
            isinstance(f, dict) and all(isinstance(f.get(k), str)
                                        for k in ("id", "fingerprint", "path", "message"))
            and "line" in f and (f["line"] is None or _is_int(f["line"])) for f in findings)):
        return None
    if not (isinstance(summary, dict) and isinstance(summary.get("files"), dict)
            and all(_is_int(n) for n in summary["files"].values())
            and all(isinstance(summary.get(k), list) for k in ("hosts", "packs"))
            and all(_is_int(summary.get(k)) for k in ("findings", "accepted"))):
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
    """What the json runs of a case say: both documents, the rules with a finding that comes,
    goes or changes, and whether the summary changed."""
    old: dict
    new: dict
    rules: frozenset[str]
    summary_changed: bool


def _finding_differences(old_only: list[dict], new_only: list[dict]) -> list[tuple[str, str]]:
    """(rule id, detail) for each finding in `old_only` (lost, -) and `new_only` (new, +); a lost
    and a new one with the same FINDING_KEY fields are one finding whose other fields changed."""
    def by_key(findings: list[dict]) -> dict[tuple, list[dict]]:
        grouped: dict[tuple, list[dict]] = {}
        for f in sorted(findings, key=_record):
            grouped.setdefault(tuple(json.dumps(f[k]) for k in FINDING_KEY), []).append(f)
        return grouped

    lost, new = by_key(old_only), by_key(new_only)
    out = []
    for key in sorted(lost.keys() | new.keys()):
        before, after = lost.get(key, []), new.get(key, [])
        for b, a in zip(before, after):
            fields = sorted(k for k in b.keys() | a.keys() if _value(b, k) != _value(a, k))
            out.append((b["id"], f"~ {_where(b)}: {', '.join(fields)} changed"))
        out += [(f["id"], f"- {_where(f)}") for f in before[len(after):]]
        out += [(f["id"], f"+ {_where(f)}") for f in after[len(before):]]
    return out


def _value(obj: dict, key: str) -> str | None:
    """A field as json, so that 1 and true or null and a missing field differ."""
    return json.dumps(obj[key]) if key in obj else None


def _stream_change(old: str, new: str) -> str:
    if _lines(old) == _lines(new):
        return f"line endings {_newline(old)!r} -> {_newline(new)!r}"
    return _changed_lines(_lines(old), _lines(new))


def _common_differences(old: Run, new: Run) -> list[tuple[str, str]]:
    out = []
    if old.exit != new.exit:
        out.append(("exit", f"{old.exit} -> {new.exit}"))
    if old.stderr != new.stderr:
        out.append(("stderr", _stream_change(old.stderr, new.stderr)))
    if _newline(old.stdout) != _newline(new.stdout):
        out.append(("stdout", f"line endings {_newline(old.stdout)!r} -> {_newline(new.stdout)!r}"))
    return out


def _summary_change(old: dict, new: dict) -> str:
    """The fields of two json summaries that differ, a field of `files` as `files.KIND`."""
    changes = []
    for key in sorted(old.keys() | new.keys()):
        before, after = old.get(key), new.get(key)
        if isinstance(before, dict) and isinstance(after, dict):
            changes += [f"{key}.{sub}: {_value(before, sub)} -> {_value(after, sub)}"
                        for sub in sorted(before.keys() | after.keys())
                        if _value(before, sub) != _value(after, sub)]
        elif _value(old, key) != _value(new, key):
            changes.append(f"{key}: {_value(old, key)} -> {_value(new, key)}")
    return ", ".join(changes) or "keys in another order"


def _others(doc: dict, rules: frozenset[str]) -> str:
    """The findings of the rules not in `rules`, in order, each with its keys in order."""
    return json.dumps([f for f in doc["findings"] if f["id"] not in rules])


def compare_json(old: Run, new: Run) -> tuple[list[tuple[str, str]], JsonChange | None]:
    """(rule, detail) for each difference between two `--format json` runs, and what changed
    in their data; None in place of the change when either stdout is not a document."""
    out = _common_differences(old, new)
    old_doc, new_doc = _document(old.stdout), _document(new.stdout)
    if old_doc is None or new_doc is None:
        if _lines(old.stdout) != _lines(new.stdout):  # a change of line endings alone is above
            out.append(("stdout", _changed_lines(_lines(old.stdout), _lines(new.stdout))))
        return out, None
    old_records = Counter(map(_record, old_doc["findings"]))
    new_records = Counter(map(_record, new_doc["findings"]))
    old_only = [json.loads(r) for r in (old_records - new_records).elements()]
    new_only = [json.loads(r) for r in (new_records - old_records).elements()]
    change = JsonChange(old_doc, new_doc, frozenset(f["id"] for f in old_only + new_only),
                        json.dumps(old_doc["summary"]) != json.dumps(new_doc["summary"]))
    out += _finding_differences(old_only, new_only)
    if change.summary_changed:
        out.append(("summary", _summary_change(old_doc["summary"], new_doc["summary"])))
    rest = [k for k in sorted(old_doc.keys() | new_doc.keys())
            if k not in ("findings", "summary") and _value(old_doc, k) != _value(new_doc, k)]
    if rest:
        out.append(("stdout", f"{', '.join(rest)} changed"))
    elif list(old_doc) != list(new_doc):
        out.append(("stdout", f"top-level keys in another order: {list(old_doc)} -> "
                              f"{list(new_doc)}"))
    # A difference of a rule covers its findings wherever they are; those of the other rules
    # must come in the same order, with their keys in the same order.
    if _others(old_doc, change.rules) != _others(new_doc, change.rules):
        out.append(("stdout", "the findings of the other rules are in another order, or their "
                              "keys are"))
    old_text, new_text = _lf(old.stdout), _lf(new.stdout)
    if (old_text == _layout(old_doc)) != (new_text == _layout(new_doc)) or (
            old_text != _layout(old_doc) and old_text != new_text):
        out.append(("stdout", "another json layout, or one this script cannot tell from the data"))
    return out, change


def _plain(text: str) -> str:
    # As emit.plain: a character that is not printable shows as its Python escape, and the
    # second '#' of a CI runner command marker too.
    text = "".join(c if c.isprintable() else c.encode("unicode_escape").decode("ascii")
                   for c in text)
    return RUNNER_COMMAND.sub(lambda _: "#\\x23", text)


def _text_line(finding: dict) -> str:
    """A finding's line in the text format (emit.to_text)."""
    path, line = finding["path"], finding["line"]
    where = path if line is None else f"{path}:{line}"
    text = _plain(f"{where}: {finding.get('severity')} {finding['id']} [{finding.get('host')}] "
                  f"{finding['message']}")
    return "./" + text if text.lstrip().startswith("::") else text


def _count(n: int, noun: str) -> str:
    return f"{n} {noun}" if n == 1 else f"{n} {noun}s"


CHECKED = re.compile(re.escape(SUMMARY_PREFIX) + r"(0|[1-9][0-9]*) file(s?) checked")


def _is_summary_line(line: str, summary: dict) -> bool:
    """Whether `line` is the text summary line that the json `summary` stands for
    (emit._summary_line). Json does not give the number of files checked, which counts a file
    of two kinds once: it lies between the largest count of a kind and their sum."""
    kinds = ", ".join(f"{n} {kind}" for kind, n in summary["files"].items() if n)
    rest = _plain((f" ({kinds})" if kinds else "")
                  + f"; hosts: {', '.join(map(str, summary['hosts']))}; rule packs: "
                  f"{', '.join(map(str, summary['packs'])) or 'none'}; "
                  f"{_count(summary['findings'], 'finding')}, {summary['accepted']} accepted by "
                  "the baseline")
    match = CHECKED.match(line)
    if match is None or line[match.end():] != rest:
        return False
    try:
        checked = int(match[1])
    except ValueError:  # more digits than int() reads
        return False
    counts = [n for n in summary["files"].values() if n]
    return (match[2] == "s") == (checked != 1) and max(counts, default=0) <= checked <= sum(counts)


def _text_without(lines: list[str], doc: dict, change: JsonChange) -> tuple[list[str], Counter]:
    """The text lines of a run without the lines of the findings of `change.rules` that the json
    run of the same version reports, and, when the summary changed, with the summary line that
    its json summary stands for in place of that line; and the lines of those findings that the
    text does not print."""
    missing = Counter(_text_line(f) for f in doc["findings"] if f["id"] in change.rules)
    summary_left = change.summary_changed
    out = []
    for line in lines:
        if missing[line] > 0:
            missing[line] -= 1
        elif summary_left and _is_summary_line(line, doc["summary"]):
            out.append("<the summary line, as the json summary says>")
            summary_left = False
        else:
            out.append(line)
    return out, +missing


def compare_text(old: Run, new: Run, change: JsonChange | None) -> list[tuple[str, str]]:
    """(rule, detail) for each difference between two `--format text` runs that `change`, from
    the json runs of the same case, does not cover. The lines of the findings of its rules are
    left out wherever they are, and when the summary changed, a summary line that matches its
    json summary stands for itself; the rest must be the same lines in the same order, and each
    version's text must print the findings of those rules its json reports, or it is a `stdout`
    difference."""
    out = _common_differences(old, new)
    old_lines, new_lines = _lines(old.stdout), _lines(new.stdout)
    if change is not None:
        old_lines, old_missing = _text_without(old_lines, change.old, change)
        new_lines, new_missing = _text_without(new_lines, change.new, change)
        not_printed = ([f"not printed by the old version: {line}"
                        for line in (old_missing - new_missing).elements()]
                       + [f"not printed by the new version: {line}"
                          for line in (new_missing - old_missing).elements()])
        if not_printed:
            out.append(("stdout", "\n".join(not_printed)))
    if old_lines != new_lines:
        out.append(("stdout", _changed_lines(old_lines, new_lines)))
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


def _counts(json_run: Run, text_run: Run) -> tuple[str, str]:
    """The number of findings a json run reports and of files its text run says it checked,
    or '-'."""
    doc = _document(json_run.stdout)
    checked = [m[1] for m in map(CHECKED.match, _lines(text_run.stdout)) if m]
    return ("-" if doc is None else str(len(doc["findings"])),
            checked[-1] if checked else "-")


def _change(old: str, new: str) -> str:
    return old if old == new else f"{old} -> {new}"


def report(cases: list[tuple[str, str, dict[tuple[str, str], Run]]], differences: list[Difference],
           expected: list[Expected]) -> tuple[str, int]:
    """The table of cases and the list of differences, and the exit code."""
    unexpected, unused = judge(differences, expected)
    rows = [("tree", "config", "exit", "files", "findings", "result")]
    for target, config, runs in cases:
        old_findings, old_files = _counts(runs["old", "json"], runs["old", "text"])
        new_findings, new_files = _counts(runs["new", "json"], runs["new", "text"])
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
    return _shown("\n".join(lines)), 1 if unexpected or unused else 0


def _env() -> dict[str, str]:
    # No PYTHONPATH, so that neither version imports other code; no Git variables that point
    # the Git commands here at another repository.
    env = {k: v for k, v in os.environ.items()
           if k not in ("PYTHONPATH", "GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE")}
    env["PYTHONIOENCODING"] = "utf-8"
    return env


def _run(cmd: list) -> str:
    proc = subprocess.run([str(c) for c in cmd], env=_env(), capture_output=True)
    if proc.returncode != 0:
        raise RuntimeError(f"{' '.join(map(str, cmd))} exited {proc.returncode}:\n"
                           f"{_shown(_decode(proc.stdout))}{_shown(_decode(proc.stderr))}")
    return _shown(_decode(proc.stdout))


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
    proc = subprocess.run(["git", "-C", REPO, "archive", "--format=tar", commit], env=_env(),
                          capture_output=True)
    if proc.returncode != 0:
        raise RuntimeError(f"git archive {commit} exited {proc.returncode}:\n"
                           f"{_shown(_decode(proc.stderr))}")
    with tarfile.open(fileobj=io.BytesIO(proc.stdout)) as tar:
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
    # --symlinks: where venv copies by default (Windows), the trial would have no link to walk.
    venv = checkout / ".venv"
    _run(_python(None, "-m", "venv", "--without-pip", "--symlinks", venv))
    if not any(p.is_symlink() and checkout not in p.resolve().parents for p in venv.rglob("*")):
        raise RuntimeError(f"{venv} holds no link that leads out of the checkout")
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
    try:
        if not sep:
            name, path = Path(value).resolve().name, value
        if not name:
            raise argparse.ArgumentTypeError(f"{value}: no name; use NAME=PATH")
        if not path or not Path(path).is_dir():
            raise argparse.ArgumentTypeError(f"{path}: not a directory")
        return name, Path(path).resolve()
    except (OSError, RuntimeError) as e:  # before Python 3.13, a link loop is a RuntimeError
        raise argparse.ArgumentTypeError(f"{value}: {e}") from e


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
    parser.add_argument("--targets", type=Path, metavar="FILE",
                        help="more trees: a UTF-8 file of one [NAME=]PATH per line, as "
                             "scripts/corpus.py writes")
    parser.add_argument("--expect", type=Path,
                        help="a YAML or JSON list of {target, rule}: the expected differences")
    args = parser.parse_args(argv)
    if args.targets:
        try:
            lines = args.targets.read_text(encoding="utf-8").splitlines()
            args.target += [_target(line) for line in lines if line.strip()]
        except (OSError, ValueError, argparse.ArgumentTypeError) as e:
            parser.error(f"--targets {args.targets}: {e}")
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
    except (OSError, RuntimeError, tarfile.TarError) as e:
        print(f"release_trials: {e}", file=sys.stderr)
        return 2
    text, code = report(cases, differences, expected)
    print(text)
    return code


if __name__ == "__main__":
    sys.exit(main())
