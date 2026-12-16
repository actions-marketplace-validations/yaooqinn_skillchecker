"""scripts/check_changelog.py, run on Git repositories made up here, as CI runs it on a pull
request: the branch `pr` against `main`."""
import importlib.util
import subprocess
import sys
import time
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "check_changelog.py"

PYPROJECT = '[project]\nname = "example"\nversion = "{version}"\n'
ENTRY = "- Read a blank file as blank (#2). A `text-present` finding comes back\n  on it.\n"
SECOND = "- Read a long integer as an integer (#3).\n"
LINKS = ("[Unreleased]: https://example.test/compare/v0.1.0...HEAD\n"
         "[0.1.0]: https://example.test/releases/v0.1.0\n")
RELEASED = "## [0.1.0] - 2026-01-01\n\n### Added\n\n- First release.\n\n"


def changelog(unreleased: str, released: str = RELEASED, links: str = LINKS) -> str:
    return f"# Changelog\n\n## [Unreleased]\n\n{unreleased}\n{released}{links}"


BASE_CHANGELOG = changelog(f"### Fixed\n\n{ENTRY}{SECOND}")


@pytest.fixture
def repo(tmp_path, monkeypatch):
    """A repository whose `main` has a source file, a test and a changelog with an entry under
    [Unreleased], checked out on a branch `pr` made from it. Git reads no config of this host."""
    root = tmp_path / "repo"
    root.mkdir()
    empty = tmp_path / "gitconfig"
    empty.write_text("", encoding="utf-8")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(empty))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    for var in ("AUTHOR", "COMMITTER"):
        monkeypatch.setenv(f"GIT_{var}_NAME", "Example")
        monkeypatch.setenv(f"GIT_{var}_EMAIL", "example@example.test")

    def git(*args):
        subprocess.run(["git", *args], cwd=root, check=True, capture_output=True)

    def commit(files: dict):
        for rel, text in files.items():
            path = root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(text.encode("utf-8"))
            git("add", rel)
        git("commit", "-q", "-m", "change")

    git("init", "-q", "-b", "main")
    commit({"pyproject.toml": PYPROJECT.format(version="0.1.0"), "src/example/a.py": "A = 1\n",
            "tests/test_a.py": "", "README.md": "Example\n", "CHANGELOG.md": BASE_CHANGELOG})
    git("checkout", "-q", "-b", "pr")
    return root, git, commit


def check(root, *args, cwd=None):
    # -X utf8: the child prints a path that is not ASCII, which Windows would write in its
    # code page.
    done = subprocess.run([sys.executable, "-X", "utf8", str(SCRIPT), "--base", "main", *args],
                          cwd=cwd or root, capture_output=True, text=True, encoding="utf-8")
    return done.returncode, done.stdout + done.stderr


def test_a_source_change_without_an_unreleased_entry_fails(repo):
    root, _, commit = repo
    commit({"src/example/a.py": "A = 2\n"})
    code, out = check(root)
    assert code == 1, out
    assert "src/example/a.py" in out
    assert "[Unreleased]" in out and "no-changelog" in out


def test_the_check_reads_the_whole_repository_from_a_subdirectory(repo):
    root, _, commit = repo
    commit({"src/example/a.py": "A = 2\n"})
    code, out = check(root, cwd=root / "tests")
    assert code == 1, out
    assert "src/example/a.py" in out


def test_a_source_change_with_an_unreleased_entry_passes(repo):
    root, _, commit = repo
    commit({"src/example/a.py": "A = 2\n",
            "CHANGELOG.md": changelog(f"### Fixed\n\n{ENTRY}{SECOND}- Set A to 2 (#4).\n")})
    code, out = check(root)
    assert code == 0, out


def test_a_source_change_that_rewords_an_unreleased_entry_passes(repo):
    root, _, commit = repo
    reworded = SECOND.replace("(#3)", "(#3, #4)")
    commit({"src/example/a.py": "A = 2\n",
            "CHANGELOG.md": changelog(f"### Fixed\n\n{ENTRY}{reworded}")})
    code, out = check(root)
    assert code == 0, out


@pytest.mark.parametrize("unreleased", [
    f"### Fixed\n\n{SECOND}{ENTRY}",
    f"### Fixed\n\n{ENTRY}",
], ids=["reordered", "dropped"])
def test_a_source_change_that_adds_no_unreleased_line_fails(repo, unreleased):
    """Moving or dropping the entries of other changes is no entry for this one; a revert of an
    unreleased change takes the label."""
    root, _, commit = repo
    commit({"src/example/a.py": "A = 2\n", "CHANGELOG.md": changelog(unreleased)})
    code, out = check(root)
    assert code == 1, out


