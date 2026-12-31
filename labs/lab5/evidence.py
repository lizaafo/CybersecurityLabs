"""Read the course ClickHouse telemetry. No schema changes or writes."""
import re
from statistics import mean


def _ids(names):
    if not names or len(names) != len(set(names)) or any(
        not re.fullmatch(r"[A-Za-z0-9_.-]+", name) for name in names
    ):
        raise ValueError("Expected distinct course run IDs")
    return ", ".join(f"'{name}'" for name in names)


def _query(settings, sql):
    from lab5.export import _query_clickhouse
    return _query_clickhouse(settings, sql)


def _tables(settings):
    return {r["name"] for r in _query(settings, """
        SELECT name FROM system.tables WHERE database = currentDatabase()
        AND startsWith(name, 'otel_')""")}


def guard_run(settings, run_id):
    """Fail closed on query errors. A clean ClickStack may have no OTel tables yet."""
    literal = _ids([run_id])
    tables = _tables(settings)
    fields = {"otel_logs": "LogAttributes['lab5.run_id']",
              "otel_traces": "SpanAttributes['lab5.run_id']",
              **{f"otel_metrics_{kind}": "Attributes['run_id']"
                 for kind in ("sum", "gauge", "histogram")}}
    for table, field in fields.items():
        if table in tables and _query(settings, f"SELECT 1 FROM {table} WHERE {field} = {literal} LIMIT 1"):
            raise ValueError(f"{run_id} already has evidence in {table}. Use a fresh run ID.")


def _window(start_ms, bins):
    # 20 s at 5 users, 7 s to add 35 users, then let the worker's 5 s rate window refresh.
    points = [{"offset_s": (ts - start_ms) / 1000, **values} for ts, values in sorted(bins.items())
              if start_ms + 32000 <= ts <= start_ms + 44000]
    result = {"bins": points, "delay_s": None, "reason":
              "I used complete four-second bins from 32 to 48 s after Locust started. "
              "This allows 20 s at five users, seven seconds to reach 40 and five seconds "
              "for the throughput window to refresh. The last two seconds are excluded."}
    if (len(points) < 3 or any(not {"lag", "eps"} <= p.keys() for p in points)
            or any(abs(b["offset_s"] - a["offset_s"] - 4) > 0.001 for a, b in zip(points, points[1:]))):
        result["reason"] += " Fewer than three complete consecutive paired bins were available."
        return result
    lag = mean(p["lag"] for p in points)
    eps = mean(p["eps"] for p in points)
    result.update(mean_lag=lag, mean_eps=eps)
    if eps > 0:
        result["delay_s"] = lag / eps
    else:
        result["reason"] += " No scored throughput was recorded."
    return result


def _examples(settings, ids, traces):
    # Matching both identifiers avoids choosing another batch on a producer trace.
    join = f"""LEFT JOIN (
        SELECT TraceId, SpanId, SpanAttributes['lab5.run_id'] AS span_run,
               Duration / 1000000 AS batch_ms
        FROM otel_traces WHERE ServiceName = 'lab5-ai-worker' AND SpanName = 'worker.process_batch'
          AND SpanAttributes['lab5.run_id'] IN ({ids})
    ) AS t ON l.TraceId = t.TraceId AND l.SpanId = t.SpanId
           AND l.LogAttributes['lab5.run_id'] = t.span_run""" if traces else ""
    duration = "if(t.SpanId != '', t.batch_ms, NULL)" if traces else "NULL"
    rows = _query(settings, f"""
        SELECT LogAttributes['lab5.run_id'] AS run_id, LogAttributes['event.id'] AS event_id,
               LogAttributes['host.name'] AS host, LogAttributes['user.name'] AS username,
               LogAttributes['mitre.technique'] AS technique, LogAttributes['ml.anomaly_score'] AS score,
               LogAttributes['lab5.label'] AS label, LogAttributes['lab5.queue_wait_ms'] AS queue_ms,
               toFloat64OrNull(LogAttributes['lab5.e2e_latency_ms']) AS e2e_ms,
               l.TraceId AS trace_id, {duration} AS duration_ms
        FROM otel_logs AS l {join}
        WHERE EventName = 'security.anomaly' AND LogAttributes['lab5.run_id'] IN ({ids})
              AND LogAttributes['event.id'] != ''
        ORDER BY (run_id = 'warmup' AND isNotNull(duration_ms)) DESC, e2e_ms DESC, event_id
        LIMIT 1 BY run_id""")
    return {row["run_id"]: row for row in rows}


