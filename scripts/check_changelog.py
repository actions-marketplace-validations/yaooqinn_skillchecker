"""Check that a pull request's changelog goes with what it changes.

Each change writes and verifies its own changelog entry, and a release only moves the entries
under its version (CONTRIBUTING.md, Changelog). Against the commit where HEAD left BASE:

- a pull request that changes a path under `src/`, a file moved out of it included, adds a
  text line to the [Unreleased] section, a new or reworded one, unless --no-changelog says
  that no user can see the change (CI passes it for the `no-changelog` label);
- a pull request that changes the version in pyproject.toml, a release, changes no path under
  `src/` and keeps every text line of the changelog, so it adds, rewords and drops no claim,
  and leaves no text line under [Unreleased]. It may move lines, and add or drop blank lines,
  headings and link definitions: it moves the entries under its version, can group them under
  headings, and updates the compare links. --no-changelog does not change this;
- either keeps one `## [Unreleased]` heading, which the next pull request reads.

A text line is one that is not blank, not a heading and not a link definition, trailing spaces
aside. It reads the commits, not the working tree. It exits 0 when the changelog goes with the
change, 1 when it does not, and 2 when it cannot tell, such as for an unknown BASE.

Usage: python scripts/check_changelog.py [--base REF] [--no-changelog]
"""
import argparse
import re
import subprocess
import sys
from collections import Counter
from collections.abc import Iterable

CHANGELOG = "CHANGELOG.md"
PYPROJECT = "pyproject.toml"
SOURCE = "src/"
VERSION = re.compile(r'^version\s*=\s*"([^"]*)"', re.MULTILINE)
# Markdown allows up to three spaces before a heading or a link definition (CommonMark 4.2, 4.7).
SECTION = re.compile(r" {0,3}##(?:[ \t]|$)")
UNRELEASED = re.compile(r" {0,3}##[ \t]+\[Unreleased\](?:[ \t]+#+)?[ \t]*$")
HEADING = r" {0,3}#{1,6}(?:[ \t]|$)"
# A whole one-line link definition, such as a compare link: label, destination, optional title.
# `[Note]: No finding is added.` has words after its destination, so it is text.
LINK_DEFINITION = (r" {0,3}\[[^\]]+\]:[ \t]*(?:<[^>]*>|\S+)"
                   r"""(?:[ \t]+(?:"[^"]*"|'[^']*'|\([^)]*\)))?[ \t]*$""")
STRUCTURE = re.compile(f"{HEADING}|{LINK_DEFINITION}")


class Unknown(Exception):
    """The check cannot tell: Git failed, or pyproject.toml has no version line."""


def git(*args: str) -> str:
    # errors="replace": a path or a changelog line that is not UTF-8 still counts as a change.
    done = subprocess.run(["git", *args], capture_output=True, text=True, encoding="utf-8",
                          errors="replace")
    if done.returncode:
        raise Unknown(f"git {' '.join(args)}: {done.stderr.strip()}")
    return done.stdout


def show(commit: str, path: str) -> str:
    return git("show", f"{commit}:{path}")


def version(commit: str) -> str:
    found = VERSION.search(show(commit, PYPROJECT))
    if found is None:
        raise Unknown(f"{PYPROJECT} at {commit} has no version line")
    return found[1]


def unreleased(text: str) -> list[str]:
    """The lines of the first [Unreleased] section, after its heading up to the next `##` one;
    none without the heading."""
    lines = text.splitlines()
    start = next((i + 1 for i, line in enumerate(lines) if UNRELEASED.match(line)), len(lines))
    end = next((i for i in range(start, len(lines)) if SECTION.match(lines[i])), len(lines))
    return lines[start:end]


def text_lines(lines: Iterable[str]) -> list[str]:
    return [line.rstrip() for line in lines if line.strip() and not STRUCTURE.match(line)]


