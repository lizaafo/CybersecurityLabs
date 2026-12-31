"""Local sklearn subset of Lab 5. Fits and scores in memory without serving a model.

The two score_batch methods and timing loop are copied from the course source
at e4522c9. Tests check that they still agree with the supplied implementation.
"""
from __future__ import annotations

import json
import platform
import random
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import sklearn
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import IsolationForest
from sklearn.metrics import f1_score, precision_score, recall_score
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from src.lab5.events import (
    ALL_CITIES,
    ALL_DEVICES,
    CAT_FEATURES,
    EVENT_TYPES,
    FEATURE_COLS,
    NUM_FEATURES,
    FastFeatureEncoder,
    build_training_dataset,
    generate_event,
)

ROOT = Path(__file__).resolve().parent


@dataclass
class BatchInferenceResult:
    anomaly_scores: np.ndarray  # higher => more anomalous (-decision_function)
    predictions: np.ndarray     # 1 = anomaly, 0 = normal
    preprocess_ms: float
    inference_ms: float


class SklearnSingleEngine:
    def __init__(self, pipeline):
        self.pipeline = pipeline

    def score_batch(self, events: list[dict[str, Any]], *, run_id: str = "auto") -> BatchInferenceResult:
        n = len(events)
        scores = np.empty(n, dtype=np.float32)
        preds = np.empty(n, dtype=np.int8)
        prep_ms = 0.0
        inf_ms = 0.0

        for i, ev in enumerate(events):
            t0 = time.perf_counter()
            row_df = pd.DataFrame(
                [
                    {
                        "city": ev.get("city"),
                        "device": ev.get("device"),
                        "event_type": ev.get("event_type"),
                        "hour": int(ev.get("hour", 0)),
                        "failed_logins_1h": int(ev.get("failed_logins_1h", 0)),
                        "success": int(ev.get("success", 0)),
                        "bytes_out_kb": float(ev.get("bytes_out_kb", 0.0)),
                        "encoded_cmd": int(ev.get("encoded_cmd", 0)),
                    }
                ],
                columns=FEATURE_COLS,
            )
            t1 = time.perf_counter()
            dec = float(self.pipeline.decision_function(row_df)[0])
            pred = int(self.pipeline.predict(row_df)[0] == -1)
            t2 = time.perf_counter()

            scores[i] = -dec
            preds[i] = pred
            prep_ms += (t1 - t0) * 1000.0
            inf_ms += (t2 - t1) * 1000.0

        return BatchInferenceResult(
            anomaly_scores=scores,
            predictions=preds,
            preprocess_ms=prep_ms,
            inference_ms=inf_ms,
        )


class SklearnBatchEngine:
    def __init__(self, forest, encoder):
        self.iforest, self.encoder = forest, encoder
        self.offset = float(forest.offset_)

    def score_batch(self, events: list[dict[str, Any]], *, run_id: str = "auto") -> BatchInferenceResult:
        t0 = time.perf_counter()
        x = self.encoder.transform_batch(events)
        t1 = time.perf_counter()
        decision = self.iforest.score_samples(x) - self.offset
        scores = (-decision).astype(np.float32)
        preds = (decision < 0.0).astype(np.int8)
        t2 = time.perf_counter()

        return BatchInferenceResult(
            anomaly_scores=scores,
            predictions=preds,
            preprocess_ms=(t1 - t0) * 1000.0,
            inference_ms=(t2 - t1) * 1000.0,
        )


def fit():
    normal_count, anomaly_count, n_estimators, contamination, seed = 4000, 350, 250, 0.08, 42
    df = build_training_dataset(normal_count=normal_count, anomaly_count=anomaly_count, seed=seed)
    x_df = df[FEATURE_COLS].copy()
    y = df["label_hint"].astype(int).to_numpy()

    preprocessor = ColumnTransformer(
        transformers=[
            (
                "cat",
                OneHotEncoder(
                    categories=[list(ALL_CITIES), list(ALL_DEVICES), list(EVENT_TYPES)],
                    handle_unknown="ignore",
                    sparse_output=False,
                    dtype=np.float32,
                ),
                list(CAT_FEATURES),
            ),
            ("num", StandardScaler(), list(NUM_FEATURES)),
        ]
    )

    iforest = IsolationForest(
        n_estimators=n_estimators,
        contamination=contamination,
        random_state=seed,
        n_jobs=1,
    )

    pipeline = Pipeline([("prep", preprocessor), ("iforest", iforest)])

    x_train, x_test, _, y_test = train_test_split(
        x_df, y, test_size=0.25, random_state=seed, stratify=y
    )

    pipeline.fit(x_train)

    pred_test = (pipeline.predict(x_test) == -1).astype(int)
    precision = float(precision_score(y_test, pred_test, zero_division=0))
    recall = float(recall_score(y_test, pred_test, zero_division=0))
    f1 = float(f1_score(y_test, pred_test, zero_division=0))

    scaler: StandardScaler = pipeline.named_steps["prep"].named_transformers_["num"]
    fast_encoder = FastFeatureEncoder(
        num_means=scaler.mean_.astype(np.float32),
        num_scales=scaler.scale_.astype(np.float32),
    )

    fitted_iforest: IsolationForest = pipeline.named_steps["iforest"]
    single = SklearnSingleEngine(pipeline)
    batch = SklearnBatchEngine(fitted_iforest, fast_encoder)
    fast_test = batch.score_batch(x_test.to_dict(orient="records"))
    mismatches = int(np.count_nonzero(fast_test.predictions != pred_test))
    stats = dict(train_rows=len(x_train), test_rows=len(x_test), test_disagreements=mismatches,
                 precision=precision, recall=recall, f1=f1)
    return single, batch, stats


