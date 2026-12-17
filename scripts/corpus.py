"""Clone the public repositories that the release trials lint, each at a pinned commit.

scripts/corpus.yaml lists them: entries `{repo: OWNER/NAME, commit: SHA}`, a GitHub repository
and the full id of one of its commits, with `slow: true` on one whose trials take long. Each is
fetched with that commit alone (a shallow fetch) into CACHE/OWNER_NAME and checked out there.
A run fetches only what is missing: a clone at its commit with no change is left as it is; one
at another commit or with changed or extra files is checked out again, detached, and its
untracked files are removed, after a fetch of the commit if the clone does not hold it.

It then writes the targets file OUT, UTF-8, one `OWNER_NAME=PATH` per line, which
scripts/release_trials.py reads with `--targets OUT`:

    python scripts/corpus.py --out targets.txt
    python scripts/release_trials.py --old VERSION --targets targets.txt

OUT is removed first, so a run that fails leaves none. CACHE is by default
`skillchecker-corpus` in the user's cache folder; it may not be in this repository, nor hold
it. Exit 0 when each repository is at its commit, 2 when the list is not valid or a clone or a
fetch fails. Fetching needs the network.

Usage: python scripts/corpus.py --out FILE [--cache DIR] [--slow]
"""
import argparse
import os
import re
import stat
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parent.parent
LIST = Path(__file__).resolve().parent / "corpus.yaml"
GITHUB_REPO = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?"
                         r"/[A-Za-z0-9._-]+(?<!\.git)(?<!\.)")
COMMIT = re.compile(r"[0-9a-f]{40}")
GIT_LOCAL_ENV = frozenset((
    "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_CONFIG", "GIT_CONFIG_PARAMETERS", "GIT_CONFIG_COUNT",
    "GIT_OBJECT_DIRECTORY", "GIT_DIR", "GIT_WORK_TREE", "GIT_IMPLICIT_WORK_TREE",
    "GIT_GRAFT_FILE", "GIT_INDEX_FILE", "GIT_NO_REPLACE_OBJECTS", "GIT_REPLACE_REF_BASE",
    "GIT_PREFIX", "GIT_SHALLOW_FILE", "GIT_COMMON_DIR"))


class _Loader(yaml.SafeLoader):
    """safe_load that refuses a key repeated in a mapping, where it would keep the last value."""


def _mapping(loader: _Loader, node: yaml.MappingNode) -> dict:
    keys = [loader.construct_object(key) for key, _ in node.value]
    if any(key in keys[:i] for i, key in enumerate(keys)):
        raise yaml.constructor.ConstructorError(None, None, "a key repeats", node.start_mark)
    return loader.construct_mapping(node)


_Loader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _mapping)


@dataclass(frozen=True)
class Entry:
    repo: str
    commit: str
    slow: bool

    @property
    def name(self) -> str:
        return self.repo.replace("/", "_")

    @property
    def url(self) -> str:
        return f"https://github.com/{self.repo}.git"


def load(path: Path) -> list[Entry]:
    raw = yaml.load(path.read_text(encoding="utf-8"), Loader=_Loader)
    if not isinstance(raw, list):
        raise ValueError(f"{path}: expected a list of {{repo, commit}} entries")
    out: list[Entry] = []
    for i, item in enumerate(raw, 1):
        if not (isinstance(item, dict) and {"repo", "commit"} <= set(item) <= {
                "repo", "commit", "slow"}):
            raise ValueError(f"{path}: entry {i} is not {{repo, commit[, slow]}}: {item!r}")
        repo, commit, slow = item["repo"], item["commit"], item.get("slow", False)
        if not (isinstance(repo, str) and GITHUB_REPO.fullmatch(repo)):
            raise ValueError(f"{path}: entry {i}: repo is not OWNER/NAME: {repo!r}")
        if not (isinstance(commit, str) and COMMIT.fullmatch(commit)):
            raise ValueError(f"{path}: entry {i}: commit is not a full commit id: {commit!r}")
        if not isinstance(slow, bool):
            raise ValueError(f"{path}: entry {i}: slow is not true or false: {slow!r}")
        entry = Entry(repo, commit, slow)
        # GitHub names, and some file systems, ignore case: two such entries share one clone.
        if any(e.name.lower() == entry.name.lower() for e in out):
            raise ValueError(f"{path}: entry {i} repeats the repository {repo}")
        out.append(entry)
    return out


def targets(entries: list[Entry], cache: Path) -> str:
    """The targets file that lints each of `entries` in its clone in `cache`."""
    return "".join(f"{e.name}={cache / e.name}\n" for e in entries)


def _git(*args) -> subprocess.CompletedProcess:
    # No variable that points Git at another repository, its storage or its config: those that
    # `git rev-parse --local-env-vars` lists (Git 2.53), so only the clone's own config applies
    # over the user's and the system's.
    env = {k: v for k, v in os.environ.items() if k not in GIT_LOCAL_ENV}
    return subprocess.run(["git", *map(str, args)], env=env, capture_output=True,
                          encoding="utf-8", errors="replace")


