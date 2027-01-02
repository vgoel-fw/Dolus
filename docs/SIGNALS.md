# intent signals

the factor taxonomy says *what kind* of allegation is there (insider sales, CWs, GAAP). intent signals look for the *patterns courts point to when they infer state of mind*: ostrich behavior, ignored red flags, suspicious timing, concealment, and so on. each one comes back with the exact sentences that triggered it.

## architecture

```
text
 ├─ sentence split (exact offsets, case names like "v." and "Inc." kept together)
 │
 ├─ perception (neural slot)      app/encoder.py
 │    every sentence → vector, compared to 2–6 example phrasings per signal
 │    → best sentence + similarity per signal
 │
 ├─ reasoning (symbolic)          app/signals.py + data/scienter_signals.json
 │    roles   each signal has named roles, e.g. conscious_avoidance = red_flag + avoidance
 │    rule    all roles have to show up within N sentences, not negated, not pleading boilerplate
 │    time    dates and "two weeks before" are pulled into a timeline; trade → disclosure
 │            gaps, plan change → trade gaps, departure ↔ disclosure gaps are computed in days
 │    counter pre-planned trading, consistent prior sales, kept shares, self-reporting,
 │            disclosed risk, innocent explanation
 │
 └─ fusion                        app/fusion.py
      status      rules decide: supported (all roles) / partial (core roles) / semantic_only
      semantic    the encoder can only propose a signal when no rule fired, the sentence is
                  not already explained by a rule or a counter-signal, and that signal is the
                  sentence's best match. always marked needs review
      confidence  .65 × rule coverage + .35 × similarity. ranking only, not a probability
      statute     the selected claim reorders signals (e.g. criminal weights conscious
                  avoidance up) and flags claims where scienter isn't an element
      opposing    counter-signals are listed next to the signal, not subtracted, since the
                  court weighs competing inferences together (Tellabs)
```

why split it this way: rules are auditable and give exact quotes, but they miss paraphrases. similarity catches paraphrases but can't tell "he ignored the warning" from "there's no allegation he ignored the warning". so rules own the yes/no and the encoder only ranks or raises a hand.

### the encoder

default is `local-concepts`: stems, a small legal concept lexicon (avoid, warn, sell, disclose, hide, leave...) and bigrams as exact sparse features. it runs offline with no dependencies, and it is **not a neural network**. it fills the neural slot. to use a real sentence model:

```bash
pip install sentence-transformers
```

```bash
DOLUS_ENCODER=sbert:all-MiniLM-L6-v2 python3 -m app.server
```

the model downloads once. if it can't load, dolus falls back to the local encoder. the semantic-only cutoff is per encoder (`threshold`), so recheck it with `scripts/evaluate_signals.py` after switching.

## signals

| id | what it looks for | needs |
| --- | --- | --- |
| `conscious_avoidance` | ostrich / willful blindness / deliberate ignorance | warning + avoidance act within 2 sentences |
| `red_flags_disregarded` | warnings with no follow-up (recklessness) | warning + disregard |
| `contrary_internal_information` | internal reports said the opposite of public statements | internal source + public statement |
| `statements_despite_warnings` | reassurance after being warned | "even after", "despite being told"... |
| `suspicious_trading_timing` | insider sales before bad news | trade + disclosure + proximity, or dated gap ≤ 120 days |
| `trading_plan_timing` | 10b5-1 plan adopted or changed near bad news | plan + change + proximity |
| `departure_timing` | officer leaves around the disclosure | departure + officer + disclosure + proximity |
| `gatekeeper_exit` | auditor resigns, withdraws opinion, material weakness | gatekeeper + exit |
| `concealment` | deleted records, side letters, "don't put it in writing" | one act |
| `concrete_personal_motive` | personal benefit tied to the fraud | incentive + link; generic "keep the stock price high" is flagged |
| `quarter_end_manipulation` | channel stuffing, pull-ins, bill-and-hold | act + period |
| `certification_with_red_flags` | SOX 302/906 signed with warnings around | certification + warning |

## claims

`10b`, `10b5_insider`, `11`, `12a2`, `14a`, `17a`, `20a`, `9`, `16b`, `sox304`, `criminal`. each has the mental-state standard, a circuit note where there is one, and authorities. for §§ 11, 12(a)(2), 14(a), 16(b) and SOX 304 every signal carries a note that scienter isn't an element.

## editing rules

everything lives in `data/scienter_signals.json`. patterns are regex fragments wrapped in word boundaries. `validate_rules` rejects unknown roles, bad regex, and statutes that emphasize signals that don't exist. after changing rules run:

```bash
python3 scripts/evaluate_signals.py
```

