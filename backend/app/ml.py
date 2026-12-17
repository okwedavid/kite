import argparse
import hashlib
import re
import unicodedata
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

import joblib
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, classification_report, confusion_matrix, f1_score
from sklearn.model_selection import StratifiedGroupKFold
from sklearn.pipeline import Pipeline
from sqlalchemy.orm import Session

from .config import Settings
from .db import Database, ModelEvaluation
from .fixtures import DEMO_CSV
from .schemas import Category, ClassificationDecision, EvaluationOut

SEED = 42
MODEL = "TF-IDF + Logistic Regression"
DEFAULT_THRESHOLD = 0.60


def linked_groups(texts: list[str], provided: list[str]) -> list[int]:
    roots = list(range(len(texts)))
    seen: dict[tuple[str, str], int] = {}

    def root(index: int) -> int:
        while roots[index] != index:
            roots[index] = roots[roots[index]]
            index = roots[index]
        return index

    for index, (value, external) in enumerate(zip(texts, provided, strict=True)):
        tokens = " ".join(re.findall(r"[^\W_]+", unicodedata.normalize("NFKC", value).casefold()))
        keys = [("tokens", tokens or value)]
        if external:
            keys.append(("provided", external))
        for key in keys:
            left, right = root(index), root(seen.setdefault(key, index))
            if left != right:
                roots[max(left, right)] = min(left, right)
    return [root(index) for index in range(len(texts))]


def grouped_holdout(frame: Any, labels: list[str]) -> tuple[list[int], list[int]]:
    categories = frame["category"].tolist()
    counts = Counter(categories)
    valid: list[tuple[float, list[int], list[int]]] = []
    splitter = StratifiedGroupKFold(n_splits=4, shuffle=True, random_state=SEED)
    for train_idx, test_idx in splitter.split(frame["text"], categories, frame["group"]):
        train, test = train_idx.tolist(), test_idx.tolist()
        held = Counter(categories[index] for index in test)
        if any(held[label] == 0 or held[label] == counts[label] for label in labels):
            continue
        error = sum(abs(held[label] / counts[label] - 0.25) for label in labels)
        valid.append((error, train, test))
    if not valid:
        raise ValueError(
            "could not form a grouped holdout containing every category; add independent examples"
        )
    _, train, test = min(valid, key=lambda fold: fold[0])
    return train, test


def train(
    db: Database,
    destination: Path,
    csv: Path | None = None,
    *,
    demo: bool = False,
    threshold: float = DEFAULT_THRESHOLD,
) -> EvaluationOut:
    if demo == (csv is not None):
        raise ValueError("provide one labeled CSV or explicitly choose --demo")
    if not 0 < threshold <= 1:
        raise ValueError("threshold must be in (0,1]")
    path = DEMO_CSV if csv is None else csv
    if path.stat().st_size > 25_000_000:
        raise ValueError("training CSV exceeds 25 MB")
    frame = pd.read_csv(path, dtype=str, keep_default_na=False, nrows=20_001)
    if not {"text", "category"}.issubset(frame.columns) or len(frame) > 20_000:
        raise ValueError("expected text and category columns and at most 20,000 examples")
    if (
        "synthetic" in frame
        and not demo
        and not frame["synthetic"].str.strip().str.lower().isin(["", "false", "0"]).all()
    ):
        raise ValueError("synthetic labels require the explicit --demo training path")
    if "group_id" not in frame:
        frame["group_id"] = ""
    frame = frame[["text", "category", "group_id"]].copy()
    frame["text"] = frame["text"].str.strip().str.lower().str.replace(r"\s+", " ", regex=True)
    frame["category"] = frame["category"].str.strip().str.lower()
    frame["group_id"] = frame["group_id"].str.strip().str.casefold()
    if not frame["text"].str.len().between(2, 4000).all():
        raise ValueError("text must contain 2–4000 characters")
    if (frame["group_id"].str.len() > 160).any():
        raise ValueError("group_id must be at most 160 characters")
    labels = sorted(frame["category"].unique().tolist())
    if len(labels) < 2 or not set(labels) <= {str(value) for value in Category}:
        raise ValueError("use at least two supported category labels")
    if (frame.groupby("text")["category"].nunique() > 1).any():
        raise ValueError("identical text has conflicting categories")
    frame = frame.drop_duplicates().sort_values(["category", "text", "group_id"])
    frame["group"] = linked_groups(frame["text"].tolist(), frame["group_id"].tolist())
    frame = frame[["text", "category", "group"]].drop_duplicates().reset_index(drop=True)
    if int(frame["category"].value_counts().min()) < 5:
        raise ValueError("need at least five distinct examples per included category")
    if int(frame.groupby("category")["group"].nunique().min()) < 4:
        raise ValueError("need at least four independent split groups per included category")
    fingerprint = hashlib.sha256(
        frame.to_csv(index=False, lineterminator="\n").encode()
    ).hexdigest()
    train_rows, test_rows = grouped_holdout(frame, labels)
    train_fold, test_fold = frame.iloc[train_rows], frame.iloc[test_rows]
    train_groups, test_groups = set(train_fold["group"]), set(test_fold["group"])
    pipeline = Pipeline(
        [
            (
                "tfidf",
                TfidfVectorizer(
                    ngram_range=(1, 2), max_features=30000, token_pattern=r"(?u)\b\w+\b"
                ),
            ),
            ("classifier", LogisticRegression(max_iter=1000, random_state=SEED)),
        ]
    )
    x_train, y_train, x_test, y_test = (
        train_fold["text"],
        train_fold["category"],
        test_fold["text"],
        test_fold["category"],
    )
    pipeline.fit(x_train, y_train)
    predictions = pipeline.predict(x_test)
    probabilities = pipeline.predict_proba(x_test).max(axis=1)
    vocabulary = pipeline.named_steps["tfidf"].transform(x_test).getnnz(axis=1) > 0
    accepted = (probabilities >= threshold) & vocabulary
    count = int(accepted.sum())
    evaluation = EvaluationOut(
        status="available",
        model=MODEL,
        trained_at=datetime.now(UTC),
        demo=demo,
        train_size=len(x_train),
        test_size=len(x_test),
        accuracy=float(accuracy_score(y_test, predictions)),
        macro_f1=float(f1_score(y_test, predictions, average="macro", zero_division=0)),
        labels=labels,
        confusion_matrix=confusion_matrix(y_test, predictions, labels=labels).tolist(),
        classification_report=classification_report(
            y_test, predictions, labels=labels, output_dict=True, zero_division=0
        ),
        dataset_sha256=fingerprint,
        random_state=SEED,
        ground_truth="synthetic_labels_only"
        if demo
        else "user_supplied_labels_not_independently_validated",
        split_method="stratified_group_4fold_holdout",
        train_groups=len(train_groups),
        test_groups=len(test_groups),
        overlapping_groups=len(train_groups & test_groups),
        abstention_threshold=threshold,
        accepted_count=count,
        coverage=count / len(x_test),
        selective_accuracy=float(accuracy_score(y_test[accepted], predictions[accepted]))
        if count
        else None,
    )
    destination = destination.resolve()
    destination.mkdir(parents=True, exist_ok=True)
    artifact = destination / f"classifier-{'demo' if demo else 'live'}-{uuid4().hex}.joblib"
    try:
        joblib.dump(pipeline, artifact, compress=3)
        with db.session() as session:
            session.merge(
                ModelEvaluation(
                    id="demo" if demo else "live",
                    report=evaluation.model_dump(mode="json"),
                    artifact=str(artifact),
                )
            )
            session.commit()
    except BaseException:
        artifact.unlink(missing_ok=True)
        raise
    return evaluation


