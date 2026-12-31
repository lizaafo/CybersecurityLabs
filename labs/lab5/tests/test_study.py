"""Check orchestration offline. No test starts a producer or connects to Docker."""
from types import SimpleNamespace
import sys
import unittest
from unittest.mock import patch, Mock

import run_study as study


class StudyTests(unittest.TestCase):
    def test_local_plan(self):
        for run in study.RUNS:
            command = study.command(run)
            self.assertEqual(command[command.index("--host") + 1], "http://127.0.0.1:8082")
            self.assertNotIn("--run-time", command)
            for key, value in run.items():
                self.assertEqual(command[command.index("--"+key.replace("_", "-"))+1], str(value))

    def test_drain(self):
        self.assertEqual(study.drain("INFO Queue drained in 0.27 s"), "0.27 s")
        self.assertEqual(study.drain("Drain limit reached, backlog may remain"), "timeout (15 s)")
        with self.assertRaises(ValueError):
            study.drain("worker exited unexpectedly")

    def test_partition_counts(self):
        one = SimpleNamespace(error=None, partitions={0})
        four = SimpleNamespace(error=None, partitions=set(range(4)))
        study.check_topics({"secops.raw.1p": one, "secops.raw.4p": four})
        with self.assertRaises(RuntimeError):
            study.check_topics({"secops.raw.1p": one, "secops.raw.4p": one})

    def test_local_defaults_only(self):
        config = Mock()
        config.load_settings.return_value = SimpleNamespace(pandaproxy_url="http://example.invalid")
        with patch.dict(sys.modules, {"lab5.config": config}), self.assertRaises(ValueError):
            study.local_settings()

    def test_manual_edit_after_readiness(self):
        course = Mock()
        class Original:
            def tick(self):
                return 5, 5
        course.LabWorkloadShape = Original
        package = Mock(locustfile=course)
        locust = Mock()
        locust.events.test_start.add_listener = lambda f: f
        modules = {"lab5": package, "lab5.locustfile": course,
                   "locust": locust, "locust.stats": Mock()}
        import importlib.util
        spec = importlib.util.spec_from_file_location("study", study.HERE / "study_locust.py")
        adapter = importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules, modules):
            spec.loader.exec_module(adapter)
        shape = adapter.StudyShape()
        env = Mock()
        env.parsed_options.run_id = "warmup"
        shape.runner = Mock(environment=env)
        with patch.object(adapter, "time", side_effect=[100, 119, 120, 149, 150]):
            adapter.start(env)
            env.shape_class.reset_time.assert_called_once()
            self.assertEqual(shape.tick(), (5, 5))
            self.assertEqual(shape.tick(), (40, 5))
            self.assertEqual(shape.tick(), (40, 5))
            self.assertIsNone(shape.tick())
            self.assertEqual(adapter.state["duration"], 50)
