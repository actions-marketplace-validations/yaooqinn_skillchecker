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


def summary_line(files, findings):
    return (f"skillchecker: {files} files checked; hosts: spec; rule packs: none; "
            f"{findings} findings, 0 accepted by the baseline")


def runs(trials, old, new, old_files=None, new_files=None, old_exit=1, new_exit=1,
         old_stderr="", new_stderr=""):
    """The four runs of one case: `old` and `new` are lists of findings; files are summary
    file counts by kind."""
    def pair(findings, files, code, stderr):
        files = files or {"skill": 1}
        doc = {"tool": "skillchecker", "findings": findings,
               "summary": {"files": files, "hosts": ["spec"], "packs": [],
                           "findings": len(findings), "accepted": 0}}
        text = "".join(text_line(f) + "\n" for f in findings)
        text += summary_line(sum(files.values()), len(findings)) + "\n"
        return (trials.Run(code, json.dumps(doc, indent=1), stderr),
                trials.Run(code, text, stderr))

    old_json, old_text = pair(old, old_files, old_exit, old_stderr)
    new_json, new_text = pair(new, new_files, new_exit, new_stderr)
    return {("old", "json"): old_json, ("old", "text"): old_text,
            ("new", "json"): new_json, ("new", "text"): new_text}


def rules(differences):
    return sorted((d.format, d.rule) for d in differences)


def test_the_same_outputs_give_no_difference(trials):
    case = runs(trials, [finding()], [finding()])
    assert trials.compare("t", "own", case) == []


def test_a_finding_only_one_version_reports_is_a_difference_of_its_rule(trials):
    gone = finding(rule="repo.no-home-path", path="demo/references/setup.md", line=3,
                   fingerprint="d9e41bd9fabe87ed-1", message="home directory path")
    case = runs(trials, [finding(), gone], [finding()],
                old_files={"skill": 1, "skill-file": 1}, new_files={"skill": 1, "skill-file": 0})
    found = trials.compare("skills-folder", "own", case)
    # The text lines of the lost finding and the summary follow from the json differences.
    assert rules(found) == [("json", "repo.no-home-path"), ("json", "summary")]
    lost = next(d for d in found if d.rule == "repo.no-home-path")
    assert lost.detail == "- demo/references/setup.md:3 d9e41bd9fabe87ed-1 home directory path"
    summary = next(d for d in found if d.rule == "summary")
    assert summary.detail == "files.skill-file: 1 -> 0, findings: 2 -> 1"


@pytest.mark.parametrize("change", [{"fingerprint": "0123456789abcdef-2"}, {"line": 5},
                                    {"path": "b/SKILL.md"}, {"message": "another message"}])
def test_a_finding_with_another_key_field_is_one_lost_and_one_new(trials, change):
    case = runs(trials, [finding()], [finding(**change)])
    found = trials.compare("t", "own", case)
    # The text lines differ too, and follow from the json differences of the rule.
    assert sorted((d.format, d.rule, d.detail[0]) for d in found) == [
        ("json", "spec.unknown-key", "+"), ("json", "spec.unknown-key", "-")]


def test_a_finding_whose_other_fields_change_is_reported_with_them(trials):
    case = runs(trials, [finding()], [finding(severity="warning")])
    found = trials.compare("t", "own", case)
    # The text line shows the severity, and is explained by the json difference of its rule.
    assert rules(found) == [("json", "spec.unknown-key")]
    assert found[0].detail.startswith("~ a/SKILL.md:4 ")
    assert found[0].detail.endswith("severity changed")


def test_a_second_finding_with_the_same_key_is_a_difference(trials):
    case = runs(trials, [finding()], [finding(), finding()])
    found = trials.compare("t", "own", case)
    assert [(d.format, d.rule, d.detail) for d in found] == [
        ("json", "spec.unknown-key", "+ a/SKILL.md:4 0123456789abcdef-1 key not in the table"),
        ("json", "summary", "findings: 1 -> 2")]


def test_exit_code_and_stderr_are_compared_in_each_format(trials):
    case = runs(trials, [], [], old_exit=0, new_exit=2, new_stderr="skillchecker: bad config\n")
    found = trials.compare("t", "own", case)
    assert rules(found) == [("json", "exit"), ("json", "stderr"), ("text", "exit"),
                            ("text", "stderr")]
    assert next(d for d in found if d.rule == "exit").detail == "0 -> 2"
    assert next(d for d in found if d.rule == "stderr").detail == "+ skillchecker: bad config"


def test_output_that_is_not_json_is_compared_as_text(trials):
    old = trials.Run(2, "", "skillchecker: no hosts selected\n")
    case = {(v, f): old for v in ("old", "new") for f in ("json", "text")}
    assert trials.compare("t", "own", case) == []
    case["new", "json"] = trials.Run(2, "Traceback\n", old.stderr)
    assert [(d.format, d.rule, d.detail) for d in trials.compare("t", "own", case)] == [
        ("json", "stdout", "+ Traceback")]


