# Lab 5 · How much does batching alone help detection under load?

Elizabetha Afonin · HIT · Introduction to AI-Based Cybersecurity

**Working draft.** The offline sklearn measurements are complete. Treelite and the streaming runs are pending. All measured results below come from the local CPU experiment.

## Environment and procedure

The course code is [revision e4522c9](https://github.com/melofon/HIT-ai-cybersecurity-labs/tree/e4522c9283c5d98a0788617e262c864a72255e29/labs/lab5%20Accelerated%20AI). The preliminary CPU test used macOS 27.2.1, an eight-core Apple M3 and 16 GB of RAM. The available Python 3.13.2 environment had scikit-learn 1.9.1, NumPy 2.5.5 and pandas 3.1.1. The course project requires pandas below 3. Its locked environment was unavailable for this measurement.

[Run plan](run_plan.json) lists the settings in execution order. `python3 lab5_report.py --plan` expands the defaults for the Locust form. Each run needs a fresh ID, and the previous workers must finish before the next run starts. A run ID labels data. It does not set any parameters.

The planned rate is 5 requests per second per user, with a compromised-user weight of 30%. The settings use one Treelite thread, 10% trace sampling and a 15-second drain limit. The shared server can combine up to 64 rows within a 15 ms window in the reference configuration.

## Preliminary CPU measurements

A single sklearn-batch call scored the same 64 events faster than 64 separate calls in all six pairs. The median **within-pair speedup was 56.18×**. I alternated which setting ran first and used the same fitted forest, encoder and inputs. Every score and prediction matched the single-event reference for this block.

| Calls for the same 64 events | Median elapsed time | Observed range |
| --- | ---: | ---: |
| 64 calls of one event | 1,034.74 ms | 726.01–1,361.23 ms |
| One call of 64 events | 17.53 ms | 15.96–18.58 ms |

The [paired timings](offline/paired.csv) include Python call overhead. For each pair, I divided the time for 64 calls by the time for one call, then took the median of the six ratios. These are repeated timings of a fixed block. They measure the benefit of sharing work across a full batch. A real worker may receive fewer events and must wait for them to arrive.

The separate [course timing loop](offline/cpu.csv) gave 15.0 EPS for sklearn-single at size 1, and 34.1 and 756.6 EPS for sklearn-batch at sizes 1 and 64. It adds the median preparation and inference times from two or five repeats, respectively. Timings varied substantially between this loop and the later paired measurements. Absolute capacity needs rechecking on an idle machine in the course environment.

[Training results](offline/summary.json) cover 3,262 training rows and 1,088 held-out rows from the course generator. The sklearn pipeline and fast encoder agreed on all 1,088 decisions. Synthetic anomalies draw from separate city and device lists, so perfect classification on this split says little about real traffic.

To reproduce the offline subset, run `python3 offline_cpu.py` in this directory with the versions above. The [script](offline_cpu.py) uses the supplied event generator and keeps the fitted model in memory. The [tests](tests/test_offline_cpu.py) compare both scoring methods, training code and timing loop against the course source. This experiment cannot measure queue lag, end-to-end p95 or SLA compliance.

## Tools warm-up

The offline benchmark measures CPU scoring throughput without the stream. The manual run uses Treelite, one worker, a batch cap of 64 and one event per POST. The plan starts at five users, moves to 40 after 20 seconds, and allows at least 30 seconds at the second setting before collecting the dashboard evidence.

| Evidence to collect | Source |
| --- | --- |
| Repeat sklearn in the course environment and measure one-thread Treelite EPS for 64 rows | Offline benchmark |
| RPS, failure rate and HTTP p95 for both user counts | Locust charts |
| Peak utilization, average lag and scored EPS over the same stable interval | ClickStack metrics |
| One alert's event ID, host, user, technique, score, label and queue delay | ClickStack logs |
| Batch duration for that event | Worker trace |
| Verdict, p95 and lag compared with both limits | Streamlit full-run export |

## Reference experiments

| Run | What changes and why |
| --- | --- |
| exp0_baseline | Score each event through the full sklearn pipeline to measure backlog under a burst. |
| exp1_batch | Use a faster encoder and a single scoring call for up to 64 events. The custom experiment isolates the batch cap. |
| exp2_treelite | Keep the fast encoder and batch cap, then use Treelite to measure the change in inference cost. |
| exp3_one_worker | Raise the target peak to 1,000 events/s with five events per POST. Add 2 ms of blocking lookup time per event on a four-partition topic with a cap of 16. |
| exp4_scaled | Increase from one to four workers to overlap the blocking lookups across partitions. |
| exp5_dynbatch | Replace local scoring with a shared model server. During the peak, record requests and batches from its health endpoint to check whether it merges calls. |

## Controlled experiment

The first two reference stages change the encoder, scoring calls and batch size together. How much can the batch cap alone reduce queue growth?

**Hypothesis.** Raising the cap from 1 to 64 with the same sklearn-batch engine will reduce mean peak lag across two runs by at least 50% because a single scoring call can serve several events. A zero baseline would make that percentage undefined. Peak utilization, actual mean batch size and end-to-end p95 will show whether the change helps or introduces additional waiting.

Each pair uses the Stage 1 burst with the same topic, producer settings, engine and worker count. The first pair runs cap 1 then 64. The second reverses the order to reduce bias from a warmer machine. Two repeats per setting support a descriptive comparison. Measured arrival rates should be checked for differences before interpreting the effect.

## Measurements

<!-- BEGIN LAB5 STREAM RESULTS -->

No streaming export has been validated. The comparison tables and hypothesis verdict are pending.

<!-- END LAB5 STREAM RESULTS -->

To refresh the tables after collecting the 11 runs, save the course export as `exports/lab5_comparison.csv`. Preview it with `python3 lab5_report.py`, then use `python3 lab5_report.py --write`. The check covers IDs, configuration, counts and SLA arithmetic. The CSV alone cannot verify run duration, reused IDs merged by ClickHouse, or screenshot provenance.

## Evidence and interpretation

The required figures are the Stage 0 dashboard, the three-service trace from Stage 5 and a dashboard from the custom experiment. Check late alerts separately, compare unique logged event IDs with the model alert counter, and inspect a delayed host. No screenshots or host-level observations have been supplied yet.

### 1. Asynchronous ingestion

The HTTP acknowledgement ends before the worker scores an event. Even when every POST succeeds, the queue can grow if arrival EPS exceeds scoring EPS. Compare Stage 0 HTTP p95 and failures with the lag and end-to-end p95.

### 2. Little’s Law

For a stable warm-up interval, divide mean queue depth by mean scored events per second over the same interval. This estimates mean waiting time in seconds. Mixing burst peak lag with run-wide average throughput does not estimate a latency percentile.

### 3. Batching and compilation

The larger of the two inference-time reductions is an empirical question. The first transition also removes duplicate scoring and changes feature preparation. Compare the streaming results with the offline benchmark and the two controlled pairs before attributing the difference to batching.

### 4. Amdahl’s Law

For Treelite in automatic thread mode at 64 rows, the preparation share is preparation time divided by total time. The ideal speedup from eliminating inference is the reciprocal of this share. Stage 3 has a separate ceiling of 500 events/s per worker from the 2 ms lookup alone, even with instant model scoring.

### 5. Shared model server

Stage 5 includes serialization, HTTP and time waiting for other requests in worker-side inference time. Stage 4 performs local scoring. A server can still help when expensive models share accelerator memory or large batches offset the added delay. Check the server request and batch counters before crediting any gain to merging.

### 6. Partitions and threads

Within one consumer group, a single partition can supply only one worker at a time. The other three would be idle. A single inference thread per worker limits CPU oversubscription when four workers run concurrently.

### 7. Scaling further

The first change at ten times the traffic depends on the observed bottleneck. Check arrival and scored EPS, lag recovery and late alerts together. A conclusion about the custom experiment requires both measured pairs.
