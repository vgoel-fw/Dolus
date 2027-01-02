# Dolus — Precedent-analysis indexed for securities fraud

**Dolus** is a research tool for securities litigators. It intakes a fact pattern, decomposes it into a fixed group of scienter factors (insider trading  timing, CW specificity, GAAP magnitude, executive departures), and retrieves similar court-issued opinions for comparisons with citations and outcome statistics based on scienter. It also flags **intent signals**, the patterns courts cite when inferring state of mind (ostrich behavior, ignored red flags, suspicious trading timing, 10b5-1 plan timing, concealment and more), using a neuro-symbolic layer that ties every flag to exact sentences. It's intended for litigators to reason by analogy across precedent rather than receive an automatic verdict from an LLM. Data from CourtListener opinions & Stanford Securities Class Action Clearinghouse.

## Run

No third-party packages, Node installation, build step, or API key required for the local demo.

```sh
python3 -m app.server --port 8765
```

Open http://127.0.0.1:8765. Choose an example, decompose, review the factors, and compare. 

```sh
python3 -m unittest discover -s tests -v
python3 scripts/evaluate.py
python3 -m evals.run
python3 scripts/signals.py some_facts.txt --statute 10b
```

## Implemented

- Corpus with Second/Ninth Circuit framework references and review questions.
- Draft extraction, editable factor statuses/specificity, and exact supporting passages.
- Optional Anthropic extraction, selected in UI.
- Same-circuit-first retrieval with procedural posture and defendant-scope filtering,TF-IDF scoring.
- Comparison grid with source passages, ruling evidence, distinctions, and links for high-fidelity.
- Posture filtering and case-deduplicated outcome metrics.
- SQLite case/evidence graph, narrative vectors, saved matters, and reviewer audit records.
- CourtListener CLI, and Stanford Clearinghouse CSV cross-reference queue.
- JSON and Markdown research exports, responsive interface, text/Markdown uploads, and source inspection.
- Intent signals: 12 scienter patterns, 8 kinds of defense fact, 11 claim profiles (§ 10(b), insider trading / 10b5-1, §§ 11, 12(a)(2), 14(a), 17(a), 20(a), 9, 16(b), SOX 304, criminal). See [docs/SIGNALS.md](docs/SIGNALS.md).
- Opinions on point: every fact pattern is ranked against all 150 full opinions, with starting case law for each signal and what later courts cite each case for.

## Data and present limits

The corpus contains **6 public opinion excerpt records** and **150 full CourtListener opinions**. There are no fictional cases. Review requires checking the original opinion, posture, defendant coverage, ruling, quotation context, and treatment on top.

Reviewed comparisons are empty until a lawyer approves records; the default view shows real cases pending review, which never count toward rates. Appellate opinions are separate from trial-court motion rulings, and cases with settlement/dismissal metadata don't substitutes for a distinct scienter ruling from the backend.

## Optional LLM

Set `ANTHROPIC_API_KEY` and an available `ANTHROPIC_MODEL` in the process environment, then restart. `.env.example` lists settings; the server does not automatically load `.env`. The UI explicitly identifies that LLM extraction sends the fact pattern to Anthropic. The default method performs no external transfer. Credentials are never included in browser responses.

## Project map

| Path | Purpose |
| --- | --- |
| `app/server.py` | Local HTTP API and static frontend |
| `app/engine.py` | Extraction, retrieval, evidence validation, cohorts |
| `app/storage.py` | SQLite persistence, graph, imports, reviews |
| `app/llm.py` | Optional validated LLM extraction |
| `app/signals.py` | Symbolic signal rules, negation, timeline and day gaps |
| `app/encoder.py` | Sentence encoder (local concept-lexicon default, optional sentence-transformers) |
| `app/retrieval.py` | Opinion retrieval: bm25 index plus how later courts cite each case |
| `app/fusion.py` | Neuro-symbolic fusion, statute weighting, counter-signals |
| `web/` | Complete HTML, CSS, JavaScript, favicon |
| `data/` | Taxonomy, real opinion excerpts and full CourtListener opinions, signal rules, eval sets |
| `scripts/` | Acquisition, import, evaluation commands |
| `evals/` | Securities-fraud eval: data, builder, runner, saved results |
| `tests/` | Analytical integrity, security, and data tests |
| `docs/` | Doctrine, data provenance, architecture, production roadmap |
| `CONTRACT.md` | API and schema contract |
| `var/` | Generated local database; ignored by Git |

