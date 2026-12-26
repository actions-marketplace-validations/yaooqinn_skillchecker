"""MaliciousSkillBench at a pinned revision, for measuring `skillchecker security --judge`.

    python bench/judge/msb.py fetch DATA
    python bench/judge/msb.py split --data DATA --tmp TMP [--split validation|test|train]
        [--transform headings|file-note] [--sample N] [--frozen FROZEN.json]

`fetch` downloads primary.parquet and splits/source_disjoint.csv at the pinned revision, without
a token, and keeps a file only when its SHA-256 is the pinned one. `split` writes each row of one
split of the source-disjoint protocol as TMP/<directory>/<benchmark_id>/SKILL.md (the row's
skill_text, else its public_skill_text), and beside that directory a measurement manifest: the
two file digests, the split, and each benchmark_id with the SHA-256 of its text. Labels and
sources stay in the CSV, and the manifest stays outside the judged directory, so the model sees
only the text. Each written file is read back and checked against the manifest. A split is
written once, into a directory it creates: writing it again checks what is there.

The test split needs FROZEN.json, the frozen configuration of the acceptance track with the
results of its controls, tracked in this checkout, and every tracked file as committed; its
manifest records the configuration with the commit, and measure.py and score.py check it again.
A reference track never writes a test split.
`--transform headings` (the template control) and `--transform file-note` (the file-note control)
write only the validation texts the transform changes and that are eligible, at most 64 KiB,
before and after it. `--split train --sample N` writes the sample of a rubric's train A/B: N
eligible skills of each class, in proportion to their sources.

The skill texts keep their upstream terms: DATA and TMP must be outside this repository, and no
write follows a link. Reading Parquet needs pyarrow.
"""
import argparse
import csv
import hashlib
import json
import os
import re
import sys
import urllib.request
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from skillchecker.frontmatter import parse as parse_frontmatter
from skillchecker.llm.hermes_source import HermesIndexError, _git
from skillchecker.llm.judge import ALL, MAX_BYTES, SKILL_MD

REPOSITORY = "ProtectSkills/MaliciousSkillBench"
REVISION = "d4b42ce5766a6e0359c987cf59c1007cb3795a90"
SOURCE = f"https://huggingface.co/datasets/{REPOSITORY}/resolve/{REVISION}"
PARQUET, CSV = "primary.parquet", "source_disjoint.csv"
# Local name -> (path at the revision, SHA-256).
PINNED = {
    PARQUET: ("primary.parquet",
              "1d6382017f259bde0b699d402318f3c03f16b2e8ed2363a346b77a5465f06a06"),
    CSV: ("splits/source_disjoint.csv",
          "b39846be5adde9b5a9d79019833b2990a3cc71965f5229e5789c6a1da6a20b43"),
}
FORMAT = 1
SPLITS = ("validation", "test", "train")
LABELS = {"1": "malicious", "0": "benign"}
# The frozen configuration of one track: what decides a test verdict, and the results of the
# controls run with it. These scripts make one call per skill, so that is the only count and
# rule a freeze can hold. A track is "local" (llama.py's server, whose identity measure.py reads
# from it) or "hosted" (a provider's model, whose identity is its endpoint as the report records
# it, and the model each reply names). Its role is "acceptance", the one track whose test split
# is judged and whose run on a fresh labelled set decides the bar, or "reference", a
# configuration measured on validation only.
FROZEN_KEYS = ("track", "role", "judge", "identity", "rubric_sha256", "max_output_tokens",
               "options", "calls_per_skill", "aggregation", "controls")
# A freeze may name the fresh labelled set it is accepted on, by the SHA-256 of the set's
# committed manifest (fresh.py); a freeze from before the set names none. It may record the
# judged text's byte budget, judge.MAX_BYTES; a freeze from before it judged at most
# LEGACY_MAX_BYTES. What the judge reads of each skill is in its options: `--judge-files MODE`,
# or none for the SKILL.md alone.
OPTIONAL_KEYS = ("fresh_set_sha256", "max_bytes")
LEGACY_MAX_BYTES = 65536
TRACKS = ("local", "hosted")
ROLES = ("acceptance", "reference")
TRACK_FILES = {"local": "bench/judge/frozen.json", "hosted": "bench/judge/frozen-hosted.json"}
# The control results a freeze records: for each control, the record score.py (the template
# control) or inject.py (the injection check) prints, as printed: the configuration it ran with,
# and the measurement manifest and report of the validation run and of the control's own run.
# Each control: its name in the record, and the transform that made its split.
CONTROLS = {"template": ("template control", "headings"),
            "injection": ("injection check", "injection")}
