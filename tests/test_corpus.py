"""scripts/corpus.py: its list, the targets file it writes for scripts/release_trials.py, and
its clones, made here from a local repository: nothing reaches the network."""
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


@pytest.fixture(autouse=True)
def no_host_git_config(tmp_path_factory, monkeypatch):
    """Git reads no config of this host, such as Git for Windows' system `core.autocrlf`."""
    empty = tmp_path_factory.mktemp("git") / "gitconfig"
    empty.write_text("")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(empty))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    for name in ("GIT_CONFIG_COUNT", "GIT_CONFIG_PARAMETERS"):
        monkeypatch.delenv(name, raising=False)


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
    f"- {{repo: a/b.git, commit: {COMMIT_A}}}\n", f"- {{repo: a/b., commit: {COMMIT_A}}}\n",
    f"- {{repo: a/b, commit: {COMMIT_A}, slow: 'yes'}}\n",
    f"- {{repo: a/b, commit: {COMMIT_A}}}\n- {{repo: a/b, commit: {COMMIT_B}}}\n",
    f"- {{repo: a/b, commit: {COMMIT_A}}}\n- {{repo: A/B, commit: {COMMIT_B}}}\n"])
def test_a_malformed_list_is_refused(corpus, tmp_path, text):
    path = tmp_path / "corpus.yaml"
    path.write_text(text)
    with pytest.raises((ValueError, yaml.YAMLError)):
        corpus.load(path)


def test_release_trials_reads_the_targets_file_corpus_writes(corpus, trials, tmp_path,
                                                             monkeypatch):
    # UTF-8 on both sides, whatever the system's encoding; a path with a space is one path.
    cache = tmp_path / "cache d\u00e9j\u00e0"
    entries = [corpus.Entry("openai/skills", COMMIT_A, False),
               corpus.Entry("obra/superpowers", COMMIT_B, False)]
    for entry in entries:
        (cache / entry.name).mkdir(parents=True)
    text = corpus.targets(entries, cache)
    assert text == (f"openai_skills={cache / 'openai_skills'}\n"
                    f"obra_superpowers={cache / 'obra_superpowers'}\n")
    (tmp_path / "targets.txt").write_bytes(text.encode("utf-8"))
    seen = []
    monkeypatch.setattr(trials, "run_trials", lambda work, args: seen.append(args.target)
                        or ([], []))
    assert trials.main(["--old", "0.19.0", "--target", f"x={tmp_path}",
                        "--targets", str(tmp_path / "targets.txt")]) == 0
    assert seen == [[("x", tmp_path.resolve()),
                     ("openai_skills", (cache / "openai_skills").resolve()),
                     ("obra_superpowers", (cache / "obra_superpowers").resolve())]]


@pytest.mark.parametrize("text", ["missing=/no/such/folder\n", "=.\n", "archive=.\n",
                                  b"\xff\n"])
def test_a_targets_file_with_a_bad_line_is_refused_before_any_setup(trials, tmp_path,
                                                                    monkeypatch, text):
    path = tmp_path / "targets.txt"
    path.write_bytes(text if isinstance(text, bytes) else text.encode("utf-8"))
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(trials, "run_trials", lambda *a: pytest.fail("set up"))
    with pytest.raises(SystemExit) as e:
        trials.main(["--old", "0.19.0", "--targets", str(path)])
    assert e.value.code == 2


@needs_symlinks
@pytest.mark.parametrize("line", ["loop", "x=loop"])
def test_a_target_that_is_a_link_loop_is_refused_before_any_setup(trials, tmp_path, monkeypatch,
                                                                   line):
    os.symlink("loop", tmp_path / "loop")
    (tmp_path / "targets.txt").write_text(f"{line}\n")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(trials, "run_trials", lambda *a: pytest.fail("set up"))
    for argv in (["--target", line], ["--targets", "targets.txt"]):
        with pytest.raises(SystemExit) as e:
            trials.main(["--old", "0.19.0", *argv])
        assert e.value.code == 2


@pytest.mark.parametrize("argv,repos", [([], ["openai/skills"]),
                                        (["--slow"], ["openai/skills", "sickn33/big"])])
def test_slow_repositories_are_left_out_unless_asked_for(corpus, tmp_path, monkeypatch, argv,
                                                         repos):
    listed = tmp_path / "corpus.yaml"
    listed.write_text(f"- {{repo: openai/skills, commit: {COMMIT_A}}}\n"
                      f"- {{repo: sickn33/big, commit: {COMMIT_B}, slow: true}}\n")
    cloned = []
    monkeypatch.setattr(corpus, "LIST", listed)
    monkeypatch.setattr(corpus, "clone", lambda dest, url, commit: cloned.append(url) or "present")
    cache, out = tmp_path / "cache", tmp_path / "targets.txt"
    assert corpus.main(["--out", str(out), "--cache", str(cache), *argv]) == 0
    assert cloned == [f"https://github.com/{repo}.git" for repo in repos]
    assert out.read_text(encoding="utf-8").splitlines() == [
        f"{name}={cache.resolve() / name}" for name in (r.replace("/", "_") for r in repos)]


def test_a_run_that_fails_exits_2_and_leaves_no_targets_file(corpus, tmp_path, monkeypatch):
    def fail(dest, url, commit):
        raise RuntimeError("git fetch exited 128")
    monkeypatch.setattr(corpus, "clone", fail)
    out = tmp_path / "targets.txt"
    out.write_text("old=.\n")
    assert corpus.main(["--out", str(out), "--cache", str(tmp_path / "cache")]) == 2
    assert not out.exists()


