"""Exercise the calculations with synthetic records kept in memory."""
import unittest

if __package__:
    from .test_report import fixture, report
else:
    from test_report import fixture, report


class AnalysisTests(unittest.TestCase):
    def setUp(self):
        self.plan = report.planned_runs()
        self.data = [fixture(r) for r in self.plan]
        self.eps = {r["run_id"]: 100 for r in self.plan[7:]}

    def rows(self):
        return [report.check_row(r, c) for r, c in zip(self.data, self.plan, strict=True)]

    def experiment(self):
        return report.analysis(self.rows(), self.eps)[7]

    def test_unequal_baselines_and_reversed_second_pair(self):
        # Cap 1 is first and last. The reduction of means differs from the mean of reductions.
        for row, lag in zip(self.data[7:], [100, 0, 200, 300], strict=True):
            row["max_consumer_lag"] = lag
        self.eps.update(custom_after_1=105, custom_after_2=95)
        text = self.experiment()
        self.assertIn("200.0 to 100.0 events", text)
        self.assertIn("50.00% reduction", text)
        self.assertIn("supported", text)
        self.assertIn("(-5.00%) in pair 2", text)

    def test_load_confound_preserves_observation(self):
        self.data[8].update(max_consumer_lag=20)
        self.data[9].update(max_consumer_lag=20)
        self.eps.update(custom_after_2=94.99)
        text = self.experiment()
        self.assertIn("96.00% reduction", text)
        self.assertIn("inconclusive", text)
        self.assertNotIn("supported", text)
        self.assertNotIn("rejected", text)

    def test_missing_or_invalid_admitted_eps(self):
        csv_only = report.analysis(self.rows())[7]
        self.assertIn("arrival rates remain unverified", csv_only)
        self.assertNotIn("admitted EPS", csv_only)
        for bad in [float("nan"), float("inf"), 0, -2, "unknown", None]:
            self.eps.update(custom_after_1=bad)
            with self.subTest(bad=bad), self.assertRaisesRegex(ValueError, "custom_after_1"):
                self.experiment()

    def test_zero_baseline_and_increasing_lag(self):
        for r in self.data[7:]:
            r.update(max_consumer_lag=0)
        self.assertIn("zero baseline", self.experiment())
        self.assertIn("inconclusive", self.experiment())
        for i in [7, 10]:
            self.data[i].update(max_consumer_lag=300)
        for i in [8, 9]:
            self.data[i].update(max_consumer_lag=600, sla_status="FAIL")
        text = self.experiment()
        self.assertIn("100.00% increase", text)
        self.assertIn("rejected", text)
        self.assertIn("four workers", text)

    def test_timing_comparisons_and_rounding(self):
        self.data[5].update(mean_inference_ms=0)
        self.data[6].update(mean_inference_ms=0.28)
        for timings, expected in [
            ([0.3, 0.2, 0.1], "equal"),
            ([0.1, 0.2, 0.3], "Neither"),
            ([1.4, 0.3, 0.1], "0 → 1"),
            ([1.4, 1.3, 0.1], "1 → 2"),
        ]:
            for row, value in zip(self.data[1:4], timings, strict=True):
                row["mean_inference_ms"] = value
            answers = report.analysis(self.rows()[::-1], self.eps)
            self.assertIn(expected, answers[3])
            self.assertIn("+0.28 ms", answers[5])

    def test_tables_show_gaps_and_limits_without_analysis(self):
        self.data[0].update(processed_events=101, p95_e2e_ms=1001, max_consumer_lag=501, sla_status="FAIL")
        rows = self.rows()
        self.assertEqual((rows[0]["gap"], rows[1]["gap"]), (-1, 1))
        self.assertEqual(rows[0]["limits"], "p95, lag")
        self.assertIsNone(rows[1]["limits"])
        text = report.render(rows, include_analysis=False)
        self.assertIn("negative gap", text)
        self.assertIn("positive gap", text)
        self.assertNotIn("hypothesis", text)
        self.assertIn(self.experiment(), report.render(rows, admitted_eps=self.eps))

    def test_reject_invalid_gauges_and_delays(self):
        for changes in [{"mean_queue_wait_ms": 2}, {"avg_throughput_eps": 0},
                        {"avg_util_pct": 2}, {"max_consumer_lag": 2.5}]:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                report.check_row(self.data[0] | changes, self.plan[0])


if __name__ == "__main__":
    unittest.main()
