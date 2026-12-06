"""Trainable pair matching with supplier-held-out evaluation and rule baselines."""

import csv
import io
import json
import re
from decimal import Decimal, InvalidOperation
from difflib import SequenceMatcher
from hashlib import sha256
from importlib.metadata import version as package_version
from pathlib import Path

import joblib
import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import confusion_matrix, precision_recall_fscore_support
from sklearn.model_selection import GroupShuffleSplit
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

FEATURE_VERSION = 2
PAIR_FIELDS = [
    "invoice_sku",
    "order_sku",
    "invoice_supplier",
    "order_supplier",
    "invoice_quantity",
    "order_quantity",
    "invoice_unit",
    "order_unit",
    "invoice_unit_price",
    "order_unit_price",
]


def numeric(value):
    try:
        number = Decimal(str(value))
        return number if number.is_finite() else None
    except (InvalidOperation, ValueError):
        return None


def structured_features(row):
    from .policy import ReconciliationPolicy

    result = []
    for left, right in [
        ("invoice_sku", "order_sku"),
        ("invoice_supplier", "order_supplier"),
        ("invoice_unit", "order_unit"),
    ]:
        a, b = (
            str(row.get(left) or "").strip().casefold(),
            str(row.get(right) or "").strip().casefold(),
        )
        if left == "invoice_unit":
            a, b = ReconciliationPolicy().unit(a), ReconciliationPolicy().unit(b)
        result.extend([float(bool(a and b and a == b)), float(bool(a and b))])
    for left, right in [
        ("invoice_quantity", "order_quantity"),
        ("invoice_unit_price", "order_unit_price"),
    ]:
        a, b = numeric(row.get(left)), numeric(row.get(right))
        known = a is not None and b is not None and a >= 0 and b >= 0
        # Money/quantity comparisons are Decimal; only the dimensionless ML feature becomes float.
        ratio = float(min(a, b) / max(a, b)) if known and max(a, b) > 0 else 0
        result.extend([ratio, float(known)])
    return result


def related_groups(rows):
    suppliers = {r["supplier"] for r in rows}
    parent = {x: x for x in suppliers}

    def root(x):
        while parent[x] != x:
            x = parent[x]
        return x

    seen = {}
    for row in rows:
        pair = tuple(
            sorted(
                (
                    " ".join(row["invoice_description"].casefold().split()),
                    " ".join(row["order_description"].casefold().split()),
                )
            )
        )
        keys = [("supplier", row["supplier"].strip().casefold()), ("pair", pair)] + [
            (key, row[key].strip().casefold())
            for key in ("template_id", "document_group")
            if row.get(key)
        ]
        for key in keys:
            if key in seen:
                a, b = root(row["supplier"]), root(seen[key])
                parent[a] = b
            else:
                seen[key] = row["supplier"]
    return [root(row["supplier"]) for row in rows]


def isolation_keys(row):
    def normalize(value):
        return " ".join(str(value).casefold().split())

    pair = sorted(
        [normalize(row["invoice_description"]), normalize(row["order_description"])]
    )
    values = [("supplier", normalize(row["supplier"])), ("pair", pair)]
    values += [
        (key, normalize(row[key]))
        for key in ("template_id", "document_group")
        if row.get(key)
    ]
    return {
        sha256(json.dumps(value, ensure_ascii=False).encode("utf-8")).hexdigest()
        for value in values
    }


def tokens(text):
    return set(re.findall(r"[a-z0-9]+", text.casefold()))


def features(rows, vectorizer):
    left = vectorizer.transform([r["invoice_description"] for r in rows])
    right = vectorizer.transform([r["order_description"] for r in rows])
    cosine = np.asarray(left.multiply(right).sum(axis=1)).ravel()
    values = []
    for row, similarity in zip(rows, cosine):
        a, b = (
            row["invoice_description"].casefold(),
            row["order_description"].casefold(),
        )
        ta, tb = tokens(a), tokens(b)
        na, nb = set(re.findall(r"\d+", a)), set(re.findall(r"\d+", b))
        values.append(
            [
                similarity,
                len(ta & tb) / max(1, len(ta | tb)),
                SequenceMatcher(None, a, b).ratio(),
                float(a == b),
                float(bool(na and nb and na != nb)),
                min(len(a), len(b)) / max(1, len(a), len(b)),
            ]
            + structured_features(row)
        )
    return np.array(values)


