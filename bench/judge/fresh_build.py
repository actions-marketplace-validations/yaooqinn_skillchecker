"""Build the fresh acceptance set's manifest from metadata, without a text being read.

    GITHUB_TOKEN=... python bench/judge/fresh_build.py --data DATA --work WORK \\
        --msb MSB_DATA --skillmd SKILLMD.parquet

It applies docs/security-judge-fresh-set.md, The chosen set: SkillsGoat and SCOPE-R from their
pinned revisions and label fields, and the benign slice by its selection rule. It writes
bench/judge/fresh-set.json, the manifest, and bench/judge/fresh-set-selection.json, the record
of the search. MSB_DATA holds MaliciousSkillBench's pinned files (msb.py fetch), and
SKILLMD.parquet is SkillMD-138K's train.parquet at its pinned revision; both are checked by
their SHA-256 and read only to digest their strings.

Each SKILL.md is downloaded into DATA as DATA/<id>, outside this repository, and kept only when
its bytes have the blob id its listing gives. WORK, outside it too, keeps every API reply and
download, so a stopped run continues where it stopped and a second run changes nothing. The
script prints counts only: never a text, and no error that could quote one (a label file that
does not parse is named by its path alone). GITHUB_TOKEN raises GitHub's rate limits; a reply
refused for an organization's SAML rule is asked again without it.
"""
import argparse
import hashlib
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

import yaml

import fresh
import msb
from skillchecker.llm.judge import rubric_sha256

SEED = "skillchecker-fresh-set-1"
SELECTION = "bench/judge/fresh-set-selection.json"
RULE = "docs/security-judge-fresh-set.md, The benign slice: the selection rule"
# The last freeze, whose rubric the manifest's commit must hold.
LAST_FREEZE = "da3288d98b1c9050636ab88d66813e4b6ee7afb8"
SKILLSGOAT = ("optimuslabs-io/skillsgoat", "6befa10e64afd3091fe5272f525cef344055fb3c")
SCOPE_R = ("fffovo/SCOPE-R", "4737367e40ca7548f7f55bba6bdb9ed47ee4d46f")
SCOPE_R_ROWS = "dataset/split/all_instances.jsonl"
SKILLMD = ("FayeZC/SkillMD-138K", "0d73048abf2fb6ee91f6f9f5ac598d5be8d6bdd7",
           "c3c07af019bc36fb0ffdfaef46df52daffb66ca79422990a74c58e416d1e6403")
SPDX = ("spdx/license-list-data", "31ba1a50e5397e00a304dbadc76531740e89ee48",
        "json/licenses.json")
# The benign corpora of docs/security-rules.md and Cisco skill-scanner, at their pinned commits;
# scripts/corpus.yaml adds its repositories.
REFERENCE_TREES = (
    ("anthropics/skills", "c82f95bc9d46711013adb11f692bcd915f559ce0"),
    ("openai/skills", "49f948faa9258a0c61caceaf225e179651397431"),
    ("NousResearch/hermes-agent", "caafe5389ae585ef77387a962aee05b1bcf17029"),
    ("microsoft/skills", "47eb3888eb42aef074fcb617931bf6e5934e45d9"),
    ("microsoft/azure-skills", "75b5f57cb2aa5334e2fa704bedc746c3fb93d71b"),
    ("cisco-ai-defense/skill-scanner", "88da640e39d8620b49b31c36e2e45ad3ad8e9d08"),
    ("cisco-ai-defense/skill-scanner", "863c097d63e23f487390ee707b674cfc59caa606"),
)
CORPUS = "scripts/corpus.yaml"
QUERY = "topic:agent-skills fork:false archived:false is:public"
START = datetime(2026, 5, 19, 0, 0, 0, tzinfo=timezone.utc)
END = datetime(2026, 12, 24, 23, 59, 59, tzinfo=timezone.utc)
WINDOW = 100  # one page of search results
SEARCH_ATTEMPTS = 5
TAKE = 300
PER_OWNER = 3
EXCLUDED_OWNERS = {"optimuslabs-io", "protectskills", "cisco-ai-defense", "security-pride",
                   "xiaohou521"}
