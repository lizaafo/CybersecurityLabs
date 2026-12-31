"""Offline checks. All input records stay in memory."""
import importlib.util
import json
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import Mock, patch

spec = importlib.util.spec_from_file_location("evidence", Path(__file__).resolve().parents[1] / "evidence.py")
ev = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ev)


class TestEvidence(unittest.TestCase):
    def test_guard(self):
        with patch.object(ev, "_query", return_value=[]) as query:
            ev.guard_run(None, "warmup")
            query.assert_called_once()
            query.side_effect = [[{"name": "otel_metrics_sum"}], [{"1": 1}]]
            with self.assertRaisesRegex(ValueError, "already"):
                ev.guard_run(None, "warmup")
            with self.assertRaises(ValueError):
                ev.guard_run(None, "a'b")
            query.side_effect = ConnectionError()
            with self.assertRaises(ConnectionError):
                ev.guard_run(None, "warmup")

    def test_window(self):
        bins = {t: {"lag": 4, "eps": 10} for t in range(28000, 49000, 4000)}
        bins[32000]["lag"] = 0
        self.assertAlmostEqual(ev._window(0, bins)["delay_s"], 0.3)
        self.assertAlmostEqual(ev._window(100, bins)["delay_s"], 0.4)
        del bins[36000]
        self.assertIsNone(ev._window(0, bins)["delay_s"])
        self.assertIsNone(ev._window(0, {})["delay_s"])

    def test_recovery(self):
        self.assertEqual(ev.recovery(0, {}), "missing")
        bins = {0: {"lag": 0}}
        self.assertEqual(ev.recovery(0, bins), "always zero")
        bins.update({4000: {"lag": 1}, 8000: {"lag": 0}, 12000: {"lag": 4}})
        self.assertEqual(ev.recovery(0, bins), "unobserved")
        bins[16000] = {"lag": 0}
        self.assertEqual(ev.recovery(500, bins), "15.5 s")

    def test_collection(self):
        api = Mock()
        api.fetch_run_summary.return_value.to_dict.return_value = [
            dict(run_id="warmup", anomalies_detected=3, processed_events=8)]
        api.fetch_mitre_breakdown.return_value.to_dict.return_value = [
            dict(run_id="warmup", alerts=2, duplicate_rows=1, late_alerts=1)]
        api.fetch_timeseries.return_value.to_dict.return_value = [
            dict(run_id="warmup", ts=datetime.fromtimestamp(t, timezone.utc), value=value, metric=metric)
            for t in [32, 36, 40] for metric, value in [
                ("lab5.consumer.lag", 0), ("lab5.worker.throughput_eps", 10)]]
        start = dict(run_id="warmup", starts="1", start_ms="0")
        alert = dict(run_id="warmup", event_id="e1", host="h", username="u", technique="t",
                     label="attack", queue_ms="1100", score="0.7", e2e_ms=1110, duration_ms=None)
        with patch.dict(sys.modules, {"lab5.export": api}), patch.object(ev, "_query") as query:
            query.side_effect = [[start], [], [alert]]
            data = ev.collect(None, ["warmup"])
            self.assertEqual(json.loads(json.dumps(data)), data)
            self.assertEqual(data["runs"]["warmup"]["duplicate_rows"], 1)
            self.assertIn("No warm-up alert could be linked", ev.markdown(data))
            alert.update(trace_id="abc", duration_ms=3.51)
            self.assertIn("3.510 ms", ev.markdown(data))
            query.side_effect = [[dict(start, starts="2")]]
            with self.assertRaisesRegex(ValueError, "exactly one"):
                ev.collect(None, ["warmup"])
