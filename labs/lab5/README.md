# Lab 5 · Accelerated AI

[Experiment report](REPORT.md) · [Comparison CSV](exports/lab5_comparison.csv) · [Supporting measurements](exports/observations.json) · [Run settings](run_plan.json)

Can one worker keep up with a burst of security events? With the same sklearn-batch engine, raising the batch cap from 1 to 64 cut peak lag from 2,022 to 36 events in the closest load match. Both cap-64 runs passed the latency and queue limits. The second pair exceeded my ±5% input-rate tolerance, so the exact effect needs another repeat.

## Check the saved measurements

From `labs/lab5/`, use Python 3.11–3.13. This check uses the standard library and sends no traffic.

```bash
python3 lab5_report.py
```

It checks all 11 run IDs, settings, SLA decisions, detection counts, successful requests and unique alert totals. The [offline benchmark](offline/course.csv) is separate from the streaming measurements.

## Repeat the study locally

Use a clean checkout, Docker with Compose, uv and a fresh Lab 5 ClickStack dataset. Keep the default loopback settings and leave `.env` absent. On macOS or Linux, start Docker and run the following from this directory.

```bash
./run.command
python3 lab5_report.py --write
```

The [runner](run_study.py) installs the [locked environment](uv.lock), tests and trains the model, then benchmarks it before traffic starts. It checks the Redpanda topics and runs [Locust](study_locust.py) headlessly. A restart resumes after completed runs. The runner rejects reused IDs from an unrelated or incomplete series.

Repeat results go to `reports/comparison.csv`, `reports/observations.json` and `reports/analysis.md`. The tracked report and evidence stay unchanged. To add new figures to that local analysis, import the [course dashboard](dashboards/lab5_clickstack.json) in [ClickStack](http://127.0.0.1:8080/dashboards/import). Select the run interval and use the following filenames under `reports/report_assets/`, then repeat the second command.

| File | View |
| --- | --- |
| `clickstack_dashboard.png` | Set charts, alerts and traces to `exp0_baseline`. |
| `trace_waterfall.png` | In Traces, open an `exp5_dynbatch` trace with the producer, worker and inference server. |
| `custom_experiment.png` | Set all three filters to `custom_after_1`. |

Use `docker compose stop` after reviewing the measurements to keep the data.

## Attribution

The [HIT starter](https://github.com/melofon/HIT-ai-cybersecurity-labs/tree/e4522c9283c5d98a0788617e262c864a72255e29/labs/lab5%20Accelerated%20AI) supplies the pipeline, app, model, event generator, workload, dashboard and course tests. The [student guide](https://github.com/melofon/HIT-ai-cybersecurity-labs/blob/7107014f98397cccfb4ff2c35374a6cb1da566b8/labs/lab5%20Accelerated%20AI/STUDENT_GUIDE.md) defines the reference runs and SLA. My work covers the paired experiment, [CPU pilot](offline_cpu.py), automation, [telemetry checks](evidence.py), results and analysis.