def recovery(start_ms, bins):
    """Start of the first four-second zero-lag bucket after the last positive one."""
    series = sorted((t, b["lag"]) for t, b in bins.items() if "lag" in b)
    if not series:
        return "missing"
    positive = [t for t, lag in series if lag > 0]
    if not positive:
        return "always zero"
    zero = next((ts for ts, lag in series if ts > positive[-1] and lag == 0), None)
    return "unobserved" if zero is None else f"{(zero-start_ms)/1000:.1f} s"


def collect(settings, run_ids):
    """Collect a JSON-safe snapshot after telemetry has flushed for the selected runs."""
    from lab5.export import fetch_mitre_breakdown, fetch_run_summary, fetch_timeseries
    names = [run_ids] if isinstance(run_ids, str) else list(run_ids)
    ids = _ids(names)
    starts = _query(settings, f"""
        SELECT LogAttributes['lab5.run_id'] AS run_id, count() AS starts,
               toUnixTimestamp64Milli(toDateTime64(min(Timestamp), 3)) AS start_ms
        FROM otel_logs WHERE EventName = 'lab5.run.start' AND LogAttributes['lab5.run_id'] IN ({ids})
        GROUP BY run_id""")
    runs = {r["run_id"]: {"starts": int(r["starts"]), "start_ms": int(r["start_ms"])} for r in starts}
    for name in names:
        if runs.get(name, {}).get("starts") != 1:
            raise ValueError(f"{name}: expected exactly one recorded run start")
    tables = _tables(settings)
    traces = "otel_traces" in tables
    alerts = _examples(settings, ids, traces)
    cpu = {}
    if "otel_metrics_gauge" in tables:
        cpu = {r["name"]: float(r["pct"]) for r in _query(settings, f"""
            SELECT Attributes['run_id'] AS name, max(Value) AS pct
            FROM otel_metrics_gauge WHERE MetricName = 'lab5.worker.cpu_pct'
                AND Attributes['run_id'] IN ({ids})
            GROUP BY name""")}
    summary = fetch_run_summary(settings, names).to_dict("records")
    breakdown = fetch_mitre_breakdown(settings, names).to_dict("records")
    series = fetch_timeseries(settings, names).to_dict("records")
    result = {"runs": {}, "warmup": None, "three_service_trace": None}
    for name in names:
        rows = [r for r in summary if r["run_id"] == name]
        if len(rows) != 1 or not rows[0]["processed_events"]:
            raise ValueError(f"{name}: expected one measured engine with scored events")
        bins = {}
        for row in series:
            key = {"lab5.consumer.lag": "lag", "lab5.worker.throughput_eps": "eps"}.get(row["metric"])
            if key and row["run_id"] == name:
                ts = int(row["ts"].timestamp() * 1000)
                bins.setdefault(ts, {})[key] = float(row["value"])
        counts = [r for r in breakdown if r["run_id"] == name]
        info = runs[name]
        info.update(recovery=recovery(info["start_ms"], bins), cpu_peak=cpu.get(name),
                    model_alerts=int(rows[0]["anomalies_detected"]), alert=alerts.get(name),
                    last_lag=next((bins[t]["lag"] for t in sorted(bins, reverse=True) if "lag" in bins[t]), None),
                    unique_alerts=sum(int(r["alerts"]) for r in counts) if counts else None,
                    duplicate_rows=sum(int(r["duplicate_rows"]) for r in counts) if counts else None,
                    late_alerts=sum(int(r["late_alerts"]) for r in counts) if counts else None)
        result["runs"][name] = info
        if name == "warmup":
            result["warmup"] = _window(info["start_ms"], bins)
    if traces and "exp5_dynbatch" in names:
        hits = _query(settings, """
            SELECT TraceId AS trace_id FROM otel_traces
            WHERE SpanAttributes['lab5.run_id'] = 'exp5_dynbatch' AND TraceId != ''
              AND ServiceName IN ('lab5-locust-producer','lab5-ai-worker','lab5-inference-server')
            GROUP BY TraceId HAVING uniqExact(ServiceName) = 3 ORDER BY min(Timestamp) LIMIT 1""")
        if hits:
            result["three_service_trace"] = hits[0]["trace_id"]
    return result


