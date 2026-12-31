"""Observe the course workload and reproduce the two manual warm-up settings."""
import json
from pathlib import Path
from time import time

from locust import events
from locust.stats import RequestStats
from lab5 import locustfile as course
from lab5.locustfile import NormalWorkstationUser, CompromisedHostUser  # Locust discovery

# Use the standard Locust response-time buckets for the two steady intervals.
WINDOWS = ((5, 5, 18), (40, 32, 49))
windows = {users: RequestStats() for users, _, _ in WINDOWS}
state = {}


@events.test_start.add_listener
def start(environment, **kwargs):
    # Pipeline readiness and OTel startup precede the measured clock.
    environment.shape_class.reset_time()
    state.update(start=time(), run_id=environment.parsed_options.run_id)


@events.request.add_listener
def record(request_type, name, response_time, response_length, exception, **kwargs):
    if state.get("run_id") != "warmup":
        return
    elapsed = time() - state["start"]
    for users, lo, hi in WINDOWS:
        if lo <= elapsed < hi:
            stats = windows[users]
            stats.log_request(request_type, name, response_time, response_length)
            if exception:
                stats.log_error(request_type, name, exception)


def http(stats, seconds):
    total = stats.total
    return dict(seconds=round(seconds, 3), requests=total.num_requests,
                failures=total.num_failures, rps=round(total.num_requests / seconds, 2),
                http_p95_ms=total.get_response_time_percentile(0.95) if total.num_requests else None)


class StudyShape(course.LabWorkloadShape):
    """Use the unchanged course pipeline, including its readiness barrier and drain."""
    def tick(self):
        target = super().tick()
        if "start" not in state:
            return target
        elapsed = time() - state["start"]
        if state["run_id"] == "warmup" and target is not None:
            if elapsed >= 20 and "edit_s" not in state:
                state["edit_s"] = elapsed
                self.runner.environment.parsed_options.num_users = 40
            if "edit_s" in state:
                target = (40, 5) if elapsed - state["edit_s"] < 30 else None
        if target is None:
            state["duration"] = elapsed
        return target


@events.test_stop.add_listener
def finish(environment, **kwargs):
    if "duration" not in state or environment.process_exit_code or environment.runner.exceptions:
        return
    state["http"] = http(environment.stats, state["duration"])
    if state["run_id"] == "warmup":
        state["windows"] = {str(n): dict(http(windows[n], b-a), interval_s=[a, b])
                            for n, a, b in WINDOWS}
    path = Path("reports") / (state["run_id"] + ".json")
    path.write_text(json.dumps(state, indent=2) + "\n")
