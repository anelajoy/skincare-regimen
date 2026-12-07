# Skincare Regimen Recommender

A prescription-aware skincare recommender that recommends a safe daily cleanser, moisturizer and sunscreen and flags likely allergen ingredients from products you tolerated vs. reacted to.

Not medical advice.

**Safety rule:** allergens and prescription conflicts are decided in code only. The LLM only reads the user's description and rewords reason codes into plain language (display only, checked in code, with the original code shown beside it). It never chooses ingredients or makes a safety decision.

## Setup

Run these from the project folder. They need Python 3.12.

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

The LLM that reads free-text descriptions needs an Anthropic API key. Copy `.env.example` to `.env` and put the key in it. `.env` is not committed. Everything else (the rules, the regimen, the product questions) works without a key.

```bash
cp .env.example .env
```

## Run the app

```bash
.venv/bin/streamlit run app.py
```

Streamlit does not reload changed Python modules while it runs. After editing code, stop it (Ctrl+C) and start it again.

Products people add by pasting an ingredient list are saved in `data/user_added.csv`. Prescriptions the rules do not cover yet are logged in `data/unknown_prescriptions.csv`. Neither file is committed.

## Run the tests

```bash
.venv/bin/python -m pytest -q
```

## Experiments

Each writes its results to `results/`.

```bash
.venv/bin/python experiments/run_safety_evaluation.py                 # full run, 10 to 15 minutes
.venv/bin/python experiments/run_safety_evaluation.py --quick         # about 10 profiles per type
.venv/bin/python experiments/run_inference_experiment.py              # allergen inference on synthetic users
.venv/bin/python experiments/run_inference_experiment.py --users 50   # quick test run
.venv/bin/python experiments/inference_intervals.py                   # confidence intervals for the inference results
.venv/bin/python experiments/run_parser_accuracy.py                   # LLM parser accuracy (calls the API)
.venv/bin/python experiments/run_parser_accuracy.py --cases test/parser_cases_holdout.json
.venv/bin/python experiments/unknown_screen_report.py                 # what the unknown-ingredient cutoffs do
```

The results draft is in `docs/Results_Draft.md`. Its `[CHECK]` flags mark places that need your decision.

## Data

- Products come from the Open Beauty Facts export in `data/raw/`, filtered by `regimen/data/ingest.py` into `data/processed/`.
- Curated products are in `data/curated/curated_products.csv`. Merge them into the pool with:

```bash
.venv/bin/python -m regimen.data.merge_curated
```

- The recognized ingredient names come from the EU glossary of common ingredient names (Commission Implementing Decision (EU) 2022/677). The cleaned list is `knowledge/canonical_ingredients.csv`. To rebuild it from the PDF (this one-off step needs `pip install pymupdf`; the app does not):

```bash
.venv/bin/python -m regimen.data.build_canonical path/to/CELEX_32022D0677_EN_TXT.pdf
```

## Rules and knowledge files

Everything the safety rules read is in `knowledge/`:

| File | What it holds |
|---|---|
| `rules.csv` | one row per prescription: side effects, conflicts, risk flags, guidance, source |
| `ingredient_classes.csv` | the conflict classes (retinoids, scrubs, exfoliating acids, drying alcohols, antibiotics, benzoyl peroxide). `position_limit` means the ingredient only counts in the first N positions |
| `allergen_categories.csv` | allergen categories (fragrance, preservatives, botanical extracts) |
| `synonyms.csv` | spelling variants mapped to one standard name |
| `drug_aliases.csv` | brand names mapped to the active ingredient |
| `concerns.csv` | skin concerns mapped to helpful ingredients |
| `canonical_ingredients.csv` | the EU glossary names used as the recognized-name list |

Rows marked `verify` (in the `confidence` column, or as `[VERIFY]` in `rules.csv`) have not been checked against a source. `docs/verify_review.csv` lists them for review.

## Prescription notifications

When someone enters a prescription the rules do not cover, the app logs it. After you add a rule for it, you can notify the people who asked:

```bash
.venv/bin/python -m regimen.data.notify_prescriptions            # dry run: lists who would be emailed
.venv/bin/python -m regimen.data.notify_prescriptions --send     # sends, once per person
```

Sending needs `SMTP_HOST`, `SMTP_USER`, `SMTP_PASSWORD` and `SMTP_FROM` in `.env` (`SMTP_PORT` defaults to 587).

## Folders

- `app.py`: the Streamlit app
- `regimen/safety/`: the pregnancy gate, the filter and the audit
- `regimen/inference/`: the allergen scorer and the discovery helpers
- `regimen/llm/`: the parser that turns a description into a profile
- `regimen/data/`: ingestion, product lookup and the saved-products and notification logs
- `knowledge/`: the rule files above
- `experiments/`, `results/`, `docs/`, `test/`
