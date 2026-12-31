"""Check course parity and the integrity of the recorded offline observations."""
import ast
import csv
import json
from pathlib import Path
from statistics import median
import unittest

ROOT = Path(__file__).resolve().parents[1]


def function(path, name, parent=None):
    tree = ast.parse((ROOT / path).read_text(encoding="utf-8"))
    if parent:
        tree = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == parent)
    return next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == name)


def rows(name):
    with (ROOT / "offline" / name).open(newline="") as f:
        return list(csv.DictReader(f))


class OfflineTests(unittest.TestCase):
    def test_course_methods_are_unchanged(self):
        for engine in ("SklearnSingleEngine", "SklearnBatchEngine"):
            source = function("src/lab5/engines.py", "score_batch", engine)
            used = function("offline_cpu.py", "score_batch", engine)
            self.assertEqual(ast.dump(source), ast.dump(used))

    def test_course_fit_and_timing_loop(self):
        def code(block):
            return [ast.dump(statement) for statement in block]

        fit = function("offline_cpu.py", "fit").body
        original = function("src/lab5/train.py", "train_and_export").body
        end = next(i for i, n in enumerate(original) if ast.unparse(n).startswith("tl_model ="))
        self.assertEqual(code(original[2:end]), code(fit[1:end - 1]))
        source = function("src/lab5/train.py", "run_offline_benchmark")
        run = function("offline_cpu.py", "benchmark")
        self.assertEqual(code(source.body[-3:]), code(run.body[-3:]))

    def test_recorded_pairs(self):
        pairs = rows("paired.csv")
        self.assertEqual(len(pairs), 12)
        durations = {}
        for row in pairs:
            pair, order, size = (int(row[k]) for k in ("pair", "order", "batch_size"))
            self.assertEqual(size, 1 if pair % 2 == order % 2 else 64)
            self.assertEqual(int(row["calls"]) * size, 64)
            self.assertEqual(int(row["events"]), 64)
            self.assertEqual(int(row["disagreements"]), 0)
            self.assertLess(float(row["max_abs_score_diff"]), 1e-5)
            elapsed = float(row["elapsed_ms"])
            self.assertGreater(elapsed, 0)
            self.assertAlmostEqual(float(row["throughput_eps"]) * elapsed, 64000)
            durations[pair, size] = elapsed
        summary = json.loads((ROOT / "offline/summary.json").read_text())
        self.assertEqual(summary["train_rows"] + summary["test_rows"], 4350)
        self.assertEqual(summary["test_disagreements"], 0)
        ratio = median(durations[i, 1] / durations[i, 64] for i in range(1, 7))
        self.assertAlmostEqual(summary["median_paired_speedup"], ratio)

    def test_recorded_cpu_benchmark(self):
        cpu = rows("cpu.csv")
        self.assertEqual([int(r["batch_size"]) for r in cpu], [1, 16, 1, 16, 64, 256, 1024])
        for row in cpu:
            self.assertGreater(float(row["total_ms"]), 0)
            self.assertAlmostEqual(float(row["total_ms"]) / int(row["batch_size"]),
                                   float(row["ms_per_event"]), delta=0.001)
