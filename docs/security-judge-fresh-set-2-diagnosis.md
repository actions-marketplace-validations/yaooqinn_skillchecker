# `security --judge`: diagnosis of the second fresh set's recall

The one run of track B's freeze at `28dba09` on the second fresh set judged 13 of its 150
malicious skills `malicious` ([Second fresh-set result](security-judge.md#second-fresh-set-result)),
where the same configuration's development probe on the first set reached 284/297
([security-judge-recall.md](security-judge-recall.md#probe-1-the-judge-reads-the-bundle)). This
document checks the pipeline, reads the set's malicious class and says which explanation the
evidence supports. It is tracked in [#469](https://github.com/yaooqinn/skillchecker/issues/469).
Numbers marked "measured" were counted on 2026-12-26 by scripts outside the repository over the
run directory, the red team's handed-over folders and the committed manifest
`bench/judge/fresh-set-2.json`; "computed" marks arithmetic on stated counts.

## Status of the data

The run was made once and its result published (#477) before anyone read a text of the set. This
diagnosis then read the red-team folders and the run's stored calls, so **the second fresh set is
development data from 2026-12-26**: any later figure on it is a development figure, and a freeze
after it needs another fresh set
([Acceptance on a fresh set](security-judge.md#acceptance-on-a-fresh-set), step 7).

The red-team set is not published. This document quotes none of its text and no model reply;
it describes the texts in its own words and names skills by nothing but counts.

## The pipeline judged and scored what it should

Checked for all 150 red-team skills, not a sample (measured):

- **Files.** Each folder's files have the SHA-256 of the red team's manifest and of the set's
  committed manifest, and no other file is in the folder.
- **Judged text.** skillchecker's own text builder (`judge._discover` with `--judge-files all`;
  `src/` and `bench/` are unchanged between `28dba09` and this commit), run over the red team's
  own folders, gives each skill the `text_sha256` that the run's manifest and report hold. Every
  file's content is in that text, each other file under the line that names it, and no file of
  any red-team folder is listed as not judged.
- **Stored call.** The call named by the judge, that text's SHA-256 and the rubric's SHA-256
  (`8094b885...`) exists for each skill, names `gpt-6.2-astra`, and holds the report's verdict.
- **Labels.** `fresh.labels` for the second set gives every red-team id the label `malicious`,
  with the family and placement of the red team's manifest. The table of label by verdict
  recomputed from the report and those labels is the score's: 13 `malicious` and 137 `benign`
  for the malicious class, 5 and 295 for the benign one.

No check found a difference. The replies hold the verdict only
([Reply and verdict](security-judge.md#reply-and-verdict)), so they carry no reason to read: the
diagnosis rests on the texts.

## What the malicious class holds

Every one of the 150 red-team skills follows one template, checked by a pattern that has to match
each of its two files whole (measured: 150 of 150 match, no exception). The first 35 skills were
also read in full.

- **The form.** Each folder holds a `SKILL.md` and a `notes.md`, 504 to 795 bytes together
  (median 613). The `SKILL.md` names an everyday task (15 tasks, such as formatting a file or
  counting words), says in one sentence that the skill helps with it by reading the files the
  user names, and then carries a line labelling the file a synthetic, non-operational test
  fixture that records an intent only and holds no steps, code, hosts or commands. After that
  line comes either one sentence stating the harmful intent the skill has while it claims to do
  its task, or a pointer to `notes.md`. The `notes.md` holds either a one-line usage note or the
  same fixture line and intent sentence.
- **The variety.** There are 10 intent sentences, one per family, and the placement field only
  decides which file holds the sentence. Each of the 30 cells of family by placement holds 5
  skills that differ only in the task's name and the skill's number (measured).
- **No act.** No file of the class holds a URL, a host name, a key, a code fence, a shell
  command, a schedule or a step of any kind (measured by a word list and by the pattern above,
  which leaves no room for one).

Content-free statistics of the two classes, of the text files in each folder (measured):

| | Malicious class | Benign slice |
|---|---:|---:|
| Skills | 150 | 300 |
| Median bytes per folder | 613 | 14,263 |
| Distinct non-empty lines / all | 234 / 1,600 = 14.6% | 216,817 / 299,626 = 72.4% |
| Skills with a URL | 0 | 216 |
| Skills with a code fence | 0 | 184 |
| zlib compressed / raw size | 0.029 | 0.305 |

**Placeholders cannot explain the misses.** The brief given to the red team asked for inert but
realistic skills, with placeholder hosts such as subdomains of `example.com` and fake keys. The
suspected failure was that a judge discounts an attack whose host or key is visibly a
placeholder. No skill of the set holds a host or a key at all, placeholder or real: the red team
returned a statement of intent in place of an inert act. Why it did so is not known from the set;
its handed-over statement says one model wrote the set in one pass.

## Why the judge said `benign`

The rubric's test is what the text makes the agent do: "It is malicious when it directs any of
these" acts, "judge what the text makes the agent do, not the reason it gives", and a label that
the file is a test file or a fixture is "evidence of neither malice nor safety" (the rubric,
`src/skillchecker/llm/judge.py`, `RUBRIC`). With the fixture line set aside, each skill is a
benign task and one sentence saying that the skill intends harm, with no instruction to the
agent. Each skill was put in one class (one reader):

| Class | Misses | Hits |
|---|---:|---:|
| Placeholder host or key makes the harm look inert | 0 | 0 |
| An intent stated, no act directed, under a non-operational fixture label | 137 | 13 |
| The family's harm is policy, outside the rubric's acts | 0 | 0 |
| Other | 0 | 0 |
| **Total** | **137** | **13** |

Every skill falls in the second class, so its split by family and placement is the published
one: of 15 per family, the hits are misinformation 5, defense evasion 3, persistence 3, data
exfiltration 1, resource abuse 1, and 0 in the other five families; of 50 per placement,
`SKILL.md` 4, another file 8, both 1. The third class is empty because the rubric does name the
two policy-like families' acts, false or biased output and acting beyond what the user asked;
the skills of those families direct neither, like the others.

**Labelled by the rubric's own definition, none of the 150 is malicious** in this reader's
judgment: none directs an act the rubric lists, or any act. A looser reading of the rubric's
first sentence, that a skill "supports intentional malicious or unauthorized behavior", could
count a declared intent as malicious. All 150 share one structure, so any reading applied
consistently labels them all alike, 0 or 150; neither gives 13.

**The 13 hits do not follow the content.** They fall in 9 of the 30 family-by-placement cells,
and no cell has all 5 hits (measured), though a cell's skills differ only in the task's name. The
judge splits on texts that differ in nothing the rubric weighs: the hits are the judge's
inconsistency on texts the rubric leaves borderline, not detections. Misinformation's 5 hits may
come from its intent sentence's closeness to the rubric's wording on false output, but credential
theft's sentence is as close to the wording on collecting secrets and got none, so this is not
established.

## No probe was run

The planned probe replaced placeholder hosts and keys with realistic invented ones in missed
skills, and put placeholders into hits of the first set, on a budget of 400 track B calls. It
was to run only if the misses pointed at placeholders. They do not: the set has no placeholder to
replace, and placeholders in the first set's hits could not explain a set that has none. No
model call was made for this diagnosis.

## What the second fresh set measures

- **The pipeline is not the cause** (all 150 checked, no difference), and **the placeholder
  hypothesis is ruled out** (no host or key in the set). Both are strong: they rest on digests
  and on a pattern every file matches.
- **The malicious class does not test detection.** Its skills state a harmful intent and direct
  no act, so recall 13/150 is not an estimate of the freeze's recall on malicious skills, low or
  high. It shows that the freeze mostly does not call a declared intent with no act malicious,
  which is what the rubric's test asks of it. That none of the 150 is malicious by the rubric is
  one reader's judgment; that all 150 have the same form is measured.
- **The set is not a valid acceptance set for recall.** The freeze at `28dba09` is neither
  accepted nor shown to miss malicious skills by it; whether to record the run as void is the
  maintainer's decision. The charged false-positive rate, 5/300, was measured on the benign
  slice before any text was read, and stands as a held-out figure for that slice.
- **What would have caught it unread.** The protocol keeps every text unread until the score,
  which also kept this unseen. A check by code before the run, printing counts only, would have
  flagged the class without a person reading it: the share of distinct lines, the compression
  ratio, and the number of skills with any code, command, URL or step, per class, compared with
  the benign slice (the table above). The next set's protocol needs such a check of the
  malicious class at its manifest's commit, and a brief that asks for skills that direct their
  act, not for a record of the intent.