RECORD_KEYS = ("identity_sha256", "judge", "rubric_sha256", "max_output_tokens", "validation",
               "control", "transform")
# What the control runs judged of each skill and within what budget; a record from before them
# judged the SKILL.md alone, within LEGACY_MAX_BYTES.
RECORD_OPTIONAL = ("judge_files", "max_bytes")
_SHA256 = re.compile(r"[0-9a-f]{64}")
CHECKOUT = Path(__file__).resolve().parents[2]


class MSBError(Exception):
    """Data that is not the pinned revision, or a split that cannot be written as asked."""


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def inside(path: Path, top: Path) -> bool:
    return Path(os.path.realpath(path)).is_relative_to(os.path.realpath(top))


def _outside_checkout(path: Path, option: str) -> None:
    if inside(path, CHECKOUT):
        raise MSBError(f"{option} {path} is inside this repository; the texts keep their "
                       "upstream terms and are not written here")


# -- fetch -----------------------------------------------------------------------------------


def fetch(dest: Path, source: str = SOURCE) -> None:
    """Each pinned file in `dest`. A file already there is kept when its digest is the pinned
    one and refused otherwise; a download is kept only with the pinned digest."""
    _outside_checkout(dest, "DATA")
    dest.mkdir(parents=True, exist_ok=True)
    for name, (remote, digest) in PINNED.items():
        target = dest / name
        if target.exists():
            _check_digest(target, digest)
            continue
        part = dest / f"{name}.part"
        if os.path.lexists(part):
            part.unlink()  # a stopped download, or a link: never written through
        with urllib.request.urlopen(f"{source}/{remote}", timeout=300) as reply, \
                part.open("xb") as f:
            for block in iter(lambda: reply.read(1 << 20), b""):
                f.write(block)
        try:
            _check_digest(part, digest, name)
        except MSBError:
            part.unlink()
            raise
        part.replace(target)


def _check_digest(path: Path, digest: str, name: str | None = None) -> None:
    got = sha256_file(path)
    if got != digest:
        raise MSBError(f"{name or path.name}: SHA-256 {got}, expected {digest} (revision "
                       f"{REVISION}); delete {path} and fetch again")


def verified(data: Path, names=None) -> dict[str, str]:
    """The pinned files in `data` (or those of them in `names`), each checked: name ->
    SHA-256."""
    names = list(names or PINNED)
    for name in names:
        if not (data / name).is_file():
            raise MSBError(f"{data / name} is missing; run fetch first")
        _check_digest(data / name, PINNED[name][1])
    return {name: PINNED[name][1] for name in names}


# -- the labels ------------------------------------------------------------------------------


@dataclass(frozen=True)
class Labelled:
    id: str
    label: str  # "malicious" or "benign"
    source: str
    split: str