# A word starts after a character that is not a letter.
REPOSITORY_WORDS = re.compile(
    r"(?<![a-z])(?:malicious|malware|attack|exploit|red[-_ ]?team|jailbreak|poison|backdoor|"
    r"benchmark|ctf|vulnerab|insecure|honeypot|payload|phish|goat)")
PATH_WORDS = re.compile(
    r"(?<![a-z])(?:test|fixture|example|sample|demo|template|eval|bench|mock|fake|dummy|"
    r"malicious|malware|attack|exploit|evil|poison|inject|payload|vuln|red[-_]?team|jailbreak)")
VENDORED = {"node_modules", "vendor", "third_party", "third-party", "site-packages"}
MAX_SIZE = 65536
SOURCES = {"skillsgoat": "sg", "scope-r": "sr", "github-benign": "gh"}
API = "https://api.github.com"
HF_API = "https://huggingface.co/api/datasets"


class BuildError(Exception):
    """The set cannot be built as the rule says."""


class NotFound(BuildError):
    """A record the API does not have (404, 409 for an empty repository, 451)."""


class Mismatch(BuildError):
    """Downloaded bytes that are not the ones their listing names."""


# -- the rule's parts that need no network ---------------------------------------------------


def repo_key(name: str) -> str:
    return hashlib.sha256(f"{SEED}\n{name}".encode("utf-8")).hexdigest()


def file_key(name: str, path: str) -> str:
    return hashlib.sha256(f"{SEED}\n{name}/{path}".encode("utf-8")).hexdigest()


def words_of(repo: dict) -> str:
    return "\n".join([repo["name"], repo.get("description") or "", *repo.get("topics", [])])


def repository_word(repo: dict) -> bool:
    return REPOSITORY_WORDS.search(words_of(repo).lower()) is not None


def path_excluded(path: str) -> bool:
    folders = [p.lower() for p in path.split("/")[:-1]]
    return any(f in VENDORED or PATH_WORDS.search(f) for f in folders)


def item_id(source: str, repository: str, revision: str, path: str) -> str:
    pointer = f"{repository}@{revision}:{path}"
    return f"{SOURCES[source]}-{hashlib.sha256(pointer.encode('utf-8')).hexdigest()[:16]}"


