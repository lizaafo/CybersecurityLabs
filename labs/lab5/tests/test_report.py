"""In-memory test records never enter the student's exports or report."""
import ast
import csv
import importlib.util
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("lab5_report", ROOT / "lab5_report.py")
report = importlib.util.module_from_spec(spec)
spec.loader.exec_module(report)


def fixture(config):
    return config | report.PLAN["sla"] | dict.fromkeys(report.METRICS, 1) | {
        "produced_events": 100, "processed_events": 99, "attacks_scored": 5,
        "true_positives": 4, "anomalies_detected": 8, "false_positives": 4,
        "precision_pct": 50, "recall_pct": 80, "max_consumer_lag": 500,
        "p95_e2e_ms": 1000, "p99_e2e_ms": 1100, "max_e2e_ms": 1300, "sla_status": "PASS"}


class TestReport(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir=ROOT)
        self.addCleanup(tmp.cleanup)
        self.file = Path(tmp.name) / "unit.csv"
        self.rows = [fixture(r) for r in report.planned_runs()]

    def read(self, records):
        with self.file.open("w", encoding="utf-8-sig", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=records[0])
            writer.writeheader()
            writer.writerows(records)
        return report.read_export(self.file)

    def test_plan_matches_course(self):
        runs = report.planned_runs()
        self.assertEqual(len(set(r["run_id"] for r in runs)), 11)
        # STUDENT_GUIDE.md at e4522c9, Part 2, rows 0–5.
        keys = ("run_id", "shape", "target_topic", "produce_batch",
                "engine", "batch_size", "workers", "enrich_ms")
        reference = [
            ("exp0_baseline", "burst", "secops.raw.1p", 1, "sklearn-single", 1, 1, 0),
            ("exp1_batch", "burst", "secops.raw.1p", 1, "sklearn-batch", 64, 1, 0),
            ("exp2_treelite", "burst", "secops.raw.1p", 1, "treelite", 64, 1, 0),
            ("exp3_one_worker", "attack_surge", "secops.raw.4p", 5, "treelite", 16, 1, 2),
            ("exp4_scaled", "attack_surge", "secops.raw.4p", 5, "treelite", 16, 4, 2),
            ("exp5_dynbatch", "attack_surge", "secops.raw.4p", 5, "remote", 16, 4, 2),
        ]
        self.assertEqual([tuple(run[key] for key in keys) for run in runs[1:7]], reference)
        source = ast.parse((ROOT / "src/lab5/locustfile.py").read_text())
        profiles = next(ast.literal_eval(node.value) for node in source.body
                        if isinstance(node, ast.AnnAssign) and node.target.id == "_SHAPE_SCHEDULES")
        for name in ("burst", "attack_surge"):
            self.assertEqual(report.PLAN["profiles"][name], list(map(list, profiles[name])))
        self.assertEqual([r["batch_size"] for r in runs[-4:]], [1, 64, 64, 1])
        for run in runs[-4:]:
            self.assertEqual({k for k in run if run[k] != runs[2][k]} - {"run_id", "batch_size"}, set())

    def test_order_boundaries_and_update(self):
        rows = self.read(self.rows[::-1])
        self.assertEqual(rows[0]["run_id"], "warmup")
        output = report.render(rows)
        self.assertTrue(all(r["run_id"] in output for r in rows))
        doc = self.file.with_suffix(".md")
        doc.write_text("intro" + report.BEGIN + "old" + report.END + "tail")
        report.update_report(doc, output)
        once = doc.read_text()
        report.update_report(doc, output)
        self.assertEqual(doc.read_text(), once)
        self.assertTrue(once.startswith("intro") and once.endswith("tail"))

    def test_reject_missing_duplicate_or_stale(self):
        for bad in [self.rows[:-1], self.rows + self.rows[:1], [{"run_id": "exp1_treelite"}]]:
            with self.assertRaises(ValueError):
                self.read(bad)

    def test_reject_bad_metrics_and_settings(self):
        for changes in ({"workers": 2}, {"engine": "remote"}, {"p95_e2e_ms": "nan"},
                        {"max_consumer_lag": 501}, {"p95_e2e_ms": 1000.01},
                        {"max_e2e_ms": 999}, {"true_positives": 5}, {"precision_pct": 51}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.read([self.rows[0] | changes, *self.rows[1:]])

    def test_zero_denominators_and_overload(self):
        self.rows[0].update(true_positives=0, attacks_scored=0, anomalies_detected=0, false_positives=0,
                            missed_attacks=0, precision_pct="", recall_pct="", sla_status="FAIL",
                            max_consumer_lag=501)
        self.assertIsNone(self.read(self.rows)[0]["precision_pct"])

    def test_refuse_unmarked_document(self):
        self.file.write_text("my text")
        with self.assertRaises(ValueError):
            report.update_report(self.file, "new")
        self.assertEqual(self.file.read_text(), "my text")

    def test_independent_http_and_alert_counts(self):
        rows = self.read(self.rows)
        extra = {r["run_id"]: dict(
            http=dict(requests=100 // r["produce_batch"], failures=0, seconds=5, http_p95_ms=50),
            unique_alerts=8, late_alerts=3, duplicate_rows=0) for r in rows}
        self.assertEqual(set(report.verified_rates(rows, extra).values()), {20})
        for change in [dict(unique_alerts=7), dict(duplicate_rows=1), dict(late_alerts=9),
                       dict(http=extra["warmup"]["http"] | dict(failures=1))]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                report.verified_rates(rows, extra | {"warmup": extra["warmup"] | change})
        extra.pop("warmup")
        with self.assertRaises(ValueError):
            report.verified_rates(rows, extra)

    def test_new_measurements_never_replace_submitted_report(self):
        from unittest.mock import patch
        local = self.file.parent / "reports"
        local.mkdir()
        self.read(self.rows)
        self.file.rename(local / "comparison.csv")
        submitted = self.file.parent / "REPORT.md"
        submitted.write_text("submitted")
        with patch.object(report, "ROOT", self.file.parent), patch("sys.argv", ["lab5_report.py", "--write"]), \
                patch("writeup.complete", return_value="rerun results"):
            self.assertEqual(report.main(), 0)
        self.assertEqual(submitted.read_text(), "submitted")
        self.assertIn("rerun results", (local / "analysis.md").read_text())