def markdown(data):
    lines = ["### Queue delay and alert delivery"]
    if data["warmup"]:
        w = data["warmup"]
        lines.append(w["reason"])
        if w["delay_s"] is not None:
            samples = ", ".join(f"{p['lag']:.2f}/{p['eps']:.2f}" for p in w["bins"])
            start, end = w["bins"][0]["offset_s"], w["bins"][-1]["offset_s"] + 4
            lines.append(f"From {start:.3f} to {end:.3f} s the lag/EPS pairs were {samples}. "
                         "Including zeros, Little’s Law gives "
                         f"{w['mean_lag']:.2f} events / {w['mean_eps']:.2f} EPS ≈ {w['delay_s']:.4f} s "
                         "of mean queue delay, assuming steady flow over these bins.")
        alert = data["runs"]["warmup"]["alert"]
        if alert:
            lines.append(f"Warm-up event `{alert['event_id']}` on `{alert['host']}` by `{alert['username']}` "
                         f"was flagged as {alert['technique']} with score {alert['score']} and synthetic "
                         f"label {alert['label']}. Queue wait was {alert['queue_ms']} ms.")
        if alert and alert["duration_ms"] is not None:
            lines.append(f"The matching worker batch took {alert['duration_ms']:.3f} ms "
                         f"in trace `{alert['trace_id']}`.")
        else:
            lines.append("No warm-up alert could be linked to a sampled worker batch.")
    lines.append("I counted each event ID once per run. A dash indicates missing logs. Late alerts exceeded 1,000 ms end to end. "
                 "A difference between model and logged counts can indicate incomplete telemetry.")
    table = ["| Run | Model alerts | Unique logged | Late | Duplicate rows |", "|---|---:|---:|---:|---:|"]
    for name, row in data["runs"].items():
        values = [row[k] for k in ("model_alerts", "unique_alerts", "late_alerts", "duplicate_rows")]
        table.append(f"| {name} | " + " | ".join("—" if v is None else str(v) for v in values) + " |")
    lines.append("\n".join(table))
    gaps = [name for name, r in data["runs"].items() if r["model_alerts"] != r["unique_alerts"]]
    if gaps:
        lines.append("Alert counts differ for " + ", ".join(gaps) +
                     ". Late counts in those runs cover only the alerts present in the logs.")
    late = [r["alert"] for r in data["runs"].values()
            if r["alert"] and (r["alert"]["e2e_ms"] or 0) > 1000]
    if late:
        a = max(late, key=lambda a: a["e2e_ms"])
        lines.append(f"In `{a['run_id']}`, event `{a['event_id']}` on synthetic host `{a['host']}` "
                     f"({a['technique']}, label {a['label']}) took {a['e2e_ms']} ms end to end, "
                     f"including {a['queue_ms']} ms before the worker received it.")
    if data.get("three_service_trace"):
        lines.append(f"Stage 5 trace `{data['three_service_trace']}` links producer, worker and inference server.")
    return "\n\n".join(lines)
