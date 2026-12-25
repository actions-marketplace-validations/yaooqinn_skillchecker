"""The fresh acceptance set, for measuring `skillchecker security --judge`: its texts fetched
by the committed manifest, and written for the judge under the acceptance track's freeze.

    python bench/judge/fresh.py fetch DATA
    python bench/judge/fresh.py split --data DATA --tmp TMP --frozen FROZEN.json

The manifest, bench/judge/fresh-set.json, names each skill by its id, source, label, pointer (a
repository, a revision and a path) and the SHA-256 of its SKILL.md; fresh_build.py wrote it
from metadata, without a text being read. The texts keep their upstream terms, so none is
committed: `fetch` downloads each pointer into DATA, outside this repository, as DATA/<id>, and
keeps a file only when its SHA-256 is the manifest's. It prints counts, never a text.
"""
import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import urllib.parse
import urllib.request
from pathlib import Path

import msb

MANIFEST = "bench/judge/fresh-set.json"
SPLIT = "fresh"
# The module whose RUBRIC, as imported, the manifest's commit must hold as the last freeze's.
JUDGE_MODULE = "skillchecker.llm.judge"
# What the author of the manifest's commit attests, in the manifest and its pull request; the
# scripts cannot check that no one read a text, so they require the statement.
ATTESTATION = ("Nobody has read the texts of this set; selection by metadata only; manifest "
               "committed before any rubric draft.")


def git_blob_id(data: bytes) -> str:
    """The id git gives a file of these bytes: the SHA-1 of a blob header and the bytes."""
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def url_of(skill: dict) -> str:
    """Where the bytes of a manifest's skill are published, at its pinned revision."""
    path = urllib.parse.quote(skill["path"])
    if skill["host"] == "github":
        return (f"https://raw.githubusercontent.com/{skill['repository']}/{skill['revision']}/"
                f"{path}")
    if skill["host"] == "huggingface":
        return (f"https://huggingface.co/datasets/{skill['repository']}/resolve/"
                f"{skill['revision']}/{path}")
    raise ValueError(f"{skill['id']}: host {skill['host']!r} is not github or huggingface")


def committed() -> tuple[dict, str]:
    """The manifest HEAD commits, and its SHA-256: a regular file in HEAD's tree whose bytes the
    checkout's file has, so an untracked file, which git status skips, is not taken for it."""
    listed = msb._git_out("ls-tree", "HEAD", "--", MANIFEST,
                          failure=f"git ls-tree failed in {msb.CHECKOUT}")
    if not listed.startswith(("100644 blob ", "100755 blob ")):
        raise msb.MSBError(f"{MANIFEST} is not committed in this checkout as a file")
    blob = _git_bytes("cat-file", "blob", f"HEAD:{MANIFEST}",
                      failure=f"{MANIFEST} is not committed in this checkout")
    path = msb.CHECKOUT / MANIFEST
    if path.is_symlink() or not path.is_file() or path.read_bytes() != blob:
        raise msb.MSBError(f"{MANIFEST} in {msb.CHECKOUT} is not the one HEAD commits")
    return json.loads(blob.decode("utf-8")), hashlib.sha256(blob).hexdigest()


def _git_bytes(*args: str, failure: str, stdin: bytes | None = None) -> bytes:
    """git's raw output in this checkout, in msb's minimal environment."""
    try:
        return msb._git(msb.CHECKOUT, *args, failure=failure, stdin=stdin)
    except msb.HermesIndexError as exc:
        raise msb.MSBError(str(exc)) from None


def binding() -> dict:
    """What a measurement manifest of the set records of the committed manifest."""
    return {"manifest": MANIFEST, "sha256": committed()[1]}


def expected(data: Path) -> dict[str, bytes]:
    """id -> the bytes of its SKILL.md, for each skill of the committed manifest, each file in
    DATA checked against the manifest's SHA-256."""
    msb._outside_checkout(data, "DATA")
    doc, _ = committed()
    blobs = {}
    for s in sorted(doc["skills"], key=lambda s: s["id"]):
        path = data / s["id"]
        if not path.is_file():
            raise msb.MSBError(f"{s['id']}: missing from {data}; run fetch first")
        blobs[s["id"]] = path.read_bytes()
        got = hashlib.sha256(blobs[s["id"]]).hexdigest()
        if got != s["sha256"]:
            raise msb.MSBError(f"{s['id']}: SHA-256 {got} in {data}, {s['sha256']} in "
                               f"{MANIFEST}")
    return blobs


def freeze(frozen: Path) -> dict:
    """The freeze a run of the set must match: what msb.freeze requires of a test split's, and
    a frozen file that names the committed manifest by its SHA-256."""
    doc = msb.freeze(frozen)
    named, digest = doc.get("fresh_set_sha256"), committed()[1]
    if named is None:
        raise msb.MSBError(f"--frozen {frozen} names no fresh set: a freeze names the set it is "
                           f"accepted on by the SHA-256 of {MANIFEST}")
    if named != digest:
        raise msb.MSBError(f"--frozen {frozen} names another fresh set ({named}) than "
                           f"{MANIFEST} ({digest})")
    manifest, _ = committed()
    if manifest.get("attestation") != ATTESTATION:
        raise msb.MSBError(f"{MANIFEST} does not attest that no text of the set was read: its "
                           f"attestation is not {ATTESTATION!r}")
    _committed_before_any_rubric_draft(manifest, doc["path"])
    return doc


