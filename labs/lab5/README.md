# Lab 5 · How much does batching reduce queue lag?

[Experiment report](REPORT.md) · [Run settings](run_plan.json) · [Offline benchmark](offline/course.csv)

The controlled experiment changes only the worker batch cap, from 1 to 64. Two pairs use the same burst in opposite orders. On the Apple M3 the locked CPU benchmark measured 56.8 and 4,597.0 events/s for these two settings with full batches. The streaming test must measure the actual batch sizes, lag and end-to-end p95.

## Reproduce the measurements

Start Docker Desktop. Use a fresh local ClickStack dataset, uv and Python 3.11–3.13. From this folder on macOS or Linux run

```bash
./run.command
```

The script installs the [locked environment](uv.lock), runs the tests, trains the course model and benchmarks it while the load generator is idle. It starts Redpanda and ClickStack on loopback. [The runner](run_study.py) checks both topics and existing run IDs, then runs [Locust](study_locust.py) headlessly. Allow the queue to drain after each trial. A completed local series can be read again without sending more traffic. The script refuses to combine existing measurements under a reused ID.

1. Open [ClickStack](http://127.0.0.1:8080/dashboards/import) and import [the dashboard](dashboards/lab5_clickstack.json) once. Match metrics, logs and traces. Choose a time range covering the runs.
2. Set all three dashboard filters to `exp0_baseline`, then to `custom_after_1`. Capture the two dashboards as `report_assets/clickstack_dashboard.png` and `report_assets/custom_experiment.png`. For `exp5_dynbatch`, open a single trace spanning the producer, worker and inference server. Save it as `report_assets/trace_waterfall.png`.
3. Check `exports/lab5_comparison.csv` against the [Streamlit comparison](app.py). The runner calls the same benchmark and export functions as Streamlit. The optional UI starts with `.venv/bin/streamlit run app.py --server.address 127.0.0.1` in an environment with OpenMP available.
4. Preview the measured section with `python3 lab5_report.py`. Use `python3 lab5_report.py --write` after checking the local evidence in `reports/`. Review the figures and conclusions before submission. Stop the services with `docker compose stop` to retain the evidence.

## Sources

The [HIT starter and student guide](https://github.com/melofon/HIT-ai-cybersecurity-labs/tree/7107014f98397cccfb4ff2c35374a6cb1da566b8/labs/lab5%20Accelerated%20AI) supply the application, model, workload, dashboard, infrastructure and course tests. My additions are the paired design, [CPU pilot](offline_cpu.py), run automation, [evidence checks](evidence.py) and [analysis](lab5_report.py). The course sample export and figures are excluded.
