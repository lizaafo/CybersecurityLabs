"""Test the join and calculations with in-memory records only."""
import csv
from pathlib import Path
import unittest
from unittest.mock import patch

import writeup

if __package__:
    from .test_report import fixture, report
else:
    from test_report import fixture, report


class WriteupTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(__file__).resolve().parents[1]
        with (self.root / "offline/course.csv").open() as f:
            self.samples = [{k: v if k == "engine" else float(v) for k, v in row.items()}
                            for row in csv.DictReader(f)]
        self.bench = dict(rows=self.samples, system="test", cpu="test", cores=1, ram_gib=1,
                          python="test", training={"test_f1": 0.8})

    def test_amdahl(self):
        self.assertEqual(len(self.samples), 17)
        _, comp, text = writeup.benchmark_summary(self.bench)
        self.assertIn("10.04×", text)
        self.assertIn("0.2144", comp)
        self.samples[-3]["preprocess_ms"] = 0
        with self.assertRaises(ValueError):
            writeup.benchmark_summary(self.bench)

    def test_ingress(self):
        counts = dict(requests=10, failures=2, seconds=5, http_p95_ms=16)
        self.assertEqual(writeup.incoming(counts, 5), 8)
        with self.assertRaises(ValueError):
            writeup.incoming(dict(counts, failures=11), 1)

    def test_wrong_run_time(self):
        row = dict(run_id="warmup", anomalies_detected=12)
        telemetry = dict(runs={"warmup": dict(starts=1, start_ms=9000, model_alerts=12)})
        with patch.object(writeup, "_read", side_effect=[telemetry, dict(run_id="warmup", start=0)]):
            with self.assertRaisesRegex(ValueError, "records match"):
                writeup.load([row], self.root)

    def test_seven_answers_without_figures(self):
        rows = [report.check_row(fixture(c), c) for c in report.planned_runs()]
        counts = dict(seconds=45, failures=0, requests=1000, rps=22.22, http_p95_ms=12)
        info = dict(starts=1, cpu_peak=70, recovery="unobserved", alert=None, model_alerts=8,
                    unique_alerts=8, duplicate_rows=0, late_alerts=2)
        data = dict(runs={r["run_id"]: info for r in rows}, warmup=dict(reason="test", delay_s=None))
        local = {r["run_id"]: dict(http=counts, drain="1 s", server=None) for r in rows}
        local["warmup"].update(edit_s=20, windows={"5": dict(counts, interval_s=[5,18]),
                                                  "40": dict(counts, interval_s=[32,49])})
        with patch.object(writeup, "load", return_value=(self.bench, local, data)):
            output = writeup.complete(rows, self.root / "tests")
        for n in range(1, 8):
            self.assertIn(f"#### {n}.", output)
        self.assertEqual(output.count("Pending capture"), 3)
        self.assertNotIn("![", output)
