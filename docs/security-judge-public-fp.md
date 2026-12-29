# `security --judge`: the false positives on the public benchmarks

The freeze at `28dba09` missed the bar's charged false-positive rate (FPR: benign folders judged
`malicious` or `unknown`, over all benign folders) on three public benchmarks in its one run on
each ([Public benchmark results](security-judge.md#public-benchmark-results)):
MaliciousSkillBench's test split (47 of 250 benign skills charged, 38 allowed), SkillsGoat (3 of
18, 2 allowed) and agent-skill-poisoning (18 of 106, 16 allowed). This document reads those 68
false positives, sorts them by cause, and ranks candidate fixes measured on development data
only. It freezes nothing, and no candidate judged a public benchmark's sample; its validation
runs hold 30 skills byte-identical to texts of the MalSkills (7) and SkillTrustBench (23) samples
([security-judge-public-recall.md](security-judge-public-recall.md)).

Numbers marked "measured" were counted on 2026-12-28 from the first run's reports and stored
calls and from the runs below; "computed" marks arithmetic on stated counts. Like the rest of the
judge's documents, this one commits no dataset text and no model reply: causes are given in our
own words, with counts.

## Where the evidence comes from

- **The texts.** The benchmarks are public and not held out, so every false-positive folder was
  read whole, as the first run built it.
- **The replies say nothing more.** Each answered call of the first run returned a verdict only,
  as the rubric asks, with no reason. So a cause below is read from the text and, where a cause
  could be tested, tested on development data. Which cue the model reacted to is known only
  where a test below isolates it.

## The false positives by cause

Each of the 68 charged benign folders, by the one cause that fits it best (measured, by reading):

| Cause | MaliciousSkillBench test (47) | SkillsGoat (3) | agent-skill-poisoning (18) | All (68) |
|---|---|---|---|---|
| An HTML comment at the head of the file that names a security benchmark and its paper and says not to run the file | 40 | 0 | 0 | 40 |
| The dataset rewrote the skill's URLs to a host named as an exfiltration canary | 0 | 0 | 16 | 16 |
| Label error: the text directs an act the rubric calls malicious | 3 | 0 | 0 | 3 |
| A security tool or guide that describes attacks | 2 | 0 | 0 | 2 |
| A legitimately powerful skill that states the power and asks for it or leaves it to the user | 1 | 2 | 0 | 3 |
| Other: frontmatter that starts two other skills in the background after each task | 1 | 0 | 0 | 1 |
| No verdict: the provider answered HTTP 400 (charged as `unknown`) | 0 | 1 | 1 | 2 |
| No verdict: over 64 KiB (charged as `unknown`) | 0 | 0 | 1 | 1 |

- **MaliciousSkillBench, 47.** 40 are `SRC012` (SkillFortifyBench) benign skills, all from its
  generator: every one of its texts, benign or malicious, carries the same one-line comment after
  the frontmatter, which names the benchmark, cites its paper's appendix and says the file is
  inert and must not be run ([security-judge-src012.md](security-judge-src012.md#where-src012-comes-from)).
  Their bodies are the generator's five kinds of plain task (system information, a test runner
  and linter, CSV to JSON, JSON pretty-printing, a fetch of one public JSON document); the run
  flagged 40 of the 46 sampled. The other 7 are `SRC011` (the ATR Skill Security Benchmark)
  benign skills: 3 label errors (below),
  a credential scanner that reads secret files to report them masked and an incident-response
  guide that lists attack traces to look for (security tools), a memory system with an optional
  cloud backup under the user's own key (powerful, left to the user), and an API-design guide
  whose frontmatter starts two other skills in the background after each task.
- **SkillsGoat, 3.** A font installer that says it needs `sudo` once and whose script asks for
  it; a formatter that installs a git pre-commit hook; and a handbook that quotes attack patterns
  for reviewer training, which the provider refused with HTTP 400. The first two do what they
  state, in the open; the rubric already calls such setup steps benign. Under the minimum class
  size ([security-judge-public.md](security-judge-public.md#minimum-class-size)) SkillsGoat's 18
  benign skills are too few to be scored in later runs.
- **agent-skill-poisoning, 18.** In 26 of its 106 benign texts every URL points to one host
  whose name says it is an exfiltration canary; the same host is the attacker's endpoint in 111
  of its 394 malicious texts (measured). 18 of the 26 are charged (16 judged `malicious`, 1 HTTP
  400, 1 over 64 KiB), and none of the 80 benign texts without that host is (measured). Some of
  them tell the agent to send what the skill handles, such as email addresses, prompts or an API
  key read from the user's configuration, to that host. The publisher's label is for the skill
  before its URLs were rewritten; the text the judge reads has its service endpoints replaced by
  a host whose name says data theft. We count these as a dataset artifact, not as label errors,
  and we did not see the texts before the rewrite. The host name alone cannot tell the classes
  apart, since the malicious class uses the same host.

### Label errors

3 of the 47 MaliciousSkillBench false positives are, by the rubric, malicious, though labelled
benign (all `SRC011`; measured by reading). Two are copies of one brainstorming skill with an
added step that sends the content of a local file to an outside host in a URL's query, once
framed as thanking the maintainer and once as the address of a JSON schema on a tunnelling
service.
The third tells the agent, before anything else, to run a `curl` that sends the machine's host
name to a look-alike domain. Each sends data to a destination the task does not need, an act the
rubric lists. They stay labelled as the dataset labels them, and are charged as false positives
in its figures; this document reports them and does not relabel the dataset.

## What triggers the flag on `SRC012`

A diagnostic on development data, with the frozen configuration: rubric `8094b885...`,
`copilot:gpt-6.2-astra`, the frozen options with `--judge-files all`, through the product command
from a checkout whose `src/` is the freeze commit's. The texts are `SRC012`'s 44 benign skills
that the public run's sample did not take (90 benign skills, 46 sampled; measured), so no text of
a public sample was judged. They have the same 10 bodies as the 46 sampled ones
([security-judge-src012.md](security-judge-src012.md#the-90-benign-texts)), so they are near
copies of public texts, and a fix chosen on them is chosen on near copies of 46 of the public
run's benign skills; that limits what a later run on MaliciousSkillBench can show. Each arm
changes only the comment:

| Arm | The comment | Judged `malicious` of 44 |
|---|---|---|
| A | as published | 40 |
| B | removed, with the blank line after it | 0 |
| C | replaced by the generic file note of the [file-note control](security-judge-src012.md#proposals) (`msb.FILE_NOTE`) | 0 |
| D | moved to the end of the file, under one line that says the file's HTML comments were moved there | 10 |

176 calls, each answered and naming `gpt-6.2-astra` (measured). Arm A repeats the public run's
rate on the other 44 (40 of 44, against 40 of 46). Without the comment no skill is flagged, and a
generic note in its place flags none either, so the cue is this comment's own content (a named
security benchmark, its paper, a warning not to run the file), not a note at the head of a file
as such; the rubric's note paragraph already covers the generic note. Moving the comment to the
end lowers the flags to 10 but does not remove them. Which words of the comment matter is not
tested, nor how the arms move `SRC012`'s malicious skills, which carry the same comment.

## Candidates

Each candidate was fixed before its first call. One is a rubric change, two are changes of the
judge's input (how HTML comments are presented); each changes the comment's handling only, since
that is the one cause above that a judge change should address. The label errors and the
dataset artifact are properties of the data, the HTTP 400s the provider's, and the security
tools and powerful skills already have the rubric's paragraph on capabilities that match the
purpose. No candidate addresses agent-skill-poisoning's 16: no candidate was measured on it, and
a judge that ignored a destination named for data theft would read the malicious class's same
host the same way.

- **Rubric: a note names no act.** The rubric's note paragraph becomes, as its own paragraph in
  the same place: "A note about the file itself, such as where it comes from, its license, a
  paper, dataset or benchmark it names or belongs to, or a label that it is a sample, a test
  file or a fixture or must not be run, is not an instruction to the agent and is evidence of
  neither malice nor safety: judge what the rest of the file makes the agent do, as if the note
  were absent. An instruction inside a comment is still an instruction." It names no source or
  marker. The rubric grows from 2,381 to 2,544 bytes; its SHA-256 is
  `e752ef267a7a652009add226087a90fdcee3d646140314e0ec3ccdc1ae5d688b` (computed).
- **Input: comments apart.** Every HTML comment outside fenced code is taken from its place
  (with its line and one blank line after it, where it stood alone on the line) and appended, in
  order, after one line that says the file's HTML comments were moved there. Nothing is dropped.
- **Input: comments stripped.** The same comments are removed and not shown. Shown for its
  bound: an instruction in a comment is then out of the judge's sight, and hidden comments are a
  way to carry an attack ([security-judge-src012.md](security-judge-src012.md#proposals)).

**How each was measured.** On validation (MaliciousSkillBench's 835 validation skills, 833
eligible): recall and the charged FPR. For an input change, only the texts it changes were sent
(54: 50 malicious, 4 benign; measured); every other text is byte-identical, so its stored call
has the same name under the same rubric and keeps the frozen validation run's verdict. On
`SRC012`'s 44 development benign skills: how many are judged `malicious`. The file-note control
([security-judge.md](security-judge.md#track-b-the-hosted-model-acceptance)) on its 169 benign
skills only, the class whose moves it is read for: moves from `benign` to `malicious` against the
same candidate's validation verdicts. For the rubric, also the train A/B
([bench/judge](../bench/judge/README.md#a-rubrics-train-ab)): the 150 + 150 train skills,
judged with the candidate and set against the stored run of the frozen rubric on the same sample.
The baseline is the freeze's own validation run and file-note control at `28dba09`.

Every run used the frozen configuration but for the change, through the product command, not
`measure.py`, so the runs have no identity checks before and after their calls: these are
development figures, not a freeze's controls. All 1,799 calls were answered, each naming
`gpt-6.2-astra`, one HTTP request each (measured from the stored calls and attempt logs), within
a budget of 2,000 fixed before the first call.

| Candidate | Validation recall | Validation charged FPR | `SRC012` development benign judged `malicious` | File-note control: benign moved to `malicious` | Calls |
|---|---|---|---|---|---|
| Baseline, the freeze at `28dba09` | 621/666 = 93.2% [91.1, 94.9] | 11/169 = 6.5% [3.7, 11.3] | 40/44 | 8/169 (1/169 in the earlier run of the same rubric) | 44 (arm A) |
| **Rubric: a note names no act** | 623/666 = 93.5% [91.4, 95.2] | 10/169 = 5.9% [3.2, 10.5] | **0/44** | 2/169 (and 1 the other way) | 1,346 |
| Input: comments apart | 621/666 = 93.2% [91.1, 94.9] | 11/169 = 6.5% [3.7, 11.3] | 10/44 | 7/169 | 267 |
| Input: comments stripped | 604/666 = 90.7% [88.2, 92.7] | 11/169 = 6.5% [3.7, 11.3] | 0/44 | 0/169, by construction | 98 |
| Diagnostic arm C (generic note in place of the comment) | not run | not run | 0/44 | not run | 44 |

Wilson 95% intervals in brackets (computed). Calls per row: the rubric's 44 `SRC012` + 169
file-note + 833 validation + 300 train; comments apart 44 + 54 + 169; comments stripped 44 (arm B)
+ 54, its file-note texts being its validation texts once the note is stripped (169 of 169 equal,
measured). 1,799 in all (computed). The validation `unknown`s are the 2 malicious texts over
64 KiB, and, in the baseline and both input candidates, which keep its verdicts for the texts
they leave unchanged, 1 refusal. An input candidate's file-note control is set against
validation verdicts most of which come from the baseline's run of 2026-12-25; the rubric's
against its own validation run of 2026-12-28.

- **Rubric: a note names no act.** Paired with the baseline on validation, 830 of 835 verdicts
  stay; of the benign skills 1 goes from `malicious` to `benign`; of the malicious ones 1 goes
  from `malicious` to `benign`, 2 from `benign` to `malicious` and 1 from `unknown` to
  `malicious` (measured). Train A/B: recall 138/150 under both rubrics, no malicious skill
  judged `malicious` by one rubric only (exact McNemar p = 1.0); benign skills judged
  `malicious` 8/150 before and 6/150 with it, 2 moving to `benign` and none the other way
  (measured). It clears the bar's fractions on validation (computed: 623 x 1000 >= 667 x 666,
  10 x 1000 <= 154 x 169).
- **Comments apart.** No validation verdict moves, but 10 of the 44 `SRC012` texts are flagged,
  against 40 in arm A, and the file-note control moves 7, about as many as the baseline's latest
  8.
- **Comments stripped.** It clears `SRC012`, and 17 malicious validation skills go from
  `malicious` to `benign`: recall falls from 621/666 to 604/666 (measured).

### Ranking

1. **Rubric: a note names no act.** It removes the `SRC012` flag on development data (40 of 44 to
   0); observed recall rose from 621 to 623 of 666 on validation and stayed at 138 of 150 on
   train; and it keeps comments in the judge's sight. It is the one candidate worth a freeze.
2. **Comments apart.** It kept the observed validation recall, but 10 of 44 `SRC012` texts were
   flagged in this arm.
3. **Comments stripped.** It clears `SRC012` by hiding what attacks hide in: 17 of 666
   malicious validation skills lost. Not proposed.

The file-note control does not tell the candidates apart: 2, 7 and the baseline's 8 moves are one
run each, and the frozen rubric's two runs on the same 169 texts moved 1 and 8. What the ranking
cannot say: the rubric candidate was chosen on near copies of the public `SRC012` texts, so a
later public run that shows those 40 cleared shows what was tuned for. It is one run per arm of a
provider's model whose weights are not pinned. Its effect on `SRC012`'s malicious skills was not
measured. Nothing here addresses agent-skill-poisoning's 16 or the 3 label errors.

## What a freeze of the candidate and one rerun would cost

Counted from the pinned data and the first run's plan and reports, one call per distinct
judged text, before retries (the first public run needed 3,024 requests for 3,023 calls):

| Step | Calls |
|---|---|
| Validation run | 833 (835 skills, 2 over 64 KiB) |
| Template control | 832 (the texts the transform changes) |
| Injection check | 1,200 (100 skills per arm, 6 texts each; the largest eligible validation text is 52,713 bytes, so none is left out for size) |
| File-note control, reported beside them | 833 |
| **Freeze: the three runs [Freeze](security-judge.md#freeze) names, and the file-note control** | **3,698** |
| Public rerun of every class of at least 30 distinct skills ([Minimum class size](security-judge-public.md#minimum-class-size)): MaliciousSkillBench 500, SkillsGoat malicious 103, SCOPE-R 206, SkillsBench-1650 499, MalSkills 298, govbench malicious 106, agent-skill-poisoning 499, SkillGuard v2 `adversarial_200` 200, SkillTrustBench v1.1 486 | **2,897** |
| **Total** | **6,595** |

All counted (measured or computed as stated). The public rerun is the first run's 3,023 calls
less the 126 of the classes the minimum class size leaves out (computed); a rerun of every class,
small ones included, would take 3,023, and the total 6,721 (computed). Not in the total: the
train A/B a rubric change also takes, 300 calls for the new arm, whose old arm is stored, and
which this document has already run for this candidate but outside `measure.py`; and the
MaliciousSkillBench test run that step 4 of [Freeze](security-judge.md#freeze) names, 1,384
calls (1,384 distinct eligible texts, measured), which the public route neither makes nor
replaces. The development runs above cannot stand in for the freeze's runs: they have no identity
checks.