def test_a_json_layout_change_alone_is_a_stdout_difference(trials):
    case = runs(trials, [finding(), finding(path="b/SKILL.md")],
                [finding(), finding(path="b/SKILL.md")])
    doc = json.loads(case["new", "json"].stdout)
    doc["findings"].reverse()
    case["new", "json"] = trials.Run(1, json.dumps(doc, indent=1), "")
    found = trials.compare("t", "own", case)
    assert [(d.format, d.rule) for d in found] == [("json", "stdout")]
    assert "another order" in found[0].detail


def test_a_text_line_the_json_runs_do_not_explain_is_a_stdout_difference(trials):
    case = runs(trials, [finding()], [finding()])
    new_text = case["new", "text"]
    case["new", "text"] = trials.Run(1, new_text.stdout.replace(" [spec] ", " (spec) "), "")
    found = trials.compare("t", "own", case)
    assert [(d.format, d.rule) for d in found] == [("text", "stdout")]
    assert found[0].detail.splitlines() == [
        "- a/SKILL.md:4: error spec.unknown-key [spec] key not in the table",
        "+ a/SKILL.md:4: error spec.unknown-key (spec) key not in the table"]


def test_a_changed_summary_line_needs_a_changed_json_summary(trials):
    case = runs(trials, [finding()], [finding()])
    case["new", "text"] = trials.Run(
        1, case["new", "text"].stdout.replace("rule packs: none", "rule packs: -"), "")
    assert rules(trials.compare("t", "own", case)) == [("text", "stdout")]


def test_expected_entries_match_differences_by_target_and_rule(trials):
    d = trials.Difference
    differences = [d("skills-folder", "own", "json", "repo.no-home-path", "- x"),
                   d("skills-folder", "all-hosts", "json", "repo.no-home-path", "- x"),
                   d("skills-folder", "own", "json", "summary", "{} -> {}"),
                   d("archive", "own", "text", "exit", "0 -> 1")]
    expected = [trials.Expected("skills-folder", "repo.no-home-path"),
                trials.Expected("skills-folder", "summary"),
                trials.Expected("checkout", "repo.not-checked")]
    unexpected, unused = trials.judge(differences, expected)
    assert unexpected == [differences[3]]
    assert unused == [trials.Expected("checkout", "repo.not-checked")]


def test_the_run_fails_on_a_difference_not_expected_or_an_entry_unused(trials):
    case = runs(trials, [finding()], [])
    differences = trials.compare("t", "own", case)
    _, code = trials.report([("t", "own", case)], differences, [])
    assert code == 1
    expected = [trials.Expected("t", "spec.unknown-key"), trials.Expected("t", "summary")]
    text, code = trials.report([("t", "own", case)], differences, expected)
    assert code == 0
    assert "2 differences, expected" in text
    text, code = trials.report([("t", "own", case)], differences,
                               expected + [trials.Expected("u", "exit")])
    assert code == 1
    assert "expected but not seen: target u, rule exit" in text


def test_the_table_shows_files_findings_and_exit_of_both_versions(trials):
    case = runs(trials, [finding()], [], old_files={"skill": 1, "skill-file": 1},
                new_files={"skill": 1}, new_exit=0)
    text, _ = trials.report([("skills-folder", "own", case)],
                            trials.compare("skills-folder", "own", case), [])
    row = text.splitlines()[1].split()
    assert row[:11] == ["skills-folder", "own", "1", "->", "0", "2", "->", "1", "1", "->", "0"]
    assert "not expected" in text.splitlines()[1]


def test_alike_runs_pass_with_no_expectations(trials):
    case = runs(trials, [finding()], [finding()])
    text, code = trials.report([("t", "own", case)], [], [])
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
                                  "- {target: a, rule: b, config: own}\n", "- {target: a, rule: 1}\n",
                                  "- skills-folder\n"])
def test_a_malformed_expect_file_is_refused(trials, tmp_path, text):
    path = tmp_path / "expect.yaml"
    path.write_text(text)
    with pytest.raises(ValueError):
        trials.load_expected(path)


@pytest.mark.parametrize("value,spec", [("0.12.0", "skillchecker==0.12.0"),
                                        ("1.0rc1", "skillchecker==1.0rc1")])
def test_old_is_a_version_on_pypi(trials, value, spec):
    assert trials._spec(value) == spec


def test_old_or_new_is_a_wheel_that_exists(trials, tmp_path):
    wheel = tmp_path / "skillchecker-9.9.9-py3-none-any.whl"
    wheel.write_bytes(b"")
    assert trials._spec(str(wheel)) == str(wheel.resolve())
    for bad in (str(tmp_path / "missing.whl"), "latest", "0.12.0; rm"):
        with pytest.raises(argparse.ArgumentTypeError):
            trials._spec(bad)