def test_an_entry_in_a_released_section_does_not_count(repo):
    root, _, commit = repo
    released = RELEASED.replace("- First release.\n", "- First release.\n- Set A to 2.\n")
    commit({"src/example/a.py": "A = 2\n",
            "CHANGELOG.md": changelog(f"### Fixed\n\n{ENTRY}{SECOND}", released=released)})
    code, out = check(root)
    assert code == 1, out


@pytest.mark.parametrize("files", [
    {"tests/test_a.py": "def test_a():\n    pass\n"},
    {"README.md": "Example, with docs\n"},
])
def test_a_change_outside_the_source_needs_no_entry(repo, files):
    root, _, commit = repo
    commit(files)
    code, out = check(root)
    assert code == 0, out


def test_the_no_changelog_flag_lets_a_source_change_pass_without_an_entry(repo):
    root, _, commit = repo
    commit({"src/example/a.py": "# Explain A.\nA = 1\n"})
    code, out = check(root, "--no-changelog")
    assert code == 0, out


def test_commits_on_main_after_the_branch_point_do_not_count(repo):
    """The base is where the branch left `main`: a source change merged to `main` since then is
    not this pull request's."""
    root, git, commit = repo
    git("checkout", "-q", "main")
    commit({"src/example/a.py": "A = 3\n"})
    git("checkout", "-q", "pr")
    commit({"README.md": "Example, with docs\n"})
    code, out = check(root)
    assert code == 0, out


def release(unreleased: str = f"### Fixed\n\n{ENTRY}{SECOND}") -> dict:
    """The files of a release 0.2.0 that moves `unreleased` under its version."""
    links = ("[Unreleased]: https://example.test/compare/v0.2.0...HEAD\n"
             "[0.2.0]: https://example.test/compare/v0.1.0...v0.2.0\n"
             "[0.1.0]: https://example.test/releases/v0.1.0\n")
    return {"pyproject.toml": PYPROJECT.format(version="0.2.0"),
            "CHANGELOG.md": changelog("", released=f"## [0.2.0] - 2026-02-01\n\n{unreleased}\n"
                                      + RELEASED, links=links)}


def test_a_release_that_moves_the_entries_under_its_version_passes(repo):
    root, _, commit = repo
    commit(release())
    code, out = check(root)
    assert code == 0, out


def test_a_release_may_reorder_the_entries_and_group_them_under_headings(repo):
    root, _, commit = repo
    commit(release(f"### Upgrading from 0.1.0\n\n#### Long integers\n\n{SECOND}\n"
                   f"#### Blank files\n\n{ENTRY}"))
    code, out = check(root)
    assert code == 0, out


def test_a_release_that_adds_a_claim_fails_and_names_it(repo):
    root, _, commit = repo
    commit(release(f"### Fixed\n\n{ENTRY}{SECOND}\nNo finding changes otherwise.\n"))
    code, out = check(root)
    assert code == 1, out
    assert "0.1.0" in out and "0.2.0" in out
    assert "+ No finding changes otherwise." in out


def test_a_release_that_rewords_an_entry_fails_and_names_both_lines(repo):
    root, _, commit = repo
    commit(release(f"### Fixed\n\n{ENTRY.replace('comes back', 'can come back')}{SECOND}"))
    code, out = check(root)
    assert code == 1, out
    assert "- - Read a blank file as blank (#2). A `text-present` finding comes back" in out
    assert "+ - Read a blank file as blank (#2). A `text-present` finding can come back" in out


def test_a_release_that_drops_an_entry_fails(repo):
    root, _, commit = repo
    commit(release(f"### Fixed\n\n{ENTRY}"))
    code, out = check(root)
    assert code == 1, out
    assert "- - Read a long integer as an integer (#3)." in out


def test_the_no_changelog_flag_does_not_let_a_release_add_a_claim(repo):
    root, _, commit = repo
    commit(release(f"### Fixed\n\n{ENTRY}{SECOND}- Nothing else changes.\n"))
    code, out = check(root, "--no-changelog")
    assert code == 1, out


def test_a_release_that_adds_a_second_copy_of_a_line_fails(repo):
    root, _, commit = repo
    commit(release(f"### Fixed\n\n{ENTRY}{SECOND}\n### Changed\n\n{SECOND}"))
    code, out = check(root)
    assert code == 1, out
    assert out.count("+ - Read a long integer as an integer (#3).") == 1