def evaluation(session: Session, demo: bool) -> EvaluationOut:
    record = session.get(ModelEvaluation, "live")
    if record is None and demo:
        record = session.get(ModelEvaluation, "demo")
    return (
        EvaluationOut.model_validate(record.report)
        if record
        else EvaluationOut(status="not_trained")
    )


def suggest(
    session: Session, value: str, demo: bool, threshold: float = DEFAULT_THRESHOLD
) -> ClassificationDecision:
    record = session.get(ModelEvaluation, "demo" if demo else "live")
    if record is None:
        return ClassificationDecision(
            category="unknown",
            status="abstained",
            reason="model_unavailable",
            threshold=threshold,
            model_probability=None,
            dataset_sha256=None,
        )
    digest = str(record.report["dataset_sha256"])
    pipeline = joblib.load(record.artifact)
    if not pipeline.named_steps["tfidf"].transform([value]).nnz:
        return ClassificationDecision(
            category="unknown",
            status="abstained",
            reason="no_vocabulary",
            threshold=threshold,
            model_probability=None,
            dataset_sha256=digest,
        )
    distribution = pipeline.predict_proba([value])[0]
    index = distribution.argmax()
    probability = float(distribution[index])
    qualifies = probability >= threshold
    return ClassificationDecision(
        category=Category(pipeline.classes_[index]) if qualifies else "unknown",
        status="suggested" if qualifies else "abstained",
        reason=None if qualifies else "below_threshold",
        threshold=threshold,
        model_probability=probability,
        dataset_sha256=digest,
    )


def main() -> None:
    parser = argparse.ArgumentParser(
        description="KITE classification experiment and artifact persistence"
    )
    commands = parser.add_subparsers(dest="command", required=True)
    training = commands.add_parser("train", aliases=["experiment"])
    source = training.add_mutually_exclusive_group(required=True)
    source.add_argument("--csv", type=Path)
    source.add_argument("--demo", action="store_true")
    training.add_argument("--artifacts", type=Path, default=Path("./artifacts"))
    args = parser.parse_args()
    settings = Settings.from_env()
    if args.demo and not settings.demo:
        parser.error("synthetic training requires KITE_DEMO=true")
    db = Database(settings.database_url)
    db.create()
    try:
        result = train(
            db,
            args.artifacts,
            args.csv,
            demo=args.demo,
            threshold=settings.classification_threshold,
        )
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    print(result.model_dump_json(indent=2))


if __name__ == "__main__":
    main()
