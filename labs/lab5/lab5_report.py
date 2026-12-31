"""Check submitted measurements or write a separate analysis of a local rerun."""
import argparse
import csv
import json
import math
import sys
from pathlib import Path
from statistics import mean

ROOT = Path(__file__).resolve().parent
PLAN = json.loads((ROOT / "run_plan.json").read_text(encoding="utf-8"))
BEGIN = "<!-- BEGIN LAB5 STREAM RESULTS -->"
END = "<!-- END LAB5 STREAM RESULTS -->"
COUNTS = ("produced_events", "processed_events", "max_consumer_lag", "attacks_scored",
          "true_positives", "anomalies_detected", "missed_attacks", "false_positives")
TIMES = ("mean_queue_wait_ms", "mean_preprocess_ms", "mean_inference_ms", "mean_enrich_ms",
         "mean_e2e_ms", "p95_e2e_ms", "p99_e2e_ms", "max_e2e_ms")
METRICS = (*COUNTS, *TIMES, "avg_batch_size", "avg_throughput_eps", "peak_throughput_eps",
           "avg_util_pct", "max_util_pct")
LOAD_TOLERANCE = 0.05  # Our pairwise check, independent of the course SLA.


def planned_runs():
    """Return a new list of complete Locust parameter dictionaries, in execution order."""
    return [PLAN["defaults"] | run for run in PLAN["runs"]]


def check_row(row, config):
    def require(condition, message):
        if not condition:
            raise ValueError(f"{config['run_id']}: {message}")

    def number(key):
        try:
            value = float(row[key])
        except (TypeError, ValueError):
            raise ValueError(f"{config['run_id']}: missing or invalid {key}") from None
        require(math.isfinite(value) and value >= 0, f"invalid {key}")
        return value

    for key, expected in (config | PLAN["sla"]).items():
        actual = row[key] if isinstance(expected, str) else number(key)
        require(actual == expected, f"{key} should be {expected}, got {actual}")
    r = {key: number(key) for key in METRICS}
    for key in COUNTS:
        require(r[key].is_integer(), f"{key} must be a whole number")
        r[key] = int(r[key])
    require(r["produced_events"] > 0 and r["processed_events"] > 0, "empty run")
    require(r["produced_events"] % config["produce_batch"] == 0, "partial producer batch")
    require(1 <= r["avg_batch_size"] <= min(config["batch_size"], r["processed_events"]),
            "invalid worker batch size")
    require(r["avg_util_pct"] <= r["max_util_pct"] <= 100, "invalid utilization")
    require(0 < r["avg_throughput_eps"] <= r["peak_throughput_eps"], "missing or invalid throughput")
    require(r["p95_e2e_ms"] <= r["p99_e2e_ms"] <= r["max_e2e_ms"], "inconsistent percentiles")
    require(r["mean_queue_wait_ms"] <= r["mean_e2e_ms"] <= r["max_e2e_ms"], "inconsistent delays")
    exceeded = []
    if r["p95_e2e_ms"] > PLAN["sla"]["sla_p95_ms"]:
        exceeded.append("p95")
    if r["max_consumer_lag"] > PLAN["sla"]["sla_lag"]:
        exceeded.append("lag")
    sla = "FAIL" if exceeded else "PASS"
    require(row["sla_status"] == sla, f"expected {sla} under course thresholds")
    tp, attacks, alerts = r["true_positives"], r["attacks_scored"], r["anomalies_detected"]
    require(tp + r["missed_attacks"] == attacks, "attack counts disagree")
    require(tp + r["false_positives"] == alerts, "alert counts disagree")
    require(attacks + r["false_positives"] <= r["processed_events"], "counts exceed scored events")
    for key, denominator in (("precision_pct", alerts), ("recall_pct", attacks)):
        if denominator:
            r[key] = number(key)
            require(r[key] == round(100 * tp / denominator, 1), f"inconsistent {key}")
        else:
            require(row[key] == "", f"{key} should be blank")
            r[key] = None
    return config | r | {"sla_status": sla, "limits": ", ".join(exceeded) or None,
                         "gap": r["produced_events"] - r["processed_events"]}