```bash
python3 -m unittest tests.test_signals
```

## API

`POST /api/signals {text, statute?, circuit?}` returns `{signals, timeline, counter_signals, statute, encoder, threshold, method, warnings}`. `/api/analyze` and `/api/compare` include the same thing under `intent`. passages carry `structure.intent_signals` (rules only) and a `semantic_score`.

CLI, rules only:

```bash
python3 scripts/signals.py facts.txt --statute 10b --circuit 2
```

## evaluation

```bash
python3 scripts/evaluate_signals.py
```

### how the eval is built

`data/signal_eval_real.json` holds 370 labeled sentences from 102 real CourtListener opinions, 50 of them positive. every item stores its character offsets and the opinion's sha256, and the evaluator refuses to run unless the text equals `opinion[start:end]` of the checksummed opinion.

**what counts as positive.** a sentence is positive for a signal only if it states an alleged or found fact about these parties that matches the signal (a sale, a warning, a concealment act, a resignation). negative: a statement of law, a description of another case, a hypothetical, "the court says it was not pleaded", and misstatements themselves (a falsified number is the lie, not concealment, unless the sentence says it was done to hide something). every sentence has a set of expected signal ids, usually empty.

**who labeled.** one labeler, Claude, not an attorney. nobody checked the labels.

**three sets, picked differently:**

| set | sentences | from | how the sentences were picked | was the labeler shown the detector's output? |
| --- | --- | --- | --- | --- |
| dev | 81 | Zucco, Daou, Novak | sentences of 40-600 chars that either triggered the detector or matched a keyword regex (sold, resign, warn, ignored, internal report...), shuffled with a fixed seed, first ones taken | yes |
| test | 109 | Nguyen, Prodanova, plus South Ferry, Silicon Graphics, Metzler, Kalnit | same recipe as dev, the last four picked with seed 11 | yes |
| test_b | 180 | 93 opinions harvested later | 30 random sentences with no keyword (one per opinion), 80 keyword sentences (max 2 per opinion), 70 "targeted" sentences from a narrow regex for sales, warnings, internal reports, resignations and concealment (max 2 per opinion). seeds 2027 and 99 | **no**, labeled blind |

dev is the only set the rules were tuned on (including the choice of the semantic cutoff). test and test_b were never used to change a rule.

**scoring.** each sentence is run through the detector on its own. the detector's signal ids (any status, including semantic-only) are compared with the expected ids. precision and recall are micro-averaged over all (sentence, signal) pairs. a false alarm is a sentence with no expected signal where the detector returned anything; the false alarm rate is over those sentences. "rules only" leaves out semantic-only matches.

### results

| set | n / positives | precision | recall | F1 | false alarms |
| --- | --- | --- | --- | --- | --- |
| dev | 81 / 9 | 0.91 | 1.00 | 0.95 | 1% |
| test | 109 / 17 | 0.55 | 0.33 | 0.41 | 5% |
| test_b (blind) | 180 / 24 | 0.36 | 0.20 | 0.26 | 5% |

history: before any real-data tuning, the first test opinions scored F1 0.43 with 22% false alarms. tuning on dev fixed legal-standard false alarms (0.83 F1 on those), but new opinions phrase insider sales differently and F1 fell to 0.41; test_b, sampled more neutrally and labeled blind, came in lower still.

**what test_b shows.** 11 of its 19 misses are insider sales stated on their own ("Murphy sold approximately 61,000 shares..."), with no disclosure in the same or the next sentence. the timing signal needs a trade plus a disclosure close in time, but the labels count any alleged insider sale. the other misses are concealment and contrary-internal-information sentences phrased in ways the rules don't list. the false alarms are mostly courts quoting "channel stuffing" or "recklessly disregarded" from another case.

next step: move test_b to dev, add a "partial" status for a lone insider sale and the missing phrasings, then sample a fresh test_c blind. CI holds frozen floors for test and test_b so nothing gets worse.

## limits

- one labeler (not an attorney review), and only 6 held-out positives, so one sentence moves recall by ~17 points. read the counts, not just the ratios
- the test sentences were seen while labeling, though no rule was changed based on them
- sentence level only, so patterns spread across sentences are undercounted
- more filings would help most. CourtListener's API needs a free token (`COURTLISTENER_TOKEN`, see `scripts/acquire.py`); with one, new opinions can be added to `data/flp_opinions.json` and labeled into the test split
- patterns are english and US-style dates only
- timing windows (120 days for trades and departures, 90 for plan changes) are research defaults, not legal thresholds
- authorities are framework pointers, check current treatment before citing
- nothing here says scienter is or isn't adequately pleaded