def benchmark(single, batch_engine, batch_sizes=(1, 16, 64, 256, 1024), n_repeats=5, seed=123):
    rng = random.Random(seed)
    max_batch = max(batch_sizes)
    pool = [generate_event(is_anomaly=(i % 5 == 0), rng=rng) for i in range(max_batch)]
    engine_configs = [("sklearn-single", single), ("sklearn-batch", batch_engine)]
    rows: list[dict[str, Any]] = []
    for label, engine in engine_configs:
        engine.score_batch(pool[: min(16, max_batch)])

        for bsz in batch_sizes:
            if label == "sklearn-single" and bsz > 16:
                continue
            batch = pool[:bsz]
            prep_samples: list[float] = []
            inf_samples: list[float] = []
            reps = 2 if label == "sklearn-single" else n_repeats
            for _ in range(reps):
                res = engine.score_batch(batch)
                prep_samples.append(res.preprocess_ms)
                inf_samples.append(res.inference_ms)

            prep_ms = float(np.median(prep_samples))
            inf_ms = float(np.median(inf_samples))
            total_ms = prep_ms + inf_ms
            eps = (bsz / (total_ms / 1000.0)) if total_ms > 0 else 0.0

            rows.append(
                {
                    "engine": label,
                    "batch_size": bsz,
                    "preprocess_ms": round(prep_ms, 3),
                    "inference_ms": round(inf_ms, 3),
                    "total_ms": round(total_ms, 3),
                    "ms_per_event": round(total_ms / bsz, 4),
                    "throughput_eps": round(eps, 1),
                }
            )

    return pd.DataFrame(rows)


def pairs(single, batch, repeats=6):
    """Score identical blocks of 64 events with 64 calls or one call, alternating order."""
    rng = random.Random(123)
    events = [generate_event(is_anomaly=(i % 5 == 0), rng=rng) for i in range(64)]
    baseline = single.score_batch(events)
    rows = []
    for rep in range(1, repeats + 1):
        for index, size in enumerate((1, 64) if rep % 2 else (64, 1), start=1):
            start = time.perf_counter()
            outputs = [batch.score_batch(events[i:i + size]) for i in range(0, 64, size)]
            elapsed = (time.perf_counter() - start) * 1000
            predictions = np.concatenate([r.predictions for r in outputs])
            scores = np.concatenate([r.anomaly_scores for r in outputs])
            rows.append(dict(pair=rep, order=index, batch_size=size, events=len(events),
                             calls=len(outputs), elapsed_ms=elapsed, throughput_eps=64000 / elapsed,
                             disagreements=int(np.count_nonzero(predictions != baseline.predictions)),
                             max_abs_score_diff=float(np.max(np.abs(scores - baseline.anomaly_scores)))))
    return pd.DataFrame(rows)


def main():
    single, batch, stats = fit()
    benchmark_rows = benchmark(single, batch)
    paired = pairs(single, batch)
    ratios = paired.pivot(index="pair", columns="batch_size", values="elapsed_ms")
    stats.update(python=platform.python_version(), sklearn=sklearn.__version__,
                 numpy=np.__version__, pandas=pd.__version__, arch=platform.machine(),
                 median_paired_speedup=float((ratios[1] / ratios[64]).median()))
    out = ROOT / "offline"
    out.mkdir(exist_ok=True)
    benchmark_rows.to_csv(out / "cpu.csv", index=False)
    paired.to_csv(out / "paired.csv", index=False)
    (out / "summary.json").write_text(json.dumps(stats, indent=2) + "\n", encoding="utf-8")
    print(benchmark_rows.to_string(index=False))
    print(paired.to_string(index=False))
    print(stats)


if __name__ == "__main__":
    main()