def read_export(path):
    expected = {run["run_id"]: run for run in planned_runs()}
    required = set(next(iter(expected.values()))) | set(PLAN["sla"]) | set(METRICS)
    required.update(("sla_status", "precision_pct", "recall_pct"))
    checked = {}
    with path.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f, strict=True)
        header = reader.fieldnames or []
        if len(header) != len(set(header)):
            raise ValueError("Repeated column name")
        missing = required.difference(header)
        if missing:
            raise ValueError("Fresh course export required. Missing fields: " + ", ".join(sorted(missing)))
        for row in reader:
            if None in row or None in row.values():
                raise ValueError(f"Malformed row {reader.line_num}")
            name = row["run_id"]
            if name not in expected or name in checked:
                raise ValueError(f"Unexpected or repeated run ID: {name}")
            checked[name] = check_row(row, expected[name])
    missing = expected.keys() - checked.keys()
    if missing:
        raise ValueError("Missing runs: " + ", ".join(sorted(missing)))
    return [checked[name] for name in expected]


def table(rows, fields):
    def line(values):
        return "| " + " | ".join("—" if v is None else str(v) for v in values) + " |"
    return "\n".join([line(fields.values()), line(["---"] * len(fields)),
                      *(line(r[k] for k in fields) for r in rows)])


def _batch_experiment(by_id, admitted_eps):
    pairs = [(by_id[f"custom_before_{i}"], by_id[f"custom_after_{i}"]) for i in (1, 2)]
    before, after = zip(*pairs)

    def load(r):
        if admitted_eps is None:
            return r["produced_events"]
        value = admitted_eps.get(r["run_id"])
        if not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0:
            raise ValueError(f"{r['run_id']}: missing or invalid admitted EPS")
        return value

    a, b = (mean(r["max_consumer_lag"] for r in group) for group in (before, after))
    loads = [(load(x), load(y)) for x, y in pairs]
    changes = [(y - x) / x for x, y in loads]
    measure = "admitted EPS" if admitted_eps is not None else "sent events"
    comparison = (
        f"From cap 1 to cap 64, {measure} went from {loads[0][0]:,.2f} to {loads[0][1]:,.2f} "
        f"({changes[0]:+.2%}) in pair 1 and from {loads[1][0]:,.2f} to {loads[1][1]:,.2f} "
        f"({changes[1]:+.2%}) in pair 2. I used ±{LOAD_TOLERANCE:.0%} per pair as a load check."
    )
    if admitted_eps is None:
        comparison += " The CSV gives counts only. Durations and arrival rates remain unverified."
    comparable = all(abs(c) <= LOAD_TOLERANCE + 1e-12 for c in changes)
    effect = f"Mean peak lag across two runs per cap went from {a:,.1f} to {b:,.1f} events."
    if a:
        reduction = (a - b) / a
        direction = "reduction" if reduction >= 0 else "increase"
        result = "met" if reduction >= 0.5 else "missed"
        effect += f" The {abs(reduction):.2%} {direction} {result} the 50% reduction target."
        if comparable and admitted_eps is not None:
            verdict = "supported" if reduction >= 0.5 else "rejected"
            effect += f" The two pairs {verdict} the hypothesis at comparable mean arrival rates."
    else:
        effect += " The percentage is undefined at a zero baseline. The hypothesis is inconclusive."
    if not comparable:
        effect += " The load difference makes the effect of batch size alone inconclusive."

    avg_batch = mean(r["avg_batch_size"] for r in after)
    signals = [f"With a cap of 64, batches averaged {avg_batch:.2f} events across runs."]
    for key, label, unit in [("p95_e2e_ms", "Mean run p95", " ms"), ("max_util_pct", "Mean peak utilization", "%")]:
        x, y = (mean(r[key] for r in group) for group in (before, after))
        signals.append(f"{label} went from {x:.2f}{unit} to {y:.2f}{unit}.")
    if avg_batch > 1:
        signals.append("The worker could share one scoring call across several events.")
    else:
        signals.append("The rounded means give no evidence of shared scoring calls.")
    if any(r["gap"] > 0 for r in (*before, *after)):
        signals.append("Events still waiting at shutdown cannot contribute to the recorded p95.")

    if any(r["sla_status"] == "FAIL" for r in after):
        next_step = (
            "At ten times the traffic, I would first compare one and four workers on the same "
            "four-partition topic. At least one cap-64 run already breached the SLA. "
            "Independent workers can score separate partitions concurrently."
        )
    else:
        next_step = (
            "Both cap-64 trials passed. I would first raise the burst in steps toward ten times "
            "the traffic and measure when lag stops clearing, then test parallel workers at that rate."
        )
    return "\n\n".join([comparison, effect, " ".join(signals), next_step])