def baseline(row):
    return (
        len(tokens(row["invoice_description"]) & tokens(row["order_description"]))
        / max(
            1,
            len(tokens(row["invoice_description"]) | tokens(row["order_description"])),
        )
        >= 0.5
    )


def metrics(y, pred):
    precision, recall, f1, _ = precision_recall_fscore_support(
        y, pred, average="binary", zero_division=0
    )
    return {
        "precision": float(precision),
        "recall": float(recall),
        "f1": float(f1),
        "confusion_matrix": confusion_matrix(y, pred, labels=[0, 1]).tolist(),
    }


def train(dataset, output):
    raw = Path(dataset).read_bytes()
    rows = list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))))
    required = {"supplier", "invoice_description", "order_description", "label"}
    if not rows or not required.issubset(rows[0]):
        raise ValueError(
            "CSV requires supplier, invoice_description, order_description, label"
        )
    if any(r["label"] not in {"0", "1"} for r in rows):
        raise ValueError("Labels must be 0 or 1")
    if len({r["supplier"] for r in rows}) < 3:
        raise ValueError("At least three supplier groups are required")
    groups = related_groups(rows)
    if len(set(groups)) < 3:
        raise ValueError(
            "At least three independent supplier/template/document groups are required"
        )
    train_idx, test_idx = next(
        GroupShuffleSplit(n_splits=1, test_size=0.34, random_state=42).split(
            rows, groups=groups
        )
    )
    training = [rows[i] for i in train_idx]
    testing = [rows[i] for i in test_idx]
    y = np.array([int(r["label"]) for r in training])
    yt = np.array([int(r["label"]) for r in testing])
    if len(set(y)) < 2 or len(set(yt)) < 2:
        raise ValueError("Both labels must occur in the training and held-out groups")
    vectorizer = TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 4), min_df=1)
    vectorizer.fit(
        [r[k] for r in training for k in ("invoice_description", "order_description")]
    )
    model = Pipeline(
        [
            ("scale", StandardScaler()),
            (
                "classifier",
                LogisticRegression(
                    class_weight="balanced", random_state=42, max_iter=1000
                ),
            ),
        ]
    )
    model.fit(features(training, vectorizer), y)
    probabilities = model.predict_proba(features(testing, vectorizer))[:, 1]
    predictions = (probabilities >= 0.5).astype(int)
    report = {
        "dataset_sha256": sha256(raw).hexdigest(),
        "feature_version": FEATURE_VERSION,
        "train_suppliers": sorted({r["supplier"] for r in training}),
        "test_suppliers": sorted({r["supplier"] for r in testing}),
        "training_pairs": len(training),
        "sklearn_version": package_version("scikit-learn"),
        "train_groups": sorted(set(related_groups(rows)[i] for i in train_idx)),
        "test_groups": sorted(set(related_groups(rows)[i] for i in test_idx)),
        "confident_coverage": float(
            np.mean((probabilities <= 0.1) | (probabilities >= 0.9))
        ),
        "abstention_coverage": float(
            np.mean((probabilities > 0.1) & (probabilities < 0.9))
        ),
        "operational_review_coverage": 1.0,
        "test_pairs": len(testing),
        "model": metrics(yt, predictions),
        "token_overlap_baseline": metrics(yt, [baseline(r) for r in testing]),
        "exact_description_baseline": metrics(
            yt,
            [
                r["invoice_description"].casefold() == r["order_description"].casefold()
                for r in testing
            ],
        ),
        "errors": [
            {**r, "score": float(p)}
            for r, p, pred in zip(testing, probabilities, predictions)
            if pred != int(r["label"])
        ],
        "notice": "Small seed dataset: benchmark of pipeline operation, not production accuracy. Scores are uncalibrated.",
    }
    target = Path(output)
    target.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(
        {
            "model": model,
            "vectorizer": vectorizer,
            "version": FEATURE_VERSION,
            "dataset_sha256": sha256(raw).hexdigest(),
            "metadata": {
                "isolation_keys": sorted(
                    {key for row in training for key in isolation_keys(row)}
                ),
                **{
                    k: report[k]
                    for k in (
                        "train_suppliers",
                        "test_suppliers",
                        "train_groups",
                        "test_groups",
                        "sklearn_version",
                    )
                },
            },
        },
        target,
    )
    target.with_suffix(".metrics.json").write_text(json.dumps(report, indent=2))
    target.with_suffix(".card.md").write_text(
        f"# Invoice-line matching model\n\nFeature version: {FEATURE_VERSION}\nDataset SHA-256: {report['dataset_sha256']}\nTraining pairs: {len(training)}; held-out pairs: {len(testing)}.\n\nSupplier/template/duplicate-related groups remain in one split. TF-IDF is fitted only on training descriptions. Features include identifier/supplier/unit agreement, quantity/price compatibility and description similarity, with missingness indicators.\n\nHeld-out precision: {report['model']['precision']:.4f}; recall: {report['model']['recall']:.4f}; F1: {report['model']['f1']:.4f}. Uncalibrated abstention coverage (0.1–0.9 scores): {report['abstention_coverage']:.4f}. Every operational match is still reviewed.\n\nThe seed corpus is synthetic and sparse. It does not establish catalog, layout, language, supplier, or hardware generalization. Do not promote without independent representative evaluation and error review. No automatic training or promotion occurs. Model and dataset licenses must be checked for contributed corpora. See metrics JSON for all errors.\n"
    )
    return report


