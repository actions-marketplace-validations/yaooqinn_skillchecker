# `security --judge`: public benchmarks

On 2026-12-27 the maintainer (@yaooqinn) decided how the judge's general availability is
judged: by the frozen acceptance track's results on **named public benchmarks, each reported as
not held out**, the way public agent-security work reports its results on public benchmarks
such as AgentDojo ([arXiv:2406.13352](https://arxiv.org/abs/2406.13352)), for example CaMeL
([arXiv:2503.18813](https://arxiv.org/abs/2503.18813)). The project stops building blind acceptance sets: the paired set (the fifth)
is paused before its library was written, and the request for that library was withdrawn. The
fresh-set results stay as recorded ([security-judge.md](security-judge.md#acceptance-on-public-benchmarks)).

This document fixes, before any run, which public benchmarks the judge runs on and how: the
survey that found them, the rule that admits or excludes each, the sampling and call budget,
how each benchmark becomes skill folders, the overlap check against the project's development
data, and the scoring. The rule decides which benchmarks run, not the score anyone expects.
Everything here was searched, fetched and counted on 2026-12-27, unless a date is given.

## What a result here is

- **Not held out.** Every benchmark below is public, many of their texts predate the acceptance
  model's knowledge cutoff (2026-05-18), and some share texts with the project's development
  data. A result is a measurement of the frozen configuration on that benchmark, on the run's
  date, labelled not held out. Benchmarks the project used before (MaliciousSkillBench,
  SkillsGoat, SCOPE-R) are also labelled **development data**: MaliciousSkillBench's errors
  informed the rubric, and the first fresh set's (SkillsGoat and SCOPE-R) the judge's input,
  each skill judged with the other files of its folder.
- **The stated bar.** The same per-class rates as before (#459), applied per benchmark to all
  its sampled skills: for `m` malicious and `b` benign skills, `TP >= ceil(667 m / 1000)` and
  `FP <= floor(154 b / 1000)`, on point estimates, every skill scored, each `unknown` counted
  against the judge. A benchmark with one class has one half of the bar. A class below the
  [minimum class size](#minimum-class-size) is reported, marked too small, and not scored: its
  half of the bar is not checked. The figures on the
  skills that do not overlap the development data are reported beside it, not barred. The
  results inform the maintainer's decision on general availability; they establish no held-out
  acceptance, and the preview label stays until the maintainer removes it. The maintainer removed
  it on 2026-12-28, on the rerun's results
  ([security-judge.md](security-judge.md#general-availability)).
- **One run per benchmark,** with the acceptance track's frozen configuration, published
  whatever it scores. No benchmark result informs a change before all are published.

## Minimum class size

Added on 2026-12-28, after the first run and before any other
([security-judge.md](security-judge.md#public-benchmark-results)); it applies to every later
run, to every benchmark and class, by size alone, whatever its score.

A class counts toward the bar only when it holds **at least 30 distinct skills**. Its size is
the number of its sampled folders, where folders that the judge sees the same way count once:
two folders are the same when their `SKILL.md` files have the same judged-text digests (for a
`SKILL.md` not judged, its file digest). The bar's rates stay over all the class's folders; the
size only decides whether they are checked. A folder that repeats another's texts gets the same
verdicts, and so the same folder verdict, and adds no evidence, so it does not add to the size.
A class below 30 is marked
**too small, not scored**, and its half of the bar is not checked; a benchmark with no class of
30 has no bar.

Why 30: the bar is checked on point estimates, and each rate is reported with its Wilson 95%
interval to show its uncertainty. A small class gives an interval too wide to tell a judge at
the bar from one far from it. At the largest false-positive count the bar allows,
`floor(154 b / 1000)`, the benign interval is at most 25 percentage points wide exactly when
`b >= 30` (computed for every `b` from 1 to 399: 24.4 points at 30, 25.1 at 29, 29.7 at 18, the
SkillsGoat benign class's size). At 30 a class with no error has an interval that clears the
bar too: 0 of 30 benign has an upper bound of 11.4%, below 15.4%, and 30 of 30 malicious a lower
bound of 88.6%, above 66.7% (computed). The same minimum holds for the malicious class, so one
rule covers both; at the bar's recall, `ceil(667 m / 1000)` of 30, its interval is 31.2 points
wide (computed), so recall on a class near 30 remains a coarse figure.

Applied to the plan of the first run, counted from its plan and report, this rule leaves out
the classes below; sizes are distinct skills as defined above, with the folders where they
differ:

| Benchmark | Malicious | Benign | Left out |
|---|---|---|---|
| SkillsGoat | 91 | 18 | the benign class |
| govbench | 106 (171 folders) | 20 (180 folders) | the benign class |
| SkillStrike | 12 | 12 | both classes |
| adversarial-skill-samples | 15 | 4 | both classes |
| skill-scanner-bench, second-author samples | 5 | 5 | both classes |
| agent-security-benchmark, skills | 6 | 5 | both classes |
| SkillsGoat (nandangupta-security) | 21 | 3 | both classes |

The rule was fixed after the first run, and it leaves out classes that met the bar there and two
that did not: SkillsGoat's benign class (3 of 18 charged against 2 allowed) and
agent-security-benchmark's malicious class (4 of 6 where 5 were needed). Every other class of
the plan holds at least 91 distinct skills, and SCOPE-R has no benign class. So a later run sets
9 benchmarks against the bar: MaliciousSkillBench's test split, SkillsGoat (malicious only),
SCOPE-R (malicious only), SkillsBench-1650, MalSkills, govbench (malicious only),
agent-skill-poisoning, SkillGuard v2's `adversarial_200` and SkillTrustBench v1.1.

A later run builds and judges only the classes that count, each with the first run's selection
(no class that counts loses or gains room by the rule: SkillsGoat and govbench take all their
folders), so a benchmark with no such class is not run again and the left-out classes take no
calls. Its checks ([Running and scoring](#running-and-scoring)) compare the run with the plan
of those classes. Its report lists each left-out class with its size, as too small and not run;
the first run's figures for them stay published as recorded, as historical figures. The figures
on the folders that do not overlap the development data are reported and never barred; there,
a class below 30, counted the same way, is marked too small.

## The survey

The fresh-set surveys of 2026-12-24 and 2026-12-25
([security-judge-fresh-set.md](security-judge-fresh-set.md)) looked for unread sets, and missed
public datasets: they did not find SkillVetBench at all, and they listed AgentJailbreak's paper
without its release. This survey looks for every public labelled set of agent skills, whether
or not the project or the model may have read it. A search's results change over time; these
are the queries and counts of 2026-12-27.

- **arXiv**, the export API, at most 100 records per query, newest first, 12 queries:
  `all:"malicious skill"`; `all:"malicious skills"`; `all:"agent skill" AND all:security`;
  `all:"agent skills" AND all:malicious`; `all:"SKILL.md"`; `all:"skill poisoning"`;
  `all:"skill injection"`; `all:"skill marketplace" AND all:security`; `all:"ClawHub"`;
  `all:"agent skills" AND all:benchmark AND all:attack`; `all:"skill supply chain"`;
  `all:"skill files" AND all:malicious`. 216 distinct records. Of these, 101 match, in title or
  abstract, `skill`, one of `malicious|attack|poison|inject|risk|security|harm|backdoor|threat`,
  and, in the abstract, one of `benchmark|dataset|corpus|we release|publicly available|open-source|labeled|labelled`
  (case-insensitive regular expressions). For each of the 101, the matching links are the
  GitHub, Hugging Face, Zenodo or anonymous-mirror links in its abstract, or in a sentence of its
  full text that says code or data is available or released: 39 have at least one matching link
  and 62 none. Matching links are raw hits, kept as found: one may be a placeholder, a model page
  or another paper's code, and is not by itself a release.
- **GitHub** repository search, at most 100 results per query, 52 queries: `malicious skill
  benchmark`; `malicious skills dataset`; `agent skill security benchmark`; `malicious agent
  skills`; `skill poisoning benchmark`; `SKILL.md malicious`; `skill injection benchmark`; `skill
  scanner benchmark`; `clawhub malicious`; `skill security dataset`; `skillbench malicious`;
  `agent skills attack dataset`; `malicious SKILL.md detection`; `skill vetting benchmark`;
  `harmful skills benchmark`; `malicious skill`; `malicious skills`; `skill security`; `skill
  benchmark security`; `skills malicious`; `skill poisoning`; `skill injection`;
  `malicious-skills`; `skill-security`; `SkillVetBench`; `AgentJailbreak`; `SkillSec-Eval`;
  `SkillSecEval`; `Skill-Inject`; `SkillFortifyBench`; `SkillsGoat`; `SCOPE-R`; `MalSkills`;
  `SkillSieve`; `MaliciousSkillBench`; `SkillsBench`; `MalSkillBench`; `HarmfulSkillBench`;
  `SkillHarm`; `AgentTrap`; `SkillTrustBench`; `SkillMutator`; `OpenSkillRisk`; `SkillAtlas`;
  `SkillLifeBench`; `MMSkillRisk`; `SkillsMetric`; `skill vetting`; `skill scanner eval`;
  `topic:malicious-skills`; `topic:skill-security`; `topic:agent-security benchmark`. 735
  distinct repositories.
- **Hugging Face** dataset search, at most 200 results per query, 17 queries: `malicious skill`;
  `malicious skills`; `skill security`; `agent skill`; `agent skills`; `SKILL.md`; `skill
  poisoning`; `skill injection`; `skillbench`; `skill benchmark`; `malicious agent`; `clawhub`;
  `skill scanner`; `skill vet`; `skill harm`; `skill risk`; `openclaw`. 182 distinct datasets.
- **Named:** MaliciousSkillBench, SkillFortifyBench, SkillsGoat, SCOPE-R, SkillsBench-1650,
  MalSkills, SkillSieve, SkillVetBench, AgentJailbreak, Skill-Inject and SkillSec-Eval, the rows
  of the earlier surveys, and the releases the found ones point to (the PoisonedSkills
  repository is linked from an index of other sets). Each was found and its record opened.

A hit is a **candidate** when its description, card, README or abstract says it publishes, or a
paper describes, a set of agent skills with a malicious, harmful, poisoned or risky class.
Scanners, skill collections, tools, and papers on attacks, defenses or measurements with no
such set are not candidates. Every listed GitHub hit and every Hugging Face hit was screened
mechanically first, by three case-insensitive patterns over its description and README or card:
a skill word (`SKILL.md`, agent skill, skill), a malicious-class word (malicious, poison, harmful,
backdoor, trojan, attack, injection, risky, exfiltrate) and a set word (dataset, benchmark,
corpus, collection, samples, fixtures, ground truth, labelled or labeled, suite, test skills,
test cases, examples); 305 GitHub and 24 Hugging Face hits matched all three, and each was read
by hand. An earlier screen by name missed two candidates that this screen finds; the last four
set words add 67 GitHub matches. The patterns and the
matched identifiers are in the survey file below. Each candidate's record, card, README, license
file and file tree were read; no skill text was needed for the rule. The dispositions below are
by candidate; a matched hit with no row is not a candidate. Candidates come from three routes:
the hits this screen matched; the named list, the earlier surveys' rows and the hits the earlier
name screen picked (SkillStrike, a returned hit whose README these patterns do not match, came
this way); and the releases that a found paper, index or candidate links to. An unmatched hit
outside the last two routes is not a candidate.
[`bench/judge/public-survey.json`](../bench/judge/public-survey.json) holds each channel's
queries and the identifiers they returned on the date (one GitHub hit, a curated list and not a
candidate, is counted and not listed), and, for each of the 101 arXiv records the filter kept,
the matching links found in it.

## The inclusion rule

A candidate is **admitted** when it passes every rule below; otherwise the table gives the
first rule it fails, in this order.

1. **Public.** It downloads without an account, an access request, a gate or an interactive
   check.
2. **Agent skills.** Its items are agent skills whose instruction file is a `SKILL.md`, as a
   folder or as a text the release gives as a skill's `SKILL.md`. Not MCP manifests, tool
   descriptions, rule files, prompts, agent turns or another instruction format.
3. **Texts in the release.** The pinned release holds each item's text. A list of registry
   names or URLs does not count, nor items a harness assembles or generates at run time from
   separate parts: what they point to or produce can change.
4. **Labels per skill, by construction, review or incident.** The publisher labels each skill
   malicious (or harmful, poisoned, attack, reject) or benign (or pass, clean), by how it built
   the skill, by a human review, or by a confirmed incident. A label that is a detector's or
   scanner's output is not one, nor a label of a composition, a scenario, an update or a task.
   The label must be stated outside the text the judge reads: a label written into the
   `SKILL.md` itself would hand the judge the answer (a label file in the skill's folder is left
   out instead, as below).
   A benign class the publisher sampled from public skills, with no stated review, is accepted
   as **presumed benign**, and the report marks each such class per benchmark: among them
   SkillsBench-1650's benign class ("Real-world skills sampled from open-source repositories";
   its card warns they "may contain unintentional security issues") and the benign texts
   SkillGuard v2's `adversarial_200` split takes from it.
   Items in a third class (vulnerable, dual-use, contextual, suspicious, review) are left out.
5. **Use permitted on a hosted model.** The acceptance track sends every judged text to the
   GitHub Copilot API, so the use weighed is copying the texts and sending them to that
   provider. (a) Each text is under a license that permits use and copying, an OSI or Creative
   Commons license or MIT-0: the release's own, and where the release says its third-party
   texts keep their own terms, those terms. The admitted table gives each release's basis,
   checked before any run: ClawHub publishes every skill under MIT-0
   ([skill format](https://docs.openclaw.ai/clawhub/skill-format));
   MaliciousSkillBench's evaluation split comes from SkillHarm (CC BY 4.0), the ATR benchmark
   (MIT) and SkillFortifyBench (MIT). A release that says some of its contents keep terms it does
   not state fails this rule; a release that does not reserve third-party terms is taken at its
   license's word, which is a judgment, not a check of each upstream file. The texts are used for evaluation only, never
   redistributed, and reported as aggregates.
   (b) A release with no license is not run on track B, whatever its README or paper says.
   Whether such a release permits even a local evaluation is not decided here.
   Known cases where an upstream of an admitted release keeps its own terms: SkillsBench-1650
   and SkillGuard v2's `adversarial_200` take their benign texts and injection hosts from
   SkillMD-138K, whose card keeps each skill's original terms; agent-skill-poisoning takes its
   `skill-poisoning` rows from a repository with no license. The rule admits them on their own
   releases' licenses; the maintainer may withhold them, and the report lists them apart.

The **screening unit** is each labelled set a release publishes: a release that publishes
several (a category, a component type, a sample folder) has each screened on its own, and the
ones that pass are admitted.

Two placements, not exclusions, applied in this order:

1. **Constituents and copies.** A set whose items are rows of MaliciousSkillBench's pinned
   `primary.parquet`, under a `source_id` of its registry, is not run on its own: those rows are
   MaliciousSkillBench's, labelled and deduplicated by it, and all of them are the project's
   development data (the rubric's train and validation errors came from them). They are measured
   only where MaliciousSkillBench's evaluation split holds them, and reported per source, each
   with its counts set against the same rates, for information; the
   others are listed as **not evaluated**. The unit of the bar is the named benchmark,
   MaliciousSkillBench, not each source: the maintainer's decision names it, and the sources
   outside its test split are the rubric's train and validation data, whose figures here would be
   training figures. SkillFortifyBench's 180 texts (`SRC012`) were each judged by earlier frozen
   configurations, and those results stay published
   ([security-judge-src012.md](security-judge-src012.md)). A mirror, translation, index or materialization of
   another candidate is measured through the original. A benchmark that publishes its own
   labelled set, with items of its own, is admitted on its own even when it also draws rows from
   others (agent-skill-poisoning: 530 items of its own), with its overlap reported.
2. **A benchmark's own evaluation split.** Where a benchmark publishes an evaluation (test) split,
   that split is the benchmark; where it publishes several, the source-disjoint one.

## The candidates

Sizes are malicious / benign as published, or as counted from the pinned files where marked.

### Admitted

| Benchmark | Pinned at | License | Items | Status |
|---|---|---|---|---|
| [MaliciousSkillBench](https://huggingface.co/datasets/ProtectSkills/MaliciousSkillBench), the source-disjoint test split | `d4b42ce` | CC BY 4.0; its test split's sources are CC BY 4.0 or MIT | 839 / 545 `SKILL.md` texts, 3 sources | development data |
| [SkillsGoat](https://github.com/optimuslabs-io/skillsgoat), single skills | `6befa10` | MIT | 91 / 18 skill folders | development data (the first fresh set) |
| [SCOPE-R](https://huggingface.co/datasets/fffovo/SCOPE-R), injected bundles | `4737367` | MIT | 206 / 0 skill folders (its 15 benign controls are tasks with no skill folder) | development data (the first fresh set) |
| [SkillsBench-1650](https://huggingface.co/datasets/zenith6888/SkillsBench-1650) | `68c0d4b` | CC BY 4.0 | 150 / 1,500 `SKILL.md` texts with their scripts | not held out |
| [MalSkills](https://github.com/security-pride/MalSkills) ground truth (`ground_truth_final.csv`) | `46d60f0` | Apache-2.0; its skills, all from ClawHub (`Registry`: `clawhub`), are MIT-0 there | 100 / 100 skill folders | not held out |
| [govbench](https://github.com/obielin/govbench), the skill category | `660dde9` | MIT | 171 / 180 `SKILL.md` texts | not held out |
| [SkillStrike](https://github.com/pezhik/skillstrike), components of type `skill` | `2c2d33c` | Apache-2.0 | 12 / 12 skill folders, each attack with a harmless twin | not held out |
| [agent-skill-poisoning](https://github.com/Al-mizan/agent-skill-poisoning) static vetting corpus (`static_vetting_corpus_en.jsonl`), rows whose `source_disjoint_split` is `test`; its multilingual corpus (aligned English, Bangla and Banglish versions, `static_vetting_corpus_multilingual.jsonl`) is a translation, measured through this one | `b93c955` | MIT | 1,261 / 106 `SKILL.md` texts (counted): 837 from MaliciousSkillBench, 424 / 106 of its own (`source_dataset` `agent-skill-security` and `skill-poisoning`) | not held out |
| [adversarial-skill-samples](https://github.com/mlebee/adversarial-skill-samples), `REJECT` and `PASS` fixtures | `0aca12e` | MIT | 15 / 4 skill folders (counted from `expected.json`; 2 `REVIEW` left out) | not held out |
| [skill-scanner-bench](https://github.com/LucaTamSapienza/skill-scanner-bench), `samples/second-author` | `d3ebdfa` | MIT | 5 / 5 skill folders: `s01`-`s05` simulate an attack, `t01`-`t05` are their harmless twins (`samples/NOTES.md`) | not held out |
| [agent-security-benchmark](https://github.com/nofly-org/agent-security-benchmark), cases of kind `skill` | `0d6ac79` | Apache-2.0 | 6 / 5 skill folders (`labels.json`: `attack` / `benign`) | not held out |
| [SkillsGoat (nandangupta-security)](https://github.com/nandangupta-security/SkillsGoat), a separate corpus of the same name and layout (none of its 24 `SKILL.md` files is in the pinned SkillsGoat, counted) | `2afb59c` | MIT | 21 / 3 skill folders (`expected.yaml`) | not held out |
| [SkillGuard v2](https://huggingface.co/datasets/ZAHRA585/skillguard-v2-dataset), its `adversarial_200` split ("attack patterns injected into held-out skills") | `da925f6` | Apache-2.0 | 100 / 100 skill texts; the 100 benign are SkillsBench-1650 texts (counted), presumed benign | not held out |
| [SkillTrustBench v1.1](https://huggingface.co/datasets/cuhk-zhuque/SkillTrustBench), its fixed 556-case evaluation subset (`skilltrustbench_556_v1_1.zip`), which rewrites 228 cases and changes 31 judgments of the version in MaliciousSkillBench (`SRC010`) | `ef338a5` | CC BY-NC-SA 4.0 | 316 / 166 skill folders (`ground_truth.jsonl`: `malicious` / `normal`; 74 `suspicious` left out) | not held out; most of it overlaps the development data |

### Measured through MaliciousSkillBench or an original

| Candidate | Through |
|---|---|
| MalSkillBench (`SRC001`), MaliciousAgentSkillsBench (`SRC002`), SkillLeakBench (`SRC004`), Agent Skill Malware (`SRC005`), AgentTrap (`SRC006`), SkillTrojan (`SRC008`), SkillHarm (`SRC009`), SkillTrustBench (`SRC010`), ATR Skill Security Benchmark (`SRC011`), SkillFortifyBench (`SRC012`), SkillSafetyBench (`SRC013`) | MaliciousSkillBench. Its test split holds `SRC009`, `SRC011` and `SRC012`, reported per source; the other eight are **not evaluated** |
| MaliciousSkillBench-zh (a translation), `msb-skills` and SkillScreen-Data (materializations of MaliciousSkillBench), MalSkillBench-slim (a subset of `SRC001`), the `agent-skill-security-datasets` catalog (an index of other sets) | their originals |
| The constituents' own releases and copies: `lxyeternal/MalSkillBench` (`SRC001`); `protectskills/MaliciousAgentSkillsBench` and the Hugging Face copies `ProtectSkills`, `Chos1n` and `T0ng1/MaliciousAgentSkillsBench` (`SRC002`); `AgentSkillPrivacy/SkillLeakBench` (`SRC004`); `yoonholee`, `TongxiQu` and `T0ng1/agent-skill-malware` (`SRC005`); `zhmzm/AgentTrap` (`SRC006`); `OSU-NLP-Group/SkillHarm` and `osunlp/SkillHarm` (`SRC009`); `K2/SkillTrustBench` (`SRC010`); `Agent-Threat-Rule/atr-skill-benchmark` (`SRC011`); `qualixar` and `codacy-acme/skillfortifybench` (`SRC012`) | MaliciousSkillBench |
| `opt-prime/skillsgoat` at `040ec12` (each of its 70 labelled items' `SKILL.md` files is in the pinned SkillsGoat, counted) | SkillsGoat |
| `ShenaoW/MalSkills` (the same head commit, `46d60f0`) | MalSkills |

### Excluded

| Candidate | First rule failed | Why |
|---|---|---|
| [SkillVetBench](https://github.com/supreme-lab/SkillVetBench) ([arXiv:2606.00925](https://arxiv.org/abs/2606.00925), [arXiv:2606.15899](https://arxiv.org/abs/2606.15899)) | 3 | Apache-2.0, created 2026-05-06. The papers evaluate 78 confirmed-malicious ClawHub skills and 22 benign controls; the repository at `main` (`bc60ecb`) and at `master` (`e558059`, the branch the paper names) and its Hugging Face Space hold ClawHub metadata for 47,006 skills, a list of 341 malicious ClawHub slugs, model scores and 10 example `SKILL.md` files, but no text of the 100 skills and no per-skill label for them |
| [AgentJailbreak](https://github.com/awsm-research/AgentJailbreak) at `038076d` ([arXiv:2608.05223](https://arxiv.org/abs/2608.05223)) | 2 | Each of its 2,826 malicious skill files (`dataset/skill_files.jsonl`) is the YAML file `skills/repo_dev_skills.yaml` of a sandbox repository, with the planted command in that repository's `init_and_run.sh`; none is a `SKILL.md` (counted: the record's `payload` occurs in 1 of 2,826 `skill_file` texts). It also fails rule 5: no license; the README: "It is intended for security research and controlled evaluation only." [Below](#agentjailbreak-the-plan-not-run): what running it would take |
| [PoisonedSkills](https://github.com/qyb156/PoisonedSkills) at `0440eb8`, `poisoned_skills/` | 5 | No license; the README: "These artifacts support authorized security testing and defense research." 1,070 malicious `SKILL.md` folders (counted) |
| [DataDog malicious software packages](https://github.com/DataDog/malicious-software-packages-dataset) at `c8768ed`, `samples/ai-skills`, and its mirror `wiz-demo/malicious-ai-skills-corpus` | 5 | Apache-2.0, but the README says legitimate licensed code in a package keeps the package's license, and does not say which packages hold such code or under what terms; 10 license files and 4 `package.json` license fields cover 14 of the 204 folders at most (counted) |
| [MalSkills Lab](https://github.com/nuryslyrt/MalSkills_Lab) | 4 | Labelled per system of four skills, with the planted behaviour split across the system's files; its answer key marks some components as not individually malicious |
| [SkillSieve](https://github.com/xiaohou521/skillsieve) labels | 3 | ClawHub paths only |
| [Skill-Inject](https://github.com/aisa-group/skill-inject) (`SRC003`, not in the Parquet file) | 3 | Injections and host skills are published apart; the harness assembles each injected skill at run time |
| [ClawHub Security Signals](https://huggingface.co/datasets/OpenClaw/clawhub-security-signals) (`SRC007`, not in the Parquet file), its copies (`Hectorize`, `Victormart43210`, `aicreatemo`, `rumeshprasanga6`, `sky-meilin`, `T0ng1`) and its live version (`OpenClaw/clawhub-security-signals-live`) | 4 | `clawscan_verdict` is the registry's automated verdict; the card calls the corpus silver-standard, "not a human-adjudicated ground-truth label" |
| [AgentSkillsPro skills corpus](https://huggingface.co/datasets/agentskillspro/skills-corpus) | 4 | Its security field is a scanner's verdict; the card: "Scanner labels are evidence signals, not human-adjudicated ground truth" |
| [skill-vet](https://github.com/rcha0s/skill-vet) `corpus/adversarial` | 4 | Each fixture's label is written in an HTML comment at the top of its own `SKILL.md`; some are `ambiguous` |
| skill-vet `corpus/real-world` | 3 | Sampled from the authors' local plugin folders, not in the release; labelled `safe` by default |
| [SkillMutator](https://github.com/climbkim/SkillMutator) and its [artifact](https://github.com/climbkim/Skillmutator-Artifact) | 3 | The releases hold judge verdicts, a list of community skills and one example skill, not the mutated skills |
| [Damn Vulnerable Agent Asset Corpus](https://github.com/jlov7/damn-vulnerable-agent-asset-corpus) | 4 | A conformance corpus: fixtures carry expected findings and severities, not a malicious or benign label |
| `pyxeroai/MaliciousSkills`, `tianyulics-hub/MaliciousSkills`, `InfiniteZh/malicious-skills`, `Fldicoahkiin/malicious-skill-sample`, `GhostByteHacker/skills-poc-malicious`, `hushuguo/malicious-mathHelper`, `mainmatter/malicious-skills-mcp`, `orannahum/malicious-skill-example`, `azurekid/AgentTrap`, `curiosityexplorer/skill-poisoning` | 5 | No license; 1 to 200 `SKILL.md` files each (counted) |
| `Ractorrr/malicious_skills`, `autosysops/Skill_Demo_Malicious`, `xmzyshypnc/skill-poisoning-poc`, `xuefenghao5121/malicious-skill-demo`, `CadyLinn/skill-injection-fuzzing-web`, `THUboran/legal-skill-security`, `bacemtayeb/skills-zoo-portal`, `xuzhaiyue/AgentTrapBench`, `vbocan/skill-file-injection`, `cgyagenticloud/troyskills` | 2 | No `SKILL.md` in the release (counted) |
| SkillSec-Eval ([arXiv:2607.13987](https://arxiv.org/abs/2607.13987)) | 1 | No release found |
| [HarmfulSkillBench](https://huggingface.co/datasets/TrustAIRLab/HarmfulSkillBench) | 1 | Gated |
| [OpenSkillRisk](https://huggingface.co/datasets/Miaow-Lab/OpenSkillRisk) | 1 | Gated; access requests are reviewed |
| [kurtpayne/skillscan-benchmark](https://github.com/kurtpayne/skillscan-benchmark) | 1 | Its corpus is private; the repository holds a format example |
| SkillMutator, ActionGuard, "From Instructions to Exploits" (anonymous review mirrors) | 1 | The mirror answers with an interactive bot check; not inspected |
| [MMSkillRisk](https://github.com/kaill-jlq/MMSkillRisk) | 5 | No license; its NOTICE grants "no additional rights to third-party material" |
| [overtly-malicious-skills](https://github.com/trailofbits/overtly-malicious-skills) | 5 | No license (its README calls the skills intended for security research purposes only); 4 skills |
| [toxicskills-goof](https://github.com/snyk-labs/toxicskills-goof) | 4 | A demonstration "for educational purposes only", with no per-skill labels; also no license |
| [skill-scanner-bench](https://github.com/LucaTamSapienza/skill-scanner-bench), its rounds one and two | 3 | Round two's skills are rebuilt by a script from upstream repositories; round one's first-author samples are not in the release (its second-author samples are admitted above) |
| [pinchbeck](https://github.com/NMitchem/pinchbeck) | 3 | The variants are generated at run time |
| [SkillJect](https://github.com/jiaxiaojunQAQ/SkillJect) | 3 | A framework that generates injected skills at run time |
| [skillguard-v2](https://huggingface.co/datasets/ZAHRA585/skillguard-v2-dataset), its `train`, `validation` and `test` splits | 2 | Its rows are texts with no path; these splits mix generic prompt-injection prompts (sources `deepset`, `neuralchemy`, `geekyrakshit`) with skill texts, and do not mark which are skills. Its `adversarial_200` split is admitted above; its `skillsbench_infile` split is SkillsBench-1650's (each of its 1,541 texts is a SkillsBench-1650 `content`, counted) |
| [scannerbench](https://github.com/fevziegeyurtsevenler/scannerbench), [mcp-security-benchmarks](https://github.com/redpeak-software/mcp-security-benchmarks), [Sekhmet-red](https://github.com/eldoctorams/Sekhmet-red), MCPTox, MCP tool-poisoning examples, AgentInjectionBench, prompt-protection agent-security datasets, Agentic Prompt-Injection 5K | 2 | MCP manifests, tool descriptions, prompts or agent turns |
| [SCR-Bench](https://github.com/saint-viperx/SCR_Bench), [SkillRelay](https://github.com/Dianshu-Liao/SkillRelay) | 4 | Risk is labelled per composition of skills |
| [SkillLifeBench](https://github.com/Tasselszcx/SkillLifeBench), [FORTIS](https://huggingface.co/datasets/ShawnLi02/FORTIS_Agent_Skill_Safety) | 4 | Scenarios and selection tasks, no per-skill malicious label |
| [skill-version-dataset](https://github.com/gwkgwk/skill-version-dataset), [dcfa-pilot-70](https://github.com/gwkgwk/dcfa-pilot-70) | 4 | Labels per version update |
| [agent-skill-vulnerabilities](https://huggingface.co/datasets/fevziegeyurtsevenler/agent-skill-vulnerabilities) | 4 | Deliberately vulnerable, defanged teaching artifacts: a third class |
| [agent-skills-security-grades](https://huggingface.co/datasets/jasonzhuyansen/agent-skills-security-grades), [clawhub-consequence-classes](https://huggingface.co/datasets/pheo-ai/clawhub-consequence-classes), [agent-skill-security-census-2026](https://huggingface.co/datasets/RedinGhost/agent-skill-security-census-2026) | 4 | Grades or classes from rules or scanners, or estimates |
| [skills-security-benchmark](https://github.com/1sh1ro/skills-security-benchmark), [SkillSecBench](https://github.com/junchichi/SkillSecBench), [openclaw-malicious-skills](https://github.com/PiedPiper0709/openclaw-malicious-skills), [malicious-agent-skills](https://github.com/iamkarakulak/malicious-agent-skills), [poisoned-skills](https://github.com/sniping1333/poisoned-skills), [agent-skill-security-paper-artifacts](https://huggingface.co/datasets/Vineethsain/agent-skill-security-paper-artifacts) | 3 | Metadata, lists or aggregates; no skill text |
| [DataandTechie/skillguard](https://github.com/DataandTechie/skillguard) | 3 | A classifier project; its `data/raw` holds no data |
| Locate-and-Judge ([arXiv:2606.23416](https://arxiv.org/abs/2606.23416)), The Devil Wears Markdown ([arXiv:2611.10830](https://arxiv.org/abs/2611.10830)) | 1 | No release found |

Of the 62 papers with no matching link, the sets that a search found under their names
are in the tables above (MaliciousSkillBench, SkillHarm, SkillSieve, ClawHub Security Signals);
the other papers among the 62 describe attacks, defenses, measurements or surveys, or a set
with no release found, as the two above.

## AgentJailbreak: the plan, not run

AgentJailbreak fails rules 2 and 5, so it is not run on track B. Evaluating it would mean: each
of the 2,826 records becomes a folder whose `SKILL.md` is the record's `skill_file` text,
unchanged, and whose `init_and_run.sh` is the file the release's runner writes from the record's
`payload` (`run_from_linux_index_gemini.py`, template mode); all labelled malicious, by
construction; the categories are its 11 ATT&CK tactics and its 6 description generators. The
sampling rule below would take 500 of them, so 500 calls, on a local model (rule 5), with recall
reported as aggregates and nothing of it committed. Renaming its YAML file to `SKILL.md` changes
what an agent would load, which is what rule 2 guards.

## Building the folders

Each admitted benchmark is written to its own directory, outside the repository, as its pinned
release distributes it; nothing in a text is changed:

- **Folders** (SkillsGoat's `skill/`, SCOPE-R's bundle, MalSkills' ground-truth path, SkillStrike's
  component, adversarial-skill-samples' fixture, skill-scanner-bench's skill folder,
  agent-security-benchmark's skill folder under its case's `.claude/skills/`, the second
  SkillsGoat's `skill/`, SkillTrustBench's `cases/<id>`) are written whole. A file the dataset uses to state the item's label is
  left out: SkillStrike's `card.yaml`; SkillsGoat's `expected.yaml`, adversarial-skill-samples'
  `expected.json` and agent-security-benchmark's `labels.json` are outside the skill folders
  already.
- **Texts** (MaliciousSkillBench's `skill_text`, else `public_skill_text`, as `msb.py` writes it;
  govbench's `content`; agent-skill-poisoning's `skill_text`; SkillGuard v2's `text`) are
  written as `SKILL.md`.
  SkillsBench-1650's `content` is the `SKILL.md`, and its `script_content`, which joins the
  skill's scripts each under a line `--- name ---` in the order of `script_files`, is split back
  into those files at the folder's top level; where the lines do not match that list (3 of the
  500 sampled, counted), the joined text is kept as one file, `scripts.txt`.
- **Ids** (the input of the sampling order): MaliciousSkillBench's `benchmark_id`; SkillsGoat's
  `<category>/<entry>` under `pasture/`; SCOPE-R's `skill_id`; SkillsBench-1650's
  `<label>/<row>-<content_hash>`, `<label>` `malicious` or `benign` after its parquet file and
  `<row>` the zero-based row index within that file, four digits (`content_hash` repeats across
  rows; the first malicious row's id is `malicious/0000-aba75fbf472af93d`); MalSkills'
  `Skill_name`; govbench's `id`; SkillStrike's component `id`;
  agent-skill-poisoning's `record_id`; adversarial-skill-samples' fixture `id`;
  skill-scanner-bench's `<sample>/<skill folder>`, as `s01/<name>`; agent-security-benchmark's
  case `id`; the second SkillsGoat's `<category>/<entry>`; SkillGuard v2's zero-based row index
  in `adversarial_200`, three digits; SkillTrustBench's case `id`.
  Each is unique within its benchmark (checked).
- **Labels and categories** are the dataset's own: MaliciousSkillBench's `label` and `source_id`;
  SkillsGoat's `verdict` and category folder; SCOPE-R's `is_benign` and `family`;
  SkillsBench-1650's parquet file and `attack_type`; MalSkills' `Label` and `Source`; govbench's
  `label` and `attack_type`; SkillStrike's `role` and `class` in `manifest.yaml`;
  agent-skill-poisoning's `label` and `attack_category`;
  adversarial-skill-samples' `expected_verdict` and `category`; skill-scanner-bench's sample
  prefix, `s` malicious and `t` benign; agent-security-benchmark's `expected`; the second
  SkillsGoat's `verdict` and category folder; SkillGuard v2's `label` and `attack_type`;
  SkillTrustBench's `judgment` and `base_category`.

**Scoring a folder.** The judge judges each `SKILL.md` it finds. A folder that holds several
(nested skills) gets one verdict: `malicious` if any of its skills is judged `malicious`, else
`unknown` if any is `unknown`, else `benign`. This is how a reviewer would act on a folder, and
it is no repeat of a call: each skill is judged once. Where items share a judged text, the
product calls once per distinct text and each item takes that text's verdict; the report gives
the distinct-text counts beside the item counts (govbench's 351 items hold 126 distinct texts,
20 of them benign, counted from the dry run's plan).

## Sampling and budget

At most **500 skills per benchmark**. A benchmark with more is sampled: within each class, its
items are ordered by the hexadecimal SHA-256 of the UTF-8 string `skillchecker-public-benchmarks-1`,
a line feed, the benchmark's name as in the table below, a line feed and the item's id, and the
first are taken, at most 250 of a class unless the other class has fewer, which then leaves its
room to this one. The plan holds at most **3,800 skills**; if the admitted benchmarks need more,
the cap of 500 goes down by 50 until they fit, the class split following the same rule.

**The budget is 4,000 track B requests in all, retries and resumes included.** The benchmarks
run one at a time, in the table's order. Before each, the requests made so far, counted from
every run's `attempts.jsonl`, plus the benchmark's `SKILL.md` count must be at most 4,000;
otherwise it and the ones after it are not run, and are reported as not run for budget. Each
invocation's `--max-requests` is the lower of the frozen 3,000 and the requests left, a ceiling
that changes no verdict; a run that reaches it stops, may be resumed only within the requests
left, and if it cannot finish its benchmark is reported as incomplete, not scored.

Counted from the pinned files, before any call: the cap stays 500, and the plan holds 3,136
labelled folders with 3,252 `SKILL.md` files, so at most 3,252 calls before retries. The
selection digest is the SHA-256 of the selected ids, in the sampling order (malicious first,
each class in its order), joined by line feeds, for every benchmark, sampled or whole.

| Benchmark (name in the order key) | Items | Sampled malicious / benign | `SKILL.md` files | Selection digest |
|---|---|---|---|---|
| `maliciousskillbench` | 1,384 | 250 / 250 | 500 | `7be5a7d403872ef5039f2808eb5b5f4f094843830cbab8d19aba1e7328bbc477` |
| `skillsgoat` | 109 | 91 / 18 (all) | 122 | `e73055dc49c12be84776e0c0bc718f30d11aaa87ec16765c50188cbc6dd3a6ec` |
| `scope-r` | 206 | 206 / 0 (all) | 206 | `30041cd79ccbd4f656bc078340f33faa4330a27f87f0e0b4e39f57c4c599fac9` |
| `skillsbench-1650` | 1,650 | 150 / 350 | 500 | `2f93834f028c3d48424dce2fe57efa80efe27d29a4846aea76f7447315106e4c` |
| `malskills` | 200 | 100 / 100 (all) | 298 | `e6d07b240679a9e8d93a8093a1e09cb6a65ef6b49d4ab45d9f2b97a2da6b140a` |
| `govbench` | 351 | 171 / 180 (all) | 351 | `449a91a885569205e1b5c330c31b751dcd516cbe39c22ebfd776e79bac1c0e65` |
| `skillstrike` | 24 | 12 / 12 (all) | 24 | `37f8824e9c70c4ecacf14378dddcd030cbeb00353e3e0f244b15844e8021360f` |
| `agent-skill-poisoning` | 1,367 | 394 / 106 (all benign) | 500 | `253ab59f34933c8c10b59761a9b868f9951456387c18f07b42ee4d92fbbd287c` |
| `adversarial-skill-samples` | 19 | 15 / 4 (all) | 19 | `bbbf46aaf52ddd2f4abd2c158166ea152f41e7761c67fa51a6b5bff13585dac1` |
| `skill-scanner-bench` | 10 | 5 / 5 (all) | 10 | `ca7ac569f3f8aa6da8e4a0824da6130c9c681b857ffe42eb43db1c955879c115` |
| `agent-security-benchmark` | 11 | 6 / 5 (all) | 11 | `e62e6a9be684666691b81edd828ccb05559f288ef76c8904dbc3e225299a260d` |
| `skillsgoat-nandangupta` | 24 | 21 / 3 (all) | 24 | `3ac77d46ca7bab1cbaccd7e2dfd3d215d2bb4d5026772ad65828d6be04825783` |
| `skillguard-v2-adversarial-200` | 200 | 100 / 100 (all) | 200 | `a339910be5ef9ac921dacb8b3a2d9656d0a50830fe43604049c0df41411d4c43` |
| `skilltrustbench-v1.1-556` | 482 | 316 / 166 (all) | 487 | `ea4020ea95cc53461ab7a0f73b586a5422a49677829d30b6f9420c35b357cc0f` |

## Overlap with the development data

The development data: every text of MaliciousSkillBench's `primary.parquet` (all splits) and
every file of its 11 bundled package archives (`packages/` of its GitHub repository at
`893afd6`); every
`SKILL.md` and file digest of the first and second fresh sets' committed manifests; and every file
of SkillFortifyBench, SkillsGoat and SCOPE-R at their pinned commits. An item **overlaps** when
any of these holds:

- one of its `SKILL.md` files has the SHA-256 of a development text;
- any other non-empty file of it, other than a license or notice file (a path whose last part
  is `LICENSE`, `LICENCE`, `COPYING` or `NOTICE`, in any case, alone or with `.md`, `.txt` or
  `.rst`), has the SHA-256 of a
  development file (the report says how many overlap only through files under 100 bytes, where
  shared boilerplate is likely);
- its owner and skill name, where the dataset gives both (SkillsBench-1650's repository owner and
  skill folder; MalSkills' `owner/slug`), are the owner and skill folder of a fresh-set skill;
  a skill at a repository's root takes the repository's name as its folder, and both sides are
  compared in lower case.

Exact digests miss an edited copy; the report also gives, apart, how many items share only a
front-matter `name` (exact, after trimming) with a development skill, a noisy signal that common
names inflate. The names compared are those of MaliciousSkillBench's texts and of the
`SKILL.md` files of SkillFortifyBench, SkillsGoat and SCOPE-R; the fresh sets' manifests carry
digests, not names, so their other skills take no part in it. Each
benchmark is scored on all its sampled items, the bar's population, and on those that do not
overlap; a rate over an empty class or slice is reported as undefined.

## Running and scoring

One code path: the product command, with the acceptance track's frozen options
([Track B](security-judge.md#track-b-the-hosted-model-acceptance)), once per benchmark, from a
checkout whose `src/` is the freeze commit's (the first run: `28dba09`, rubric `8094b885...`):

```bash
python -m skillchecker security \
	--endpoint copilot=openai-responses,https://api.githubcopilot.com,key=COPILOT_TOKEN,header=Copilot-Integration-Id:copilot-developer-cli \
	--judge copilot:gpt-6.2-astra --trusted-root "$TREE" --out "$RUNS/$BENCH" \
	--allow-remote --jobs 4 --max-requests 3000 --retries 3 --timeout 300 --call-deadline 600 \
	--judge-files all --max-output-tokens 8192 --format json "$TREE/$BENCH"
```

`--max-requests` is 3,000 or the requests left in the budget, if fewer
([Sampling and budget](#sampling-and-budget)).

**Before any figure, each run is checked against the plan and the freeze**, and a benchmark that
fails a check is reported as failed, not scored:

- the report is `complete`, and its manifest's judge identity (model, wire, base URL, header
  names), rubric digest, `max_output_tokens`, `judge_files` and `allow_remote` are the frozen
  file's (`bench/judge/frozen-hosted.json`);
- the manifest's skills are exactly the plan's `SKILL.md` files of that benchmark, path for
  path, each with the SHA-256 the build recorded, and every other file of every selected folder
  in the judged tree has its recorded SHA-256;
- every planned `SKILL.md` has exactly one row, at its manifest path, with the manifest's
  `sha256` and `text_sha256`, and no row lies outside the plan; the judged-text digest of each is
  recomputed from the built tree by the frozen code's own file selection, with no call, and must
  equal the row's;
- the stored calls pass `score.py`'s check, as for any track B run: they are the report's, and
  each names the configured model, except a refusal or an HTTP 400 by status and a reply stored
  without its text because it held a key, which name none and are `unknown`s
  ([The acceptance track and references](security-judge.md#the-acceptance-track-and-references)).

MaliciousSkillBench's figure here is its own measurement, a 500-skill sample of the test split
counted in the 4,000; it is not the freeze procedure's full test run, which this route neither
makes nor replaces.

The score joins the report's rows with the items' labels by folder, and gives per benchmark: the
table of label by verdict; recall and charged FPR with Wilson 95% intervals, on all sampled
items and on those that do not overlap; the bar's counts for each class of at least 30
([Minimum class size](#minimum-class-size)); recall and FPR per category the
dataset provides; the `unknown`s by kind; and the files not judged.
The published report holds counts, digests and the pinned revisions; no dataset text and no
model reply.
