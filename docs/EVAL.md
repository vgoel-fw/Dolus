# the securities-fraud eval

built for one practice: pleading and attacking scienter under § 10(b), Rule 10b-5 and the PSLRA. everything in it comes from the 150 CourtListener opinions in the repo, and the runner refuses to start if an item no longer matches the checksummed opinion it came from.

```bash
python3 -m evals.run
```

takes about 12 seconds. `--out file.json` saves per-item results, `--vs file.json` runs head to head against saved results, and `DOLUS_ENGINE=/path/to/old/checkout` scores another version with the same code.

## what it borrows, and from where

| source | idea taken | how it is used here |
| --- | --- | --- |
| [LegalBench](https://arxiv.org/abs/2308.11462) | legal reasoning is several skills (issue spotting, rule recall, rule application...), so test them separately | six tracks with separate scores, never one blended number |
| [Harvey LAB](https://github.com/harveyai/harvey-labs) | whole matters, each with atomic pass/fail criteria, "all-pass" next to a criterion rate, criteria limited to what a supervising attorney would check | the matters track |
| [Harvey LAB 2.0](https://www.harvey.ai/blog/introducing-legal-agent-benchmark-2-0) | moved its main grading from rubrics to head-to-head comparison | every release is scored head to head against the last one |
| [Crosby / micro1 RedlineBench](https://www.micro1.ai/benchmarks/crosby-micro1-redlinebench) | multi-turn work, and watching for a one-sided position | the "answer filed" stress test, and criteria for defense facts |

what was actually read: Harvey's repo docs directly. the LAB 2.0 post and the Crosby pages were blocked from the build environment, so those two rows rest on search summaries. no benchmark called "Legal Reason Bench" turned up, and LegalBench was taken to be the one meant.

what was not copied: their graders are lawyers or LLM judges. this one is fully deterministic, so a score never moves unless the engine or the data does.

## the six tracks

**1. issue spotting.** 480 sentences, 62 positive. does a sentence allege a fact that supports one of 12 intent signals? negatives are mostly the hard kind: statements of law, other cases, "the complaint does not allege".

**1b. defense facts.** 401 sentences, 86 positive. does a sentence state something that cuts against scienter: the risk was disclosed, the sales fit a pattern, the witness is weak, nothing ties the knowledge to this defendant? negatives include the lookalikes: "without disclosing", "failed to cooperate", cautionary language the court called meaningless.

**2. authority.** 942 questions. a court states a proposition and cites a case we hold; the citation and the case name are removed, and the engine has to find the case. only opinions older than the citing one count, and the citing opinion is hidden from the engine. **the gold answer is the judge's own citation, so nobody on this project labeled it.** built by `evals/build_authority.py`.

**3. matters.** 56 fact patterns as real opinions recount them, each with a checklist:

| criterion | a partner would ask |
| --- | --- |
| signal | did it catch the intent theory that was pleaded? |
| defense | did it surface the facts that cut the other way? Tellabs weighs competing inferences, so a one-sided read is wrong |
| factor | did it mark the right pleading factors? |
| trap | did it stay quiet where the court said the theory was not there? |
| grounded | is every quote exact? |
| authority | is at least one case this court relied on in its top 10? |

**4. stress.** 185 tests that change one legally decisive thing in a real allegation: deny it ("the complaint does not allege that..."), move it to another case, shift the dates, make the seller a pension fund or the company instead of an insider, or file an answer with defense facts (the signal must survive *and* the defense facts must appear beside it).

**5. claims.** 6 checks that each claim's mental-state rule is right (§ 11 needs no scienter, § 17(a)(2) needs negligence, the Second Circuit wants culpable participation under § 20(a)), each backed by a quote from a court.

## splits

| split | meaning |
| --- | --- |
| **calibration** | rules and weights may be tuned on it |
| **holdout** | never tuned on |
| **blind_holdout** | never tuned on, and labeled without seeing the engine's output; for matters, drawn and labeled after the rules were frozen |

these replace the old names dev, dev_b, test and test_c. within a track no opinion appears in two splits.

a set stops being blind the moment its failures are looked at or its text is read before a rule change. when that happens it moves down: the first 12 blind matters are now calibration, the next 12 are holdout, and the first blind batch of defense sentences is calibration. matters with a sentence that was tuned on are flagged `contains_calibration_sentence`. the current blind sets for defense facts and matters come only from opinions that no defense tuning sentence came from, 8 of them added to the corpus after the rules were written.

## defense facts, second release of 2 January 2027

old = commit 74b2c6b, scored by the same code on 150 opinions.

| | split | n / positives | old | new |
| --- | --- | --- | --- | --- |
| defense sentences, recall | blind | 97 / 19 | 16% | **53%** |
| defense sentences, precision | blind | | 60% | 48% |
| defense sentences, F1 | blind | | 0.25 | **0.50** |
| false alarms | blind | | 3% | 13% |
| defense facts in fact patterns | blind, 9 matters | 6 | 0/6 | **2/6** |
| | holdout, 26 matters | 9 | 5/9 | **7/9** |
| matters with every criterion passed | blind / holdout | | 0/9, 10/26 | **2/9, 11/26** |
| issue spotting F1 | holdout | 109 / 17 | 0.61 | 0.59 |

head to head on the 35 held-out matters: new wins 4, ties 31, loses 0. authority, stress and claims did not move.

it took two rounds, and the first one is worth keeping on record. after tuning on 194 sentences the calibration F1 was 0.92 and the blind F1 was 0.41. the patterns were lists of phrases. the second round rewrote the biggest category as structure (a negation, then knowledge, about a defendant) and scored 0.50 on a new blind draw. calibration F1 is 0.97, which mostly measures fit.

what changed: a new "no link to this defendant" category, broader patterns for the other seven, and two kinds of filter. a denied or inadequate disclosure no longer counts as a disclosure, and a sentence that states a rule about investors counts for neither side.

**so: it finds about half of the defense facts, and about half of what it flags is right.** it is a prompt to look, not a list to rely on. the app says so next to the list.

three things to know when reading these numbers:
- **one change came after the freeze.** the new counter rules added two false alarms to the issue spotting holdout (F1 0.61 to 0.57). `app/fusion.py` was then changed so a sentence that states a rule of law counts as evidence for neither side, which brought it to 0.59. that fix was prompted by a holdout result, so the issue spotting holdout is no longer fully untouched. it did not change any defense, authority, matters or stress score.
- **4 calibration labels were corrected after seeing the engine's output** (each has a `note`). that flatters the calibration F1. no blind label was changed.
- **12 blind matters were drawn and 9 kept.** 3 were dropped after reading them and before running anything, because the passage was about limitations periods, filing rules or trial procedure and not about intent.

## results, first release of 2 January 2027

these are dated results on 142 opinions. the splits have moved since, as described above.

old = commit cb3b732, scored by the same code.

| track | split | n | metric | old | new |
| --- | --- | --- | --- | --- | --- |
| authority | holdout | 540 | cited case in top 10 | 54% | **85%** |
| | | | cited case ranked first | 17% | **41%** |
| | | | MRR@10 | 0.27 | **0.56** |
| matters | holdout | 14 | criteria passed | 74% | **90%** |
| | | | all criteria passed | 2/14 | **6/14** |
| | blind | 12 | criteria passed | 78% | **89%** |
| | | | all criteria passed | 3/12 | **6/12** |
| issue spotting | holdout | 109 | F1 | 0.57 | 0.61 |
| | blind | 110 | F1 | 0.48 | 0.52 |
| | | | false alarms | 10% | 11% |
| stress | holdout | 55 | passed | 82% | 85% |
| | blind | 34 | passed | 85% | 88% |
| claims | | 6 | passed | 6/6 | 6/6 |

head to head on the 26 held-out matters: new wins 15, ties 10, loses 1. on the 540 authority questions: new ranks the cited case higher 330 times, ties 140, loses 70.

calibration, for comparison: authority top-10 87%, matters 97% of criteria, issue spotting F1 0.93.

### read the matters score with care

an engine that says nothing at all passes every trap and every quote check, which is 50-52% of the criteria. so the honest number is how much it **finds** (signals, defense facts and factors):

| | old | new |
| --- | --- | --- |
| holdout | 18/39 (46%) | **33/39 (85%)** |
| blind | 14/30 (47%) | **21/30 (70%)** |
| blind, without the 3 overlapping matters | 8/19 (42%) | **12/19 (63%)** |

by kind, on blind matters:

| | old | new |
| --- | --- | --- |
| signals | 3/8 | 4/8 |
| defense facts | 0/3 | **0/3** |
| factors | 11/19 | 17/19 |
| authority | 9/12 | 11/12 |

**the weak spots at that point were signals and defense facts.** defense facts went from 0/5 to 5/5 on the holdout the labeler had read and stayed at 0/3 on the blind set, which means that fix has not been shown to generalize. signals in full fact patterns are found about half the time, and only 1 of 4 once the overlapping matters are taken out. most of the gain on matters comes from factors and authority.

## what changed in the engine because of this

| problem the eval exposed | change | effect |
| --- | --- | --- |
| a fact pattern was compared to 6 annotated excerpts and never to the 142 full opinions | `analyze` now ranks all opinions, and gives starting case law for each signal | new "Opinions on point" list |
| passage search ranked by tag overlap and raw word counts | `app/retrieval.py`: bm25 over stems, word pairs and legal concepts | most of the authority gain |
| an opinion's own words are often far from how courts use it | a second index of the sentences that cite each opinion | top-10 82% → 87% on calibration |
| defense facts never surfaced (0 of 11) | six defense lists rewritten, and a new "source is weak or disavowed" signal for confidential-witness attacks | 5/5 holdout, 0/3 blind |
| factors matched exact keywords ("sold shares" but not "sold stock") | patterns next to keywords in `data/taxonomy.json` | 14/24 → 23/24 holdout, 11/19 → 17/19 blind |
| a pension fund or the company selling stock looked like insider selling | the seller has to be an insider | wrong-seller tests 0/2 → 2/2 |
| every passage was tagged at startup | tags are computed when a passage is shown | cold start 71 s → 3.5 s |
| search scored every passage | inverted index | 0.72 s → 0.03 s |

weights were picked on calibration only. the tag-overlap score turned out to add almost nothing to ranking, so its share went from 60% to 10%.

## limits

- issue spotting and matters were labeled by one labeler, Claude, not an attorney. a securities litigator should relabel at least the matters
- 35 held-out matters and 6-9 defense facts per split are small. one item moves a number a lot
- authority gold is what the court cited, not the only good answer, so 85% understates useful results and never measures whether a case is still good law
- courts choose what to recount. a real complaint is longer and messier than these fact patterns
- appellate opinions from two circuits only
- `tests/test_evals.py` holds the holdout and blind scores as floors in CI. once anyone tunes on a holdout item it has to move to calibration
