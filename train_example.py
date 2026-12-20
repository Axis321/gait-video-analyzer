"""Train an educational sequence classifier from manually labeled feature CSVs.

labels.csv columns: video, label, subject_id. Videos are paths understood by
gait_cv.py. This starter uses per-video means/stds and a subject-held-out split.
It does not produce a medical diagnosis.
"""
from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import classification_report
from sklearn.model_selection import GroupShuffleSplit
from sklearn.pipeline import make_pipeline
from sklearn.impute import SimpleImputer
import joblib


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("labels", help="CSV with video,label,subject_id columns")
    p.add_argument("--feature-dir", default="output/features")
    p.add_argument("--model", default="output/gait_demo.joblib")
    args = p.parse_args()
    labels = pd.read_csv(args.labels)
    required = {"video", "label", "subject_id"}
    if not required.issubset(labels.columns):
        raise SystemExit("labels CSV must contain video,label,subject_id")
    feature_dir = Path(args.feature_dir)
    records = []
    for row in labels.itertuples(index=False):
        path = feature_dir / f"{Path(row.video).stem}_frames.csv"
        if not path.exists():
            raise SystemExit(f"Missing extracted features: {path}; run gait_cv.py first")
        data = pd.read_csv(path)
        cols = [c for c in data.columns if c.endswith("_angle_deg")]
        values = {}
        for col in cols:
            values[f"{col}_mean"] = data[col].mean()
            values[f"{col}_std"] = data[col].std()
        values.update(label=row.label, subject_id=row.subject_id)
        records.append(values)
    table = pd.DataFrame(records).dropna(subset=["label"])
    x = table.drop(columns=["label", "subject_id"])
    y, groups = table["label"], table["subject_id"]
    if groups.nunique() < 2:
        raise SystemExit("Need at least two distinct subject_id values for subject-held-out evaluation")
    train, test = next(GroupShuffleSplit(n_splits=1, test_size=0.25, random_state=42).split(x, y, groups))
    model = make_pipeline(SimpleImputer(strategy="median"), RandomForestClassifier(n_estimators=250, class_weight="balanced", random_state=42))
    model.fit(x.iloc[train], y.iloc[train])
    print(classification_report(y.iloc[test], model.predict(x.iloc[test]), zero_division=0))
    model_path = Path(args.model)
    model_path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump({"model": model, "columns": list(x.columns)}, model_path)
    print(f"Saved model: {model_path}")


if __name__ == "__main__":
    main()