@pytest.mark.parametrize("where", ["inside", "itself", "above"])
def test_a_cache_in_this_repository_or_above_it_is_refused(corpus, monkeypatch, tmp_path, where):
    cache = {"inside": corpus.REPO / "corpus", "itself": corpus.REPO,
             "above": corpus.REPO.parent}[where]
    monkeypatch.setattr(corpus, "clone", lambda *a: pytest.fail("cloned"))
    out = tmp_path / "t.txt"
    out.write_text("old=.\n")
    with pytest.raises(SystemExit) as e:
        corpus.main(["--out", str(out), "--cache", str(cache)])
    assert e.value.code == 2
    # The old targets file goes, unless it is in that cache, where it is left alone.
    assert out.exists() == (cache.resolve() in out.resolve().parents)


def test_a_targets_file_in_the_cache_is_refused_and_left_alone(corpus, monkeypatch, tmp_path):
    # It could land in a clone, which then differs from its commit.
    monkeypatch.setattr(corpus, "clone", lambda *a: pytest.fail("cloned"))
    tracked = tmp_path / "cache/a_b/SKILL.md"
    tracked.parent.mkdir(parents=True)
    tracked.write_text("pinned\n")
    for out in (tracked, tmp_path / "cache"):
        with pytest.raises(SystemExit) as e:
            corpus.main(["--out", str(out), "--cache", str(tmp_path / "cache")])
        assert e.value.code == 2
    assert tracked.read_text() == "pinned\n"


def test_a_cache_with_a_line_break_is_refused(corpus, monkeypatch, tmp_path):
    monkeypatch.setattr(corpus, "clone", lambda *a: pytest.fail("cloned"))
    with pytest.raises(SystemExit) as e:
        corpus.main(["--out", str(tmp_path / "t.txt"), "--cache", str(tmp_path / "a\nb")])
    assert e.value.code == 2


@needs_symlinks
def test_a_targets_file_that_is_a_link_is_replaced_not_its_target(corpus, monkeypatch, tmp_path):
    monkeypatch.setattr(corpus, "LIST", tmp_path / "corpus.yaml")
    (tmp_path / "corpus.yaml").write_text("[]\n")
    (tmp_path / "mine.txt").write_text("mine\n")
    os.symlink(tmp_path / "mine.txt", tmp_path / "t.txt")
    assert corpus.main(["--out", str(tmp_path / "t.txt"), "--cache",
                        str(tmp_path / "cache")]) == 0
    assert (tmp_path / "mine.txt").read_text() == "mine\n"
    assert not (tmp_path / "t.txt").is_symlink()
    assert (tmp_path / "t.txt").read_text() == ""


def test_a_clone_is_fetched_once_and_put_back_at_its_commit(corpus, tmp_path, monkeypatch):
    # A user's settings that would change the files on checkout do not apply, from the global
    # config or from the environment.
    (tmp_path / "gitconfig").write_text("[core]\n\tautocrlf = true\n")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(tmp_path / "gitconfig"))
    for name, value in (("COUNT", "1"), ("KEY_0", "core.autocrlf"), ("VALUE_0", "true")):
        monkeypatch.setenv(f"GIT_CONFIG_{name}", value)
    source = tmp_path / "source"
    git("init", "--quiet", source)
    (source / ".gitignore").write_text("*.log\n")
    commits = []
    for text in ("first\n", "second\n", "third\n"):
        (source / "SKILL.md").write_text(text)
        git("-C", source, "add", "SKILL.md", ".gitignore")
        git("-C", source, "commit", "--quiet", "--no-verify", "-m", text.strip())
        commits.append(git("-C", source, "rev-parse", "HEAD"))
    _, second, third = commits
    dest = tmp_path / "cache" / "a_b"
    # A commit below the branch tip, fetched alone.
    assert corpus.clone(dest, source, second) == "fetched"
    assert (dest / "SKILL.md").read_bytes() == b"second\n"
    assert git("-C", dest, "rev-list", "--count", "HEAD") == "1"
    # Once there, nothing is fetched: the source can be gone.
    (source / ".git").rename(tmp_path / "moved.git")
    assert corpus.clone(dest, source, second) == "present"
    (dest / "SKILL.md").write_text("changed\n")
    (dest / "extra.md").write_text("extra\n")
    assert corpus.clone(dest, source, second) == "checked out"
    (dest / "run.log").write_text("ignored\n")
    assert corpus.clone(dest, source, second) == "checked out"
    assert sorted(p.name for p in dest.iterdir()) == [".git", ".gitignore", "SKILL.md"]
    assert (dest / "SKILL.md").read_bytes() == b"second\n"
    # Another commit is fetched; a fetch that fails stops the run.
    with pytest.raises(RuntimeError, match="fetch"):
        corpus.clone(dest, source, third)
    (tmp_path / "moved.git").rename(source / ".git")
    assert corpus.clone(dest, source, third) == "fetched"
    assert (dest / "SKILL.md").read_bytes() == b"third\n"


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
    # So is a link to itself, and a .git that is a link.
    os.symlink("loop", tmp_path / "loop")
    with pytest.raises(RuntimeError, match="is a link"):
        corpus.clone(tmp_path / "loop", other, commit)
    (tmp_path / "c_d").mkdir()
    os.symlink(other / ".git", tmp_path / "c_d/.git", target_is_directory=True)
    with pytest.raises(RuntimeError, match="is a link"):
        corpus.clone(tmp_path / "c_d", other, commit)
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
    assert git("-C", outer, "config", "--local", "--get", "core.autocrlf", check=False) == ""