# Run in a separate, isolated interpreter (-I: no PYTHONPATH, no user site, not its working
# directory) with a commit's src/ first on its path: the rubric the judge sends, however the
# module builds it.
_RUBRIC_PROBE = """
import hashlib, importlib, os, sys
src = os.path.realpath(sys.argv[1])
sys.path.insert(0, src)
judge = importlib.import_module(sys.argv[2])
if not os.path.realpath(judge.__file__).startswith(src + os.sep):
    sys.exit("the judge imported is not the commit's")
if not isinstance(judge.RUBRIC, str):
    sys.exit("RUBRIC is not a string")
print(hashlib.sha256(judge.RUBRIC.encode("utf-8")).hexdigest())
"""


def _write_tree(commit: str, top: str, into: str) -> None:
    """The regular files under `top` in a commit's tree, written below `into` from git's
    objects (links and submodules are left out; the judge's package holds neither)."""
    listing = _git_bytes("ls-tree", "-r", "-z", commit, "--", top,
                         failure=f"git ls-tree failed for {commit}")
    files = []
    for entry in filter(None, listing.split(b"\0")):
        meta, path = entry.split(b"\t", 1)
        mode, kind, oid = meta.split()
        if kind == b"blob" and mode in (b"100644", b"100755"):
            files.append((oid, path.decode("utf-8")))
    if not files:
        raise msb.MSBError(f"{commit} holds no {top}/")
    out = _git_bytes("cat-file", "--batch", stdin=b"".join(oid + b"\n" for oid, _ in files),
                     failure=f"git cat-file failed for {commit}")
    root, at = os.path.realpath(into), 0
    for oid, path in files:
        header_end = out.index(b"\n", at)
        got, _, size = out[at:header_end].split()
        if got != oid:
            raise msb.MSBError(f"git cat-file gave {got.decode()} for {oid.decode()}")
        start = header_end + 1
        target = os.path.realpath(os.path.join(root, path))
        if not target.startswith(root + os.sep):
            raise msb.MSBError(f"{commit} names a path outside its tree: {path!r}")
        os.makedirs(os.path.dirname(target), exist_ok=True)
        with open(target, "wb") as f:
            f.write(out[start:start + int(size)])
        at = start + int(size) + 1


def rubric_at(commit: str) -> str:
    """The SHA-256 of the RUBRIC that JUDGE_MODULE holds once imported from a commit's src/."""
    with tempfile.TemporaryDirectory() as tmp:
        _write_tree(commit, "src", tmp)
        run = subprocess.run([sys.executable, "-I", "-c", _RUBRIC_PROBE,
                              os.path.join(tmp, "src"), JUDGE_MODULE],
                             capture_output=True, text=True, cwd=tmp, check=False)
    digest = run.stdout.strip()
    if run.returncode or not msb._SHA256.fullmatch(digest):
        last = (run.stderr.strip().splitlines() or ["no output"])[-1]
        raise msb.MSBError(f"the judge at {commit} gives no rubric: {last}")
    return digest


def _committed_before_any_rubric_draft(manifest: dict, frozen_path: str) -> None:
    """The commit that last changed the manifest holds the rubric of the last freeze before
    it, the one the manifest records, and that freeze, a valid one of this track, froze it:
    the set was committed before any rubric was drafted."""
    commit = msb._git_out("log", "-1", "--format=%H", "--", MANIFEST,
                          failure=f"git log failed in {msb.CHECKOUT}")
    if not commit:
        raise msb.MSBError(f"{MANIFEST} is not committed in this checkout")
    last = msb._git_out("log", "-1", "--first-parent", "--format=%H", commit, "--",
                        frozen_path, failure=f"git log failed in {msb.CHECKOUT}")
    recorded = manifest["rubric"]
    if recorded["freeze_commit"] != last:
        raise msb.MSBError(f"{MANIFEST} records the freeze {recorded['freeze_commit']}, which "
                           f"is not the last freeze before its commit {commit}, {last}")
    name = f"{frozen_path} at {last}"
    then = msb._frozen_doc(name, text=msb._git_out("show", f"{last}:{frozen_path}",
                                                   failure=f"{last} holds no {frozen_path}"))
    if msb.TRACK_FILES[then["track"]] != frozen_path:
        raise msb.MSBError(f"{name} holds track {then['track']}")
    if then["rubric_sha256"] != recorded["sha256"]:
        raise msb.MSBError(f"the freeze {last} froze the rubric {then['rubric_sha256']}, "
                           f"not the one {MANIFEST} records, {recorded['sha256']}")
    if rubric_at(commit) != recorded["sha256"]:
        raise msb.MSBError(f"the rubric the judge imports at {commit}, the commit of {MANIFEST}, "
                           f"differs from the last freeze's: the set is committed before any "
                           "rubric draft")


