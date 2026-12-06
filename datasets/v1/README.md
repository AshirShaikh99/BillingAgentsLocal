# Dataset v1

`matches.csv`: 48 manually authored synthetic positive/negative description pairs across 6 fictitious suppliers. Balanced labels within each supplier. Labels reflect intended product identity, not guaranteed semantic equivalence in a real catalog. It deliberately includes quantity/model/color/material confusions and synonyms.

`cases.json`: 7 synthetic reconciliation scenarios: missing two item deliveries, fully matched, partial delivery, missing order/delivery, incorrect invoice total, price mismatch, and mixed currencies. These measure deterministic correctness; they do not measure OCR or generalization to unseen layouts.

The deterministic split uses `GroupShuffleSplit(random_state=42, test_size=.34)`. Suppliers Atlas, Cedar, and Summit are held out; Evergreen, Harbor, and Northstar are training groups. Character vectorization and scaling fit only on training data. The seed matcher obtains F1 0.88 on 24 held-out pairs in this checkout. Errors include a black/cyan toner false positive, a coffee-unit synonym false negative, and a keyboard/mouse false positive. These are concrete reasons to require human matching decisions and expand the corpus.

Before making performance claims, collect consented/de-identified reviewed records; annotate identity, ambiguous cases, exact page references, totals/quantities/currencies, layout IDs, supplier IDs, and extraction gold; split by supplier and layout; retain difficult negatives; publish version hashes, metrics and errors. Avoid letting an LLM-generated label become its own evaluation ground truth.

Seed data is released under the repository's MIT license.

Feature version 2 adds missingness-aware identifier/supplier/unit agreement and quantity/price similarity. The seed rows do not contain all these fields; their generalization is unmeasured. Dataset preparation rejects contradictory reviewed labels and removes duplicate rows. Splitting unions supplier groups connected by a shared template/document group or duplicate description pair. The vectorizer and classifier only fit on the training groups.

Abstention coverage is the fraction of scores strictly between 0.1 and 0.9. These thresholds are uncalibrated experimental reporting thresholds. Operational review coverage remains 100%; no classifier score silently confirms a financial match. `scripts/evaluate_matcher.py` excludes trained suppliers; `scripts/promote_matcher.py` requires a matching artifact hash, evaluation count/quality thresholds and explicit human error-review acknowledgement.
