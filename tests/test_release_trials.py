"""The comparison logic of scripts/release_trials.py, on outputs made up here: nothing installs
or runs skillchecker."""
import argparse
import importlib.util
import json
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "release_trials.py"


@pytest.fixture(scope="module")
def trials():
    spec = importlib.util.spec_from_file_location("release_trials", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def finding(rule="spec.unknown-key", path="a/SKILL.md", line=4, fingerprint="0123456789abcdef-1",
            message="key not in the table", severity="error"):
    return {"id": rule, "path": path, "line": line, "host": rule.split(".")[0],
            "severity": severity, "source": "https://example.test", "message": message,
            "fingerprint": fingerprint}


def text_line(f):
    where = f["path"] if f["line"] is None else f"{f['path']}:{f['line']}"
    return f"{where}: {f['severity']} {f['id']} [{f['host']}] {f['message']}"


def outputs(trials, findings, files=None, code=1, stderr="", checked=None):
    """The json and text runs of one version, laid out as skillchecker lays them out. `checked`
    is the number of files checked, by default the sum of the kinds."""
    files = files or {"skill": 1}
    doc = {"tool": "skillchecker", "findings": findings,
           "summary": {"files": files, "hosts": ["spec"], "packs": [],
                       "findings": len(findings), "accepted": 0}}
    text = "".join(text_line(f) + "\n" for f in findings)
    kinds = ", ".join(f"{n} {kind}" for kind, n in files.items() if n)
    checked = sum(files.values()) if checked is None else checked
    text += (f"skillchecker: {checked} file{'' if checked == 1 else 's'} checked ({kinds}); "
             f"hosts: spec; rule packs: none; {len(findings)} finding"
             f"{'' if len(findings) == 1 else 's'}, 0 accepted by the baseline\n")
    json_run = trials.Run(code, json.dumps(doc, indent=1) + "\n", stderr)
    return json_run, trials.Run(code, text, stderr)


def case(trials, old, new, **kw):
    """The four runs of one case: `old` and `new` are lists of findings; a keyword that starts
    with old_ or new_ goes to that version's outputs."""
    pick = {v: {k[len(v) + 1:]: a for k, a in kw.items() if k.startswith(v + "_")}
            for v in ("old", "new")}
    old_json, old_text = outputs(trials, old, **pick["old"])
    new_json, new_text = outputs(trials, new, **pick["new"])
    return {("old", "json"): old_json, ("old", "text"): old_text,
            ("new", "json"): new_json, ("new", "text"): new_text}


def found(trials, runs):
    return [(d.format, d.rule, d.detail) for d in trials.compare("t", "own", runs)]


def replace(run, old, new, trials):
    assert old in run.stdout
    return trials.Run(run.exit, run.stdout.replace(old, new), run.stderr)


def test_the_same_outputs_give_no_difference(trials):
    assert found(trials, case(trials, [finding()], [finding()])) == []


def test_a_finding_only_one_version_reports_is_a_difference_of_its_rule(trials):
    gone = finding(rule="repo.no-home-path", path="demo/references/setup.md", line=3,
                   fingerprint="d9e41bd9fabe87ed-1", message="home directory path")
    runs = case(trials, [finding(), gone], [finding()],
                old_files={"skill": 1, "skill-file": 1}, new_files={"skill": 1, "skill-file": 0})
    # The text lines of the lost finding and of the summary follow from the json differences.
    assert found(trials, runs) == [
        ("json", "repo.no-home-path",
         "- demo/references/setup.md:3 d9e41bd9fabe87ed-1 home directory path"),
        ("json", "summary", "files.skill-file: 1 -> 0, findings: 2 -> 1")]


@pytest.mark.parametrize("change", [{"line": 5}, {"path": "b/SKILL.md"},
                                    {"message": "another message"}])
def test_a_finding_with_another_key_field_is_one_lost_and_one_new(trials, change):
    moved = finding(**change)
    assert sorted(found(trials, case(trials, [finding()], [moved]))) == [
        ("json", "spec.unknown-key", f"+ {moved['path']}:{moved['line']} 0123456789abcdef-1 "
                                     f"{moved['message']}"),
        ("json", "spec.unknown-key", "- a/SKILL.md:4 0123456789abcdef-1 key not in the table")]


def test_a_new_fingerprint_alone_changes_no_text_line(trials):
    runs = case(trials, [finding()], [finding(fingerprint="0123456789abcdef-2")])
    assert [(f, r) for f, r, _ in found(trials, runs)] == [("json", "spec.unknown-key")] * 2


def test_a_text_change_beside_a_new_fingerprint_is_a_stdout_difference(trials):
    runs = case(trials, [finding()], [finding(fingerprint="0123456789abcdef-2")])
    runs["new", "text"] = replace(runs["new", "text"], " [spec] ", " (spec) ", trials)
    assert [(f, r) for f, r, _ in found(trials, runs)] == [
        ("json", "spec.unknown-key"), ("json", "spec.unknown-key"), ("text", "stdout"),
        ("text", "stdout")]
    _, code = trials.report([("t", "own", runs)], trials.compare("t", "own", runs),
                            [trials.Expected("t", "spec.unknown-key")])
    assert code == 1


def test_a_finding_whose_other_fields_change_is_reported_with_them(trials):
    runs = case(trials, [finding()], [finding(severity="warning")])
    assert found(trials, runs) == [
        ("json", "spec.unknown-key",
         "~ a/SKILL.md:4 0123456789abcdef-1 key not in the table: severity changed")]


def test_findings_with_the_same_key_are_counted_one_by_one(trials):
    error, warning = finding(), finding(severity="warning")
    assert found(trials, case(trials, [error, warning], [error])) == [
        ("json", "spec.unknown-key", "- a/SKILL.md:4 0123456789abcdef-1 key not in the table"),
        ("json", "summary", "findings: 2 -> 1")]
    assert found(trials, case(trials, [error, error, warning], [error, warning, warning])) == [
        ("json", "spec.unknown-key",
         "~ a/SKILL.md:4 0123456789abcdef-1 key not in the table: severity changed")]


def test_a_field_only_the_new_version_writes_is_named(trials):
    added = dict(finding(), column=7)
    assert found(trials, case(trials, [finding()], [added])) == [
        ("json", "spec.unknown-key",
         "~ a/SKILL.md:4 0123456789abcdef-1 key not in the table: column changed")]


def test_exit_code_and_stderr_are_compared_in_each_format(trials):
    runs = case(trials, [], [], old_code=0, new_code=2, new_stderr="skillchecker: bad config\n")
    assert sorted(found(trials, runs)) == [
        ("json", "exit", "0 -> 2"), ("json", "stderr", "+ skillchecker: bad config"),
        ("text", "exit", "0 -> 2"), ("text", "stderr", "+ skillchecker: bad config")]


def test_output_that_is_not_a_findings_document_is_compared_as_text(trials):
    old_doc = case(trials, [], [])["old", "json"].stdout
    old = trials.Run(2, "", "skillchecker: no hosts selected\n")
    runs = {(v, f): old for v in ("old", "new") for f in ("json", "text")}
    assert found(trials, runs) == []
    for stdout in ("Traceback\n", '{"findings": null}\n', '{"findings": [], "summary": []}\n',
                   json.dumps({"findings": [dict(finding(), id=[])],
                               "summary": json.loads(old_doc)["summary"]})):
        runs["new", "json"] = trials.Run(2, stdout, old.stderr)
        assert [(f, r) for f, r, _ in found(trials, runs)] == [("json", "stdout")]
        text, _ = trials.report([("t", "own", runs)], trials.compare("t", "own", runs), [])
        assert text.splitlines()[1].split()[3:5] == ["-", "-"]


def test_another_order_of_the_findings_of_other_rules_is_a_stdout_difference(trials):
    a, b, c = finding(rule="spec.a"), finding(rule="spec.b"), finding(rule="spec.c")
    # The order changes beside a finding that goes, which must not hide it.
    runs = case(trials, [a, b, c], [b, a])
    assert sorted((f, r) for f, r, _ in found(trials, runs)) == [
        ("json", "spec.c"), ("json", "stdout"), ("json", "summary"), ("text", "stdout")]


def test_a_rule_that_differs_covers_where_its_findings_are(trials):
    a, b = finding(rule="spec.a"), finding(rule="spec.b")
    runs = case(trials, [a, b], [b, dict(a, severity="warning")])
    assert [(f, r) for f, r, _ in found(trials, runs)] == [("json", "spec.a")]


def test_a_finding_that_goes_leaves_the_others_in_order(trials):
    a, b = finding(rule="spec.a"), finding(rule="spec.b")
    runs = case(trials, [a, b, a], [a, b])
    assert [(f, r) for f, r, _ in found(trials, runs)] == [("json", "spec.a"), ("json", "summary")]


def test_another_json_layout_is_a_stdout_difference_beside_a_data_change(trials):
    runs = case(trials, [finding()], [finding(fingerprint="0123456789abcdef-2")])
    doc = json.loads(runs["new", "json"].stdout)
    runs["new", "json"] = trials.Run(1, json.dumps(doc, indent=2) + "\n", "")
    assert [(f, r) for f, r, _ in found(trials, runs)] == [
        ("json", "spec.unknown-key"), ("json", "spec.unknown-key"), ("json", "stdout")]


def test_another_key_order_of_any_finding_is_a_stdout_difference(trials):
    runs = case(trials, [finding(rule="spec.a"), finding(rule="spec.b")],
                [finding(rule="spec.a"), finding(rule="spec.b")])
    doc = json.loads(runs["new", "json"].stdout)
    doc["findings"][1] = dict(reversed(list(doc["findings"][1].items())))
    runs["new", "json"] = trials.Run(1, json.dumps(doc, indent=1) + "\n", "")
    assert found(trials, runs) == [
        ("json", "stdout",
         "the findings of the other rules are in another order, or their keys are")]


MISSING = object()


@pytest.mark.parametrize("before,after", [(MISSING, None), (1, True), (0, False)])
def test_values_that_python_calls_equal_but_json_does_not_differ(trials, before, after):
    runs = case(trials, [finding()], [finding()])
    for version, value in (("old", before), ("new", after)):
        doc = json.loads(runs[version, "json"].stdout)
        if value is not MISSING:
            doc["extra"] = value
        runs[version, "json"] = trials.Run(1, json.dumps(doc, indent=1) + "\n", "")
    assert [(f, r) for f, r, _ in found(trials, runs)] == [("json", "stdout")]


def test_another_order_of_the_top_level_keys_is_a_stdout_difference(trials):
    runs = case(trials, [finding()], [finding()])
    doc = json.loads(runs["new", "json"].stdout)
    runs["new", "json"] = trials.Run(1, json.dumps(dict(reversed(list(doc.items()))), indent=1)
                                     + "\n", "")
    assert [(f, r) for f, r, _ in found(trials, runs)] == [("json", "stdout")]


def test_a_text_line_the_json_runs_do_not_explain_is_a_stdout_difference(trials):
    runs = case(trials, [finding()], [finding()])
    runs["new", "text"] = replace(runs["new", "text"], " [spec] ", " (spec) ", trials)
    assert found(trials, runs) == [("text", "stdout", "\n".join([
        "- a/SKILL.md:4: error spec.unknown-key [spec] key not in the table",
        "+ a/SKILL.md:4: error spec.unknown-key (spec) key not in the table"]))]


def test_a_text_line_that_stays_where_the_json_says_it_goes_is_a_stdout_difference(trials):
    runs = case(trials, [finding()], [])
    runs["new", "text"] = runs["old", "text"]
    text = [d for f, r, d in found(trials, runs) if (f, r) == ("text", "stdout")]
    assert text and "+ a/SKILL.md:4: error spec.unknown-key [spec] key not in the table" \
        in text[0].splitlines()


@pytest.mark.parametrize("summary", ["skillchecker: garbage",
                                     "skillchecker: 1 file checked (1 skill); hosts: spec; rule "
                                     "packs: none; 1 finding, 0 accepted by the baseline",
                                     "skillchecker: 999 files checked (1 skill); hosts: spec; "
                                     "rule packs: none; 0 findings, 0 accepted by the baseline",
                                     "skillchecker: 1 files checked (1 skill); hosts: spec; "
                                     "rule packs: none; 0 findings, 0 accepted by the baseline",
                                     "skillchecker: 01 file checked (1 skill); hosts: spec; "
                                     "rule packs: none; 0 findings, 0 accepted by the baseline",
                                     f"skillchecker: {'1' * 5000} files checked (1 skill); hosts: "
                                     "spec; rule packs: none; 0 findings, 0 accepted by the "
                                     "baseline",
                                     None])
def test_a_text_summary_that_is_not_the_json_summary_is_a_stdout_difference(trials, summary):
    runs = case(trials, [finding()], [])
    lines = runs["new", "text"].stdout.split("\n")
    lines[-2:-1] = [] if summary is None else [summary]  # before the empty last line
    runs["new", "text"] = trials.Run(1, "\n".join(lines), "")
    assert ("text", "stdout") in [(f, r) for f, r, _ in found(trials, runs)]


def test_a_finding_the_text_does_not_print_is_a_stdout_difference(trials):
    runs = case(trials, [finding()], [finding(fingerprint="0123456789abcdef-2")])
    runs["new", "text"] = trials.Run(1, runs["new", "text"].stdout.split("\n", 1)[1], "")
    assert ("text", "stdout",
            "not printed by the new version: "
            "a/SKILL.md:4: error spec.unknown-key [spec] key not in the table") \
        in found(trials, runs)


def test_a_file_of_two_kinds_is_counted_once_in_the_summary_line(trials):
    files = {"skill": 1, "skill-file": 1}
    runs = case(trials, [finding()], [], old_files=files, new_files=files, new_checked=1)
    assert [(f, r) for f, r, _ in found(trials, runs)] == [
        ("json", "spec.unknown-key"), ("json", "summary")]
    text, _ = trials.report([("t", "own", runs)], trials.compare("t", "own", runs), [])
    assert text.splitlines()[1].split()[3:6] == ["2", "->", "1"]


def test_a_kind_name_is_escaped_in_the_summary_line(trials):
    runs = case(trials, [finding()], [], old_files={"we\tird": 1}, new_files={"we\tird": 2})
    for version in ("old", "new"):
        runs[version, "text"] = replace(runs[version, "text"], "we\tird", "we\\tird", trials)
    assert [(f, r) for f, r, _ in found(trials, runs)] == [
        ("json", "spec.unknown-key"), ("json", "summary")]


@pytest.mark.parametrize("fields,printed", [
    ({"message": "a\tb"}, "a/SKILL.md:4: error spec.e [spec] a\\tb"),
    ({"path": "::x/SKILL.md", "message": "a ##[error] b"},
     "./::x/SKILL.md:4: error spec.e [spec] a #\\x23[error] b")])
def test_a_line_that_needs_an_escape_is_matched_as_the_text_prints_it(trials, fields, printed):
    runs = case(trials, [], [finding(rule="spec.e", **fields)])
    summary = runs["new", "text"].stdout.split("\n", 1)[1]
    runs["new", "text"] = trials.Run(1, printed + "\n" + summary, "")
    assert [(f, r) for f, r, _ in found(trials, runs)] == [("json", "spec.e"), ("json", "summary")]


def test_bytes_that_are_not_utf8_differ_from_their_escapes(trials, monkeypatch):
    def lint_printing(stdout):
        monkeypatch.setattr(trials.subprocess, "run",
                            lambda *a, **k: trials.subprocess.CompletedProcess(a, 0, stdout, b""))
        return trials.lint(Path("skillchecker"), Path("."), "own", "text")

    old, new = lint_printing(b"a \\xff b\n"), lint_printing(b"a \xff b\n")
    runs = {("old", "json"): old, ("new", "json"): old, ("old", "text"): old, ("new", "text"): new}
    differences = trials.compare("t", "own", runs)
    assert [(d.format, d.rule) for d in differences] == [("text", "stdout")]
    text, _ = trials.report([("t", "own", runs)], differences, [])
    assert "+ a \\xff b" in text


def test_line_endings_are_compared(trials):
    runs = case(trials, [finding()], [finding()])
    runs["new", "text"] = replace(runs["new", "text"], "\n", "\r\n", trials)
    assert [(f, r) for f, r, _ in found(trials, runs)] == [("text", "stdout")]


def test_windows_line_endings_on_both_sides_are_alike(trials):
    runs = case(trials, [finding()], [finding(fingerprint="0123456789abcdef-2")])
    runs = {k: replace(run, "\n", "\r\n", trials) for k, run in runs.items()}
    assert [(f, r) for f, r, _ in found(trials, runs)] == [("json", "spec.unknown-key")] * 2


def test_a_missing_last_newline_is_a_stdout_difference(trials):
    runs = case(trials, [finding()], [finding()])
    runs["new", "text"] = trials.Run(1, runs["new", "text"].stdout.rstrip("\n"), "")
    assert [(f, r) for f, r, _ in found(trials, runs)] == [("text", "stdout")]


def test_a_change_of_line_endings_alone_is_one_difference_per_stream(trials):
    old = trials.Run(2, "error\n", "skillchecker: bad config\n")
    new = trials.Run(2, "error\r\n", "skillchecker: bad config\r\n")
    runs = {("old", "json"): old, ("new", "json"): new, ("old", "text"): old, ("new", "text"): new}
    endings = "line endings '\\n' -> '\\r\\n'"
    assert found(trials, runs) == [("json", "stderr", endings), ("json", "stdout", endings),
                                   ("text", "stderr", endings), ("text", "stdout", endings)]


def test_a_lone_surrogate_in_a_json_message_is_shown_escaped(trials):
    runs = case(trials, [], [finding(message="\ud800")])
    runs["new", "text"] = replace(runs["new", "text"], "\ud800", "\\ud800", trials)  # as plain()
    differences = trials.compare("t", "own", runs)
    assert [(d.format, d.rule) for d in differences] == [("json", "spec.unknown-key"),
                                                         ("json", "summary")]
    text, code = trials.report([("t", "own", runs)], differences, [])
    assert code == 1
    assert "+ a/SKILL.md:4 0123456789abcdef-1 \\ud800" in text
    text.encode("utf-8")


def test_the_summary_line_is_explained_only_by_one_changed_json_summary(trials):
    runs = case(trials, [finding()], [finding()])
    runs["new", "text"] = replace(runs["new", "text"], "rule packs: none", "rule packs: -", trials)
    assert [(f, r) for f, r, _ in found(trials, runs)] == [("text", "stdout")]
    runs = case(trials, [finding()], [], new_code=1)
    lines = runs["new", "text"].stdout
    runs["new", "text"] = trials.Run(1, lines + lines, "")
    assert ("text", "stdout") in [(f, r) for f, r, _ in found(trials, runs)]


def test_expected_entries_match_differences_by_target_and_rule(trials):
    d = trials.Difference
    differences = [d("skills-folder", "own", "json", "repo.no-home-path", "- x"),
                   d("skills-folder", "all-hosts", "json", "repo.no-home-path", "- x"),
                   d("skills-folder", "own", "json", "summary", "findings: 2 -> 1"),
                   d("archive", "own", "text", "exit", "0 -> 1")]
    expected = [trials.Expected("skills-folder", "repo.no-home-path"),
                trials.Expected("skills-folder", "summary"),
                trials.Expected("checkout", "repo.not-checked")]
    unexpected, unused = trials.judge(differences, expected)
    assert unexpected == [differences[3]]
    assert unused == [trials.Expected("checkout", "repo.not-checked")]


def test_the_run_fails_on_a_difference_not_expected_or_an_entry_unused(trials):
    runs = case(trials, [finding()], [])
    differences = trials.compare("t", "own", runs)
    _, code = trials.report([("t", "own", runs)], differences, [])
    assert code == 1
    expected = [trials.Expected("t", "spec.unknown-key"), trials.Expected("t", "summary")]
    text, code = trials.report([("t", "own", runs)], differences, expected)
    assert code == 0
    assert "2 differences, expected" in text
    text, code = trials.report([("t", "own", runs)], differences,
                               expected + [trials.Expected("u", "exit")])
    assert code == 1
    assert "expected but not seen: target u, rule exit" in text


def test_the_table_shows_exit_files_and_findings_of_both_versions(trials):
    runs = case(trials, [finding(), finding(path="b/SKILL.md"), finding(path="c/SKILL.md")], [],
                old_files={"skill": 3, "skill-file": 1}, new_files={"skill": 3, "skill-file": 0},
                new_code=0)
    text, _ = trials.report([("skills-folder", "own", runs)],
                            trials.compare("skills-folder", "own", runs), [])
    header, row = text.splitlines()[:2]
    assert header.split() == ["tree", "config", "exit", "files", "findings", "result"]
    assert row.split()[:11] == ["skills-folder", "own", "1", "->", "0", "4", "->", "3",
                                "3", "->", "0"]
    assert row.endswith("not expected")


def test_alike_runs_pass_with_no_expectations(trials):
    runs = case(trials, [finding()], [finding()])
    text, code = trials.report([("t", "own", runs)], [], [])
    assert code == 0
    assert text.splitlines()[1].split()[-1] == "alike"


def test_the_expect_file_is_a_list_of_target_and_rule(trials, tmp_path):
    path = tmp_path / "expect.yaml"
    path.write_text("- {target: skills-folder, rule: summary}\n"
                    "- target: checkout\n  rule: repo.not-checked\n")
    assert trials.load_expected(path) == [trials.Expected("skills-folder", "summary"),
                                          trials.Expected("checkout", "repo.not-checked")]
    path.write_text(json.dumps([{"target": "archive", "rule": "exit"}]))
    assert trials.load_expected(path) == [trials.Expected("archive", "exit")]
    path.write_text("")
    assert trials.load_expected(path) == []


@pytest.mark.parametrize("text", ["{target: a, rule: b}\n", "- {target: a}\n",
                                  "- {target: a, rule: b, config: own}\n",
                                  "- {target: a, rule: 1}\n", "- skills-folder\n",
                                  "- {target: a, rule: b}\n- {target: a, rule: b}\n"])
def test_a_malformed_expect_file_is_refused(trials, tmp_path, text):
    path = tmp_path / "expect.yaml"
    path.write_text(text)
    with pytest.raises(ValueError):
        trials.load_expected(path)


@pytest.mark.parametrize("argv", [["--old", "latest"], ["--old", "0.12.0; rm"],
                                  ["--old", "missing.whl"], ["--old", "0.12.0", "--new", "0.12.1"],
                                  ["--old", "0.12.0", "--target", "archive=."],
                                  ["--old", "0.12.0", "--target", "=."],
                                  ["--old", "0.12.0", "--target", "extra="],
                                  ["--old", "0.12.0", "--target", "a=.", "--target", "a=."]])
def test_bad_arguments_are_refused_before_any_setup(trials, monkeypatch, argv):
    monkeypatch.setattr(trials, "run_trials", lambda *a: pytest.fail("set up"))
    with pytest.raises(SystemExit) as e:
        trials.main(argv)
    assert e.value.code == 2


def test_a_setup_error_exits_2_and_runs_no_trial(trials, monkeypatch, tmp_path, capsys):
    wheel = tmp_path / "skillchecker-9.9.9-py3-none-any.whl"
    wheel.write_bytes(b"")
    installs = []

    def missing(venv, spec):
        installs.append(spec)
        raise FileNotFoundError(2, "No such file or directory", str(venv / "bin" / "python"))

    # Neither the checkout this test runs in nor the temporary directory matters here.
    monkeypatch.setattr(trials, "_outside_git", lambda path: True)
    monkeypatch.setattr(trials, "_run", lambda cmd: "0" * 40 + "\n")
    monkeypatch.setattr(trials, "install", missing)
    monkeypatch.setattr(trials, "builtin_trees", lambda *a: pytest.fail("trees made"))
    monkeypatch.setattr(trials, "lint", lambda *a: pytest.fail("linted"))
    assert trials.main(["--old", "0.12.0", "--new", str(wheel)]) == 2
    assert installs == ["skillchecker==0.12.0"]
    assert "release_trials: [Errno 2] No such file or directory" in capsys.readouterr().err


@pytest.mark.parametrize("value,spec", [("0.12.0", "skillchecker==0.12.0"),
                                        ("1.0rc1", "skillchecker==1.0rc1"),
                                        ("1.2.3.post1", "skillchecker==1.2.3.post1"),
                                        ("1.2.3.dev1", "skillchecker==1.2.3.dev1")])
def test_old_is_a_version_on_pypi(trials, value, spec):
    assert trials._spec(value) == spec


def test_old_or_new_is_a_wheel_that_exists(trials, tmp_path):
    wheel = tmp_path / "skillchecker-9.9.9-py3-none-any.whl"
    wheel.write_bytes(b"")
    assert trials._spec(str(wheel)) == trials._wheel(str(wheel)) == str(wheel.resolve())
    with pytest.raises(argparse.ArgumentTypeError):
        trials._wheel(str(tmp_path / "missing.whl"))
