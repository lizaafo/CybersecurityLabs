"""Join reviewed run IDs with the locally captured counters for the report."""
import json

import evidence
import lab5_report as report
from lab5_report import incoming

FIGURES = {
    "clickstack_dashboard.png": "Stage 0 · exp0_baseline · ClickStack queue and latency",
    "trace_waterfall.png": "Stage 5 · exp5_dynbatch · producer, worker and dynamic batching server",
    "custom_experiment.png": "Controlled test · custom_after_1 · worker cap 64",
}


def figure(folder, name):
    path = folder / "report_assets" / name
    if not path.is_file():
        return f"**Pending capture** — {FIGURES[name]}."
    with path.open("rb") as image:
        if image.read(8) != b"\x89PNG\r\n\x1a\n":
            raise ValueError(f"Invalid PNG signature in {name}")
    return f"![{FIGURES[name]}](report_assets/{name})"


def _read(path):
    return json.loads(path.read_text())


def load(rows, folder):
    root = folder / "reports"
    telemetry = _read(root / "telemetry.json")
    local = {}
    for r in rows:
        key = r["run_id"]
        rec = _read(root / f"{key}.json")
        info = telemetry["runs"][key]
        if (rec["run_id"] != key or info["starts"] != 1 or
                abs(rec["start"] - info["start_ms"] / 1000) > 2 or
                info["model_alerts"] != r["anomalies_detected"]):
            raise ValueError(f"Check that the local and exported records match for {key}")
        local[key] = rec
    return _read(root / "benchmark.json"), local, telemetry


def observations(rows, folder):
    """Export only the supporting measurements that the course CSV omits."""
    _, local, telemetry = load(rows, folder)
    runs = {}
    for row in rows:
        name = row["run_id"]
        rec, metrics = local[name], telemetry["runs"][name]
        runs[name] = {"http": rec["http"], "drain": rec["drain"],
                      **{k: metrics[k] for k in ("unique_alerts", "late_alerts", "duplicate_rows")}}
    warm = local["warmup"]
    runs["warmup"].update(edit_s=round(warm["edit_s"], 3), windows=warm["windows"],
                         bins=telemetry["warmup"]["bins"])
    remote = local["exp5_dynbatch"]
    if remote["server"]:
        health = remote["server"]
        runs["exp5_dynbatch"]["server"] = {
            "offset_s": round(health["at"] - remote["start"], 3),
            **{k: health[k] for k in ("total_requests", "total_batches", "total_rows",
                                     "avg_dynamic_batch_rows")}}
    return runs


def benchmark_summary(bench):
    lookup = {(x["engine"], x["batch_size"]): x for x in bench["rows"]}
    samples = [lookup[k] for k in (("sklearn-single", 1), ("sklearn-batch", 64),
                                   ("treelite (1T)", 64), ("treelite (auto)", 64))]
    auto = samples[-1]
    total = auto["total_ms"]
    if not 0 < auto["preprocess_ms"] <= total:
        raise ValueError("Cannot estimate Amdahl's bound with these rounded medians")
    share = auto["preprocess_ms"] / total
    bound = (f"For Treelite auto at 64 rows, preparation took {auto['preprocess_ms']:.3f} of "
             f"{total:.3f} ms ({share:.2%}). With the same preparation and zero inference time, "
             f"the batch could run at most {1/share:.2f}× faster. The estimates use rounded medians.")
    summary = report.table(samples, {"engine": "Engine", "batch_size": "Rows", "preprocess_ms": "Prep ms",
                                     "inference_ms": "Inference ms", "throughput_eps": "EPS"})
    costs = [r["inference_ms"]/r["batch_size"] for r in samples[:3]]
    comparison = ("Offline inference per row at these batch sizes was "
                  f"{costs[0]:.4f}, {costs[1]:.4f} and {costs[2]:.4f} ms respectively. "
                  "Stream batches can be smaller than their caps.")
    return summary, comparison, bound