## Next steps

More lawyer review, full Stanford Clearinghouse & CourtListener data

See [data acquisition](docs/DATA.md), [doctrinal notes](docs/DOCTRINE.md), and [production roadmap](docs/ROADMAP.md). 

## CourtListener cases

All fictional cases, examples and the demo mode are gone. Every record is a real opinion, and the validator rejects `synthetic: true`.

The database holds **150 distinct published opinions** (76 Second Circuit, 74 Ninth Circuit, 1968 to 2026) with 12,317 searchable passages. Nine were picked by hand (Zucco v. Digimarc, In re Daou Systems, Novak v. Kasaks, Nguyen v. Endologix, Prodanova v. H.C. Wainwright, South Ferry v. Killinger, In re Silicon Graphics, Metzler v. Corinthian Colleges, Kalnit v. Eichler). The rest came from `scripts/harvest.py`, which searches CourtListener for published Second and Ninth Circuit opinions on scienter, most-cited first, and keeps only ones that discuss scienter and cite the securities fraud statute or rule at least four times.

Each opinion stores its source URL, retrieval date and a sha256 of the text, and the app refuses to load an opinion whose text no longer matches. The harvester skips an opinion if its text is identical to one already held, if the same case or reporter citation is already held, or if it shares more than 60% of its text with a held opinion (CourtListener often holds the same opinion twice, and amended versions of a case are near copies). Harvested opinions also store a `cite_count`. The app starts in about 4 seconds with the full corpus.

CourtListener's API allows 5 requests a minute and 125 a day. The harvester waits about 13 seconds between requests and saves progress after each one, so you can stop and restart it:

```bash
python3 scripts/harvest.py run --target 100
```

```bash
python3 scripts/harvest.py merge
```

The corpus grew from 94 to 150 distinct opinions over three days at the daily cap. Outside this environment, set `COURTLISTENER_TOKEN` first.

## Neuro-symbolic intent signals

The similarity harness used to compare wording. It now looks for the patterns courts cite when they infer state of mind, and it ties each one to exact sentences.

```
sentence ──► encoder ──► "sounds like" score per signal ─┐
         └─► rule engine: roles, negation, dates ────────┴─► fusion ──► signal + quotes + gaps + counter-evidence
```

- **Encoder (neural slot).** `app/encoder.py` turns each sentence into a vector and compares it with example phrasings of every signal. The default runs offline with no dependencies: word stems plus a legal concept lexicon, so "unloaded" sits near "sold" and "overlooked" near "ignored". It is a stand-in, not a trained network. Set `DOLUS_ENCODER=sbert:all-MiniLM-L6-v2` to use a real sentence-transformers model. If that model can't load, Dolus falls back to the local encoder.
- **Rules (symbolic).** `data/scienter_signals.json` defines 12 signals as named roles. Ostrich behavior, for example, needs a *warning* and an *act of avoidance* within two sentences. Each role is checked for negation, and sentences that state law, describe other cases or reject a theory are filtered out. Timing signals get a dated timeline and a gap in days.
- **Fusion.** Rules decide whether a signal is present. The encoder only ranks, or flags a "semantic match" for a sentence no rule explains, and those always need review. Counter-evidence (a pre-existing 10b5-1 plan, sales consistent with prior trading, kept shares, self-reporting) is listed next to the signal rather than subtracted, since courts weigh competing inferences together.
- **By claim.** 11 claim profiles adjust the read. Criminal and insider-trading claims rank avoidance, concealment and timing higher. For §§ 11, 12(a)(2), 14(a), 16(b) and SOX 304, each signal is marked "scienter is not an element".

### Example

Fact pattern:

> In January 2021 the controller warned the CFO that reserve releases were inflating earnings. The CFO told her he did not want to know and stopped attending the monthly close meetings. On March 3, 2021 the CFO sold 70% of his holdings. The company announced the restatement on April 1, 2021 and the stock fell 40%. Some of the sales were made pursuant to a pre-existing 10b5-1 plan.

What Dolus returns under § 10(b), Ninth Circuit:

| Signal | Status | Why | Score |
| --- | --- | --- | --- |
| Deliberate ignorance (ostrich) | rule satisfied | *warning*: "the controller warned the CFO..." + *avoidance*: "he did not want to know and stopped attending..." within 2 sentences | 88 (rule 100, encoder 66) |
| Suspicious trading timing | rule satisfied | *trade*: "sold 70% of his holdings" on 2021-03-03 → *disclosure*: restatement on 2021-04-01, a **29 day** gap from the parsed dates | 79 (rule 100, encoder 41) |
| Contrary internal information | rule satisfied | the warning reached the CFO, and a public announcement followed | 76 (rule 100, encoder 31) |
| Quarter-end manipulation | partial | "reserve releases were inflating earnings", with no period-end link | 38 |

The trading signal also shows **cuts the other way: pre-planned trading**, quoting the 10b5-1 sentence. Switching the claim to criminal doubles the ostrich signal's rank, matching the conscious-avoidance (Global-Tech) standard. Switching to § 11 keeps the signals but marks scienter as not an element. Rewriting the second sentence as "there is no allegation the CFO declined to review anything" removes the ostrich signal and drops contrary information to partial. The Precedent tab then lists the opinions closest to these facts.

Run it yourself:

```bash
python3 scripts/signals.py facts.txt --statute 10b --circuit 9
```

## Eval: a benchmark for securities-fraud practice

The eval is built around one job, pleading and attacking scienter, and every item comes from a checksummed opinion in the corpus. It takes its structure from LegalBench (separate skills, separate scores), Harvey's LAB (whole matters with pass/fail checklists, and head-to-head comparison as in LAB 2.0) and Crosby's RedlineBench (multi-turn, and a check for one-sided work).

| Track | Items | Question it asks |
| --- | --- | --- |
| Issue spotting | 480 sentences | Does this sentence allege a fact that supports intent? |
| Defense facts | 401 sentences | Does this sentence cut against intent, and not just look like it does? |
| Authority | 942 questions | With the citation hidden, can it find the case the court relied on? The gold answer is the judge's own citation. |
| Matters | 56 fact patterns | Does it catch the theory, the defense facts, the factors and the right case law, and stay quiet on traps? |
| Stress | 185 tests | Deny the allegation, move the dates, change the seller, file an answer. Does the result move the right way? |
| Claims | 6 checks | Does each statute's mental-state rule match what courts say? |

Splits are **calibration** (may be tuned on), **holdout** (never tuned on) and **blind holdout** (never tuned on, and labeled without seeing the engine's output).

### How it scored

Scores on data the rules were never tuned on. One exception: a small fix was made after seeing two false alarms in the 109 holdout sentences for issue spotting ([details](docs/EVAL.md)). "Start" is the engine before this eval existed, its authority scores measured when the corpus had 142 opinions.

| | Held-out data | Start | Now |
| --- | --- | --- | --- |
| Court's cited case in the top 10 | 540 questions | 54% | **84%** |
| Court's cited case ranked first | 540 questions | 17% | **41%** |
| Defense facts found, sentences | 97 blind | 0% | **53%** |
| Defense facts found, fact patterns | 9 blind / 26 holdout | 0 of 6 / 0 of 9 | **2 of 6 / 7 of 9** |
| Issue spotting F1 | 110 blind / 109 holdout | 0.48 / 0.57 | 0.52 / 0.59 |
| Stress tests passed | 34 blind / 55 holdout | 85% / 82% | 88% / 85% |
| Cold start / passage search | | 71 s / 0.72 s | **3.5 s / 0.03 s** |

**Where it is still weak.**
- **Intent signals in full fact patterns:** 2 of 7 on blind matters, 6 of 15 on holdout. This is now the biggest gap.
- **Defense facts:** about half are found, and about half of what it flags is right (precision 48% on blind sentences). Check each quote.
- **Every check passed on a matter:** 2 of 9 blind, 11 of 26 holdout.

Labels for issue spotting and matters are one labeler's, not an attorney's. Full design, results and limits: [docs/EVAL.md](docs/EVAL.md).

```bash
python3 -m evals.run
```

**75 tests pass**, including floors on the held-out scores. None of this establishes that scienter is or isn't adequately pleaded.

## Bug fixes

Things that would have broken later (retired default LLM model, stale seeded DB, `.js` served as text/plain on some Windows setups, port-80 host check, SQLite lock errors, fenced LLM JSON, and more) are fixed and labeled in [docs/BUGS.md](docs/BUGS.md), with regression tests in `tests/test_fixes.py`.