@pytest.mark.parametrize("second", ["## [Unreleased]", "## [Unreleased] ##"])
def test_a_release_that_adds_a_second_unreleased_heading_fails(repo, second):
    """An empty [Unreleased] above the old one would leave the entries under the old one."""
    root, _, commit = repo
    commit({"pyproject.toml": PYPROJECT.format(version="0.2.0"),
            "CHANGELOG.md": BASE_CHANGELOG.replace("## [Unreleased]\n",
                                                   f"## [Unreleased]\n\n{second}\n")})
    code, out = check(root)
    assert code == 1, out
    assert "[Unreleased]" in out


@pytest.mark.parametrize("flags", [(), ("--no-changelog",)], ids=["unlabelled", "labelled"])
def test_a_release_that_changes_the_source_fails(repo, flags):
    """A release moves the entries of changes merged before it; a change of its own would have
    none."""
    root, _, commit = repo
    files = release()
    files["src/example/a.py"] = "A = 2\n"
    commit(files)
    code, out = check(root, *flags)
    assert code == 1, out
    assert "src/example/a.py" in out


def test_a_release_that_leaves_the_entries_under_unreleased_fails(repo):
    root, _, commit = repo
    commit({"pyproject.toml": PYPROJECT.format(version="0.2.0")})
    code, out = check(root)
    assert code == 1, out
    assert "[Unreleased]" in out


def test_a_release_that_drops_the_unreleased_heading_fails(repo):
    """Each later pull request reads [Unreleased], so a release leaves an empty one."""
    root, _, commit = repo
    files = release()
    files["CHANGELOG.md"] = files["CHANGELOG.md"].replace("## [Unreleased]\n\n", "")
    commit(files)
    code, out = check(root)
    assert code == 1, out
    assert "[Unreleased]" in out


REVIEW = "## Review\n\n- Review rounds: 3\n- Deferred findings: #12, #13\n"


def described(root, body: str) -> str:
    """The --pr-body option for a file outside the repository that holds `body` as it is."""
    path = root.parent / "body.md"
    path.write_bytes(body.encode("utf-8"))
    return f"--pr-body={path}"


@pytest.mark.parametrize("body", [
    REVIEW,
    "Review rounds: 0\r\nDeferred findings: none\r\n",
    # Python's int() refuses a string of more than 4300 digits.
    f"Review rounds: {'0' * 5000}3\nDeferred findings: none\n",
    "Review rounds: 00\nDeferred findings: none\n",
], ids=["listed", "crlf", "zeros", "zero-zeros"])
def test_a_release_whose_description_states_its_review_passes(repo, body):
    root, _, commit = repo
    commit(release())
    code, out = check(root, described(root, body))
    assert code == 0, out


@pytest.mark.parametrize("body, missing", [
    ("", "Review rounds"),
    (REVIEW.replace("- Review rounds: 3\n", ""), "Review rounds"),
    (REVIEW.replace("- Deferred findings: #12, #13\n", ""), "Deferred findings"),
    (REVIEW.replace("#12, #13", "later"), "Deferred findings"),
    (REVIEW.replace("#12", "#0"), "Deferred findings"),
    (REVIEW.replace("rounds: 3", "rounds: 4"), "4 review rounds"),
    (REVIEW.replace("rounds: 3", "rounds: 0010"), "it states 10 review rounds"),
    # More digits than int() reads: the length counts first.
    (REVIEW.replace("rounds: 3", f"rounds: {'1' * 5000}"),
     f"it states {'1' * 5000} review rounds"),
    (REVIEW + "- Review rounds: 2\n", "Review rounds"),
    (REVIEW + "- Deferred findings: none\n", "Deferred findings"),
    # The template's hint is a comment, which GitHub does not show; nor does it show the rest
    # of a description after a comment that is not closed.
    (f"<!--\n{REVIEW}-->\n", "Review rounds"),
    (f"<!--\n{REVIEW}", "Review rounds"),
    # The lines on either side of a comment stay apart.
    ("Review rounds: <!--\n-->3\nDeferred findings: none\n", "Review rounds"),
    # The description is text, not rendered Markdown: a `<!--` in code starts a comment too.
    (f"Write `<!--` for a comment.\n{REVIEW}", "Review rounds"),
], ids=["empty", "no-rounds", "no-deferred", "bad-deferred", "issue-zero", "four-rounds",
        "ten-rounds", "long-rounds", "rounds-twice", "deferred-twice", "comment", "open-comment",
        "split-by-comment", "comment-in-code"])
def test_a_release_whose_description_does_not_state_its_review_fails(repo, body, missing):
    root, _, commit = repo
    commit(release())
    code, out = check(root, described(root, body))
    assert code == 1, out
    assert missing in out and "Release review" in out