def frozen_of(manifest: dict) -> dict | None:
    """The freeze of a measurement manifest, checked again in this checkout before anything
    else is read: for the set, what write_split checked; for MaliciousSkillBench's splits,
    msb.frozen_of."""
    if manifest["split"] != SPLIT:
        return msb.frozen_of(manifest)
    if manifest["frozen"] is None:
        raise msb.MSBError("the fresh set's manifest holds no freeze; write it with fresh.py "
                           "split --frozen")
    for option in ("sample", "transform"):
        if manifest[option] is not None:
            raise msb.MSBError(f"the fresh set's manifest holds no {option}")
    frozen = freeze(msb.CHECKOUT / manifest["frozen"]["path"])
    if frozen != manifest["frozen"]:
        raise msb.MSBError(f"the fresh set's manifest was written under another freeze than "
                           f"this checkout's, at {frozen['commit']}")
    return frozen


def labels() -> dict[str, msb.Labelled]:
    """Each skill's label and source, from the committed manifest."""
    return {s["id"]: msb.Labelled(s["id"], s["label"], s["source"], SPLIT)
            for s in committed()[0]["skills"]}


def write_split(data: Path, tmp: Path, frozen: Path) -> Path:
    """Write the set under `tmp` and its measurement manifest beside it, under the freeze in
    `frozen`; returns the manifest's path. Writing it again checks it."""
    frozen_doc = freeze(frozen)
    blobs = expected(data)
    manifest = {
        "format": msb.FORMAT, "dataset": binding(), "split": SPLIT, "directory": SPLIT,
        "transform": None, "sample": None, "frozen": frozen_doc,
        "skills": [{"id": i, "sha256": hashlib.sha256(b).hexdigest()} for i, b in blobs.items()],
    }
    return msb.write_tree(tmp, manifest, blobs)


def fetch(data: Path) -> int:
    """Each skill of the committed manifest in DATA as DATA/<id>, downloaded from its pointer
    and kept only with the manifest's SHA-256; a file already there is checked, not asked for
    again. Returns the count; a skill whose bytes differ is named, by id, once all are tried."""
    msb._outside_checkout(data, "DATA")
    data.mkdir(parents=True, exist_ok=True)
    doc, _ = committed()
    failed = []
    for skill in sorted(doc["skills"], key=lambda s: s["id"]):
        target, part = data / skill["id"], data / f"{skill['id']}.part"
        if os.path.lexists(target):
            got = msb.sha256_file(target) if target.is_file() and not target.is_symlink() else None
            if got != skill["sha256"]:
                failed.append(f"{skill['id']}: {target} is not the manifest's text (SHA-256); "
                              "delete it and fetch again")
            continue
        if not _removed(part, skill["id"], failed):  # a stopped download, or a link
            continue
        try:
            with urllib.request.urlopen(url_of(skill), timeout=300) as reply, \
                    part.open("xb") as f:
                for block in iter(lambda: reply.read(1 << 20), b""):
                    f.write(block)
        except Exception as exc:  # its message can quote the reply: only its type is named
            failed.append(f"{skill['id']}: the download failed ({type(exc).__name__})")
            _removed(part, skill["id"], failed)
            continue
        got = msb.sha256_file(part)
        if got != skill["sha256"]:
            failed.append(f"{skill['id']}: SHA-256 {got} downloaded, {skill['sha256']} in "
                          f"{MANIFEST}")
            _removed(part, skill["id"], failed)
            continue
        part.replace(target)
    if failed:
        raise msb.MSBError("; ".join(failed))
    return len(doc["skills"])


def _removed(part: Path, skill_id: str, failed: list[str]) -> bool:
    """Whether `part` is gone, never written through; a failure to remove it is named by its
    path and the error's type, not its message."""
    try:
        if os.path.lexists(part):
            part.unlink()
        return True
    except OSError as exc:
        failed.append(f"{skill_id}: its partial file {part} stays ({type(exc).__name__})")
        return False


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="fresh.py", description="The fresh labelled set: fetch its texts, and write it for "
                                     "skillchecker security --judge under the acceptance freeze.")
    sub = parser.add_subparsers(dest="command", required=True)
    f = sub.add_parser("fetch", help="download and check each text of the manifest")
    f.add_argument("data", type=Path)
    s = sub.add_parser("split", help="write the set and its measurement manifest")
    s.add_argument("--data", type=Path, required=True)
    s.add_argument("--tmp", type=Path, required=True, help="outside this repository")
    s.add_argument("--frozen", type=Path, required=True,
                   help="the committed frozen configuration that names the set")
    args = parser.parse_args(argv)
    try:
        if args.command == "fetch":
            print(f"{fetch(args.data)} skills in {args.data}")
        else:
            print(write_split(args.data, args.tmp, args.frozen))
    except msb.MSBError as exc:
        print(f"fresh.py: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