def complete(rows, folder):
    bench, local, telemetry = load(rows, folder)
    offline, comparison, bound = benchmark_summary(bench)
    records = []
    rates = {}
    for r in rows:
        key = r["run_id"]
        info = telemetry["runs"][key]
        observed = local[key]["http"]
        rates[key] = incoming(observed, r["produce_batch"])
        records.append(dict(run=key, rate=round(rates[key], 2), **observed, cpu=info["cpu_peak"],
                            recovery=info["recovery"], drain=local[key]["drain"]))
    warm, zero, _, _, three, four, five = rows[:7]
    windows = local["warmup"]["windows"]
    for w in windows.values():
        incoming(w, 1)
    http = records[1]
    answers = report.analysis(rows, rates)
    figures = [figure(folder / "reports", name) for name in FIGURES]
    sla = "Both limits held." if not warm["limits"] else f'Exceeded limits were {warm["limits"]}.'
    health = local["exp5_dynbatch"]["server"]
    server = "No peak server sample was available."
    if health and health["total_batches"]:
        offset = health["at"] - local["exp5_dynbatch"]["start"]
        server = (f"At {offset:.1f} s the server had received {health['total_requests']} requests "
                  f"and processed {health['total_rows']} rows in {health['total_batches']} batches "
                  f"({health['avg_dynamic_batch_rows']} rows per batch). Counters are cumulative.")
    q2 = telemetry["warmup"]
    delay = ("The paired observations above were insufficient for a numerical estimate."
             if q2["delay_s"] is None else
             f"The paired four-second intervals above give an estimated mean wait of {q2['delay_s']:.4f} s.")
    parts = [
        f"Measured on {bench['system']} with {bench['cpu']}, {bench['cores']} physical cores, "
        f"{bench['ram_gib']} GiB RAM and Python {bench['python']}. The synthetic holdout F1 was "
        f"{bench['training']['test_f1']:.4f}. [Comparison CSV](comparison.csv).",
        "### Tools warm-up",
        "The [course benchmark](benchmark.json) used seed 123 and an idle producer. "
        "Throughput is based on median preparation and inference times, with two repeats "
        "for sklearn-single and five for each other engine.", offline,
        report.table([dict(users=n, **windows[n]) for n in ("5", "40")],
                     dict(users="Users", interval_s="Interval (s)", rps="RPS", failures="Failed POSTs",
                          http_p95_ms="HTTP p95 ms")),
        f"The clock started after worker readiness. The manual user target changed at "
        f"{local['warmup']['edit_s']:.2f} s. HTTP timing ends at the broker acknowledgement. "
        "End-to-end timing also covers queueing and worker processing. "
        f"Warm-up peak busy time was {warm['max_util_pct']}% in the four-second export. "
        f"At p95 {warm['p95_e2e_ms']} ms and peak lag {warm['max_consumer_lag']}, "
        f"the warm-up verdict was **{warm['sla_status']}**. {sla}",
        report.render(rows, include_analysis=False, source="comparison.csv"),
        "### Load, recovery and shutdown",
        report.table(records, dict(run="Run", seconds="Load s", rate="In EPS", failures="HTTP errors",
                                   http_p95_ms="HTTP p95 ms", cpu="Peak CPU %", recovery="Zero lag",
                                   drain="Drain")),
        "In EPS uses successful requests × events per POST divided by load duration. CPU is the largest "
        "reported process sample. Zero lag gives the start of the first zero four-second bucket after "
        "the last positive one, relative to run start. The drain clock begins when traffic stops. A "
        "timeout can exclude queued events from the latency distribution.",
        figures[0],
        f"With a 2 ms lookup, scaling from one to four workers changed peak scored throughput from "
        f"{three['peak_throughput_eps']} to {four['peak_throughput_eps']} EPS and peak lag from "
        f"{three['max_consumer_lag']} to {four['max_consumer_lag']} events. Stage 5 kept four "
        f"workers and used the remote engine. Its p95 was {five['p95_e2e_ms']} ms. {server}",
        figures[1], evidence.markdown(telemetry), "### Controlled experiment", figures[2],
        answers[7].rsplit("\n\n", 1)[0],
        "### Analysis", "#### 1. HTTP success and detection delay",
        f"Stage 0 had {http['failures']} failed POSTs out of {http['requests']} "
        f"({http['failures']/http['requests']:.2%}) and HTTP p95 of {http['http_p95_ms']} ms. "
        f"Lag peaked at {zero['max_consumer_lag']} events and E2E p95 reached {zero['p95_e2e_ms']} ms. "
        "Redpanda can acknowledge writes while the consumer is still scoring earlier batches.",
        "#### 2. Little’s Law", delay + " Peak lag and mean throughput refer to different points "
        "in a burst. Even a matched steady-state ratio estimates a mean and cannot recover p95.",
        "#### 3. Batching and compilation", answers[3] + " " + comparison,
        "#### 4. Amdahl’s Law", bound + f" Stage 3 measured {three['mean_enrich_ms']} ms per lookup "
        f"and {three['mean_inference_ms']} ms per inference. The blocking 2 ms lookup alone limits "
        "a worker to 500 EPS even with instantaneous inference.",
        "#### 5. Shared model serving", answers[5],
        "#### 6. Partitions and threads", PARTITIONS,
        "#### 7. The batch cap and tenfold traffic",
        "The distinction that matters is between the configured cap and the observed batch size. "
        + answers[7].rsplit("\n\n", 1)[1]]
    return "\n\n".join(parts)


PARTITIONS = ("One partition can feed only one active consumer in a group. Three of four workers "
              "would be idle. One inference thread per worker keeps four concurrent workers from "
              "each trying to use all CPU cores.")