def evaluate(dataset, model_path):
    artifact = joblib.load(model_path)
    if artifact.get("version") != FEATURE_VERSION:
        raise ValueError("Unsupported matching feature version")
    raw = Path(dataset).read_bytes()
    rows = list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))))
    if not rows or any(
        not {"supplier", "invoice_description", "order_description", "label"}.issubset(
            row
        )
        or row["label"] not in {"0", "1"}
        for row in rows
    ):
        raise ValueError(
            "Evaluation requires reviewed supplier, description-pair and binary-label fields"
        )
    training = set(artifact["metadata"]["train_suppliers"])
    training_keys = set(artifact["metadata"].get("isolation_keys", []))
    groups = related_groups(rows)
    contaminated = {
        group
        for row, group in zip(rows, groups)
        if row["supplier"] in training or isolation_keys(row) & training_keys
    }
    heldout = [row for row, group in zip(rows, groups) if group not in contaminated]
    if not heldout:
        raise ValueError("No held-out supplier rows remain for independent evaluation")
    if {row["label"] for row in heldout} != {"0", "1"}:
        raise ValueError(
            "Independent evaluation requires both positive and negative held-out examples"
        )
    probabilities = artifact["model"].predict_proba(
        features(heldout, artifact["vectorizer"])
    )[:, 1]
    labels = [int(r["label"]) for r in heldout]
    return {
        "model_sha256": sha256(Path(model_path).read_bytes()).hexdigest(),
        "dataset_sha256": sha256(raw).hexdigest(),
        "feature_version": FEATURE_VERSION,
        "leakage_protection_complete": bool(training_keys),
        "excluded_related_rows": len(rows) - len(heldout),
        "evaluation_notice": "Supplier, duplicate-pair, template and document-group overlaps excluded"
        if training_keys
        else "Legacy artifact lacks isolation keys. Retrain before using this evaluation for promotion.",
        "heldout_suppliers": sorted({r["supplier"] for r in heldout}),
        "excluded_training_suppliers": sorted(training),
        "pairs": len(heldout),
        "model": metrics(labels, (probabilities >= 0.5).astype(int)),
        "token_overlap_baseline": metrics(labels, [baseline(row) for row in heldout]),
        "exact_description_baseline": metrics(
            labels,
            [
                row["invoice_description"].casefold()
                == row["order_description"].casefold()
                for row in heldout
            ],
        ),
        "abstention_coverage": float(
            np.mean((probabilities > 0.1) & (probabilities < 0.9))
        ),
        "operational_review_coverage": 1.0,
        "human_error_review_required": True,
        "errors": [
            {**r, "score": float(score)}
            for r, score in zip(heldout, probabilities)
            if (score >= 0.5) != bool(int(r["label"]))
        ],
    }


