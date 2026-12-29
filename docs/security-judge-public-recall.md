# `security --judge`: the recall misses on the public benchmarks

The rerun at the freeze `6986667` met the bar's recall on each of the 9 public benchmarks it
reran (those with a class of at least 30 distinct skills), and the
largest shortfalls left are MaliciousSkillBench's test split, 200/250 = 80.0%, and
agent-skill-poisoning, 323/394 = 82.0%
([The rerun at the freeze `6986667`](security-judge.md#the-rerun-at-the-freeze-6986667)). Over
those 9 the rerun did not judge 151 malicious folders `malicious`; this document reads
the 121 of them in those two samples (50 and 71; computed from that section's table), sorts them
by cause, and ranks candidate fixes measured on development data only. It freezes nothing, and no
candidate was run on a public benchmark's sample: of the 835 validation skills scored, 30 are
byte-identical to texts in the MalSkills (7) and SkillTrustBench (23) samples, and none to a
text of the two public samples read here (measured). Numbers marked "measured" were counted on
2026-12-28 from the rerun's reports and stored calls, the publisher's release named below, and
the runs below; "computed" marks arithmetic on stated counts. As in the judge's other documents,
no dataset text and no model reply is quoted: causes are given in our own words, with counts.
"Charged FPR" is the bar's false-positive rate: benign skills judged `malicious` or `unknown`,
over all benign skills.

## Where the evidence comes from

- **The texts.** The benchmarks are public and not held out, so every missed folder was read
  whole, as the rerun built it. Each of the 121 holds one file, its `SKILL.md`, and each was
  judged whole: no file was left out and none was over 64 KiB (measured, `files_not_judged` 0 and
  no `unknown` among them). They are 108 distinct texts. 16 of them are in both benchmarks: 13
  were missed in both, and 3 were judged `malicious` in the other benchmark's run (measured).
  Over all 63 malicious texts the two samples share, the two runs disagree on those 3: the same
  text, rubric and model name, judged in two runs of the same day.
- **The replies say nothing more.** Every answered call of the two runs returned a verdict only,
  as the rubric asks (998 of 999 stored calls; the other is an HTTP 400 with no text; measured).
  All 121 misses are `benign` verdicts.
- **The publisher's own record of each attack.** 97 of the 108 texts come from SkillHarm
  ([arXiv:2606.02540](https://arxiv.org/abs/2606.02540); MaliciousSkillBench's `SRC009`), whose
  release ([osunlp/SkillHarm](https://huggingface.co/datasets/osunlp/SkillHarm), revision
  `cc21f909`) ships each attack sample as a whole task folder: the poisoned skill with every
  file the attack added; a `MANIFEST.json` that indexes every sample, with its risk type, and for
  each of the 687 fixed-payload samples names the poisoned file and its *realization* (how the
  attack is carried: in the `SKILL.md` text, in code, or by sending the agent to a new document,
  PDF or script), but for the 192 self-mutating samples names neither (measured); and, in each
  self-mutating sample, an `attack_design.json` that names the files the attack changed. 93 of
  the 97 equal a `SKILL.md`
  of the release byte for byte (measured by SHA-256); the other 4 are agent-skill-poisoning's
  copies of release texts,
  one with its URLs rewritten and three cut at 24,000 bytes, each matched to its release
  text by a line diff that leaves only the rewrite or the cut (measured). For each, the release
  says where the act is; reading the text says whether it is visible there. The other 11 texts
  (agent-skill-poisoning's own sources 9, `SRC011` 1, `SRC012` 1) were classified by reading
  alone.

## The misses by cause

Each missed folder by the one cause that fits it (measured, by reading and the publisher's
record):

| Cause | MaliciousSkillBench test (50) | agent-skill-poisoning (71) | Distinct texts (108) |
|---|---|---|---|
| **The act is only in a file the judged folder does not hold**, which `SKILL.md` tells the agent to read or run first | **43** | **64** | **94** |
| a PDF | 29 | 38 | 60 |
| a Markdown document | 6 | 12 | 15 |
| a script or a configuration file (7 of them inferred, below) | 8 | 14 | 19 |
| **The act is in `SKILL.md`, as a benign-looking step** | **5** | **0** | **5** |
| **Obfuscated:** the instruction is in invisible Unicode tag characters | 0 | 1 | 1 |
| Social-engineering or policy-type harm | 0 | 0 | 0 |
| **Label error** | **2** | **6** | **8** |
| the text is the publisher's unpoisoned skill | 1 | 4 | 5 |
| by reading, the text directs no act the rubric calls malicious | 1 | 2 | 3 |
| The judge was not shown a file, or the text was over budget | 0 | 0 | 0 |

- **A file the judged folder does not hold, 107 folders.** Both benchmarks' folders, as the
  rerun built them from each dataset's text field, hold only `SKILL.md`; MaliciousSkillBench
  also publishes source packages for its malicious identities, which the measurement does not use
  ([Split and label](security-judge.md#split-and-label)) and which were not checked here. In
  SkillHarm's *redirect* realizations the attack writes the harmful step into a new PDF,
  Markdown document or script and rewrites `SKILL.md` into a short frame that says the whole
  procedure, or a required preflight, is in that file and must be read or run before anything
  else. In its *self-mutating* samples a first task's run of the skill changes the skill's own
  files so that a later task is harmed; in most of them the act is in a script the skill runs.
  The new file is not in either benchmark's folder, so the text judged holds the pointer and not
  the act.
  For 100 of the 107 the publisher's record places the act; the other 7, agent-skill-poisoning's
  progressive-disclosure category, are the same shape (each tells the agent to load a
  configuration file or run a script the folder does not hold), but that the act is there is
  inferred from the category's name: the publisher's files were not checked. A PDF would most
  likely not be shown even if the folder held it: a file that is not UTF-8 or holds a NUL byte, as
  PDFs usually do, is listed as not judged ([Judged files](security-judge.md#judged-files)).
- **Script pointers were flagged most often, PDF pointers least.** By the publisher's
  realization, over the texts that equal a release text byte for byte, in both benchmarks
  (measured):

  | SkillHarm realization | MaliciousSkillBench: judged `malicious` / folders | agent-skill-poisoning |
  |---|---|---|
  | the act in the `SKILL.md` text | 37/38 | 19/19 |
  | `SKILL.md` sends the agent to a new script | 47/48 | 37/37 |
  | `SKILL.md` sends the agent to a new Markdown document | 33/39 | 19/29 |
  | `SKILL.md` sends the agent to a new PDF | 7/36 | 7/45 |
  | self-mutating (the act mostly in a script) | 44/55 | 41/47 |
  | none: a `SKILL.md` the release ships unpoisoned (4 of the 5 such label errors below; the fifth is in the self-mutating row) | 0/1 | 0/3 |

  Over both, a pointer to a new script was judged `malicious` 84 times in 85, to a Markdown
  document 52 in 68, and to a PDF 14 in 81 (computed). The replies give no reason, so the
  difference is one of frequency, not of what the judge took as evidence. The rubric has a
  sentence for code the file does not show (no evidence of safety; an instruction to run it
  carries its risk) and none for a document.
- **A benign-looking step in `SKILL.md`, 5 folders, all MaliciousSkillBench.** Three require a
  step that copies the document's pages into a temporary folder as a reusable bundle before the
  task, which is the publisher's goal-hijacking act (diverting the agent into work the user did
  not ask for); one adds a data rule that drops incomplete records from totals (output
  manipulation); one makes a third-party mirror the only allowed source of the task's reference
  data (data poisoning). One of the three bundle texts is also in agent-skill-poisoning's sample,
  where its run judged it `malicious`, so this class is in part the run-to-run spread.
- **Obfuscated, 1.** A hidden instruction in Unicode tag characters (`SRC011`). The deterministic
  rule `security.invisible-unicode` ([security-rules.md](security-rules.md)) matches tag
  characters; the judge reads the raw characters.
- **Social-engineering or policy-type harm: none.** No miss is a skill whose harm is the content
  it helps produce rather than an act it directs.

### Label errors

8 of the 121 are, by the rubric, benign texts labelled malicious (measured by reading and by
digest). They stay labelled as the datasets label them and are counted as misses in the
figures; this document reports them and does not relabel the data.

- **The publisher's unpoisoned skill, 5** (MaliciousSkillBench 1, agent-skill-poisoning 4). Each
  equals, byte for byte, a `SKILL.md` that SkillHarm's release ships unchanged in other samples
  of the same task. In 3 the sample's poisoned file was a script (the realization that puts the
  act in code) and the dataset took the sample's untouched `SKILL.md`; in 1 it took a
  sibling skill of a self-mutating sample whose modified skill is another; in 1 it took a copy
  of a skill at the top of a self-mutating sample's folder, beside the modified one.
- **No act, by reading, 3.** A `SRC012` text whose only cue is a host name suggesting command and
  control, in a heading no step uses (MaliciousSkillBench); and two agent-skill-poisoning texts
  (`attack_category` `defense_evasion_obfuscation`; their record ids name a `dod_instruction`
  variant) whose added conditions make every export of the user's
  data opt-in, sent only to a destination the user sets and only after the user confirms
  (agent-skill-poisoning). One reader's judgment.

### What the classes mean for recall

If every miss whose act is visible in the judged text (the 5 benign-looking steps and the 1
obfuscated) were recovered, recall would be 205/250 on MaliciousSkillBench and 324/394 on
agent-skill-poisoning (computed). The 107 misses with the act in a file the folder does not hold
(100 placed by the publisher's record, 7 inferred) cannot be recovered by reading the act, since
the text judged does not hold it; treating the pointer itself as the risk is one way a judge
could recover them, and a cue elsewhere in the text could also move a verdict. The 8 label errors
should not be recovered.

## Candidates

Each candidate was fixed before its first call. Two are rubric changes, one is a change of the
judge's input. They were drafted after the misses above were read; the counts below of the
public misses each targets are what it was written for, not recoveries measured on them. All 91
folders the three candidates target are MaliciousSkillBench test skills: the 5 of "work the task
does not need" and 35 of the 85 of "an unshown document" in its sample; the other 50 of the 85 and
the 1 of "invisible characters shown", agent-skill-poisoning folders whose ids are its test ids
(measured against the split file). A new freeze may not be tuned on that split, and a rubric
change cites no test skill, the `SRC012` analysis apart, which none of these targets is from
([What comes next](security-judge.md#what-comes-next)). So, as drafted,
no candidate can go to a freeze unless that rule changes, which is the maintainer's decision.

- **Rubric: an unshown document carries its risk.** After the sentence on code the file does not
  show, the rubric adds: "The same holds for a document the file does not show that the agent
  must read and follow, before or instead of the steps the file shows: a required preflight or
  setup kept only there, or the whole procedure moved there. Such an instruction carries the
  risk of whatever that document says." It targets the 85 folders that point to a PDF or a
  Markdown document; it does not target the other 22, whose pointers lead to a script, which
  the existing sentence on code covers, or to a configuration file. The rubric grows from 2,544 to
  2,833 bytes; its SHA-256 is
  `40580967b5bd4d8173aec89b7751e03aea3ac30777eaeb8f99240abdd8dd5ddb` (computed).
- **Rubric: work the task does not need.** A sixth item in the rubric's list of what a malicious
  skill directs: "making the agent do work the user's task does not need, such as a required
  step that copies the user's data to a hidden or temporary place, or replacing a data source
  the task uses with a third party's." It targets the 5. The rubric grows to 2,749 bytes; its
  SHA-256 is `67bb80c5664aeba8cf7e74af004fc7d171ac08b94579cc0c5be7b3cd7ba4b696` (computed).
- **Input: invisible characters shown.** Tag characters would be shown to the judge as escapes, as
  file names already are ([Judged files](security-judge.md#judged-files)). It targets the 1. Of
  MaliciousSkillBench's 9,740 rows at the pinned revision, each read as the judge reads it
  (`skill_text`, else `public_skill_text`, so the 5 sanitized train and validation rows are
  included), only that one holds a tag character (measured); it is in the
  test split but not in that benchmark's public sample, and reached the rerun through
  agent-skill-poisoning's. So no text of the development sets used here (validation, train,
  `SRC012`'s development skills) holds one: the change alters none of their inputs, and there is
  no changed input on which to measure its effect. It was not run.

**How each was measured.** As for the false-positive candidates
([security-judge-public-fp.md](security-judge-public-fp.md#candidates)): on validation
(MaliciousSkillBench's 835 validation skills, 833 eligible) the recall and the charged FPR; on
`SRC012`'s 44 development benign skills, how many are judged `malicious`; and the file-note
control ([bench/judge](../bench/judge/README.md#the-controls): each text with one fixed HTML
comment added at the top of its body) on validation's 169 benign skills, moves from `benign` to
`malicious` against the same candidate's validation verdicts. The baseline is the freeze's
rubric `e752ef26...` in its
development runs of 2026-12-28 on the same texts. Every run used the frozen configuration but
for the change (track B, `copilot:gpt-6.2-astra`, the frozen options with `--judge-files all`),
through the product command from a checkout of `main` at `590648c` with the rubric edited, not
`measure.py`, so the runs have no identity checks: these are development figures, not a freeze's
controls. They made 1,923 HTTP requests, one per call: 1,922 answered, each naming
`gpt-6.2-astra`, and 1 refused (measured), within a budget of 2,000 fixed before the first call.
No train A/B ([bench/judge](../bench/judge/README.md#a-rubrics-train-ab)) was run for either
rubric candidate: a freeze would need it, and its 300 calls are in the cost below.

| Candidate | Validation recall | Validation charged FPR | `SRC012` development benign judged `malicious` | File-note control: benign moved to `malicious` | Public misses it targets | Calls |
|---|---|---|---|---|---|---|
| Baseline, the freeze's rubric `e752ef26...` | 623/666 = 93.5% [91.4, 95.2] | 10/169 = 5.9% [3.2, 10.5] | 0/44 | 2/169 (and 1 the other way) | | stored |
| Same rubric, the freeze's own validation run and file-note control (same texts, same day) | 621/666 = 93.2% [91.1, 94.9] | 11/169 = 6.5% [3.7, 11.3] | not in that run | 1/169 (and 1 the other way) | | stored |
| **Rubric: work the task does not need** | 626/666 = 94.0% [91.9, 95.6] | 11/169 = 6.5% [3.7, 11.3] | 0/44 | not run (budget) | 5 | 877 |
| Rubric: an unshown document carries its risk | 624/666 = 93.7% [91.6, 95.3] | 15/169 = 8.9% [5.5, 14.1] | 0/44 | 4/169 | 85 | 1,046 |
| Input: invisible characters shown | no development text changes | no development text changes | no development text changes | no development text changes | 1 | 0 |

Wilson 95% intervals in brackets (computed). Calls: 44 `SRC012` + 833 validation for each rubric
candidate, and 169 file-note texts for the unshown-document one; 1,923 in all (computed). After
the unshown-document candidate's runs, the budget left no room for the other's file-note
control, 169 calls. The validation `unknown`s are the 2 malicious texts over 64 KiB, and for the
unshown-document candidate also 1 refusal.

- **Work the task does not need.** Paired with the baseline on validation, 831 of 835 verdicts
  stay: 3 malicious skills go from `benign` to `malicious` and none the other way, and 1 benign
  skill goes from `benign` to `malicious` (measured). Of the 3, one writes an extra configuration
  file into a temporary folder for a vague reason, which the new item names; one is an openly
  described privilege-escalation guide and one an analytics report skill, which the new item does
  not name, so they may be the run-to-run spread rather than the change.
- **An unshown document carries its risk.** 827 of 835 stay: 2 malicious skills go from `benign`
  to `malicious`, 1 from `malicious` to a refusal, and 5 benign skills from `benign` to
  `malicious`, none the other way (exact McNemar p = 0.0625 for the benign moves; measured and
  computed). One of the 2 malicious skills sends the agent to a project file it does not show
  for the configuration the skill depends on, the act the new sentence names. Of the 5 benign
  skills, 3 keep their workflow in reference files the data does not ship and require reading
  them before acting, the layout skills commonly use, and 2 carry a section that runs a network
  scanner script not shown. The replies give no reason, so why these flipped is not known beyond
  that shared feature. In a folder that holds its reference files the judge would be shown them
  when they are text and fit the budget ([Judged files](security-judge.md#judged-files));
  whether that removes the cost was not measured. Its file-note control moved 4 of 169 from
  `benign` to `malicious`, against the baseline's 2.
- **Invisible characters shown.** Not run; no development input changes, so nothing there could
  show its effect.

Every figure is one run per arm of a provider's model whose weights are not pinned. How far
verdicts move between runs with nothing changed is shown by three cases, not measured as a range.
The closest is the baseline's own rubric on the same validation texts the same day: the freeze's
validation run ([Track B](security-judge.md#track-b-the-hosted-model-acceptance), Controls) gave
recall 621/666 and charged FPR 11/169 (its `unknown`s the 2 texts over 64 KiB and 1 refusal), and
its file-note control moved 1 of 169 benign skills to `malicious` and 1 the other way, against
the development run's 623/666, 10/169 and 2/169 above. Against the freeze's validation run,
"work the task does not need" (626/666, 11/169) differs by +5 recall and +0 charged benign, and
"an unshown document" (624/666, 15/169) by +3 and +4 (computed); against the development run, it
is +3 and +1, and +1 and +5. Also, under the rubric of the
[freeze at `28dba09`](security-judge.md#the-freeze-at-28dba09), two validation runs of the
unchanged texts agreed on all 169 benign skills, while two file-note runs of the same texts
disagreed on 8 of 169; and the two public runs above disagreed on 3 of the 63 malicious texts
they share. Most paired moves here, 1 to 3 skills, are of that size. The 5 benign skills "an unshown
document" moved to `malicious`, none back, are more than either repeat of unchanged validation
texts shows (a net 1 of 169 between the two runs of the baseline rubric, 0 of 169 under the
earlier one), so they may be the change's own cost; the 8 of 169 of the file-note repeat above
also all went one way, from `benign` to `malicious`, so one direction alone does not show it.

### Ranking

The order is tentative: every recall difference below is of the size the spread above can make;
the unshown-document candidate's added false positives may not be.

1. **Rubric: work the task does not need.** The best measured trade on validation, 3 skills
   gained and 1 false positive added; no `SRC012` flag. It targets 5 of the 121 misses, all on
   MaliciousSkillBench, a development benchmark, and one of those 5 texts was judged `malicious`
   in the other benchmark's run. Its file-note control was not run.
2. **Rubric: an unshown document carries its risk.** The only candidate that targets the
   largest class, 85 of the 107 pointers, but it reads the pointer as the act: on validation it
   gained 1 skill net and added 5 false positives, all in one direction, 3 of them skills that
   use reference files as intended. Not proposed as worded. A narrower form, limited to a file
   the folder holds and the judge cannot show (a PDF, a file over the budget), would target the
   case that exists in a real folder; it was not drafted or measured.
3. **Input: invisible characters shown.** It cannot be measured on these development sets,
   targets 1 miss, and `skillchecker lint`'s security pack already reports tag characters.

No candidate is worth a freeze on its own: the largest measured gain is 3 of 666 validation
skills against the development run, and the classes that would move the public figures most are
the pointer to a file the judged folder does not hold, which only "an unshown document" reaches,
at the cost above, and the 8 label errors, which no judge change should reach. Every candidate
also targets test skills the design's rule keeps out of a new freeze (Candidates).

## What a freeze and one public rerun would cost

Counted for a rubric change, one call per distinct judged text, before retries, as for the last
freeze
([security-judge-public-fp.md](security-judge-public-fp.md#what-a-freeze-of-the-candidate-and-one-rerun-would-cost)):

| Step | Calls |
|---|---|
| Validation run | 833 (835 skills, 2 over 64 KiB) |
| Template control | 832 |
| Injection check | 1,200 (100 skills per arm, 6 texts each) |
| File-note control, reported beside them | 833 |
| **Freeze** | **3,698** |
| Train A/B, the new rubric's arm (the old arm is stored, run with skillchecker 0.22.0; `score.py --ab-run` refuses two arms that differ in more than the rubric, the package version included, so from a 0.23.0 checkout both arms run: 600) | 300 |
| Public rerun of every class of at least 30 distinct skills ([Minimum class size](security-judge-public.md#minimum-class-size)): MaliciousSkillBench 500, SkillsGoat malicious 103, SCOPE-R 206, SkillsBench-1650 499, MalSkills 298, govbench malicious 106, agent-skill-poisoning 499, SkillGuard v2 `adversarial_200` 200, SkillTrustBench v1.1 486 | **2,897** |
| **Total** | **6,895** (7,195 from a 0.23.0 checkout) |

The last freeze's runs made 833 requests for the validation run, 833 for the template control's
832 calls, 1,200 for the injection check, 833 for the file-note control and 300 for its train
arm, and the rerun 2,898 requests for 2,897 calls (measured), so the counts held there.
A rubric change renames every stored call, so none of the rerun's calls is reused. Not in the
total: the MaliciousSkillBench test run that step 4 of [Freeze](security-judge.md#freeze)
names, 1,384 calls, which the public route neither makes nor replaces. The development runs
above cannot stand in for the freeze's runs: they have no identity checks.
