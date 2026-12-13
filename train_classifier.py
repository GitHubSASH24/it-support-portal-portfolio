"""Fit TF-IDF and logistic regression using the user-provided training data."""

import argparse
import csv
import hashlib
import io
from collections import Counter
from pathlib import Path

import sklearn
from joblib import dump
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline

from classifier import CATEGORIES

DEFAULT_MODEL = Path(__file__).resolve().parent / "instance" / "classifier.joblib"


def train(training_csv, output=DEFAULT_MODEL):
    if training_csv.resolve() == output.resolve():
        raise ValueError("The training CSV and model output must be different files.")
    payload = training_csv.read_bytes()
    rows = csv.DictReader(io.StringIO(payload.decode("utf-8-sig"), newline=""))
    if rows.fieldnames != ["description", "category"]:
        raise ValueError("Expected CSV header: description,category")
    descriptions, labels = [], []
    for row in rows:
        description, label = row["description"], row["category"]
        if None in row or not description or not description.strip() or label not in CATEGORIES:
            raise ValueError(f"Invalid description or category at CSV line {rows.line_num}.")
        descriptions.append(description)
        labels.append(label)
    counts = Counter(labels)
    missing = set(CATEGORIES) - counts.keys()
    if missing:
        raise ValueError("Missing training categories: " + ", ".join(sorted(missing)))

    pipeline = Pipeline([
        ("tfidf", TfidfVectorizer(ngram_range=(1, 2))),
        ("classifier", LogisticRegression(max_iter=1000, random_state=42)),
    ])
    pipeline.fit(descriptions, labels)
    output.parent.mkdir(parents=True, exist_ok=True)
    dump(pipeline, output)
    print(f"Training CSV: {training_csv}")
    print(f"SHA-256: {hashlib.sha256(payload).hexdigest()}")
    print(f"Training rows: {len(labels)} ({', '.join(f'{c}={counts[c]}' for c in CATEGORIES)})")
    print(f"scikit-learn: {sklearn.__version__}")
    print(f"Saved model: {output}")
    return pipeline


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("training_csv", type=Path, help="user-provided training data only")
    parser.add_argument("--output", type=Path, default=DEFAULT_MODEL)
    args = parser.parse_args()
    try:
        train(args.training_csv, args.output)
    except (OSError, ValueError, csv.Error) as exc:
        parser.exit(1, f"Training failed: {exc}\n")


if __name__ == "__main__":
    main()