def missing(lines: list[str], other: list[str]) -> list[str]:
    """The lines of `lines`, in their order, that `other` does not hold as often."""
    extra = Counter(lines) - Counter(other)
    out = []
    for line in lines:
        if extra[line]:
            extra[line] -= 1
            out.append(line)
    return out


def check_release(old: str, new: str, left: list[str], sources: list[str], old_version: str,
                  new_version: str) -> int:
    before, after = text_lines(old.splitlines()), text_lines(new.splitlines())
    dropped, added = missing(before, after), missing(after, before)
    if not dropped and not added and not left and not sources:
        print(f"check_changelog: the release from {old_version} to {new_version} keeps every "
              f"text line of {CHANGELOG}")
        return 0
    print(f"check_changelog: the version changes from {old_version} to {new_version}, so this "
          f"is a release, which moves the entries out of [Unreleased] under its version and may "
          f"group them under headings, but changes no text line of {CHANGELOG} and no file "
          f"under {SOURCE}. Make a change, or fix a claim, in its own pull request before the "
          f"release.")
    if sources:
        print(f"Files under {SOURCE} that change:")
        for path in sources:
            print(f"  {path}")
    if left:
        print("Lines left under [Unreleased]:")
        for line in left:
            print(f"  {line}")
    if dropped or added:
        print("Lines dropped (-) and added (+):")
        for line in dropped:
            print(f"- {line}")
        for line in added:
            print(f"+ {line}")
    return 1


def check(base: str, no_changelog: bool) -> int:
    fork = git("merge-base", base, "HEAD").strip()
    old, new = show(fork, CHANGELOG), show("HEAD", CHANGELOG)
    headings = sum(1 for line in new.splitlines() if UNRELEASED.match(line))
    if headings != 1:
        print(f"check_changelog: {CHANGELOG} has {headings} '## [Unreleased]' headings; keep "
              f"one, which each pull request reads, with no entries after a release.")
        return 1
    section = unreleased(new)
    # Without renames, a file moved out of src/ shows under its old path; -z keeps a name that
    # is not ASCII as it is, where Git would quote it; :(top) reads src/ at the root from any
    # directory.
    sources = [path for path in git("diff", "--no-renames", "--name-only", "-z", fork, "HEAD",
                                    "--", f":(top){SOURCE}").split("\0") if path]
    old_version, new_version = version(fork), version("HEAD")
    if old_version != new_version:
        return check_release(old, new, text_lines(section), sources, old_version, new_version)
    # A base without the heading has an empty section, so a pull request can restore it. Lines
    # that only move or go are other changes' entries, not one for this change.
    entry_added = missing(text_lines(section), text_lines(unreleased(old)))
    if not sources:
        print(f"check_changelog: no file under {SOURCE} changes")
        return 0
    if entry_added:
        print(f"check_changelog: {len(sources)} file(s) under {SOURCE} change, and "
              f"{len(entry_added)} text line(s) of the [Unreleased] section of {CHANGELOG} are "
              f"new")
        return 0
    if no_changelog:
        print(f"check_changelog: {len(sources)} file(s) under {SOURCE} change, and "
              f"--no-changelog says no user can see it")
        return 0
    print(f"check_changelog: these files under {SOURCE} change, but the [Unreleased] section "
          f"of {CHANGELOG} has no new text line:")
    for path in sources:
        print(f"  {path}")
    print("Add the entry (CONTRIBUTING.md, Changelog), or, where no user can see the change, "
          "label the pull request no-changelog.")
    return 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Check that a pull request's changelog goes with what it changes.")
    parser.add_argument("--base", default="origin/main",
                        help="the branch the pull request merges into (default: origin/main)")
    parser.add_argument("--no-changelog", action="store_true",
                        help="a change under src/ that no user can see needs no entry")
    args = parser.parse_args(argv)
    try:
        return check(args.base, args.no_changelog)
    except Unknown as e:
        print(f"check_changelog: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