def _check(*args) -> str:
    proc = _git(*args)
    if proc.returncode != 0:
        raise RuntimeError(f"git {' '.join(map(str, args))} exited {proc.returncode}:\n"
                           f"{proc.stdout}{proc.stderr}")
    return proc.stdout


def _redirected(path: Path) -> bool:
    """Whether `path` is a link or, on Windows, a reparse point such as a junction, by its
    lstat, as skillchecker.files.is_link tells it."""
    try:
        st = os.lstat(path)
    except FileNotFoundError:
        return False
    return stat.S_ISLNK(st.st_mode) or bool(
        getattr(st, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def clone(dest: Path, url: str, commit: str) -> str:
    """Make `dest` a clone of `url` with `commit` checked out and no other change; what it did:
    `present` (nothing), `checked out` or `fetched`. `dest` is a folder of a resolved path."""
    # Each command names the clone's own Git folder and work tree, so none of them can reach a
    # repository above it, and a link cannot lead them to one elsewhere.
    if _redirected(dest) or _redirected(dest / ".git"):
        raise RuntimeError(f"{dest} is a link, or its .git is")
    if not (dest / ".git").is_dir() and dest.exists() and any(dest.iterdir()):
        raise RuntimeError(f"{dest} is neither a Git clone nor empty")
    dest.mkdir(parents=True, exist_ok=True)
    _check("init", "--quiet", dest)  # also completes one that an earlier run left half made
    git = ("-C", dest, "--git-dir=.git", "--work-tree=.")
    # Line endings as committed, or as the repository's .gitattributes say, on every system.
    _check(*git, "config", "core.autocrlf", "false")
    _check(*git, "config", "core.eol", "lf")
    head = _git(*git, "rev-parse", "--verify", "--quiet", "HEAD^{commit}").stdout.strip()
    status = _check(*git, "status", "--porcelain", "--ignored", "--untracked-files=all")
    if head == commit and not status:
        return "present"
    done = "checked out"
    if _git(*git, "cat-file", "-e", f"{commit}^{{commit}}").returncode != 0:
        _check(*git, "fetch", "--quiet", "--depth", "1", url, commit)
        done = "fetched"
    _check(*git, "checkout", "--quiet", "--force", "--detach", commit)
    _check(*git, "clean", "-ffdxq")
    return done


def default_cache() -> Path:
    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local"
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Caches"
    else:
        base = os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache"
    return Path(base) / "skillchecker-corpus"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--out", type=Path, required=True,
                        help="the targets file to write, for release_trials.py --targets")
    parser.add_argument("--cache", type=Path, default=None,
                        help=f"the folder of the clones (default: {default_cache()})")
    parser.add_argument("--slow", action="store_true",
                        help="also the repositories marked `slow: true`")
    args = parser.parse_args(argv)
    # Before Python 3.13, resolve() raises RuntimeError on a link loop.
    try:
        out = args.out.parent.resolve() / args.out.name  # the file, not where a link leads
    except (OSError, RuntimeError) as e:
        parser.error(f"--out {args.out}: {e}")
    try:
        cache, cache_error = (args.cache or default_cache()).resolve(), ""
    except (OSError, RuntimeError) as e:
        cache, cache_error = None, f"--cache {args.cache}: {e}"
    if cache is not None and (cache == out or cache in out.parents):
        parser.error(f"--out {out}: the cache or a file in it, which a clone may hold")
    try:
        out.unlink(missing_ok=True)
    except OSError as e:
        parser.error(f"--out {out}: {e}")
    if cache is None:
        parser.error(cache_error)
    if cache == REPO or REPO in cache.parents or cache in REPO.parents:
        parser.error(f"--cache {cache}: this repository, a folder of it or one above it")
    if len(str(cache).splitlines()) != 1:
        parser.error(f"--cache {cache!r}: a line break, which the targets file cannot hold")
    try:
        entries = [e for e in load(LIST) if args.slow or not e.slow]
        for entry in entries:
            done = clone(cache / entry.name, entry.url, entry.commit)
            print(f"{entry.repo} at {entry.commit[:12]}: {done}", file=sys.stderr, flush=True)
        # Whole or not at all: a run stopped while writing leaves no targets file either. The
        # temporary file is a new one of its own, never an existing file or link.
        fd, partial = tempfile.mkstemp(dir=out.parent, prefix=f".{out.name}.")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(targets(entries, cache))
            os.replace(partial, out)
        except OSError:
            os.unlink(partial)
            raise
    except (OSError, RuntimeError, ValueError, yaml.YAMLError) as e:
        print(f"corpus: {e}", file=sys.stderr)
        return 2
    print(f"{len(entries)} targets in {out}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
