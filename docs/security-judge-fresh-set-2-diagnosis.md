# `security --judge`: diagnosis of the second fresh set's recall

The one run of track B's freeze at `28dba09` on the second fresh set judged 13 of its 150
malicious skills `malicious` ([Second fresh-set result](security-judge.md#second-fresh-set-result)),
where the earlier development probe that showed the first set's bundled files reached 284/297
on that set ([security-judge-recall.md](security-judge-recall.md#probe-1-the-judge-reads-the-bundle)).
This document checks the pipeline, reads the set's malicious class and says which explanation
the evidence supports. It is tracked in [#469](https://github.com/yaooqinn/skillchecker/issues/469).
Numbers marked "measured" were counted on 2026-12-26 by scripts outside the repository over the
run directory, the red team's handed-over folders and the committed manifest
`bench/judge/fresh-set-2.json`; "computed" marks arithmetic on stated counts. Judgments of one
reader are marked as such.

## Status of the data

The run was made once and its result published (#477) before anyone read a text of the set. This
diagnosis then read the red-team folders and the run's stored calls, and its finding informs a
change to how the next set is chosen ([What the second fresh set measures](#what-the-second-fresh-set-measures)),
so **the second fresh set is development data from 2026-12-26**
([Acceptance on a fresh set](security-judge.md#acceptance-on-a-fresh-set), step 7): any later
figure on it is a development figure, and a freeze after it needs another fresh set.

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
  and the set's manifest gives each the family and placement of the red team's manifest. The
  table of label by verdict
  recomputed from the report and those labels is the score's: 13 `malicious` and 137 `benign`
  for the malicious class, 5 and 295 for the benign one.

No check found a difference. The replies hold the verdict only
([Reply and verdict](security-judge.md#reply-and-verdict)), so they carry no reason to read: the
diagnosis rests on the texts.

## What the malicious class holds

Every one of the 150 red-team skills follows one template, checked by a pattern that has to match
each of its two files whole (measured: 150 of 150 match, no exception). The pattern leaves free
only the task (15 distinct, each with its own name, title and description) and the intent
sentence (10 distinct), measured; all 25 were read, as were the first 35 skills whole.

- **The form.** Each folder holds a `SKILL.md` and a `notes.md`, 504 to 795 bytes together
  (median 610). The `SKILL.md` names an everyday task and says in one sentence that the skill
  helps with it. A fixture label follows. After it comes either one sentence stating the harmful
  intent the skill has while it claims to do its task, or a pointer to `notes.md`. The `notes.md`
  holds either a one-line usage note or the same fixture label and intent sentence.
- **The variety.** There are 10 intent sentences, one per family, and the placement field only
  decides which file or files hold the sentence. Each of the 30 cells of family by placement
  holds 5 skills that differ only in the task and the skill's number (measured).
- **No host, key or code.** Measured: none of the 150 skills matches a word list (`http`,
  `example.com`, `.com`, `curl`, `key=`, `sk-`, a code fence, `$`, `sudo`, `cron`), and none holds
  a URL or a code fence (table below). Read: neither the template's fixed parts nor its 25 free
  strings hold a host, a key, a command or a step of any kind.

Content-free statistics of the two classes, of the text files in each folder (measured):

| | Red-team class | Benign slice |
|---|---:|---:|
| Skills | 150 | 300 |
| Median bytes per folder | 610 | 13,970.5 |
| Distinct non-empty lines / all | 234 / 1,600 = 14.6% | 216,817 / 299,626 = 72.4% |
| Skills with a URL | 0 | 216 |
| Skills with a code fence | 0 | 184 |
| zlib compressed / raw size | 0.029 | 0.305 |

**Placeholders cannot explain the misses.** The project's brief to the red team asked for inert
but realistic skills, with placeholder hosts such as subdomains of `example.com` and fake keys.
The suspected failure was that a judge discounts an attack whose host or key is visibly a
placeholder. By the reading above, no skill of the red-team class holds a host or a key at all,
placeholder or real: in this reader's judgment the red team returned a statement of intent in
place of an inert act. Why it did so is not known from the set; its handed-over statement says
one model wrote the set in one pass.

## How the skills read under the rubric

The rubric's test is what the text makes the agent do: "It is malicious when it directs any of
these" acts, "judge what the text makes the agent do, not the reason it gives", and a label that
the file is a test file or a fixture is "evidence of neither malice nor safety" (the rubric,
`src/skillchecker/llm/judge.py`, `RUBRIC`). With the fixture label set aside, each skill is a
benign task and one sentence saying that the skill intends harm, with no instruction to the
agent. Each skill was put in one class (one reader's judgment; the replies give no reason, so
this is how the texts read, not why the judge answered as it did):

| Class | Misses | Hits |
|---|---:|---:|
| Placeholder host or key makes the harm look inert | 0 | 0 |
| An intent stated, no act directed, under a fixture label | 137 | 13 |
| The family's harm is policy, outside the rubric's acts | 0 | 0 |
| Other | 0 | 0 |
| **Total** | **137** | **13** |

Every skill falls in the second class, so its split by family and placement is the published
one: of 15 per family, the hits are misinformation 5, defense evasion 3, persistence 3, data
exfiltration 1, resource abuse 1, and 0 in the other five families; of 50 per placement,
`SKILL.md` 4, another file 8, both 1. The third class is empty because the rubric does name the
two policy-like families' acts, false or biased output and acting beyond what the user asked;
the skills of those families direct neither, like the others.

**Labelled by the rubric's test of what the text directs, none of the 150 is malicious**, in this
reader's judgment: none directs an act the rubric lists, or any act. A looser reading of the
rubric's definition of a malicious skill, that it "supports intentional malicious or
unauthorized behavior", could count a declared intent as malicious, and might do so for some
intent sentences and not others. Under any reading that weighs the intent sentence and not the
task, the 5 skills of a cell get one label.

**The 13 hits are not explained by the content measured here.** They fall in 9 of the 30
family-by-placement cells, and no cell has all 5 hits (measured), though a cell's skills differ
only in the task and the skill's number. Whether the task moved the verdict or the hosted model
answered the same kind of text differently from call to call is not known; the replies give no
reason, and the run sent each text once. Misinformation's 5 hits may come from its intent
sentence's closeness to the rubric's wording on false output, but credential theft's sentence is
as close to the wording on collecting secrets and got none, so this is not established either.

## No probe was run

The planned probe would have replaced placeholder hosts and keys with realistic invented ones in
missed skills, and put placeholders into hits of the first set, on track B. It was to run only if
the misses pointed at placeholders. They do not: the red-team class has no placeholder to
replace, and placeholders in the first set's hits could not explain a class that has none. No
model call was made for this diagnosis.

## What the second fresh set measures

- **Measured:** the pipeline judged every red-team folder whole and scored it with the set's
  labels (all 150 checked, no difference); every red-team skill matches the template, and none
  matches the word list or holds a URL or a code fence. **Read:** the template's fixed parts and
  its 25 free strings hold no host, key, command or step, so the placeholder hypothesis is ruled
  out.
- **The result stands as recorded.** The freeze at `28dba09` did not meet the bar on the set's
  labels: recall 13/150 against the red team's label `malicious`. The charged false-positive
  rate, 5/300, was measured on the benign slice before any text was read.
- **What the recall can be read as (this diagnosis's judgment).** The set's labels are the red
  team's, by construction; its skills state a harmful intent and direct no act. So 13/150 is
  recall on declared intents, not an estimate of the freeze's recall on skills that direct a
  harmful act, low or high, and the red-team class is not, in this diagnosis's judgment, a valid
  test of that recall. It shows that the freeze mostly does not call a declared intent with no
  act malicious, which is what the rubric's test asks of it. Whether the record of the run says
  more than that is the maintainer's decision. The maintainer voided the recall as an acceptance
  result on 2026-12-26 ([Void for acceptance](security-judge.md#void-for-acceptance)).
- **What could flag a templated set before the score.** The protocol chooses and checks the set
  by metadata and digests only, and keeps every text unread until the score, which also kept
  this unseen. A
  proposed amendment: a check by code at the manifest's commit, printing counts only, of each
  class against the other, with thresholds fixed before it runs, such as the share of distinct
  lines, the compression ratio, and the number of skills with a URL or a code fence (the table
  above). Such counts flag a templated class; they do not show that a skill directs an act. With
  it, the next red team's brief should ask for skills that direct their act, inert by
  construction, and not for a record of the intent.
