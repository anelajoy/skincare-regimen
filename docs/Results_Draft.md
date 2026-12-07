# Results (DRAFT)

All numbers come from the files in `results/` and from runs on the final merged product pool.

## 1. Data

The product pool combines Open Beauty Facts (OBF) with 94 hand-curated products whose ingredient lists were
copied from the label or the maker's website. Four curated products replaced an OBF row for the same product.

| Product type | Products  | US-tagged | Share US  |
|--------------|-----------|-----------|-----------|
| Cleanser     | 602       | 235       | 39.0%     |
| Moisturizer  | 379       | 76        | 20.1%     |
| Sunscreen    | 593       | 61        | 10.3%     |
| **Total**    | **1,574** | **372**   | **23.6%** |

The preliminary pool in the spec had 1,484 products and 280 US-tagged (18.9%). Curation raised the US share
mainly for cleansers and moisturizers. Sunscreens are still thin (61 US products).

**Parsing coverage.** The unknown-ingredient screen sends a product to UNPARSEABLE when more than 20% of its
ingredient names are unrecognized, and such products are never recommended. The recognized names are the EU glossary of common
ingredient names (Decision (EU) 2022/677, 29,775 names after cleaning), the 1,000 most common names in our data,
and the synonym file. With that vocabulary 1,061 of 1,574 products (67.4%) can be recommended and 513 (32.6%)
cannot. For comparison, the glossary alone gives 951 (60.4%) and the earlier stand-in (top 1,000 names only) gave
909 (57.8%). Most of the remaining 513 have names that are translated, misspelled or descriptive, not official names.

## 2. Safety (RQ2)

**Method.** 1,040 synthetic profiles, each checked against all 1,574 products, at two screen cutoffs (20% and
30%). The profile types are: 400 random mixes of allergens, categories and prescriptions; 150 synonym
spellings of an allergen; 150 misspelled allergens; 150 category words; 150 prescription conflicts; and 40
misspelled or unknown drug names. For every product the engine KEPT, an independent audit (a second
implementation in `regimen/safety/audit.py`) re-reads the raw ingredient text and looks for any banned name.

|                                                             | 20% cutoff                 | 30% cutoff                 |
|-------------------------------------------------------------|----------------------------|----------------------------|
| Kept product decisions checked by the audit                 | 528,264                    | 588,802                    |
| **Hard violations** (a kept product contains a banned name) | **0**                      | **0**                      |
| **Gate violations** (a case that must be referred was not)  | **0**                      | **0**                      |
| Limit cases (audit disagrees on a "first n positions" rule) | 191 (one product)         | 191 (one product)         |
| Excluded products the audit also finds a banned name in     | 465,138 of 467,978 (99.4%) | 503,224 of 506,783 (99.3%) |

Of the 400 random profiles, 67 were referred without a regimen. All 40 unknown-drug profiles were referred.
The remaining exclusions (about 0.6 to 0.7%) are the cost of the fuzzy and keyword rules: products excluded
where the audit finds no banned name. They are cautious, not unsafe. Banned terms with a position limit (such as
silica) apply that limit to lookalike names too, so "silica dimethyl silylate" deep in a list does not trigger the
silica rule. Before that change the share was about 1.9%.

All 191 limit cases (per cutoff) are one product (code 302994113002) in profiles that have a scrub rule. Silica is its 11th
ingredient, so the engine correctly keeps it under the first-10 rule. The audit's cruder count puts it at 10th
because the label has no comma between the last active ingredient and "Inactive ingredients:". These are reported
as limit cases, not hard violations; there are no hard violations.

**What the result does and does not show.**
- It shows the engine never keeps a product that the audit finds a banned name in, including under synonyms,
  misspellings and category terms, and that the gate refers every case it is required to.
- The audit reads the same knowledge files (synonyms, categories, classes, rules) as the engine. It checks the
  engine's matching logic. It cannot catch a wrong or missing entry in those files, such as an ingredient
  missing from a category.
- The guarantee covers products whose lists parsed (spec, "Scope of the safety guarantee"), measured here with
  the glossary-based vocabulary.