def analysis(rows, admitted_eps=None):
    """Return the CSV evidence for questions 3, 5 and 7 from read_export() rows.

    Optional admitted_eps maps the four custom run IDs to successful events per
    second over actual load time, excluding startup and drain.
    """
    by_id = {r["run_id"]: r for r in rows}
    stages = [by_id[run["run_id"]] for run in PLAN["runs"][1:7]]
    s0, s1, s2, _, s4, s5 = [r["mean_inference_ms"] for r in stages]
    # The exporter rounds these batch-normalized means to hundredths of a millisecond.
    d01, d12 = round(s1 - s0, 2), round(s2 - s1, 2)
    if min(d01, d12) >= 0:
        finding = "Neither step reduced the reported mean."
    elif d01 == d12:
        finding = "The two reductions were equal at the precision of the CSV."
    else:
        larger = "0 → 1" if d01 < d12 else "1 → 2"
        finding = f"Stages {larger} gave the larger saving."
    q3 = (
        f"Mean inference time went from {s0:.2f} to {s1:.2f} to {s2:.2f} ms per event "
        f"through Stages 0–2. The successive changes were {d01:+.2f} and {d12:+.2f} ms. "
        f"{finding} Stage 1 also changes feature encoding and replaces two model calls with one. "
        "Stage 2 keeps the encoder and batch cap while switching to Treelite."
    )
    q5 = (
        f"Worker-side inference averaged {s4:.2f} ms per event in Stage 4 and {s5:.2f} ms in Stage 5 "
        f"({s5 - s4:+.2f} ms). The remote timer includes serialization, HTTP and any wait during "
        f"the server's {stages[5]['max_wait_ms']} ms batching window. A shared server can help when combining "
        "requests saves enough model time to cover those costs or when several workers need one "
        "copy of a large model in accelerator memory."
    )
    return {3: q3, 5: q5, 7: _batch_experiment(by_id, admitted_eps)}


