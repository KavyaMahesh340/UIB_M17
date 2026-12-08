"""Train and evaluate the M17 Manufacturing Process Classifier (TF-IDF + LogisticRegression)."""
from __future__ import annotations

import json
from pathlib import Path
import sys

import joblib
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import StratifiedKFold, cross_val_score
from sklearn.pipeline import FeatureUnion, Pipeline

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from app.ml.training_corpus import TRAINING_CORPUS


MODEL_PATH = ROOT_DIR / "app" / "ml" / "process_classifier.joblib"
METRICS_PATH = ROOT_DIR / "app" / "ml" / "training_metrics.json"


def build_pipeline() -> Pipeline:
    features = FeatureUnion(
        [
            (
                "word_tfidf",
                TfidfVectorizer(
                    lowercase=True,
                    ngram_range=(1, 2),
                    sublinear_tf=True,
                    token_pattern=r"(?u)\b[A-Za-z0-9Ø±°.,/-]{2,}\b",
                ),
            ),
            (
                "char_tfidf",
                TfidfVectorizer(
                    lowercase=True,
                    analyzer="char_wb",
                    ngram_range=(3, 5),
                    sublinear_tf=True,
                ),
            ),
        ]
    )
    clf = LogisticRegression(
        C=4.0,
        max_iter=1500,
        class_weight="balanced",
    )
    return Pipeline([("features", features), ("clf", clf)])


def train_and_save(extra_samples: list[tuple[str, str]] | None = None) -> dict:
    samples = list(TRAINING_CORPUS)
    if extra_samples:
        samples.extend(extra_samples)

    texts = [t for t, _ in samples]
    labels = [y for _, y in samples]

    pipeline = build_pipeline()
    cv = StratifiedKFold(n_splits=5, shuffle=True, random_state=42)
    cv_scores = cross_val_score(pipeline, texts, labels, cv=cv, scoring="accuracy")

    pipeline.fit(texts, labels)
    MODEL_PATH.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(pipeline, MODEL_PATH)

    metrics = {
        "total_samples": len(samples),
        "classes": sorted(set(labels)),
        "cv_5fold_accuracy_mean": round(float(cv_scores.mean()), 4),
        "cv_5fold_accuracy_min": round(float(cv_scores.min()), 4),
        "model_path": str(MODEL_PATH),
    }
    METRICS_PATH.write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    return metrics


if __name__ == "__main__":
    result = train_and_save()
    print(json.dumps(result, indent=2))