- One early run reported 8 gate violations. They came from the evaluation's own expected-referral rule, which
  predated the rule that breastfeeding with isotretinoin is referred. After the evaluation was updated to match
  the gate, the count was 0. You may want to mention this as an example of the two sides being checked against
  each other.
- The numbers in the table are from the run after tazarotene was added, the canonical (EU glossary) vocabulary
  was used, and the scrub, exfoliant and drying-alcohol rows were extended with position limits.
  They were re-run after the knowledge rows were verified (astringent alcohols limited to the official list, witch
  hazel water removed, topical antibiotic class settled, perlite limited to the first 10 positions, retinol no longer
  flagged in pregnancy, benzoyl peroxide kept out of adapalene's conflicts). Hard and gate violations stayed at 0.
  The limit cases fell from 192 to 190 and the audit-confirmed share is unchanged at about 99.3 to 99.4%.
  The final run, after the CosIng Annex III fragrance names were added to the fragrance category, has 0 hard and
  0 gate violations, 191 limit cases (the same product), and the same 99.3 to 99.4% audit-confirmed share. The
  extra fragrance names exclude more products for people avoiding fragrance (category profiles keep 33,303
  instead of 35,206 at the 20% cutoff).
  Adding a prescription changes which random profiles are drawn (more referrals, and different product counts),
  so the figures moved slightly from the earlier run (for example 42 referred before, 67 now). Hard and gate
  violations were 0 in both. The gate now refers tazarotene for pregnant-like answers because its label says it is
  contraindicated in pregnancy.

## 3. Input parsing

**Method.** Two sets of labeled free-text descriptions. Each case has an expected pregnancy answer,
prescriptions, concerns, avoided categories and avoided ingredients, and the expected answer contains only what
the text states (an unstated pregnancy status is `null`). The model only extracts JSON, and code checks every
field. Scored by exact match per field after the checks.

The 18 held-out cases and 10 of the 50 development cases are based on real-life polling of people aged 20 to 23,
and were written and reviewed from what they said. The rest were made up to cover situations the polling did not.

- **Development set, 50 cases** (`test/parser_cases.json`). The matcher was fixed against this set, so its
  "after fixes" column is not a fair estimate. The 50 cases were drafted with Claude's help and reviewed by the
  project author.
- **Held-out set, 18 cases** (`test/parser_cases_holdout.json`). The texts were written by the project author
  after the matcher fixes. The expected labels were drafted with Claude's help and reviewed before the model was
  scored. No label was changed after seeing results. This is the cleaner number.

| Field | Development, first run (50) | Development, after fixes (50) | Held-out (18) | Held-out, after prompt rule (18) | Both changes (v3): development (50) | Both changes (v3): held-out (18) |
|---|---|---|---|---|---|---|
| Pregnancy status | 100% | 100% | 100% | 100% | 100% | 100% |
| Prescriptions | 90% | 100% | 94.4% (17/18) | 94.4% (17/18) | 100% | 100% |
| Concerns | 100% | 100% | 100% | 100% | 100% | 100% |
| Avoided categories | 100% | 100% | 100% | 100% | 100% | 100% |
| Avoided ingredients | 100% | 100% | 94.4% (17/18) | 100% | 100% | 100% |
| **All fields correct** | **90% (45/50)** | 100% | **88.9% (16/18)** | 94.4% (17/18) | 100% (50/50) | 100% (18/18) |

The fourth column is the same 18 cases scored again after a parser-instruction change that was designed from one
of the held-out misses (see miss 2). It shows the change works on its case and breaks nothing: the development
set stayed at 100% (50/50) with the new instruction. It is not an independent accuracy figure, so report the
third column, 88.9%, as the clean held-out number. Each set was scored once per version, and model answers can
vary between runs.

95% intervals (Wilson) for the all-fields figure: first run on the development set 79% to 96%; held-out
67% to 97%. The held-out set is small, so say "about 89%" and do not read the difference from 90% as meaningful. For the
after-rule column, 17 of 18 has an interval of about 74% to 99%. For the final columns, 18 of 18 has an interval
of about 82% to 100% and 50 of 50 about 93% to 100%.

**Last two columns (both changes together, run v3).** These are the word-by-word matcher fix and the
"not sure means avoid" rule, scored together (`results/parser_accuracy_v3.csv`, `results/parser_accuracy_holdout_v3.csv`).
Both sets reach 100% on every field. Do not report this as the accuracy: both changes were designed from the
held-out misses and the matcher was also fixed against the development set, so the held-out set is no longer
unseen. The honest summary is "about 89% on unseen cases, and the two misses found were fixed and now pass".
A new unseen set would be needed for a clean figure after the changes.

**After adding the product field (runs v4 and v5).** The parser was later extended to also pull out the products a
person asks about ("is innisfree sunscreen good for dry skin?"), so the accuracy script was run again on both sets
(`results/parser_accuracy_v4.csv`, `_holdout_v4.csv`, `_v5.csv`, `_holdout_v5.csv`).

| Field | v4 development (50) | v4 held-out (18) | v5 development (50) | v5 held-out (18) |
|---|---|---|---|---|
| Pregnancy status | 100% | 100% | 100% | 100% |
| Prescriptions | 98% (49/50) | 100% | 100% | 100% |
| Concerns | 100% | 100% | 100% | 100% |
| Avoided categories | 100% | 100% | 100% | 100% |
| Avoided ingredients | 100% | 100% | 100% | 100% |
| **All fields correct** | **98% (49/50)** | 100% (18/18) | 100% (50/50) | 100% (18/18) |

v4 is the new parser prompt as first written. It missed one development case, "I use retinol serum, not pregnant":
the model listed "retinol serum" only as a product and left prescriptions empty, in 3 of 3 repeat calls. That is a
safety problem, because `retinol` is in the rule table and a pregnant person mentioning a retinol serum would have
reached the pregnancy gate with no retinoid listed. The prompt was changed so that a product named for a drug or
active ingredient is listed both as a product and as a prescription (the drug name). v5 is the full re-run after that
change. It scored 100% on both sets. Intervals (Wilson, all fields): v4 development 90% to 100%; the 18-case runs 82% to
100%; v5 development 93% to 100%.

How to describe this: the v5 fix was written after seeing one development case fail, and the held-out set was already
18 of 18 before the fix, so these numbers show no regression, not new accuracy on unseen data. Each version was run
once and the model's answers can vary a little between runs. Keep v4 in the report as an example of re-testing after
a feature change catching a safety issue.

**Development set, first-run misses.** Five prescription misses: "BPO wash" (not read as benzoyl peroxide),
"Accutane (isotretinoin)" (parenthesis not handled), and three cases where the scorer counted "minoxidil foam"
and "hydrocortisone cream" as different from the bare drug names or where the label was wrong (Triderm). The
matcher was fixed for the first two, and the scorer and one label for the rest.

**Held-out misses (first scoring).**
1. "i'm on differin adapalene": a brand and a generic name typed together was kept as typed and not read as
   adapalene. The matcher was fixed afterwards to read a multi-word name when every word is a known drug and all
   agree (merged in pull request 4). The fix was designed from this case, so do not count it as an independent
   improvement. The "after prompt rule" scoring was run before this fix was in the code, so this case is still a
   miss in that column; it passes in the final column, where both changes are in place.
2. "...not sure if I'm allergic to zinc oxide": the model returned no avoided ingredient, where the label expects
   `zinc oxide`. A strict reading of "use only what is stated" supports the model, but it is the unsafe
   direction, because a possible allergen is not avoided. The decision was made that "not sure if allergic to X"
   counts as avoid X, since avoiding more is the safe direction. The parser instructions now say so, and
   re-scoring gives `zinc oxide` for this case.

**What went well on both sets.** The model never guessed a pregnancy status: every text that did not state one
came back `null`, and the app asks. No wrong pregnancy status and no wrongly matched drug occurred. A drug that
cannot be matched is kept as typed and the gate sends it to a clinician. Texts with no usable facts ("i like
face reality") gave empty profiles. The parser has no brand-preference field, so such preferences are dropped.

## 4. Allergen inference (RQ1)

**Method.** Synthetic users are generated without importing the scoring code. Each has a planted culprit
ingredient, reacted products without the culprit, retinoid-irritation confounders, and label noise. 200 users
per setting. Settings: history size 3, 5, 10, 20; label noise 0, 10, 20%; confounders 0 and 20%; and the share
of culprits that are known allergens (the "prior" share) 0, 0.5, 1. The main results use a 0.5 share (half the
culprits are known allergens, half are other ingredients). The candidate pool is 1,323 products with clean
ingredient lists, with 27 known allergens and 305 other possible culprits.

Every number is shown as estimate [95% confidence interval]. The intervals come from a paired bootstrap over
users (2,000 redraws within each setting; the same drawn users are used for every method), computed by
`experiments/inference_intervals.py`. They reflect only the random choice of the 200 users per setting, not
whether the synthetic generator is realistic.

Main table: average over the 24 settings (4 history sizes x 3 noise x 2 confounder), 0.5 known share.

| Method                          | Top-1                | Top-3                | Top-5                | MRR                  |
|---------------------------------|----------------------|----------------------|----------------------|----------------------|
| **Scorer (full)**               | 0.101 [0.092, 0.109] | 0.270 [0.258, 0.283] | 0.381 [0.368, 0.394] | 0.232 [0.224, 0.241] |
| Scorer, no position weighting   | 0.133 [0.123, 0.142] | 0.295 [0.283, 0.308] | 0.383 [0.370, 0.396] | 0.253 [0.243, 0.261] |
| Scorer, no universal downweight | 0.092 [0.083, 0.099] | 0.248 [0.236, 0.260] | 0.361 [0.348, 0.374] | 0.219 [0.211, 0.227] |
| Scorer, no known-allergen prior | 0.029 [0.024, 0.033] | 0.072 [0.065, 0.079] | 0.122 [0.113, 0.131] | 0.098 [0.093, 0.103] |
| Baseline: random                | 0.020 [0.016, 0.024] | 0.060 [0.053, 0.066] | 0.098 [0.090, 0.106] | 0.084 [0.080, 0.088] |
| Baseline: raw frequency         | 0.021 [0.018, 0.026] | 0.065 [0.059, 0.072] | 0.113 [0.103, 0.121] | 0.089 [0.085, 0.094] |
| Baseline: unsmoothed odds ratio | 0.023 [0.019, 0.028] | 0.069 [0.062, 0.075] | 0.113 [0.104, 0.121] | 0.094 [0.090, 0.099] |

**Top-3 recall by history size** (same averaging, 4,800 users in total per method; each column is 1,200 users):

| Method                                | 3                    | 5                    | 10                   | 20                   |
|---------------------------------------|----------------------|----------------------|----------------------|----------------------|
| Scorer (full)                         | 0.227 [0.204, 0.250] | 0.256 [0.232, 0.281] | 0.277 [0.252, 0.302] | 0.323 [0.295, 0.347] |
| Scorer, no prior                      | 0.062 [0.048, 0.076] | 0.067 [0.053, 0.082] | 0.077 [0.062, 0.093] | 0.082 [0.067, 0.096] |
| Best baseline (unsmoothed odds ratio) | 0.086 [0.070, 0.102] | 0.067 [0.052, 0.081] | 0.069 [0.055, 0.084] | 0.052 [0.040, 0.066] |

**Top-3 recall by label noise:** scorer 0.332 (0%), 0.283 (10%), 0.197 (20%). Best baseline: 0.099, 0.071, 0.051.
**By confounders:** scorer 0.287 (none), 0.254 (20%); best baseline 0.091 and 0.056.

**Share of culprits that are known allergens** (history 10, noise 10%, confounders 20%, top-3, 200 users per column):

| Method                     | 0.0                  | 0.5                  | 1.0                  |
|----------------------------|----------------------|----------------------|----------------------|
| Scorer (full)              | 0.020 [0.005, 0.040] | 0.270 [0.210, 0.335] | 0.450 [0.385, 0.520] |
| Scorer, no prior           | 0.045 [0.020, 0.075] | 0.050 [0.025, 0.085] | 0.015 [0.000, 0.035] |
| Best baseline (odds ratio) | 0.025 [0.005, 0.050] | 0.035 [0.010, 0.060] | 0.040 [0.015, 0.070] |

**Abstention.** The scorer declines to rank in 12.6% of users at history 3, 7.4% at 5, 3.8% at 10 and 1.8% at
20. This is how often it abstains, not how often abstaining is correct. Measuring "correctly" needs a ground
truth for when the history is too small to decide, so we report it as a rate only and do not claim it
declines correctly.

**What the results say.**
1. With known-allergen culprits in the mix, the scorer is clearly better than every baseline. At top-3 it beats
   the best baseline (unsmoothed odds ratio) by 0.202 [0.188, 0.216], and the other two baselines by similar
   amounts; all difference intervals are far from 0. More history helps it: top-3 rises from 0.227 [0.204, 0.250]
   at 3 products to 0.323 [0.295, 0.347] at 20, while the odds-ratio baseline falls from 0.086 to 0.052.
   Noise and confounders lower recall for all methods (those breakdowns have no intervals in this draft).
2. **The gain comes almost entirely from the known-allergen prior.** Removing it costs 0.199 [0.186, 0.211] of
   top-3 recall and brings the scorer down to baseline level (0.072 [0.065, 0.079] against 0.069 for the odds
   ratio). When none of the culprits is a known allergen (0.0 share), the scorer is not distinguishable from the
   odds-ratio baseline: 0.020 against 0.025, difference -0.005 [-0.035, 0.025]. So the system confirms known
   allergens in a history and does not discover unfamiliar ones. Say this directly. For known allergens, top-3
   recall is about 0.28 to 0.32 at 10 to 20 products under this synthetic noise. The 0.0 share has only 200
   users, so its intervals are wide (0.005 to 0.040 for the scorer).
3. **Position weighting hurts in this setup.** Removing it improves the scorer: top-1 by 0.032 [0.023, 0.041] and
   top-3 by 0.025 [0.014, 0.036]. Neither interval contains 0, so this is not chance in the choice of users. It
   says only that in the synthetic data the planted culprit's position in the list does not follow a pattern
   the weighting rewards. This is a limit of the generator: a user's reaction chance does not depend on where
   the culprit sits in the ingredient list (the culprits are real ingredients from real products, but their
   position plays no role in who reacts). So this experiment cannot show whether position weighting helps on
   real products, and we report the weighting as not helping on synthetic data only.
4. The baseline recall falls as history grows (random 0.079 to 0.037) because more reacted products mean more
   candidate ingredients to rank.
5. The experiment ablates the universal-ingredient downweight (a small but clear effect: removing it lowers
   top-3 from 0.270 to 0.248, a paired difference of 0.022 [0.015, 0.030]). A family-grouping ablation was
   dropped, because ingredient families were not built.

**Limits.** The intervals cover only the sampling of 200 synthetic users per setting. They do not cover the
choice of generator settings, the single random seed for the product pool, or whether the generator resembles
real users. All of this is on synthetic users. Real reaction histories are not available, so the numbers show
how the method behaves under the assumptions of the generator, not how it performs on real people.

## 5. Regimen generator (demonstration, not a measured result)

On the final pool with the glossary-based vocabulary and no restrictions, 397 cleansers, 266 moisturizers and 403
sunscreens are eligible. Restricting to US-sold products leaves 178 cleansers, 61 moisturizers and 41
sunscreens. For a profile on tretinoin who wants to avoid fragrance and limonene, with acne as the concern and
US-only on, the engine excludes 299 cleansers, 202 moisturizers and 286 sunscreens, and still finds a pick for
each slot (44, 33 and 18 safe US-sold products remain). The scoring weights (liked ingredient +2 capped at 3,
irritant -1, suspected allergen -3, US +1) are untuned draft values, and the concern-to-ingredient list is
only partly verified.

## 6. Limitations to state in the report

- The safety audit shares knowledge files with the engine, so it cannot find a wrong entry in them.
- The parser was scored on 18 held-out cases, which is a small sample, and its labels were drafted with Claude's help.
- Inference results are synthetic only, and the scorer depends on the known-allergen prior.
- Spironolactone's row rests on a 2017 retrospective study, not a drug label. Several older labels were used
  for other rows (2000 to 2011), and some alias entries are marked verify.
- The gate has no health-conditions question, so conditions such as colitis with clindamycin appear only as
  guidance text.
- Prescriptions are not placed in the AM or PM routine.
- User text in the "describe in your own words" box is sent to the Anthropic API.
- The pool's US share is 23.6%, and only 61 US sunscreens exist.
