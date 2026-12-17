"""scripts/corpus.py: its list, the arguments it prints for scripts/release_trials.py, and its
clones, made here from a local repository: nothing reaches the network."""
import importlib.util
import os
import subprocess
from pathlib import Path

import pytest
import yaml

from helpers import needs_symlinks

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
COMMIT_A, COMMIT_B = "a" * 40, "b" * 40


def _load(name):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / f"{name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def corpus():
    return _load("corpus")


@pytest.fixture(scope="module")
def trials():
    return _load("release_trials")


def git(*args, check=True):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.test",
                           "-c", "commit.gpgsign=false", *map(str, args)],
                          capture_output=True, text=True, check=check).stdout.strip()


def test_the_list_pins_each_repository_and_marks_the_slow_ones(corpus):
    entries = corpus.load(corpus.LIST)
    assert len(entries) == 32
    assert {e.repo for e in entries if e.slow} == {
        "alirezarezvani/claude-skills", "hashgraph-online/awesome-codex-plugins",
        "sickn33/agentic-awesome-skills"}


def test_an_entry_is_a_github_repository_a_commit_and_whether_it_is_slow(corpus, tmp_path):
    path = tmp_path / "corpus.yaml"
    path.write_text(f"- {{repo: openai/skills, commit: {COMMIT_A}}}\n"
                    f"- repo: fabioc-aloha/Alex_Skill_Mall\n  commit: {COMMIT_B}\n  slow: true\n")
    entries = corpus.load(path)
    assert entries == [corpus.Entry("openai/skills", COMMIT_A, False),
                       corpus.Entry("fabioc-aloha/Alex_Skill_Mall", COMMIT_B, True)]
    assert [(e.name, e.url) for e in entries] == [
        ("openai_skills", "https://github.com/openai/skills.git"),
        ("fabioc-aloha_Alex_Skill_Mall", "https://github.com/fabioc-aloha/Alex_Skill_Mall.git")]


@pytest.mark.parametrize("text", [
    "", f"{{repo: a/b, commit: {COMMIT_A}}}\n", "- {repo: a/b}\n", f"- {{commit: {COMMIT_A}}}\n",
    f"- {{repo: a/b, commit: {COMMIT_A}, config: {{version: 1}}}}\n",
    f"- {{repo: a/b, commit: {COMMIT_A}, commit: {COMMIT_B}}}\n",
    "- {repo: a/b, commit: abc1234}\n", f"- {{repo: a/b, commit: {COMMIT_A.upper()}}}\n",
    f"- {{repo: b, commit: {COMMIT_A}}}\n", f"- {{repo: a/b/c, commit: {COMMIT_A}}}\n",
    f"- {{repo: a/.., commit: {COMMIT_A}}}\n", f"- {{repo: 'a/b c', commit: {COMMIT_A}}}\n",
    f"- {{repo: -a/b, commit: {COMMIT_A}}}\n", f"- {{repo: a-/b, commit: {COMMIT_A}}}\n",
    f"- {{repo: a/b, commit: {COMMIT_A}, slow: 'yes'}}\n",
    f"- {{repo: a/b, commit: {COMMIT_A}}}\n- {{repo: a/b, commit: {COMMIT_B}}}\n",
    f"- {{repo: a/b, commit: {COMMIT_A}}}\n- {{repo: A/B, commit: {COMMIT_B}}}\n"])
def test_a_malformed_list_is_refused(corpus, tmp_path, text):
    path = tmp_path / "corpus.yaml"
    path.write_text(text)
    with pytest.raises((ValueError, yaml.YAMLError)):
        corpus.load(path)