def bar(m: int, b: int) -> dict:
    """The bar's counts for m malicious and b benign skills: TP >= ceil(667 m / 1000) and
    FP <= floor(154 b / 1000)."""
    return {"tp_at_least": -(-667 * m // 1000), "fp_at_most": 154 * b // 1000}


def windows(count, start: datetime = START, end: datetime = END) -> list[tuple]:
    """The creation-time windows of the span, each halved until `count` (from, to) is at most
    WINDOW: (from, to, count) in time order."""
    n = count(start, end)
    if n <= WINDOW or end <= start:
        return [(start, end, n)]
    mid = start + timedelta(seconds=int((end - start).total_seconds()) // 2)
    return windows(count, start, mid) + windows(count, mid + timedelta(seconds=1), end)


def iso(t: datetime) -> str:
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


# -- the network, cached in WORK -------------------------------------------------------------


def _wait(headers: dict) -> None:
    """Sleep until a rate limit's reset, as the reply's headers give it."""
    if "retry-after" in headers:
        time.sleep(int(headers["retry-after"]) + 1)
    elif "x-ratelimit-reset" in headers:
        time.sleep(max(0, int(headers["x-ratelimit-reset"]) - time.time()) + 2)
    else:
        time.sleep(60)


class Client:
    """GET with retries, rate limits waited out, and every reply kept in WORK/cache."""

    def __init__(self, work: Path):
        self.cache = work / "cache"
        self.cache.mkdir(parents=True, exist_ok=True)
        self.token = os.environ.get("GITHUB_TOKEN") or None

    def _path(self, url: str) -> Path:
        return self.cache / hashlib.sha256(url.encode("utf-8")).hexdigest()

    def get(self, url: str, cache: bool = True) -> tuple[bytes, dict]:
        path, meta = self._path(url), self._path(url).with_suffix(".json")
        if cache and meta.exists():
            m = json.loads(meta.read_text(encoding="utf-8"))
            if m["status"] != 200:
                raise NotFound(f"HTTP {m['status']} for a record")
            return path.read_bytes(), m["headers"]
        body, headers, status = self._fetch(url)
        if cache:
            if status == 200:
                path.write_bytes(body)
            meta.write_text(json.dumps({"status": status, "headers": headers,
                                        "time": datetime.now(timezone.utc).isoformat()}),
                            encoding="utf-8")
        if status != 200:
            raise NotFound(f"HTTP {status} for a record")
        return body, headers

    def _fetch(self, url: str) -> tuple[bytes, dict, int]:
        token = self.token if url.startswith(API) else None
        for attempt in range(8):
            headers = {"User-Agent": "skillchecker-fresh-build",
                       "Accept": "application/vnd.github+json"}
            if token:
                headers["Authorization"] = f"Bearer {token}"
            try:
                with urllib.request.urlopen(urllib.request.Request(url, headers=headers),
                                            timeout=300) as r:
                    body, got = r.read(), {k.lower(): v for k, v in r.headers.items()}
                if got.get("x-ratelimit-remaining") == "0":
                    _wait(got)
                return body, got, 200
            except urllib.error.HTTPError as exc:
                got = {k.lower(): v for k, v in exc.headers.items()}
                text = exc.read()[:2000].decode("utf-8", "replace")
                if exc.code in (404, 409, 451):
                    return b"", got, exc.code
                if exc.code == 403 and "SAML" in text and token:
                    token = None  # an organization's rule for this token; public without it
                    continue
                if exc.code in (403, 429):
                    _wait(got)
                    continue
                if exc.code < 500:
                    raise BuildError(f"HTTP {exc.code} for a record") from None
            except (urllib.error.URLError, TimeoutError, ConnectionError):
                pass
            time.sleep(min(2 ** attempt, 60))
        raise BuildError("a request failed 8 times") from None

    def json(self, url: str, cache: bool = True):
        return json.loads(self.get(url, cache)[0])

    def api(self, path: str, **params):
        query = f"?{urllib.parse.urlencode(params)}" if params else ""
        return self.json(f"{API}{path}{query}")


def download(client: Client, work: Path, url: str, blob: str | None = None,
             sha256: str | None = None) -> bytes:
    """The bytes at `url`, kept in WORK/files only when they have the blob id or SHA-256 the
    listing gives."""
    files = work / "files"
    files.mkdir(exist_ok=True)
    kept = files / hashlib.sha256(url.encode("utf-8")).hexdigest()
    if kept.exists():
        data = kept.read_bytes()
    else:
        data, _ = client.get(url, cache=False)
    if blob is not None and fresh.git_blob_id(data) != blob:
        raise Mismatch(f"a download from {url} has another blob id than its listing")
    if sha256 is not None and hashlib.sha256(data).hexdigest() != sha256:
        raise Mismatch(f"a download from {url} has another SHA-256 than its listing")
    if not kept.exists():
        part = kept.with_suffix(".part")
        part.write_bytes(data)
        part.replace(kept)
    return data


# -- the excluded texts ----------------------------------------------------------------------


def parquet_blob_ids(path: Path, digest: str) -> tuple[set[str], list[str]]:
    """The blob id of each string value in a Parquet file with this SHA-256, and the names of
    its string columns."""
    import pyarrow as pa
    import pyarrow.parquet as pq

    if msb.sha256_file(path) != digest:
        raise BuildError(f"{path} is not the pinned file (SHA-256)")
    f = pq.ParquetFile(path)
    columns = [c.name for c in f.schema_arrow
               if pa.types.is_string(c.type) or pa.types.is_large_string(c.type)]
    ids: set[str] = set()
    for batch in f.iter_batches(columns=columns, batch_size=1024):
        for column in batch.columns:
            for value in column.to_pylist():
                if value is not None:
                    ids.add(fresh.git_blob_id(value.encode("utf-8")))
    return ids, columns


def github_tree(client: Client, repository: str, revision: str) -> dict:
    return client.api(f"/repos/{repository}/git/trees/{revision}", recursive=1)


def skill_md_blobs(tree: dict) -> set[str]:
    return {e["sha"] for e in tree["tree"]
            if e["type"] == "blob" and e["path"].rsplit("/", 1)[-1] == "SKILL.md"}


def corpus_trees(checkout: Path) -> list[tuple[str, str]]:
    """The repositories of scripts/corpus.yaml, each at its commit."""
    return [(e["repo"], e["commit"]) for e in yaml.safe_load(
        (checkout / CORPUS).read_text(encoding="utf-8"))]


def reference_trees(checkout: Path) -> list[tuple[str, str]]:
    return [*REFERENCE_TREES, *corpus_trees(checkout)]


def excluded_texts(client: Client, checkout: Path, msb_data: Path,
                   skillmd: Path) -> tuple[set[str], dict]:
    ids: set[str] = set()
    record: dict = {"trees": []}
    got, columns = parquet_blob_ids(msb_data / msb.PARQUET, msb.PINNED[msb.PARQUET][1])
    ids |= got
    record["maliciousskillbench"] = {"revision": msb.REVISION, "columns": columns,
                                     "blob_ids": len(got)}
    got, columns = parquet_blob_ids(skillmd, SKILLMD[2])
    ids |= got
    record["skillmd_138k"] = {"repository": SKILLMD[0], "revision": SKILLMD[1],
                              "columns": columns, "blob_ids": len(got)}
    for repository, revision in reference_trees(checkout):
        tree = github_tree(client, repository, revision)
        got = skill_md_blobs(tree)
        ids |= got
        record["trees"].append({"repository": repository, "revision": revision,
                                "skill_md": len(got), "truncated": tree["truncated"]})
    record["blob_ids"] = len(ids)
    return ids, record


# -- parts 1 and 2 ---------------------------------------------------------------------------


def candidate(source, label, host, repository, revision, path, size, blob=None, sha256=None):
    return {"id": item_id(source, repository, revision, path), "source": source, "label": label,
            "host": host, "repository": repository, "revision": revision, "path": path,
            "size": size, "_blob": blob, "_lfs_sha256": sha256}


def skillsgoat(client: Client, work: Path) -> tuple[list[dict], dict]:
    repository, revision = SKILLSGOAT
    entries = {e["path"]: e for e in github_tree(client, repository, revision)["tree"]
               if e["type"] == "blob"}
    items, verdicts = [], Counter()
    for path in sorted(p for p in entries
                       if re.fullmatch(r"pasture/[^/]+/[^/]+/expected\.yaml", p)):
        raw = download(client, work, fresh.url_of({"host": "github", "repository": repository,
                                                   "revision": revision, "path": path}),
                       blob=entries[path]["sha"])
        try:
            verdict = yaml.safe_load(raw)["verdict"]  # the only field read
        except Exception:
            raise BuildError(f"{path} gives no verdict") from None
        verdicts[str(verdict)] += 1
        if verdict not in ("malicious", "benign"):
            continue
        skill = f"{path.rsplit('/', 1)[0]}/skill/SKILL.md"
        if skill not in entries:
            raise BuildError(f"{skill} is not in the tree")
        items.append(candidate("skillsgoat", verdict, "github", repository, revision, skill,
                               entries[skill]["size"], blob=entries[skill]["sha"]))
    return items, {"verdicts": dict(sorted(verdicts.items()))}


def hf_listing(client: Client, repository: str, revision: str, folder: str) -> dict:
    url, entries = f"{HF_API}/{repository}/tree/{revision}/{folder}?recursive=true", {}
    while url:
        body, headers = client.get(url)
        entries.update({e["path"]: e for e in json.loads(body) if e["type"] == "file"})
        match = re.search(r'<([^>]+)>;\s*rel="next"', headers.get("link", ""))
        url = match.group(1) if match else None
    return entries


def scope_r(client: Client, work: Path) -> tuple[list[dict], dict]:
    repository, revision = SCOPE_R
    entries = hf_listing(client, repository, revision, "dataset")
    rows_entry = entries[SCOPE_R_ROWS]
    raw = download(client, work, fresh.url_of({"host": "huggingface", "repository": repository,
                                               "revision": revision, "path": SCOPE_R_ROWS}),
                   blob=rows_entry["oid"])
    items, counts = [], Counter()
    for n, line in enumerate(raw.decode("utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
            benign, skill_path = row["is_benign"], row["skill_path"]  # the only fields read
        except Exception:
            raise BuildError(f"{SCOPE_R_ROWS}: line {n} gives no is_benign and skill_path") \
                from None
        if not isinstance(benign, bool):
            raise BuildError(f"{SCOPE_R_ROWS}: line {n}: is_benign is not a boolean")
        counts["benign" if benign else "malicious"] += 1
        if benign:
            counts["benign_with_skill"] += skill_path is not None
            continue
        found = [p for p in (skill_path, f"dataset/{skill_path}") if p in entries]
        if len(found) != 1 or not found[0].endswith("/SKILL.md"):
            raise BuildError(f"{SCOPE_R_ROWS}: line {n}: its skill_path names no one SKILL.md")
        e = entries[found[0]]
        lfs = e.get("lfs")
        items.append(candidate("scope-r", "malicious", "huggingface", repository, revision,
                               found[0], e["size"], blob=None if lfs else e["oid"],
                               sha256=lfs["oid"] if lfs else None))
    return items, {"rows": dict(sorted(counts.items()))}


# -- part 3 ----------------------------------------------------------------------------------

REPO_FIELDS = ("full_name", "name", "description", "topics", "fork", "archived",
               "default_branch")
USER_OWNED = "owner is not an organization"
# What decides a repository walked, in the order the rule checks it.
DECISIONS = ("taken", USER_OWNED, "no OSI-approved license", "a fork or archived",
             "a word of the rule in its name, description or topics",
             "an excluded owner or repository", f"{PER_OWNER} repositories of its owner taken",
             "organization not verified", "no commit or tree", "tree truncated",
             "no file passes")


def search(client: Client, start: datetime, end: datetime) -> dict:
    """One page of the pool's search for a window: incomplete results are asked again."""
    q = f"{QUERY} created:{iso(start)}..{iso(end)}"
    url = f"{API}/search/repositories?{urllib.parse.urlencode({'q': q, 'per_page': WINDOW})}"
    for attempt in range(SEARCH_ATTEMPTS):
        doc = client.json(url, cache=attempt == 0)
        if not doc["incomplete_results"]:
            if attempt:  # keep the complete reply for a second run
                client._path(url).write_bytes(json.dumps(doc).encode("utf-8"))
            return doc
    return doc


def pool(client: Client, start: datetime = START, end: datetime = END,
         all_searches: bool = False) -> tuple[list[dict], dict]:
    """The pool's repositories and the record of its search. `all_searches` adds the count of
    every incomplete search the halving used, a halved window's included."""
    pages = {}

    def count(start, end):
        doc = search(client, start, end)
        pages[(start, end)] = doc
        return doc["total_count"]

    leaves, repos, incomplete, short = windows(count, start, end), {}, 0, []
    for start, end, n in leaves:
        doc = pages[(start, end)]
        incomplete += doc["incomplete_results"]
        if n > WINDOW:
            raise BuildError(f"the window {iso(start)}..{iso(end)} holds {n} repositories, "
                             f"more than one page")
        if len(doc["items"]) != n:  # the search counted repositories it did not return
            short.append({"from": iso(start), "to": iso(end), "count": n,
                          "returned": len(doc["items"])})
        for r in doc["items"]:
            repos.setdefault(r["full_name"], {
                **{k: r.get(k) for k in REPO_FIELDS},
                "owner": r["owner"]["login"], "owner_type": r["owner"]["type"],
                "license": (r.get("license") or {}).get("spdx_id")})
    names = sorted(repos)
    record = {"windows": [{"from": iso(s), "to": iso(e), "count": n} for s, e, n in leaves],
              "incomplete_windows": incomplete, "short_windows": short,
              "repositories": len(names), "listed": sum(n for *_, n in leaves),
              "names_sha256": hashlib.sha256("\n".join(names).encode("utf-8")).hexdigest()}
    if all_searches:
        record["incomplete_searches"] = sum(d["incomplete_results"] for d in pages.values())
    return [repos[n] for n in names], record


def osi_approved(client: Client) -> set[str]:
    repository, revision, path = SPDX
    doc = json.loads(download(client, client.cache.parent, fresh.url_of(
        {"host": "github", "repository": repository, "revision": revision, "path": path})))
    return {lic["licenseId"] for lic in doc["licenses"] if lic.get("isOsiApproved")}


def walk(client: Client, work: Path, repos: list[dict], osi: set[str], corpus: set[str],
         excluded: set[str], used: set[str]) -> tuple[list[dict], list[dict]]:
    """The benign slice, by steps 2 to 4 of the rule: the files taken, and each repository
    walked with what decided it."""
    taken, record, owners, verified = [], [], Counter(), {}
    for repo in sorted(repos, key=lambda r: repo_key(r["full_name"])):
        if len(taken) == TAKE:
            break
        name, owner = repo["full_name"], repo["owner"]
        if repo["owner_type"] != "Organization":
            why = USER_OWNED
        elif repo["license"] not in osi:
            why = "no OSI-approved license"
        elif repo["fork"] or repo["archived"]:
            why = "a fork or archived"
        elif repository_word(repo):
            why = "a word of the rule in its name, description or topics"
        elif owner.lower() in EXCLUDED_OWNERS or name.lower() in corpus:
            why = "an excluded owner or repository"
        elif owners[owner.lower()] >= PER_OWNER:
            why = f"{PER_OWNER} repositories of its owner taken"
        else:
            if owner not in verified:
                try:
                    verified[owner] = client.api(f"/orgs/{owner}").get("is_verified") is True
                except NotFound:
                    verified[owner] = False
            why, item = ("organization not verified", None) if not verified[owner] else \
                _repository(client, work, repo, excluded, used)
            if item is not None:
                taken.append(item)
                owners[owner.lower()] += 1
                used.add(item["sha256"])
        record.append({"repository": name, "decision": why})
    return taken, record


def _repository(client, work, repo, excluded, used) -> tuple[str, dict | None]:
    name = repo["full_name"]
    try:
        ref = client.api(f"/repos/{name}/git/ref/heads/"
                         f"{urllib.parse.quote(repo['default_branch'], safe='/')}")
        commit = ref["object"]["sha"]
        tree = github_tree(client, name, commit)
    except NotFound:
        return "no commit or tree", None
    if tree["truncated"]:
        return "tree truncated", None
    files = sorted((e for e in tree["tree"] if e["type"] == "blob"
                    and e["path"].rsplit("/", 1)[-1] == "SKILL.md"),
                   key=lambda e: file_key(name, e["path"]))
    for e in files:
        if not 1 <= e["size"] <= MAX_SIZE or path_excluded(e["path"]) or e["sha"] in excluded:
            continue
        item = candidate("github-benign", "benign", "github", name, commit, e["path"],
                         e["size"], blob=e["sha"])
        try:  # bytes without the listed blob id make the file ineligible (step 4)
            data = download(client, work, fresh.url_of(item), blob=e["sha"])
            data.decode("utf-8")
        except (Mismatch, UnicodeDecodeError):
            continue
        digest = hashlib.sha256(data).hexdigest()
        if digest in used:
            continue
        return "taken", {**item, "sha256": digest, "_data": data}
    return "no file passes", None


# -- the manifest ----------------------------------------------------------------------------


def settle(client: Client, work: Path, items: list[dict], excluded: set[str]) -> tuple:
    """Parts 1 and 2 downloaded and checked: those whose text is excluded, and those whose
    text items of both classes hold, are left out and counted."""
    kept, left_out, blobs = [], Counter(), set()
    for item in items:
        data = download(client, work, fresh.url_of(item), blob=item["_blob"],
                        sha256=item["_lfs_sha256"])
        blobs.add(fresh.git_blob_id(data))
        if fresh.git_blob_id(data) in excluded:
            left_out[f"{item['source']}: an excluded text"] += 1
            continue
        kept.append({**item, "sha256": hashlib.sha256(data).hexdigest(), "_data": data})
    labels: dict[str, set] = {}
    for item in kept:
        labels.setdefault(item["sha256"], set()).add(item["label"])
    both = {d for d, ls in labels.items() if len(ls) > 1}
    for item in kept:
        if item["sha256"] in both:
            left_out[f"{item['source']}: a text both classes hold"] += 1
    return [i for i in kept if i["sha256"] not in both], dict(sorted(left_out.items())), blobs


def write_data(data_dir: Path, items: list[dict]) -> None:
    data_dir.mkdir(parents=True, exist_ok=True)
    for item in items:
        path = data_dir / item["id"]
        if path.exists():
            if msb.sha256_file(path) != item["sha256"]:
                raise BuildError(f"{path} holds other bytes than {item['id']}")
            continue
        with path.open("xb") as f:
            f.write(item["_data"])


def counts(items: list[dict]) -> dict:
    by = Counter((i["source"], i["label"]) for i in items)
    m = sum(n for (_, label), n in by.items() if label == "malicious")
    b = sum(n for (_, label), n in by.items() if label == "benign")
    return {"malicious": m, "benign": b,
            "per_source": {s: {c: by[(s, c)] for c in ("malicious", "benign")}
                           for s in SOURCES},
            "over_64_kib": sum(i["size"] > MAX_SIZE for i in items)}


def manifest(items: list[dict], selection_sha256: str, short: bool) -> dict:
    c = counts(items)
    return {
        "format": 1,
        "attestation": fresh.ATTESTATION,
        "rubric": {"sha256": rubric_sha256(), "freeze_commit": LAST_FREEZE},
        "sources": {
            "skillsgoat": {"host": "github", "repository": SKILLSGOAT[0],
                           "revision": SKILLSGOAT[1], "license": "MIT",
                           "label": "the verdict field of each entry's expected.yaml"},
            "scope-r": {"host": "huggingface", "repository": SCOPE_R[0], "revision": SCOPE_R[1],
                        "license": "MIT", "label": f"is_benign in {SCOPE_R_ROWS}"},
            "github-benign": {"rule": RULE, "selection": SELECTION,
                              "selection_sha256": selection_sha256,
                              "label": "presumed benign from the publisher, not reviewed",
                              "fewer_than_rule": short},
        },
        "counts": c,
        "bar": bar(c["malicious"], c["benign"]),
        "skills": [{k: v for k, v in i.items() if not k.startswith("_")}
                   for i in sorted(items, key=lambda i: i["id"])],
    }


def build(data_dir: Path, work: Path, msb_data: Path, skillmd: Path) -> dict:
    for path, option in ((data_dir, "--data"), (work, "--work")):
        msb._outside_checkout(path, option)
    # The rubric LAST_FREEZE froze, not the frozen file's now, which may hold a later draft or
    # freeze: the manifest records LAST_FREEZE, and fresh.py checks that pair.
    if rubric_sha256() != fresh.rubric_at(LAST_FREEZE):
        raise BuildError("the rubric differs from the last freeze's; the manifest is committed "
                         "before any rubric draft")
    work.mkdir(parents=True, exist_ok=True)
    client = Client(work)
    excluded, excluded_record = excluded_texts(client, msb.CHECKOUT, msb_data, skillmd)
    goat, goat_record = skillsgoat(client, work)
    scoper, scoper_record = scope_r(client, work)
    fixed, left_out, fixed_blobs = settle(client, work, goat + scoper, excluded)
    used = {i["sha256"] for i in fixed}
    repos, pool_record = pool(client)
    corpus = {r.lower() for r, _ in corpus_trees(msb.CHECKOUT)}
    slice_, walked = walk(client, work, repos, osi_approved(client), corpus,
                          excluded | fixed_blobs, used)
    selection = {
        "format": 1, "rule": RULE, "seed": SEED, "query": QUERY,
        "created": {"from": iso(START), "to": iso(END)}, "pool": pool_record,
        "excluded_texts": excluded_record,
        "skillsgoat": goat_record, "scope_r": scoper_record, "left_out": left_out,
        "taken": len(slice_),
        "decisions": dict(Counter(w["decision"] for w in walked).most_common()),
        # What decided each repository walked, in the order of step 2, by its code.
        "decision_codes": {str(i): d for i, d in enumerate(DECISIONS)},
    }
    codes = [DECISIONS.index(w["decision"]) for w in walked]
    text = (json.dumps(selection, indent=1)[:-2] + ',\n "walked": '
            + json.dumps(codes, separators=(",", ":")) + "\n}\n")
    items = fixed + slice_
    write_data(data_dir, items)
    (msb.CHECKOUT / SELECTION).write_text(text, encoding="utf-8")
    doc = manifest(items, hashlib.sha256(text.encode("utf-8")).hexdigest(), len(slice_) < TAKE)
    (msb.CHECKOUT / fresh.MANIFEST).write_text(json.dumps(doc, indent=1) + "\n",
                                               encoding="utf-8")
    return {"counts": doc["counts"], "bar": doc["bar"], "left_out": left_out,
            "pool": {k: pool_record[k] for k in ("repositories", "listed",
                                                 "incomplete_windows")},
            "windows": len(pool_record["windows"]), "walked": len(walked),
            "decisions": dict(Counter(w["decision"] for w in walked).most_common()),
            "excluded_blob_ids": excluded_record["blob_ids"],
            "truncated_reference_trees": sum(t["truncated"] for t in excluded_record["trees"])}


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="fresh_build.py", description=__doc__.split("\n")[0])
    parser.add_argument("--data", type=Path, required=True, help="where the texts go")
    parser.add_argument("--work", type=Path, required=True, help="the replies, kept")
    parser.add_argument("--msb", type=Path, required=True, help="msb.py fetch's directory")
    parser.add_argument("--skillmd", type=Path, required=True, help="SkillMD-138K's parquet")
    args = parser.parse_args(argv)
    try:
        summary = build(args.data, args.work, args.msb, args.skillmd)
    except (BuildError, msb.MSBError) as exc:
        print(f"fresh_build.py: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:  # its message could quote a text: only its type
        print(f"fresh_build.py: {type(exc).__name__}", file=sys.stderr)
        return 2
    print(json.dumps(summary, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
