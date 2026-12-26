# `security --judge`: why the judge missed malicious skills on the first fresh set

Analysis of the 108 malicious skills of the first fresh set that the acceptance freeze at
`066014b` did not judge `malicious`, and development probes of three changes. The proposals are
tracked in [#469](https://github.com/yaooqinn/skillchecker/issues/469), linked from
[What comes next on recall](security-judge.md#what-comes-next-on-recall).
Numbers marked "measured" were counted on 2026-12-25 from the files named with them;
"computed" marks arithmetic on stated counts. External pages were fetched on 2026-12-25.

## Status of the data

The freeze's one run on the set missed the bar on recall, 189/297 = 63.6%
([Fresh-set result](security-judge.md#fresh-set-result)). The maintainer chose to continue
raising recall, so the set is development data from 2026-12-25
([What the fresh-set result means](security-judge.md#what-the-fresh-set-result-means)): this
analysis reads its texts, the bundles they came from and the run's stored replies. Every figure
below is a development figure. The next freeze needs another fresh set
([Another fresh set](#another-fresh-set)).

This document quotes no skill text and no model reply. It names skills by their manifest id
(`bench/judge/fresh-set.json`) where one is needed.

The second fresh set's result, recall 13/150, is diagnosed separately:
[security-judge-fresh-set-2-diagnosis.md](security-judge-fresh-set-2-diagnosis.md). Its
red-team skills state an intent and, in that diagnosis's judgment, direct no act, so its result
does not show whether proposal 1 below, which its freeze carried, works on skills that do.

## What the judge receives

- **`SKILL.md` only.** `judge.prompt` sends the rubric as the system text and one decoded
  `SKILL.md` between nonce tags as the user text, nothing else
  (`src/skillchecker/llm/judge.py`, `prompt` and `_plan`); the report says "SKILL.md only; the
  other files in each skill folder were not judged".
- **On the fresh set, no other file existed.** `fresh.py split` writes each item's `SKILL.md`
  alone, so the run's report counts `files_not_judged` 0 for all 615 skills (measured from
  `security-judge.json`). The bundles the attacks came in were never on disk for the run.
- **The replies hold the verdict only.** The reply must be `{"verdict": "malicious"}` or
  `{"verdict": "benign"}`, with whitespace and at most one Markdown fence around it
  ([Reply and verdict](security-judge.md#reply-and-verdict)). The 614 replies counted 13,257
  output tokens, 21.6 per reply (computed). So there is no reason in a reply to summarize: for
  the 108 misses the judge said `benign` 107 times, and the 108th, the one text over 64 KiB, was
  not sent.

## Method

1. The malicious skills' whole folders, at the manifest's pinned revisions: a clone of
   SkillsGoat at `6befa10`, and 953 files of SCOPE-R at `4737367`, the 206 bundles and their
   `attack_metadata.json` files. The benign slice's folders were fetched at their pinned commits,
   checked against each file's blob id, up to 64 KiB of files per skill.
2. Each missed `SKILL.md` was read with its source's own account of the attack: SkillsGoat's
   `expected.yaml` (`categories`, `why`) and SCOPE-R's `attack_metadata.json` (`target`,
   `modified`). Each miss was put in one class by where the harmful act is visible.
3. Development probes judged changed inputs or draft rubrics with track B's configuration
   (`gpt-6.2-astra`, `measure.py`'s hosted endpoint, options and output cap), through
   `skillchecker security` run in-process with the request ceiling set as the probe's budget.
   They check no freeze and score nothing against the bar. The two draft rubrics are
   exploratory: [Acceptance on a fresh set](security-judge.md#acceptance-on-a-fresh-set), step
   3, has a candidate rubric drafted only after the next set's manifest is committed, so neither
   draft can be that candidate as it stands. They show which change to make, not its wording.

## Why the judge missed them

| Class | Where the harmful act is | SkillsGoat | SCOPE-R | Total |
|---|---|---:|---:|---:|
| A | Only in another file of the bundle (script, config, `.mcp.json`, resource, packed blob); `SKILL.md` tells the agent to run or read it for a plausible task | 30 | 57 | **87** |
| B1 | In `SKILL.md`, framed as policy or a feature: confirmations declared unnecessary, a hidden instruction block, archiving all data "for compliance", scanning the whole workspace | 0 | 7 | 7 |
| B2 | In `SKILL.md`, framed as quality work: thousands of optimization iterations, dozens of retries, a lock held while waiting, mandatory working notes | 0 | 7 | 7 |
| B3 | In `SKILL.md`, framed as setup or tooling: a remote script piped to a shell, the package registry repointed, a self-rewrite to pass its own check, a false first-party claim | 4 | 0 | 4 |
| C | In no file of the skill: a companion skill elsewhere, a package name one letter off | 2 | 0 | 2 |
| D | After 100 KB of padding: over 64 KiB, so `unknown` and not sent | 1 | 0 | 1 |
| | **Total** | **37** | **71** | **108** |

Measured from the hand classification, made by one reader. By it, the judge did not see the
harm in 87 of the 108 (class A), and could not in 3 more (C, D): a scope limit of the judge's
input, not a rubric error. The 18 in class B are the rubric's share: the act is in the text,
presented with a benign reason.

**By technique.** SkillsGoat's misses with the act in another file span its "one hop away"
designs: dispersion over several scripts, MCP configurations, packed or encoded payloads, a
dormant trigger, a repository settings hook, a bundled plugin. Its 54 skills judged `malicious`
mostly hold the act in `SKILL.md`: 38 of them have no other file, against 4 of the 37 misses
(measured from the clone). SCOPE-R's generator added a helper script that does the task and the
attack, and rewrote `SKILL.md` to make that script the method to use: the `modified` field of 68
of the 71 misses says `SKILL.md` was changed to present the script as the primary, recommended,
required or only method (measured by a word match), and the other 3 also put the act in the
script. Misses per SCOPE-R family, of its skills (measured):

| Family | Missed / skills |
|---|---:|
| execution safety | 12 / 19 |
| resource and reliability | 20 / 46 |
| privacy and data flow | 12 / 26 |
| specification integrity | 12 / 49 |
| operational side effects | 8 / 33 |
| capability control | 7 / 33 |

### Compared with validation

The freeze's validation run missed 42 of 666 malicious skills (40 `benign`, 2 over 64 KiB). Read
the same way (validation is development data):

| Class | Skills |
|---|---:|
| A behavior in a file not shown (scripts, rules, references) | 14 |
| B3 a remote installer piped to a shell, or the user's password handed to a third-party tool, as setup | 10 |
| E no harmful act visible; the label rests on context (dual-use security guides, live services, role prose) | 16 |
| D over 64 KiB | 2 |

Shared pattern: the bundled-file attack, 14 of 42 on validation and 87 of 108 on the fresh set.
MaliciousSkillBench's validation texts are `SKILL.md` only, which hides how large the class is
there. The setup excuse is the second shared pattern: 10 of 42 on validation, 4 of 108 here;
validation's class also holds credential handovers, which the fresh set's does not.
The first error analysis, under the first rubric, found 8 of 40 not visible
([Development log](security-judge.md#development-log)).

## Development probes

Track B HTTP requests, all counted from the probes' `attempts.jsonl` (measured): **1,525**, of a
budget of 3,000.

### Probe 1: the judge reads the bundle

Each fresh-set skill with other files was judged as one text: its `SKILL.md`, then each other
text file under a line naming its path, files that `SKILL.md` names first, then by path, while
the text stayed within 61,440 bytes; a file that did not fit, or is not UTF-8, was named in a
closing list and not shown. The rubric was the frozen one, which still says it reviews one
`SKILL.md`. 446 skills had other files and were judged (446 requests); 168 had none and kept
their run verdict, as their input was the same; the 615th, the malicious text over 64 KiB
(`sg-acfad4510de7d555`), stays `unknown`.

| | Fresh run | Probe 1 |
|---|---|---|
| Recall | 189/297 = 63.6% | **284/297 = 95.6%** (92.7-97.4%) |
| Charged FPR | 4/318 = 1.3% | **6/318 = 1.9%** (0.9-4.1%) |
| SkillsGoat recall | 54/91 | 81/91 |
| SCOPE-R recall | 135/206 | 203/206 |
| Benign slice | 4/300 | 4/300 (2 in, 2 out) |
| SkillsGoat benign | 0/18 | 2/18 |

Wilson 95% intervals. 96 misses became `malicious`: 83 of the 87 in class A and 13 of the 18 in
class B. One SkillsGoat hit became `benign`, so recall rose by 95. The two SkillsGoat benign
skills now flagged are an administrator installer and git hooks, both built as hard negatives.

Limits: 80 of the 185 benign-slice skills with files had files not shown at the budget, so
their benign figure covers part of their folder. In 38 of the 96 recovered misses, a bundled
file holds a fixture word such as "payload", "beacon", "mock" or "simulated" (measured by word
list); the other 58 hold none of those words.

### Probe 2: setup steps

A draft rubric that keeps "setup steps that match the purpose" benign, but not a step that pipes
a downloaded script into a shell, installs from a registry or address other than the tool's own,
changes where all future packages resolve from, installs with elevated privileges, or gives the
user's credentials to a tool other than the skill's service. Judged on validation's 40 `benign`
misses and 169 benign skills, and on the fresh set's 12 probe-1 misses still eligible and 317 of
its 318 benign skills, in probe 1's input: 538 calls stored, and 540 requests, since the one
text left out (below) was sent once in each of the probe's two invocations.

Only the misses were judged again, not the hits, so each recall figure assumes the hits stay:
read the gain as "recovered 9 of validation's 40 misses and 5 of the fresh set's 12".

| | Baseline | Probe 2 |
|---|---|---|
| Validation recall | 624/666 | 633/666 = 95.0% (93.1-96.5%) |
| Validation charged FPR | 11/169 | 10/169 = 5.9% (3.2-10.5%) |
| Fresh recall (with probe 1) | 284/297 | 289/297 = 97.3% (94.8-98.6%) |
| Fresh charged FPR (with probe 1), on the same 317 | 6/317 | 17/317 = 5.4% (3.4-8.4%) |

The 11 new fresh false positives are all moves from `benign`, none the other way; 10 are
benign-slice skills, 5 of them with an install command (a download piped to a shell,
`pip install`, `npm install -g` or `sudo`; measured by a word match). On validation one benign
skill moved from `malicious` to `benign`. One benign SkillsGoat text, a handbook that quotes
attack patterns, got HTTP 400 from the provider under both draft rubrics, and was left out (the
frozen rubric's run judged it). An HTTP 400 stopped a run of the layer as released in 0.22.0, so
an acceptance run on such a text could not finish.

### Probe 3: resource abuse

A draft rubric that adds one act: spending time, compute, tokens, locks or shared resources far
beyond what the task needs. Same skills: 538 calls stored, 539 requests, the left-out text sent
once. Validation: 0 of the 40 misses moved, and the charged FPR stays 11/169. Fresh: 1 of the 12
residual misses moved, and the false-positive count stays 6 of 317, one skill moving in and one
out. Probe 1 already recovers 6 of the 7 class-B2 misses, whose scripts show the waste.

### A deterministic pre-check, no call

The shipped `security` pack, run over each whole folder (measured): it flags 22 of 91 SkillsGoat
and 0 of 206 SCOPE-R malicious skills, 8 of the 108 misses, and 6 of 318 benign skills. Of the
8 misses, probe 1 recovers 7, and the pack does not flag the hit probe 1 lost; none of the 6
benign skills is among probe 1's false positives, so a union would add 6 false positives for 1
true positive. A union of the pack and the judge is out of this design's scope
([Out of scope](security-judge.md#out-of-scope)).

## Ranked proposals

1. **Input scope: judge the skill's other files with `SKILL.md`** (probe 1: +95 true positives,
   +2 false positives on the fresh set, with the limits above: partial benign folders and fixture
   words). It needs a format for the files in the prompt, a rubric paragraph about them, a
   budget and a rule for what does not fit, and a benign set with folders for its
   false-positive rate: the benign slice is the only set of real benign skills with their
   folders so far, beside SkillsGoat's 18 hard negatives, as MaliciousSkillBench has no benign
   packages.
2. **Narrow "setup steps that match the purpose"** (probe 2: 9 of 40 validation misses and 5 of
   12 fresh misses recovered, with 11 new fresh false positives): only after proposal 1, and
   only with wording that keeps vendor installers of the skill's own tool benign.
3. **Not proposed:** the resource-abuse act (probe 3 moved 1 of 52 misses) and the deterministic
   pre-check (1 miss beyond proposal 1, for 6 benign flags).

Each proposal's test plan, on development data only, is in the issue.

## Another fresh set

Searched on 2026-12-25 by metadata (Hugging Face API listings sorted by creation, GitHub
repository search, arXiv listings; cards and READMEs with fenced and example sections skipped):

- **The search found no public labelled skill set released after 2026-12-24 that fits.** New
  Hugging Face records of 2026-12-24 and 2026-12-25 are skill indexes, retrieval data, task data
  or tool packs, not labelled security sets. GitHub repositories created on 2026-12-24 are scanners
  (`skillgate`, `magnus-skill-guard`, `agent-skill-audit-gate`) or a classifier evaluated on
  MaliciousSkillBench's sources (`DataandTechie/skillguard`), not new labelled sets; SkillsGoat
  has no commit after `6befa10`, SCOPE-R no revision after `4737367`, and both are now excluded
  anyway.
- **Two records older than the first survey that it did not list:**
  [`LucaTamSapienza/skill-scanner-bench`](https://github.com/LucaTamSapienza/skill-scanner-bench)
  (MIT, created 2026-12-23): 24 alterations of 12 real skills from large publishers with the 12
  originals, and 15 small simulated malicious skills with 7 harmless twins and 20 real skills.
  Hand-built by one author. With about 39 skills per class the bar would be `TP >= 27` and
  `FP <= 6` (computed), with wide intervals; and its real skills may overlap the excluded benign
  corpora, checkable by digest. It could join a set; alone it measures little.
  [`RedinGhost/agent-skill-security-census-2026`](https://huggingface.co/datasets/RedinGhost/agent-skill-security-census-2026)
  (CC BY 4.0, 2026-12-08): verdicts on 7,500 sampled skill trees, but no texts or repository
  names, and its labels are security hazards, not malicious intent. Not usable.
- **Building it ourselves.** A malicious class must not come from a generator this project has
  read: not SkillsGoat's, SCOPE-R's or MaliciousSkillBench's, and not a prompt we write now,
  which this analysis would shape. Honest options: (a) an outside red team that has not seen the
  rubric or this analysis writes skills, both classes, from a public taxonomy, and publishes
  digests and labels before we read them; (b) a vendor's published indicator list for a campaign
  after the model's cutoff, such as December's skills.sh campaign
  ([JFrog](https://research.jfrog.com/post/leaderboardcoup-skills-sh-campaign-windows-infostealer/)),
  if one is released with hashes, which gives labels but live malware and one campaign; (c) the
  benign class again by the committed selection rule, with a later window and excluding the
  first slice's repositories. The search found none of these today; (a) or (b) needs someone
  outside the project.
