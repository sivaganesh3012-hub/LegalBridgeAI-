"""Evaluate document risk levels against independently assigned labels."""

import argparse
import csv
import json
from pathlib import Path

from sklearn.metrics import accuracy_score, classification_report, confusion_matrix

from backend.engine import analyze, extract


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path, help="CSV with path and expected_level columns")
    args = parser.parse_args()
    labels = ["Low", "Medium", "High"]
    expected, predicted = [], []
    seen = set()

    with args.manifest.open(encoding="utf-8-sig", newline="") as source:
        rows = csv.DictReader(source)
        if not {"path", "expected_level"} <= set(rows.fieldnames or []):
            parser.error("CSV requires path and expected_level columns.")
        for row in rows:
            name = (row["path"] or "").strip()
            label = (row["expected_level"] or "").strip().title()
            path = (args.manifest.parent / name).resolve()
            if not name or label not in labels or path in seen:
                parser.error(f"Line {rows.line_num}: provide a unique path and a valid risk label.")
            try:
                if path.stat().st_size > 10 * 1024 * 1024:
                    raise ValueError("Maximum upload is 10 MB.")
                pages, warnings = extract(path.name, path.read_bytes())
                result = analyze(pages, warnings)
            except (OSError, ValueError) as error:
                parser.error(f"Line {rows.line_num}: {error}")
            seen.add(path)
            expected.append(label)
            predicted.append(result["level"])

    if not expected:
        parser.error("Provide at least one labeled contract.")
    print(json.dumps({
        "contracts": len(expected),
        "accuracy": accuracy_score(expected, predicted),
        "metrics": classification_report(
            expected, predicted, labels=labels, output_dict=True, zero_division=0
        ),
        "confusion_matrix_labels": labels,
        "confusion_matrix": confusion_matrix(expected, predicted, labels=labels).tolist(),
    }, indent=2))


if __name__ == "__main__":
    main()