@pytest.fixture(scope="module")
def check_changelog():
    spec = importlib.util.spec_from_file_location("check_changelog", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("tail", ["x", "1x"], ids=["zeros", "zeros-then-digit"])
def test_a_long_review_rounds_line_that_does_not_match_is_read_in_linear_time(
        check_changelog, capsys, tail):
    # A description holds at most 65,536 characters. Where `0*` and the digits of the round
    # count both matched zeros, such a line of zeros that does not match backtracked over every
    # split, quadratic in its length: over 20 s on one machine (#396), against about 2 ms read
    # in linear time. CPU time leaves out the time other processes take.
    rest = "\nDeferred findings: none\n"
    prefix = "Review rounds: "
    body = prefix + "0" * (65_536 - len(prefix) - len(tail) - len(rest)) + tail + rest
    assert len(body) == 65_536
    started = time.process_time()
    assert check_changelog.check_review(body) == 1
    assert time.process_time() - started < 1
    assert "Review rounds" in capsys.readouterr().out


def test_a_release_with_the_template_as_it_is_fails(repo):
    """The template's hint names the lines, but in a comment, so it states no review."""
    root, _, commit = repo
    commit(release())
    template = SCRIPT.parent.parent / ".github" / "pull_request_template.md"
    code, out = check(root, f"--pr-body={template}")
    assert code == 1, out
    assert "Review rounds" in out and "Deferred findings" in out


def test_a_change_that_is_not_a_release_needs_no_review_lines(repo):
    root, _, commit = repo
    commit({"src/example/a.py": "A = 2\n",
            "CHANGELOG.md": BASE_CHANGELOG.replace(ENTRY, f"{ENTRY}- Read a tab as a tab.\n")})
    code, out = check(root, described(root, ""))
    assert code == 0, out


def test_a_description_file_that_cannot_be_read_is_an_error(repo):
    root, _, _ = repo
    code, out = check(root, f"--pr-body={root.parent / 'no-such-file.md'}")
    assert code == 2, out
    assert "no-such-file.md" in out


def test_indented_headings_and_link_definitions_are_structure(repo):
    """Markdown allows up to three spaces before a heading or a link definition."""
    root, _, commit = repo
    files = release(f"   ### Fixed\n\n{ENTRY}{SECOND}")
    files["CHANGELOG.md"] = files["CHANGELOG.md"].replace("[0.2.0]: ", "  [0.2.0]: ")
    commit(files)
    code, out = check(root)
    assert code == 0, out


def test_text_after_a_bracketed_label_is_a_claim(repo):
    """`[Note]: No finding is added.` looks like a link definition but is a sentence."""
    root, _, commit = repo
    commit(release(f"### Fixed\n\n{ENTRY}{SECOND}\n[Note]: No finding is added.\n"))
    code, out = check(root)
    assert code == 1, out
    assert "+ [Note]: No finding is added." in out


def test_moving_a_source_file_out_of_src_needs_an_entry(repo):
    root, git, commit = repo
    (root / "tools").mkdir()
    git("mv", "src/example/a.py", "tools/a.py")
    commit({})
    code, out = check(root)
    assert code == 1, out
    assert "src/example/a.py" in out


def test_a_source_file_with_a_non_ascii_name_needs_an_entry(repo):
    root, _, commit = repo
    commit({"src/example/\u00e9t\u00e9.py": "A = 2\n"})
    code, out = check(root)
    assert code == 1, out
    assert "src/example/\u00e9t\u00e9.py" in out


def test_a_changelog_without_an_unreleased_section_fails(repo):
    root, _, commit = repo
    commit({"src/example/a.py": "A = 2\n",
            "CHANGELOG.md": BASE_CHANGELOG.replace("## [Unreleased]\n", "")})
    code, out = check(root)
    assert code == 1, out
    assert "[Unreleased]" in out


def test_a_pull_request_that_restores_the_unreleased_heading_passes(repo):
    root, git, commit = repo
    git("checkout", "-q", "main")
    commit({"CHANGELOG.md": changelog("").replace("## [Unreleased]\n\n", "")})
    git("checkout", "-q", "-B", "pr")
    commit({"CHANGELOG.md": changelog("")})
    code, out = check(root)
    assert code == 0, out


def test_an_unknown_base_is_an_error(repo):
    root, _, _ = repo
    done = subprocess.run([sys.executable, str(SCRIPT), "--base", "no-such-ref"], cwd=root,
                          capture_output=True, text=True, encoding="utf-8")
    assert done.returncode == 2, done.stdout + done.stderr
    assert "no-such-ref" in done.stderr
