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
import hashlib
import urllib.parse

MANIFEST = "bench/judge/fresh-set.json"
SPLIT = "fresh"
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
