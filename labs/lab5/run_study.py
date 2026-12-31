"""Reproduce the planned HIT Lab 5 runs, one local Locust process per ID."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import sys
import time

import lab5_report as report

HERE = Path(__file__).resolve().parent
CACHE = HERE / "reports"
CSV = HERE / "exports/lab5_comparison.csv"
RUNS = report.planned_runs()
IDS = [r["run_id"] for r in RUNS]


def write(path, data):
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(data, indent=2, allow_nan=False) + "\n")
    temp.replace(path)


def local_settings():
    from lab5.config import load_settings
    settings = load_settings()
    expected = dict(pandaproxy_url="http://127.0.0.1:8082", kafka_bootstrap="127.0.0.1:9092",
                    otlp_endpoint="http://127.0.0.1:4318", clickhouse_url="http://127.0.0.1:8123",
                    inference_server_url="http://127.0.0.1:8095", models_dir=Path("models"),
                    topic_1p="secops.raw.1p", topic_4p="secops.raw.4p")
    if any(getattr(settings, key) != val for key, val in expected.items()):
        raise ValueError("Restore the course loopback endpoints, topics and local models directory.")
    if any(k.startswith("LOCUST_") for k in os.environ):
        raise ValueError("Start in a clean shell without Locust environment overrides.")
    return settings


def benchmark(settings):
    from lab5.train import train_and_export, run_offline_benchmark
    import psutil
    path = CACHE / "benchmark.json"
    lock = hashlib.sha256(Path("uv.lock").read_bytes()).hexdigest()
    if path.exists():
        saved = json.loads(path.read_text())
        if lock != saved["lock"] or fingerprints() != saved["models"]:
            raise ValueError("Model or lockfile changed since the benchmark. Keep runs separate.")
        print("Reusing the verified model and benchmark from this series.")
        return
    print("Training the course model and running the Streamlit CPU benchmark.", flush=True)
    meta = train_and_export(settings.models_dir)
    table = run_offline_benchmark(settings.models_dir)
    print(table.to_string(index=False))
    cpu = platform.processor() or platform.machine()
    if sys.platform == "darwin":
        cpu = subprocess.run(["sysctl", "-n", "machdep.cpu.brand_string"], text=True,
                             capture_output=True).stdout.strip() or platform.machine()
    write(path, dict(lock=lock, models=fingerprints(), training=meta, cpu=cpu,
                     cores=psutil.cpu_count(logical=False), logical=os.cpu_count(),
                     ram_gib=round(psutil.virtual_memory().total / 2**30, 1),
                     system=platform.platform(), python=platform.python_version(),
                     rows=table.to_dict("records")))


def fingerprints():
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
            for p in Path("models").glob("*") if p.suffix in (".joblib", ".json", ".tl")}


def check_topics(metadata):
    for topic, expected in (("secops.raw.1p", 1), ("secops.raw.4p", 4)):
        item = metadata.get(topic)
        if item is None or item.error or len(item.partitions) != expected:
            raise RuntimeError(f"{topic} must have {expected} partitions before testing.")


def wait_for_stack(settings):
    import httpx
    from confluent_kafka.admin import AdminClient
    from lab5.export import _query_clickhouse
    for _ in range(90):
        try:
            topics = httpx.get(settings.pandaproxy_url + "/topics", timeout=2,
                               headers={"Accept": "application/vnd.kafka.v2+json"}).json()
            if {settings.topic_1p, settings.topic_4p} <= set(topics):
                _query_clickhouse(settings, "SELECT 1")
                kafka = AdminClient({"bootstrap.servers": settings.kafka_bootstrap})
                check_topics(kafka.list_topics(timeout=10).topics)
                return
        except (httpx.HTTPError, ValueError, TypeError):
            pass
        time.sleep(2)
    raise RuntimeError("Check docker compose ps -a and docker compose logs redpanda-init.")


def command(run):
    args = [sys.executable, "-m", "locust", "-f", "study_locust.py", "--headless",
            "-u", "5", "-r", "5", "--host", "http://127.0.0.1:8082",
            "--exit-code-on-error", "3"]
    for key, value in run.items():
        args.extend(["--" + key.replace("_", "-"), str(value)])
    return args


def drain(log):
    match = re.search(r"Queue drained in ([\d.]+) s", log)
    if match:
        return match.group(1) + " s"
    if "Drain limit reached" in log:
        return "timeout (15 s)"
    raise ValueError("Missing drain result in Locust log")


def run_once(run):
    import httpx
    key = run["run_id"]
    path = CACHE / (key + ".json")
    log = CACHE / (key + ".log")
    sample = None
    with log.open("w") as stream:
        with subprocess.Popen(command(run), stdout=stream, stderr=subprocess.STDOUT) as proc:
            while proc.poll() is None:
                if run["engine"] == "remote":
                    try:
                        health = httpx.get("http://127.0.0.1:8095/health", timeout=1).json()
                        # Keep a timestamped high-load sample, before server shutdown.
                        if health["total_batches"] > 0:
                            if sample is None or time.time() - sample["first_batch"] <= 25:
                                sample = dict(health, at=time.time(),
                                              first_batch=sample["first_batch"] if sample else time.time())
                    except (httpx.HTTPError, ValueError, KeyError):
                        pass
                time.sleep(1)
    output = log.read_text(errors="replace")
    if proc.returncode not in (0, 3) or not path.exists() or "Pipeline failed" in output or "Forcing " in output:
        print(output[-2000:])
        raise RuntimeError(f"Inspect {log}. Do not reuse a started ID.")
    data = json.loads(path.read_text())
    if proc.returncode and not data["http"]["failures"]:
        raise ValueError(f"Unexpected Locust error in {log}")
    minimum = report.PLAN["profiles"][run["shape"]][-1][0]
    if data["duration"] + 0.2 < minimum or not data["http"]["requests"]:
        raise ValueError(f"Incomplete profile for {key}")
    data["drain"] = drain(output)
    data["server"] = sample
    write(path, data)
    print(key, data["http"], "Drain", data["drain"], flush=True)


def measure(settings):
    import evidence
    wait_for_stack(settings)
    done = []
    for run in RUNS:
        key = run["run_id"]
        path = CACHE / (key + ".json")
        if path.exists():
            saved = json.loads(path.read_text())
            if saved.get("run_id") != key or not saved.get("drain"):
                raise ValueError(f"Interrupted run {key}. Inspect its log before continuing.")
            done.append(key)
        else:
            evidence.guard_run(settings, key)
    if done != IDS[:len(done)]:
        raise ValueError("Results are out of order. Inspect reports/ before continuing.")
    if done:
        evidence.collect(settings, done)
    for i, run in enumerate(RUNS[len(done):], len(done)+1):
        print(f"[{i}/{len(RUNS)}] {run['run_id']}", flush=True)
        evidence.guard_run(settings, run["run_id"])
        run_once(run)
    time.sleep(6)  # Let the last OTLP export reach ClickHouse.
    export(settings)


def export(settings):
    import evidence
    from lab5.export import fetch_run_summary
    telemetry = evidence.collect(settings, IDS)
    write(CACHE / "telemetry.json", telemetry)
    candidate = CACHE / "comparison.csv"
    fetch_run_summary(settings, run_ids=IDS).to_csv(candidate, index=False)
    rows = report.read_export(candidate)
    if CSV.exists() and CSV.read_bytes() != candidate.read_bytes():
        raise ValueError("A different CSV already exists. Compare it with reports/comparison.csv.")
    CSV.parent.mkdir(exist_ok=True)
    CSV.write_bytes(candidate.read_bytes())
    print(report.render(rows, include_analysis=False))
    print("Verified", len(rows), "rows in", CSV)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["benchmark", "measure", "export"])
    args = parser.parse_args()
    os.chdir(HERE)
    CACHE.mkdir(exist_ok=True)
    {"benchmark": benchmark, "measure": measure, "export": export}[args.action](local_settings())