def render(rows, include_analysis=True, admitted_eps=None, source="exports/lab5_comparison.csv"):
    result = ["### Streaming measurements", f"Source [course export]({source}). "
              "The SLA requires both p95 ≤ 1,000 ms and peak lag ≤ 500 events. "
              "Lag is the largest sum of four-second worker averages. Peak EPS counts scored events."]
    for title, group in [("Warm-up", rows[:1]), ("Reference runs", rows[1:7]),
                         ("Controlled batch experiment", rows[7:])]:
        result += ["#### " + title, table(group, {
            "run_id": "Run", "batch_size": "Cap", "avg_batch_size": "Mean batch",
            "peak_throughput_eps": "Peak EPS", "max_consumer_lag": "Peak lag",
            "max_util_pct": "Peak busy %", "p95_e2e_ms": "p95 ms", "sla_status": "SLA",
            "limits": "Exceeded"})]
    result += ["#### Where time went", table(rows, {
        "run_id": "Run", "mean_queue_wait_ms": "Queue ms", "mean_preprocess_ms": "Prep ms",
        "mean_inference_ms": "Inference ms", "mean_enrich_ms": "Lookup ms", "mean_e2e_ms": "E2E ms"}),
        "Queue and E2E use individual events. The worker divides processing times by batch size "
        "and the exporter averages these ratios equally across batches. They need not sum to E2E.",
        "#### Detection quality on scored events", table(rows, {
            "run_id": "Run", "produced_events": "Sent", "processed_events": "Scored", "gap": "Sent − scored",
            "attacks_scored": "Attacks", "true_positives": "TP", "missed_attacks": "FN",
            "false_positives": "FP", "precision_pct": "Precision %", "recall_pct": "Recall %"}),
        "Precision and recall cover scored events only. A dash marks an undefined percentage."]
    if any(r["gap"] > 0 for r in rows):
        result.append("A positive gap may reflect a backlog at drain timeout or incomplete counters. "
                      "It cannot establish how many events were lost.")
    if any(r["gap"] < 0 for r in rows):
        result.append("A negative gap can occur when the broker accepts a final POST after counting stops. "
                      "Reused run IDs and missing counters also warrant checking.")
    if include_analysis:
        answers = analysis(rows, admitted_eps)
        for number, title in [(3, "Batching and compilation"), (5, "Shared model server"), (7, "Scaling further")]:
            result += [f"#### {number}. {title}", answers[number]]
    return "\n\n".join(result)


def update_report(path, content):
    original = path.read_text(encoding="utf-8")
    if original.count(BEGIN) != 1 or original.count(END) != 1 or original.index(BEGIN) > original.index(END):
        raise ValueError("Expected one marked measurement section in REPORT.md")
    start = original.index(BEGIN) + len(BEGIN)
    path.write_text(original[:start] + "\n\n" + content + "\n\n" + original[original.index(END):],
                    encoding="utf-8")


def incoming(counts, batch):
    req, failed, sec = counts["requests"], counts["failures"], counts["seconds"]
    if not (0 <= failed <= req and req > 0 and math.isfinite(sec) and sec > 0
            and counts["http_p95_ms"] is not None):
        raise ValueError("Invalid or incomplete Locust statistics")
    return (req - failed) * batch / sec


def verified_rates(rows, support):
    """Join HTTP and alert counters to the graded CSV without needing Docker."""
    if set(support) != {r["run_id"] for r in rows}:
        raise ValueError("Run IDs differ between the comparison and observations")
    rates = {}
    for row in rows:
        name = row["run_id"]
        data = support[name]
        http = data["http"]
        rates[name] = incoming(http, row["produce_batch"])
        if (http["requests"] - http["failures"]) * row["produce_batch"] != row["produced_events"]:
            raise ValueError(f"{name}: inconsistent HTTP and producer counts")
        if (data["unique_alerts"] != row["anomalies_detected"]
                or not isinstance(data["late_alerts"], int)
                or not 0 <= data["late_alerts"] <= data["unique_alerts"] or data["duplicate_rows"] != 0):
            raise ValueError(f"{name}: check missing, late or repeated alert rows")
    return rates


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--plan", action="store_true", help="Print full settings without sending traffic")
    mode.add_argument("--write", action="store_true", help="Write the local rerun to reports/analysis.md")
    args = parser.parse_args()
    if args.plan:
        print(json.dumps(planned_runs(), indent=2))
        return 0
    try:
        if args.write:
            from writeup import complete
            draft = ROOT / "reports/analysis.md"
            rows = read_export(ROOT / "reports/comparison.csv")
            content = complete(rows, ROOT)
            if not draft.exists():
                draft.write_text("# Lab 5 · Local measurements\n\n" + BEGIN + "\n" + END + "\n",
                                 encoding="utf-8")
            update_report(draft, content)
            print("Wrote reports/analysis.md. The submitted report is unchanged.")
        else:
            rows = read_export(ROOT / "exports/lab5_comparison.csv")
            support = json.loads((ROOT / "exports/observations.json").read_text())
            print(render(rows, admitted_eps=verified_rates(rows, support)))
    except (ValueError, OSError, KeyError, csv.Error) as error:
        print(f"Report unchanged. {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
