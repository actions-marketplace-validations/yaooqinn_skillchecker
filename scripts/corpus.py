"""Clone the public repositories that the release trials lint, each at a pinned commit.

scripts/corpus.yaml lists them: entries `{repo: OWNER/NAME, commit: SHA}`, a GitHub repository
and the full id of one of its commits, with `slow: true` on one whose trials take long. Each is
fetched with that commit alone (a shallow fetch) into CACHE/OWNER_NAME and checked out there,
detached. A run fetches only what is missing: a clone at its commit with no change is left as
it is; one at another commit or with changed or extra files is checked out again, and its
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
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parent.parent
LIST = Path(__file__).resolve().parent / "corpus.yaml"
GITHUB_REPO = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?"
                         r"/[A-Za-z0-9._-]+(?<!\.git)(?<!\.)")
COMMIT = re.compile(r"[0-9a-f]{40}")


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
    # As release_trials: no Git variables that point the commands at another repository.
    env = {k: v for k, v in os.environ.items()
           if k not in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE")}
    return subprocess.run(["git", *map(str, args)], env=env, capture_output=True,
                          encoding="utf-8", errors="replace")


def _check(*args) -> str:
    proc = _git(*args)
    if proc.returncode != 0:
        raise RuntimeError(f"git {' '.join(map(str, args))} exited {proc.returncode}:\n"
                           f"{proc.stdout}{proc.stderr}")
    return proc.stdout


def _redirected(path: Path) -> bool:
    """Whether `path` is a link or a Windows junction (which is_symlink() does not tell)."""
    return os.path.lexists(path) and os.path.realpath(path) != os.path.abspath(path)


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
    cache, out = (args.cache or default_cache()).resolve(), args.out.resolve()
    try:
        out.unlink(missing_ok=True)
    except OSError as e:
        parser.error(f"--out {out}: {e}")
    if cache == REPO or REPO in cache.parents or cache in REPO.parents:
        parser.error(f"--cache {cache}: this repository, a folder of it or one above it")
    if cache in out.parents:
        parser.error(f"--out {out}: a file in the cache, which a clone may hold")
    try:
        entries = [e for e in load(LIST) if args.slow or not e.slow]
        for entry in entries:
            done = clone(cache / entry.name, entry.url, entry.commit)
            print(f"{entry.repo} at {entry.commit[:12]}: {done}", file=sys.stderr, flush=True)
        # Whole or not at all: a run stopped while writing leaves no targets file either.
        partial = out.with_name(out.name + ".partial")
        partial.write_text(targets(entries, cache), encoding="utf-8")
        partial.replace(out)
    except (OSError, RuntimeError, ValueError, yaml.YAMLError) as e:
        print(f"corpus: {e}", file=sys.stderr)
        return 2
    print(f"{len(entries)} targets in {out}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