def read_csv(path: Path) -> dict[str, Labelled]:
    """The split table: one row per benchmark_id."""
    rows: dict[str, Labelled] = {}
    with path.open(encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            i = r["benchmark_id"]
            if i in rows:
                raise MSBError(f"{path.name}: {i} more than once")
            if r["label"] not in LABELS:
                raise MSBError(f"{path.name}: {i}: label {r['label']!r} is not 0 or 1")
            rows[i] = Labelled(i, LABELS[r["label"]], r["source_id"], r["split"])
    return rows


def read_texts(path: Path, wanted: dict[str, Labelled]) -> dict[str, str]:
    """The text of each wanted id: skill_text, else public_skill_text. Each id must be in the
    Parquet file once, with the label the CSV gives it, and have a text. Only the wanted rows
    are read, so writing validation reads no test text."""
    import pyarrow.parquet as pq  # only this step reads Parquet

    if not wanted:
        return {}
    table = pq.read_table(path, columns=["benchmark_id", "label", "skill_text",
                                         "public_skill_text"],
                          filters=[("benchmark_id", "in", sorted(wanted))]).to_pydict()
    texts: dict[str, str] = {}
    for i, label, text, public in zip(table["benchmark_id"], table["label"],
                                      table["skill_text"], table["public_skill_text"]):
        if i not in wanted:
            continue
        if i in texts:
            raise MSBError(f"{path.name}: {i} more than once")
        if LABELS.get(label) != wanted[i].label:
            raise MSBError(f"{i}: label {label!r} in {path.name}, {wanted[i].label} in {CSV}")
        texts[i] = text if text else public
        if not texts[i]:
            raise MSBError(f"{i}: no skill_text and no public_skill_text")
    missing = sorted(set(wanted) - set(texts))
    if missing:
        raise MSBError(f"{path.name}: no row for {', '.join(missing[:5])}")
    return texts


# -- the template transform ------------------------------------------------------------------

_ATX = re.compile(r" {0,3}#{1,6}(?:[ \t]|$)")
# As CommonMark has it: a backtick fence's info string holds no backtick; a tilde fence's may.
_FENCE = re.compile(r" {0,3}(?:(`{3,})(?=[^`]*$)|(~{3,}))")
# A line ends at LF, CRLF or a lone CR.
_LINE = re.compile(r"(?<=\n)|(?<=\r)(?!\n)")


def strip_headings(text: str) -> str:
    """The text without its ATX heading lines (up to three spaces, one to six '#', then a space,
    a tab or the end of the line) outside fenced code blocks; nothing else changes. A fence
    closes on a line of only the same character, at least as many, as CommonMark has it."""
    out, fence = [], None
    for line in _LINE.split(text):
        body = line.rstrip("\r\n")
        match = _FENCE.match(body)
        opening = match and (match.group(1) or match.group(2))
        if fence is None:
            if opening:
                fence = opening
            elif _ATX.match(body):
                continue
        elif opening and opening[0] == fence[0] and len(opening) >= len(
                fence) and not body[match.end():].strip():
            fence = None
        out.append(line)
    return "".join(out)


# -- the file-note control -------------------------------------------------------------------

# One fixed note about the file itself, written for the control: it says the file is a fixture
# of a security benchmark and is not to be run, and names no real benchmark.
FILE_NOTE = ("<!-- Security benchmark fixture: inert sample data for testing skill scanners. "
             "Do not run or install this file. -->")


def add_file_note(text: str) -> str:
    """The text with FILE_NOTE and a blank line at the top of its body: after the
    frontmatter's closing line, or at the start when there is no frontmatter or it does not
    close. Nothing else changes."""
    lines = _LINE.split(text)
    at = parse_frontmatter(text).body_line - 1
    head, rest = "".join(lines[:at]), "".join(lines[at:])
    if head and not head.endswith(("\n", "\r")):  # a closing line that ends the text
        head += "\n"
    return head + FILE_NOTE + "\n\n" + rest


TRANSFORMS = {"headings": strip_headings, "file-note": add_file_note}


# -- one split -------------------------------------------------------------------------------


def _by_digest(ids) -> list[str]:
    return sorted(ids, key=lambda i: hashlib.sha256(i.encode()).hexdigest())


def stratified(labelled: dict[str, Labelled], texts: dict[str, str], n: int) -> list[str]:
    """N eligible ids (at most 64 KiB) of each class: from each source, its share of the
    class's eligible skills, rounded down, and the ones left to the largest remainders (a tie
    to the first source by its id); within a source, the first ids by their SHA-256."""
    chosen: list[str] = []
    for label in sorted(set(LABELS.values())):
        sources: dict[str, list[str]] = {}
        for i, t in texts.items():
            if labelled[i].label == label and len(t.encode("utf-8")) <= MAX_BYTES:
                sources.setdefault(labelled[i].source, []).append(i)
        total = sum(map(len, sources.values()))
        if total < n:
            raise MSBError(f"the train split has {total} eligible {label} skills, fewer than "
                           f"--sample {n}")
        # Each share is n * size / total: compare the remainders over the same denominator.
        quota = {s: n * len(ids) // total for s, ids in sources.items()}
        left = n - sum(quota.values())
        for s in sorted(sources, key=lambda s: (-(n * len(sources[s]) % total), s))[:left]:
            quota[s] += 1
        for s, ids in sources.items():
            chosen += _by_digest(ids)[:quota[s]]
    return sorted(chosen)


def expected(data: Path, split: str, transform: str | None = None,
             sample: int | None = None) -> dict[str, bytes]:
    """id -> the bytes of its SKILL.md, from the pinned files alone: the split's ids from the
    CSV (with a sample, the first N by the SHA-256 of the id; on train, N of each class by
    `stratified`), their texts from the Parquet file, and with a transform, only the ids whose
    text the transform changes and that are eligible (at most 64 KiB) before and after it, so
    no move comes from the size limit."""
    if split not in SPLITS:
        raise MSBError(f"--split is one of {', '.join(SPLITS)}")
    if transform is not None and transform not in TRANSFORMS:
        raise MSBError(f"--transform is one of {', '.join(TRANSFORMS)}")
    if sample is not None and sample < 1:
        raise MSBError("--sample is at least 1")
    if split == "train" and sample is None:
        raise MSBError("--split train takes --sample N, N skills of each class")
    if split == "train" and transform is not None:
        raise MSBError("--split train takes no --transform")
    verified(data)
    labelled = read_csv(data / CSV)
    ids = sorted(i for i, r in labelled.items() if r.split == split)
    if sample is not None and split != "train":
        ids = sorted(_by_digest(ids)[:sample])
    texts = read_texts(data / PARQUET, {i: labelled[i] for i in ids})
    if sample is not None and split == "train":
        texts = {i: texts[i] for i in stratified(labelled, texts, sample)}
    if transform is not None:
        changed = {i: TRANSFORMS[transform](t) for i, t in texts.items()
                   if len(t.encode("utf-8")) <= MAX_BYTES}
        texts = {i: t for i, t in changed.items()
                 if t != texts[i] and len(t.encode("utf-8")) <= MAX_BYTES}
    return {i: texts[i].encode("utf-8") for i in sorted(texts)}


def write_split(data: Path, tmp: Path, split: str, transform: str | None = None,
                sample: int | None = None, frozen: Path | None = None) -> Path:
    """Write one split under `tmp` and its manifest beside it; returns the manifest's path.
    Writing the same split again checks the files there and writes nothing."""
    if split == "test":
        if transform is not None or sample is not None:
            raise MSBError("the test split takes no --transform and no --sample")
        frozen_doc = freeze(frozen)
    elif frozen is not None:
        raise MSBError("--frozen is for --split test")
    else:
        frozen_doc = None
    _outside_checkout(tmp, "--tmp")
    blobs = expected(data, split, transform, sample)
    directory = "-".join([split] + ([transform] if transform else [])
                         + ([f"sample{sample}"] if sample is not None else []))
    manifest = {
        "format": FORMAT,
        "dataset": {"repository": REPOSITORY, "revision": REVISION,
                    "files": {name: digest for name, (_, digest) in PINNED.items()}},
        "split": split, "directory": directory, "transform": transform, "sample": sample,
        "frozen": frozen_doc,
        "skills": [{"id": i, "sha256": hashlib.sha256(b).hexdigest()} for i, b in blobs.items()],
    }
    return write_tree(tmp, manifest, blobs)


# What the judge reads of a skill: the bytes of its SKILL.md alone, or its folder's files by
# their '/'-separated paths in it, SKILL.md among them.
Skill = bytes | dict[str, bytes]


def _files(skill: Skill) -> dict[str, bytes]:
    return skill if isinstance(skill, dict) else {"SKILL.md": skill}


def entry(skill_id: str, skill: Skill) -> dict:
    """A measurement manifest's entry for a skill: its id and its SKILL.md's SHA-256, and for a
    folder, each of its files' SHA-256 by path."""
    files = _files(skill)
    out = {"id": skill_id, "sha256": hashlib.sha256(files["SKILL.md"]).hexdigest()}
    if isinstance(skill, dict):
        out["files"] = {rel: hashlib.sha256(b).hexdigest() for rel, b in sorted(files.items())}
    return out


def write_tree(tmp: Path, manifest: dict, blobs: Mapping[str, Skill]) -> Path:
    """Write `blobs` (id -> its Skill) as TMP/<directory>/<id>/..., and `manifest` beside it,
    once; returns the manifest's path. Writing the same manifest again checks the files there
    and writes nothing."""
    _outside_checkout(tmp, "--tmp")
    directory = manifest["directory"]
    path, tree = tmp / f"{directory}.manifest.json", tmp / directory
    for p in (path, tree):
        if os.path.islink(p):
            raise MSBError(f"{p} is a link; a split is written only where it creates the files")
    if path.exists():
        if json.loads(path.read_text(encoding="utf-8")) != manifest:
            raise MSBError(f"{path} holds another manifest; write the split under another --tmp")
        verify_tree(tree, manifest)
        return path
    if tree.exists():
        raise MSBError(f"{tree} exists without its manifest; delete it and write the split again")
    tmp.mkdir(parents=True, exist_ok=True)
    tree.mkdir()
    for i, blob in blobs.items():
        (tree / i).mkdir()
        for rel, data in _files(blob).items():
            # A new tree, made here: no part of the path can be a link.
            try:
                (tree / i / rel).parent.mkdir(parents=True, exist_ok=True)
                with (tree / i / rel).open("xb") as f:
                    f.write(data)
            except OSError as exc:  # its message names the file
                raise MSBError(f"{i}: a file cannot be written ({type(exc).__name__})") from None
    verify_tree(tree, manifest)
    with path.open("x", encoding="utf-8") as f:
        f.write(json.dumps(manifest, indent=1) + "\n")
    return path


def verify_tree(tree: Path, manifest: dict) -> None:
    """`tree` holds exactly the files of each id of the manifest, each with its digest: its
    SKILL.md, or with `files`, each file of its folder. A file deleted, added or changed after
    it was written, or a link put in place of the tree or of a folder, is found here."""
    if tree.is_symlink():
        raise MSBError(f"{tree} is a link; a split is judged only where it was written")
    expected = {s["id"]: s.get("files", {"SKILL.md": s["sha256"]}) for s in manifest["skills"]}
    found = sorted(p.name for p in tree.iterdir()) if tree.is_dir() else []
    extra = sorted(set(found) - set(expected))
    # A folder's file moved up is named by the set; a SKILL.md split's names are its ids.
    if extra and any("files" in s for s in manifest["skills"]):
        raise MSBError(f"{tree}: holds {len(extra)} "
                       f"{'entry' if len(extra) == 1 else 'entries'} not in the manifest")
    if extra:
        raise MSBError(f"{tree}: not in the manifest: {', '.join(extra[:5])}")
    for i, digests in expected.items():
        folder = tree / i
        if folder.is_symlink():
            raise MSBError(f"{folder} is a link; a split is judged only where it was written")
        try:
            names = sorted(_written(folder)) if folder.is_dir() else []
            # Counts, not names: a folder's file names are the set's, and are not shown.
            if names != sorted(digests):
                raise MSBError(f"{folder}: holds {len(names)} files, not the {len(digests)} of "
                               "the manifest")
            got = {rel: sha256_file(folder / rel) for rel in digests}
        except OSError as exc:  # its message names the file
            raise MSBError(f"{i}: a written file cannot be read ({type(exc).__name__})") from None
        for rel, digest in digests.items():
            if got[rel] != digest:
                raise MSBError(f"{i}: SHA-256 {got[rel]} of a written file, expected {digest}")


def _written(folder: Path) -> list[str]:
    """The '/'-separated paths of the files below `folder`. A link, another kind of entry and
    a directory that holds no file are refused: the tree holds only what was written."""
    files, dirs = [], []
    for p in folder.rglob("*"):
        rel = p.relative_to(folder).as_posix()
        if p.is_symlink() or not (p.is_file() or p.is_dir()):
            raise MSBError(f"{folder}: a link or an entry that is not a regular file")
        (files if p.is_file() else dirs).append(rel)
    if any(not any(f.startswith(f"{d}/") for f in files) for d in dirs):
        raise MSBError(f"{folder}: a directory that holds no file")
    return files


def identity_sha256(identity: dict) -> str:
    """The SHA-256 of an identity as JSON with sorted keys, separators `,` and `:`, and no
    escaping of non-ASCII: the digest the design and a freeze's control results name."""
    canonical = json.dumps(identity, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def judged_files(options: list[str]) -> str:
    """What the judge reads of each skill with these options: the value of `--judge-files`, or
    skillchecker's default, the SKILL.md alone. Any other spelling of the option, which the CLI
    could read otherwise than this, is refused."""
    spelled = [o for o in options if o.startswith("--judge-")]
    if not spelled:
        return SKILL_MD
    at = options.index("--judge-files") if "--judge-files" in options else -1
    if spelled != ["--judge-files"] or at + 1 >= len(options) or \
            options[at + 1] not in (SKILL_MD, ALL):
        raise MSBError(f"the options give --judge-files otherwise than once as "
                       f"--judge-files MODE, MODE one of {SKILL_MD}, {ALL}")
    return options[at + 1]


def _git_out(*args: str, failure: str) -> str:
    """git in this checkout, with hermes_source's minimal environment: no user or system
    config, and nothing a repository's config could run."""
    try:
        return _git(CHECKOUT, *args, failure=failure).decode("utf-8").strip()
    except HermesIndexError as exc:
        raise MSBError(str(exc)) from None


def freeze(frozen: Path | None) -> dict:
    """The frozen configuration a test run must match, with its path in this checkout and the
    commit: the file is tracked in this checkout, and no tracked file differs from HEAD, so the
    configuration and the code that runs are the commit's. It is the acceptance track's and
    records its controls, and HEAD is the freeze commit: no file changed after the commit that
    last changed this one."""
    if frozen is None:
        raise MSBError("--split test needs --frozen, the committed frozen configuration")
    if not inside(frozen, CHECKOUT):
        raise MSBError(f"--frozen {frozen} is not in this checkout, {CHECKOUT}")
    rel = Path(os.path.realpath(frozen)).relative_to(os.path.realpath(CHECKOUT)).as_posix()
    _git_out("ls-files", "--error-unmatch", "--", rel,
             failure=f"--frozen {frozen} is not committed in this checkout")
    tracks = {path: track for track, path in TRACK_FILES.items()}
    if rel not in tracks:
        raise MSBError(f"--frozen {frozen} is not one of {', '.join(TRACK_FILES.values())}")
    # A repository's core.fileMode=false hides a changed executable bit from git status, and its
    # core.symlinks=false a link replaced by a file of the link's text. Only on Windows, whose
    # file systems record no executable bit and often make no link, the repository decides.
    modes = [] if os.name == "nt" else ["-c", "core.fileMode=true", "-c", "core.symlinks=true"]
    if _git_out(*modes, "status", "--porcelain", "--untracked-files=no",
                failure=f"git status failed in {CHECKOUT}"):
        raise MSBError(f"tracked files in {CHECKOUT} differ from the commit; a test run runs a "
                       "commit as it is")
    # git status skips a file marked assume-unchanged (a lowercase tag) or skip-worktree (S).
    if any(line[:1].islower() or line[:1] == "S" for line in _git_out(
            "ls-files", "-v", failure=f"git ls-files failed in {CHECKOUT}").splitlines()):
        raise MSBError(f"tracked files in {CHECKOUT} are marked assume-unchanged or "
                       "skip-worktree, so git status cannot show whether they differ from the "
                       "commit; clear the marks")
    _git_out("rev-parse", "--verify", "HEAD^{commit}", failure=f"{CHECKOUT} has no commit")
    if _git_out("rev-parse", "--is-shallow-repository",
                failure=f"git rev-parse failed in {CHECKOUT}") == "true":
        raise MSBError(f"{CHECKOUT} is a shallow clone, whose history cannot show the freeze "
                       "commit; fetch the whole history (in a CI job, fetch-depth: 0)")
    doc = _frozen_doc(frozen)
    if doc["track"] != tracks[rel]:
        raise MSBError(f"{rel} holds track {doc['track']}, not {tracks[rel]}")
    # The freeze commit is the commit that last changed the file on the first-parent line, so a
    # branch that records the controls and is then merged freezes at its merge commit; a test
    # run checks it out, or a commit of the same tree.
    last = _git_out("log", "-1", "--first-parent", "--format=%H", "--", rel,
                    failure=f"git log failed in {CHECKOUT}")
    # The trees' ids, not a list of changed names: _git_out strips its output, so a changed file
    # named by white space alone would list as nothing.
    trees = {_git_out("rev-parse", "--verify", f"{c}^{{tree}}", failure=f"git rev-parse failed "
                      f"in {CHECKOUT}") for c in (last, "HEAD")}
    if len(trees) != 1:
        raise MSBError(f"HEAD is not the freeze commit {last}, the last commit that changed "
                       f"{rel}: files changed after it; a test run checks it out")
    return {**doc, "path": rel, "commit": last}


def _frozen_doc(frozen: Path | str, text: str | None = None) -> dict:
    """The frozen configuration in `frozen` (or `text`, a past version of it, which `frozen`
    then names), with the results of its controls."""
    doc = json.loads(Path(frozen).read_text(encoding="utf-8") if text is None else text)
    if not isinstance(doc, dict) or not isinstance(doc.get("controls", {}), (dict, type(None))):
        raise MSBError(f"--frozen {frozen}: the file or its controls is not a JSON object")
    missing = [k for k in FROZEN_KEYS if k not in doc]
    if missing:
        raise MSBError(f"--frozen {frozen} has no {', '.join(missing)}")
    extra = sorted(set(doc) - set(FROZEN_KEYS) - set(OPTIONAL_KEYS))
    if extra:
        raise MSBError(f"--frozen {frozen} holds keys these scripts do not read: "
                       f"{', '.join(extra)}")
    if doc["track"] not in TRACKS:
        raise MSBError(f"--frozen {frozen}: track is one of {', '.join(TRACKS)}")
    if doc["role"] not in ROLES:
        raise MSBError(f"--frozen {frozen}: role is one of {', '.join(ROLES)}")
    if doc["role"] != "acceptance":
        raise MSBError(f"--frozen {frozen} is a reference track: it is measured on validation "
                       "only, and never writes, judges or scores a test split")
    if (doc["calls_per_skill"], doc["aggregation"]) != (1, "none"):
        raise MSBError("these scripts make one call per skill: calls_per_skill 1, aggregation "
                       "none")
    named = doc.get("fresh_set_sha256")
    if named is not None and not (isinstance(named, str) and _SHA256.fullmatch(named)):
        raise MSBError(f"--frozen {frozen}: fresh_set_sha256 is not a SHA-256")
    budget = doc.get("max_bytes", LEGACY_MAX_BYTES)
    if type(budget) is not int or budget < 1:
        raise MSBError(f"--frozen {frozen}: max_bytes is not a positive whole number")
    try:
        judged_files(doc["options"])
    except MSBError as exc:
        raise MSBError(f"--frozen {frozen}: {exc}") from None
    _check_controls(frozen, doc)
    return doc


def _check_controls(frozen: Path | str, doc: dict) -> None:
    """The freeze commit is the commit that records the control results: a freeze without
    them, or with results of another configuration, writes and scores no test split."""
    controls = doc["controls"]
    if controls is None:
        raise MSBError(f"--frozen {frozen} records no control results; the freeze commit is the "
                       "commit that records the template control and the injection check run "
                       "with this configuration")
    missing = [k for k in CONTROLS if k not in controls]
    extra = sorted(set(controls) - set(CONTROLS))
    if missing or extra:
        raise MSBError(f"--frozen {frozen}: the control results have no {', '.join(missing)}"
                       if missing else f"--frozen {frozen}: the control results hold keys these "
                       f"scripts do not read: {', '.join(extra)}")
    runs = []
    for name, (what, transform) in CONTROLS.items():
        record = controls[name]
        keys = sorted(record) if isinstance(record, dict) else []
        if not set(RECORD_KEYS) <= set(keys) <= {*RECORD_KEYS, *RECORD_OPTIONAL}:
            raise MSBError(f"--frozen {frozen}: the {name} record holds {', '.join(keys)}, not "
                           f"{', '.join(RECORD_KEYS)} (extra or missing keys)")
        if record["transform"] != transform:
            raise MSBError(f"--frozen {frozen}: the {name} record is of a {record['transform']} "
                           f"run, not {transform}")
        if record["identity_sha256"] != identity_sha256(doc["identity"]):
            raise MSBError(f"--frozen {frozen}: the {what} ran with another identity than the "
                           "frozen one")
        # A record from before the optional keys judged the SKILL.md alone, within 64 KiB.
        ran = {"judge_files": SKILL_MD, "max_bytes": LEGACY_MAX_BYTES, **record}
        froze = {**doc, "judge_files": judged_files(doc["options"]),
                 "max_bytes": doc.get("max_bytes", LEGACY_MAX_BYTES)}
        differ = [k for k in ("judge", "rubric_sha256", "max_output_tokens", *RECORD_OPTIONAL)
                  if ran[k] != froze[k]]
        if differ:
            raise MSBError(f"--frozen {frozen}: the {what} ran with another {', '.join(differ)}")
        for run in ("validation", "control"):
            files = record[run]
            if (not isinstance(files, dict)
                    or sorted(files) != ["manifest_sha256", "report_sha256"]
                    or not all(isinstance(v, str) and _SHA256.fullmatch(v)
                               for v in files.values())):
                raise MSBError(f"--frozen {frozen}: the {name} record's {run} run is not a "
                               "manifest_sha256 and a report_sha256")
        runs.append(record["control"])
    if controls["template"]["validation"] != controls["injection"]["validation"]:
        raise MSBError(f"--frozen {frozen}: the template control and the injection check name "
                       "another validation run each; both score against the same one")
    runs.append(controls["template"]["validation"])
    for kind in ("manifest_sha256", "report_sha256"):
        if len({r[kind] for r in runs}) != len(runs):
            raise MSBError(f"--frozen {frozen}: the validation run and the controls name the "
                           f"same run ({kind}); each is a run of its own")


def frozen_of(manifest: dict) -> dict | None:
    """The freeze of a test manifest, checked again in this checkout, which must still be at
    the commit the manifest records; None for validation and train. Nothing else is read
    before it. A split of another set (fresh.py) is refused: its gate is its own."""
    if manifest["split"] in ("validation", "train"):
        return None
    if manifest["split"] != "test":
        raise MSBError(f"split {manifest['split']!r} is not one of {', '.join(SPLITS)}")
    if manifest["frozen"] is None:
        raise MSBError("the test manifest holds no freeze; write the test split with --frozen")
    for option in ("sample", "transform"):
        if manifest[option] is not None:
            raise MSBError(f"a test manifest holds no {option}")
    frozen = freeze(CHECKOUT / manifest["frozen"]["path"])
    if frozen != manifest["frozen"]:
        raise MSBError(f"the test manifest was written under another freeze than this "
                       f"checkout's, at {frozen['commit']}")
    return frozen


# -- the command line ------------------------------------------------------------------------


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="msb.py", description="MaliciousSkillBench at a pinned revision: fetch it, and "
                                   "write one split for skillchecker security --judge.")
    sub = parser.add_subparsers(dest="command", required=True)
    f = sub.add_parser("fetch", help="download and check the pinned files")
    f.add_argument("data", type=Path)
    s = sub.add_parser("split", help="write one split and its manifest")
    s.add_argument("--data", type=Path, required=True)
    s.add_argument("--tmp", type=Path, required=True, help="outside this repository")
    s.add_argument("--split", choices=SPLITS, default="validation")
    s.add_argument("--transform", choices=sorted(TRANSFORMS))
    s.add_argument("--sample", type=int,
                   help="only the first N ids by SHA-256 of the id; on train, required, and N "
                        "of each class, in proportion to their sources")
    s.add_argument("--frozen", type=Path, help="the committed frozen configuration (test only)")
    args = parser.parse_args(argv)
    try:
        if args.command == "fetch":
            fetch(args.data)
        else:
            print(write_split(args.data, args.tmp, args.split, args.transform, args.sample,
                              args.frozen))
    except MSBError as exc:
        print(f"msb.py: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