class Matcher:
    def __init__(self, path):
        # Joblib files execute Python on load. Only load a locally trained, trusted artifact.
        self.artifact = joblib.load(path)
        if self.artifact.get("version") != FEATURE_VERSION:
            raise ValueError("Unsupported matching feature version")
        self.version = self.artifact["dataset_sha256"]

    def score(self, left, right, context=None):
        rows = [
            {"invoice_description": left, "order_description": right, **(context or {})}
        ]
        return float(
            self.artifact["model"].predict_proba(
                features(rows, self.artifact["vectorizer"])
            )[0, 1]
        )

    def candidates(self, invoice, orders):
        result = []
        budget = 4096
        mapped = {m["invoice_line"] for m in invoice.get("mappings", [])}
        for i, line in enumerate(invoice["data"]["lines"]):
            if i in mapped:
                continue
            exact = any(
                bool(line["sku"]) and item["sku"] == line["sku"]
                for d in orders
                for item in d["data"]["lines"]
            )
            if exact:
                continue
            options = []
            for doc in orders:
                for j, candidate in enumerate(doc["data"]["lines"]):
                    if budget <= 0:
                        return result
                    budget -= 1
                    context = {
                        f"{prefix}_{key}": record.get(key, "")
                        for prefix, record in [("invoice", line), ("order", candidate)]
                        for key in ["sku", "quantity", "unit", "unit_price"]
                    }
                    context.update(
                        invoice_supplier=invoice["data"]["supplier"],
                        order_supplier=doc["data"]["supplier"],
                    )
                    score = self.score(
                        line["description"], candidate["description"], context
                    )
                    if score >= 0.5:
                        options.append(
                            {
                                "invoice_line": i,
                                "order_document": doc["id"],
                                "order_line": j,
                                "invoice_description": line["description"],
                                "order_description": candidate["description"],
                                "invoice_sku": line["sku"],
                                "order_sku": candidate["sku"],
                                "score": score,
                                "model_version": self.version,
                                "page": candidate["page"],
                                "features": context,
                            }
                        )
            result.extend(sorted(options, key=lambda r: r["score"], reverse=True)[:3])
        return result


def _candidate_process(pipe, path, invoice, orders):
    try:
        pipe.send({"proposals": Matcher(path).candidates(invoice, orders)})
    except BaseException as exc:
        pipe.send({"error": str(exc)})
    finally:
        pipe.close()


def isolated_candidates(path, invoice, orders, timeout=60, cancelled=lambda: False):
    """Bound CPU-heavy pair featurization in a disposable worker process."""
    import multiprocessing as mp
    import time

    from .inference import Cancelled

    context = mp.get_context("spawn")
    parent, child = context.Pipe(duplex=False)
    process = context.Process(
        target=_candidate_process, args=(child, str(path), invoice, orders), daemon=True
    )
    try:
        process.start()
    except BaseException:
        parent.close()
        child.close()
        raise
    child.close()
    try:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if cancelled():
                raise Cancelled("Matching cancelled")
            if parent.poll(0.1):
                result = parent.recv()
                if "error" in result:
                    raise RuntimeError(result["error"])
                return result["proposals"]
            if not process.is_alive():
                raise RuntimeError("Matching process exited without a result")
        raise TimeoutError("Matching exceeded its CPU time budget")
    finally:
        process.join(timeout=1)
        if process.is_alive():
            process.terminate()
        process.join(timeout=3)
        if process.is_alive():
            process.kill()
            process.join(timeout=2)
        parent.close()
