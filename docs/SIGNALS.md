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

`data/signal_eval_real.json` holds 480 labeled sentences from 137 real CourtListener opinions, 62 of them positive. every item stores its character offsets and the opinion's sha256, and the evaluator refuses to run unless the text equals `opinion[start:end]` of the checksummed opinion.

**what counts as positive.** a sentence is positive for a signal only if it states an alleged or found fact about these parties that matches the signal (a sale, a warning, a concealment act, a resignation). negative: a statement of law, a description of another case, a hypothetical, "the court says it was not pleaded", and sales the sentence itself calls small or innocent. a falsified number is the lie, not concealment, unless the sentence says it was done to hide something. every sentence has a set of expected signal ids, usually empty.

**who labeled.** one labeler, Claude, not an attorney. nobody checked the labels.

**four sets, picked differently:**

| set | sentences | opinions | how the sentences were picked | labeler saw the detector's output? | tuned on? |
| --- | --- | --- | --- | --- | --- |
| dev | 81 | Zucco, Daou, Novak | sentences of 40-600 chars that triggered the detector or matched a keyword regex, shuffled with a fixed seed | yes | yes |
| dev_b | 180 | 93 later-harvested opinions | 30 random, 80 keyword, 70 targeted (sales, warnings, internal reports, resignations, concealment), max 2 per opinion | no | yes, the insider-sale fix was built on it |
| test | 109 | Nguyen, Prodanova, South Ferry, Silicon Graphics, Metzler, Kalnit | same recipe as dev | yes | never |
| test_c | 110 | 35 opinions no other set uses | 20 random, 30 keyword, 60 targeted, max 3 per opinion | no | never |

**scoring.** each sentence is run through the detector on its own. the detector's signal ids (any status, including partial and semantic-only) are compared with the expected ids. precision and recall are micro-averaged over all (sentence, signal) pairs. a false alarm is a sentence with no expected signal where the detector returned anything; the false alarm rate is over those sentences.

### results

| set | n / positives | precision | recall | F1 | false alarms |
| --- | --- | --- | --- | --- | --- |
| dev | 81 / 9 | 0.83 | 1.00 | 0.91 | 3% |
| dev_b (tuned on) | 180 / 24 | 0.83 | 1.00 | 0.91 | 3% |
| test (never tuned) | 109 / 17 | 0.59 | 0.56 | 0.57 | 8% |
| test_c (never tuned, blind) | 110 / 12 | 0.41 | 0.58 | 0.48 | 10% |

**the insider-sale fix.** before it, the same 180 sentences (then held out as test_b) scored F1 0.26: the detector only flagged a sale when a disclosure was nearby, while the labels count any alleged insider sale. the fix adds a `partial` status for an insider sale stated alone (an officer or named person selling shares, with exclusions for plaintiffs, funds and "whether/would have sold"), plus patterns for concealment plans, internal-report phrasing, warnings before a statement and collateral-backed motive, and a filter for sentences that only restate law. the old test set went from F1 0.41 to 0.57 without being looked at while fixing. on fresh blind test_c the result is 0.48, so the fix generalizes, but the gap between 0.91 (tuned) and 0.48 (fresh) shows how much of the tuned score is overfit.

**what test_c still gets wrong.** false alarms are mostly courts discussing a concept ("the court also disregarded the memorandum", "the defendant secretly intended not to perform", "sold only 3,265 shares"). misses are sales stated in a long allegation sentence ("while selling VISX stock") and concealment phrased as "enabled Enron to conceal its debt".

## limits

- one labeler (not an attorney review), and only 6 held-out positives, so one sentence moves recall by ~17 points. read the counts, not just the ratios
- the test sentences were seen while labeling, though no rule was changed based on them
- sentence level only, so patterns spread across sentences are undercounted
- more filings would help most. CourtListener's API needs a free token (`COURTLISTENER_TOKEN`, see `scripts/acquire.py`); with one, new opinions can be added to `data/flp_opinions.json` and labeled into the test split
- patterns are english and US-style dates only
- timing windows (120 days for trades and departures, 90 for plan changes) are research defaults, not legal thresholds
- authorities are framework pointers, check current treatment before citing
- nothing here says scienter is or isn't adequately pleaded