def test_release_trials_reads_the_printed_targets_from_a_file(corpus, trials, tmp_path,
                                                              monkeypatch):
    # A path with a space stays one argument: each line of the file is one.
    cache = tmp_path / "cache dir"
    entries = [corpus.Entry("openai/skills", COMMIT_A, False),
               corpus.Entry("obra/superpowers", COMMIT_B, False)]
    for entry in entries:
        (cache / entry.name).mkdir(parents=True)
    lines = corpus.targets(entries, cache)
    assert lines == [f"--target=openai_skills={cache / 'openai_skills'}",
                     f"--target=obra_superpowers={cache / 'obra_superpowers'}"]
    (tmp_path / "targets.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    seen = []
    monkeypatch.setattr(trials, "run_trials", lambda work, args: seen.append(args.target)
                        or ([], []))
    assert trials.main(["--old", "0.19.0", f"@{tmp_path / 'targets.txt'}"]) == 0
    assert seen == [[("openai_skills", (cache / "openai_skills").resolve()),
                     ("obra_superpowers", (cache / "obra_superpowers").resolve())]]


@pytest.mark.parametrize("argv,repos", [([], ["openai/skills"]),
                                        (["--slow"], ["openai/skills", "sickn33/big"])])
def test_slow_repositories_are_left_out_unless_asked_for(corpus, tmp_path, monkeypatch, capsys,
                                                         argv, repos):
    listed = tmp_path / "corpus.yaml"
    listed.write_text(f"- {{repo: openai/skills, commit: {COMMIT_A}}}\n"
                      f"- {{repo: sickn33/big, commit: {COMMIT_B}, slow: true}}\n")
    cloned = []
    monkeypatch.setattr(corpus, "LIST", listed)
    monkeypatch.setattr(corpus, "clone", lambda dest, url, commit: cloned.append(url) or "present")
    cache = tmp_path / "cache"
    assert corpus.main(["--cache", str(cache), *argv]) == 0
    assert cloned == [f"https://github.com/{repo}.git" for repo in repos]
    assert capsys.readouterr().out.splitlines() == [
        f"--target={name}={cache.resolve() / name}"
        for name in (repo.replace("/", "_") for repo in repos)]


def test_a_cache_in_this_repository_is_refused(corpus, monkeypatch):
    monkeypatch.setattr(corpus, "clone", lambda *a: pytest.fail("cloned"))
    with pytest.raises(SystemExit) as e:
        corpus.main(["--cache", str(corpus.REPO / "corpus")])
    assert e.value.code == 2


def test_a_clone_is_fetched_once_and_put_back_at_its_commit(corpus, tmp_path):
    source = tmp_path / "source"
    git("init", "--quiet", source)
    (source / "SKILL.md").write_text("first\n")
    git("-C", source, "add", "SKILL.md")
    git("-C", source, "commit", "--quiet", "--no-verify", "-m", "first")
    first = git("-C", source, "rev-parse", "HEAD")
    (source / "SKILL.md").write_text("second\n")
    git("-C", source, "commit", "--quiet", "--no-verify", "-am", "second")
    second = git("-C", source, "rev-parse", "HEAD")
    dest = tmp_path / "cache" / "a_b"
    # A commit below the branch tip, fetched alone.
    assert corpus.clone(dest, source, first) == "fetched"
    assert (dest / "SKILL.md").read_text() == "first\n"
    assert git("-C", dest, "rev-list", "--count", "HEAD") == "1"
    # Once there, nothing is fetched: the source can be gone.
    (source / ".git").rename(tmp_path / "moved.git")
    assert corpus.clone(dest, source, first) == "present"
    (dest / "SKILL.md").write_text("changed\n")
    (dest / "extra.md").write_text("extra\n")
    assert corpus.clone(dest, source, first) == "checked out"
    assert sorted(p.name for p in dest.iterdir()) == [".git", "SKILL.md"]
    assert (dest / "SKILL.md").read_text() == "first\n"
    # Another commit is fetched; a fetch that fails stops the run.
    with pytest.raises(RuntimeError, match="fetch"):
        corpus.clone(dest, source, second)
    (tmp_path / "moved.git").rename(source / ".git")
    assert corpus.clone(dest, source, second) == "fetched"
    assert (dest / "SKILL.md").read_text() == "second\n"


def test_a_folder_that_is_not_a_clone_is_left_alone(corpus, tmp_path):
    dest = tmp_path / "a_b"
    dest.mkdir()
    (dest / "notes.md").write_text("mine\n")
    with pytest.raises(RuntimeError, match="neither a Git clone nor empty"):
        corpus.clone(dest, tmp_path / "source", COMMIT_A)
    assert sorted(p.name for p in dest.iterdir()) == ["notes.md"]


def one_commit_repository(path):
    git("init", "--quiet", path)
    (path / "SKILL.md").write_text("pinned\n")
    git("-C", path, "add", "SKILL.md")
    git("-C", path, "commit", "--quiet", "--no-verify", "-m", "pinned")
    return git("-C", path, "rev-parse", "HEAD")


@needs_symlinks
def test_a_clone_that_is_a_link_is_refused_and_left_alone(corpus, tmp_path):
    other = tmp_path / "other"
    commit = one_commit_repository(other)
    (other / "SKILL.md").write_text("my edit\n")
    os.symlink(other, tmp_path / "a_b", target_is_directory=True)
    with pytest.raises(RuntimeError, match="is a link"):
        corpus.clone(tmp_path / "a_b", other, commit)
    assert (other / "SKILL.md").read_text() == "my edit\n"


def test_a_clone_left_half_made_in_another_checkout_is_completed_there(corpus, tmp_path):
    # Git started in a folder whose .git is not yet a repository would look for one above it.
    source, outer = tmp_path / "source", tmp_path / "outer"
    commit = one_commit_repository(source)
    one_commit_repository(outer)
    (outer / "SKILL.md").write_text("my edit\n")
    dest = outer / "cache" / "a_b"
    (dest / ".git").mkdir(parents=True)
    assert corpus.clone(dest, source, commit) == "fetched"
    assert (dest / "SKILL.md").read_text() == "pinned\n"
    assert (outer / "SKILL.md").read_text() == "my edit\n"
    assert git("-C", outer, "config", "--get", "core.autocrlf", check=False) == ""
