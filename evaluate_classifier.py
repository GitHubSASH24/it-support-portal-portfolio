"""Compare a locally trained model with keyword routing on held-out requests."""

import argparse
import csv
from pathlib import Path

from classifier import CATEGORIES, ai_classify, keyword_classify


def read_examples(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        if not {"description", "category"} <= set(reader.fieldnames or []):
            raise ValueError(f"{path}: expected description and category columns")
        examples = []
        for row in reader:
            description = (row["description"] or "").strip()
            category = (row["category"] or "").strip()
            if not description or category not in CATEGORIES:
                raise ValueError(f"{path}: invalid example on line {reader.line_num}")
            examples.append((description, category))
    if not examples:
        raise ValueError(f"{path}: no examples")
    return examples


def normalise(description):
    return " ".join(description.casefold().split())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("training", type=Path, help="CSV used to train the model")
    parser.add_argument("evaluation", type=Path, help="Held-out CSV")
    parser.add_argument("model", type=Path, help="Trusted local model produced by train_classifier.py")
    args = parser.parse_args()
    try:
        training = {normalise(text) for text, _ in read_examples(args.training)}
        held_out = read_examples(args.evaluation)
        evaluation_keys = {normalise(text) for text, _ in held_out}
        if training & evaluation_keys:
            raise ValueError("Training and evaluation descriptions overlap after normalisation.")
        if len(evaluation_keys) != len(held_out):
            raise ValueError("The evaluation CSV contains duplicate descriptions.")
        from joblib import load

        model = load(args.model)
        counts = {category: [0, 0, 0] for category in CATEGORIES}
        for text, category in held_out:
            tally = counts[category]
            tally[0] += 1
            tally[1] += keyword_classify(text) == category
            tally[2] += ai_classify(model, text) == category
    except (ValueError, OSError, csv.Error, ImportError) as error:
        parser.exit(2, f"Evaluation failed: {error}\n")

    print(f"{'Category':<12} {'Examples':>8} {'Keyword':>10} {'Model':>10}")
    for category, tally in [*counts.items(), ("TOTAL", list(map(sum, zip(*counts.values()))))]:
        size, keyword, model_correct = tally
        baseline = f"{keyword / size:.1%}" if size else "n/a"
        accuracy = f"{model_correct / size:.1%}" if size else "n/a"
        print(f"{category:<12} {size:>8} {baseline:>10} {accuracy:>10}")


if __name__ == "__main__":
    main()
