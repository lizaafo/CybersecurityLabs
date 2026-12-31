# Lab 5 · Can a larger worker batch keep security alerts on time?

Elizabetha Afonin · HIT · Introduction to AI-Based Cybersecurity · 31 December 2026

[Comparison CSV](exports/lab5_comparison.csv) · [HTTP and alert counts](exports/observations.json) · [Run settings](run_plan.json) · [Reproduction](README.md)

**Both bursts with a batch cap of 64 passed the course SLA. Both runs with a cap of 1 failed.** In the more closely matched pair, raising the cap cut peak lag from 2,022 to 36 events. One alert still arrived late. An SLA on the 95th percentile allows individual delays above the limit.

## 1. Environment and method

I ran the [HIT pipeline](https://github.com/melofon/HIT-ai-cybersecurity-labs/tree/7107014f98397cccfb4ff2c35374a6cb1da566b8/labs/lab5%20Accelerated%20AI) locally on an Apple M3 with eight cores and 16 GiB of RAM, running macOS 27.2.1. The [locked environment](uv.lock) used Python 3.13.2, scikit-learn 1.10.0, Treelite 4.8.1 and Locust 2.48.0. Docker hosted Redpanda and ClickStack. All inference ran on the CPU, including the separate server in Stage 5.

The generator produced 4,000 normal and 350 anomalous events. A stratified split assigned 3,262 to training and 1,088 to testing. The Isolation Forest used seed 42, 250 trees and contamination 0.08. The maximum absolute difference between the sklearn and Treelite scores was 2.98 × 10⁻⁹. The synthetic holdout F1 was 1.0000. Some synthetic anomalies use distinct devices and cities, so this result says little about real traffic.

I used [headless Locust](study_locust.py) and the same benchmark and comparison functions as the course Streamlit app. Each trial started a fresh consumer group at the end of its topic. The settings were five target POSTs/s per user, a 30% compromised-user weight, one inference thread, 10% trace sampling and up to 15 seconds of draining after traffic stopped. The weight does not guarantee exactly 30% attack events.

**A run passes when end-to-end p95 is at most 1,000 ms and peak lag is at most 500 events.** I used the [course exporter](src/lab5/export.py) for both decisions. It estimates p95 from cumulative event histograms and caps the estimate at the observed maximum. In each four-second interval it sums worker averages for lag and throughput and averages worker utilization. Live dashboard tiles use their own intervals and aggregation.

## 2. Tools warm-up

### Offline throughput

With the load generator idle, I ran the [course benchmark](offline/course.csv) with seed 123, two repeats for sklearn-single and five for the other engines. Throughput uses the median preparation and inference times for a batch.

| Engine | Rows | Preparation (ms) | Inference (ms) | Events/s |
| --- | ---: | ---: | ---: | ---: |
| sklearn-single | 1 | 0.474 | 32.910 | 30.0 |
| sklearn-batch | 1 | 0.031 | 17.579 | 56.8 |
| sklearn-batch | 64 | 0.198 | 13.724 | 4,597.0 |
| Treelite, one thread | 64 | 0.140 | 2.723 | 22,358.1 |
| Treelite, automatic | 64 | 0.200 | 1.807 | 31,881.1 |

### HTTP, utilization and latency

The `warmup` run used one Treelite worker, a cap of 64 and one event per POST. The runner changed the manual target from five to 40 users at 20.02 s and added five users per second. I excluded ramp-up from the HTTP comparison.

| Users | Interval after start | Successful POSTs | RPS | HTTP p95 |
| ---: | --- | ---: | ---: | ---: |
| 5 | 5–18 s | 325 | 25.00 | 29 ms |
| 40 | 32–49 s | 3,083 | 181.35 | 270 ms |

All 5,618 POSTs succeeded and the worker scored 5,618 events. HTTP timing ends at broker acknowledgement. End-to-end timing follows the event through the queue to scoring. Tile 5 showed a **13.96%** peak in worker utilization and 11% CPU in the interval starting at 09:31:15 (UTC+2). The dashboard showed 275 ms p95. The export recorded 11.4% peak utilization, **273.94 ms p95 and 28 events of peak lag**, so `warmup` passed both limits.

### Following a late alert

Twelve of 1,738 alerts exceeded one second. At 09:31:31.791, the detector flagged a synthetic login by `user_079` on `win-10`. The attack label, **T1110 Brute Force** tag and anomaly score **0.09558** came from the teaching pipeline.

| Measurement | Duration |
| --- | ---: |
| Production to worker receipt, including transit and batch collection | 1,434.68 ms |
| Production to scoring | 1,444.16 ms |
| Worker span for the 40-event batch | 14.646 ms |
| Inference inside that span | 7.176 ms |

The event was already late when it reached the worker. The worker span includes telemetry after scoring. Adding the entire span to the queue wait would overstate the event latency.

<details>
<summary>ClickStack identifiers for the synthetic alert</summary>

Event `1f1194b4-f9e6-4051-a0bb-dcfce20af0b4` belongs to trace `8acaae5fe5fbad7702faae818d047230` and worker span `1685fbd933bfb83a`. I matched the event and batch in `warmup` using both the trace and span IDs.

</details>

## 3. Reference experiments

The `burst` profile used 5 → 40 → 5 users for 10, 15 and 20 seconds, one event per POST and one partition. For `attack_surge` the phases lasted 10, 30 and 15 seconds, with five events per POST and four partitions. Peak targets were 200 and 1,000 events/s (EPS).

Incoming EPS is successful POSTs × events per POST divided by actual load duration. Peak scored EPS is a four-second peak. The two rates cover different intervals.

| Run | Incoming EPS | Peak scored EPS | Peak lag | Peak busy | E2E p95 (ms) | SLA |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| exp0_baseline | 57.23 | 10.8 | 2,301 | 99.0% | 48,966.65 | FAIL |
| exp1_batch | 65.00 | 186.9 | 45 | 81.5% | 691.00 | PASS |
| exp2_treelite | 76.18 | 195.6 | 14 | 15.3% | 246.96 | PASS |
| exp3_one_worker | 533.88 | 336.7 | 17,122 | 93.6% | 29,699.36 | FAIL |
| exp4_scaled | 548.88 | 980.3 | 151 | 69.8% | 426.18 | PASS |
| exp5_dynbatch | 569.16 | 968.3 | 1,781 | 90.4% | 7,559.10 | FAIL |

### Stages 0–2 · Scoring the burst

**0. One event at a time.** One sklearn-single worker scored only 410 of 2,578 counted events before shutdown. The last worker status still showed 2,206 waiting and the 15-second drain timed out.

![ClickStack with all three filters set to exp0_baseline, showing the gap between produced and processed events](report_assets/clickstack_dashboard.png)

*Figure 1. The dashboard counted 150 alerts across 29 hosts. Its p95 tile reads 55,568 ms. The CSV estimator caps p95 at the largest observed latency of 48,966.65 ms. The line reaching zero at the edge of the chart does not establish recovery.*

**1. Micro-batching.** Switching to sklearn-batch with a cap of 64 let the worker share each scoring call across an average of 10.48 events. The queue drained in 1.23 s despite a higher arrival rate.

**2. Compiled inference.** Treelite kept the fast encoder and cap of 64. Peak utilization fell from 81.5% to 15.3%, leaving spare capacity even as incoming EPS rose to 76.18. The queue drained in 1.30 s.

### Stages 3–5 · Scaling through a surge

**3. Blocking lookup.** I switched to the surge, capped worker batches at 16 and added a simulated 2 ms threat-intelligence lookup per event. One Treelite worker spent an average 2.28 ms per row on lookups and 0.31 ms on inference. The queue still held work at the 15-second timeout.

**4. Four workers.** Four partitions let the workers overlap those waits. Peak lag fell from 17,122 to 151, p95 fell from 29,699.36 to 426.18 ms and late alerts fell from 4,233 to four. The queue drained in 1.88 s. The CSV records a peak health warning of `OVERLOADED` while both course SLA limits passed. Those checks use different thresholds.

**5. Shared inference.** I kept four workers and moved Treelite to a local HTTP server with a 64-row target and a 15 ms batching window. At 25.2 s, during the surge, `/health` showed **1,198 requests, 493 batches and 14,894 rows**. That works out to 2.43 requests and 30.2 rows per server batch. The queue drained in 0.84 s after traffic stopped, but both SLA limits had already been exceeded.

![ClickStack trace for exp5_dynbatch linking producer, worker and inference server, with four requests and 25 rows selected](report_assets/trace_waterfall.png)

*Figure 2. Trace `ab6f077f21e97915920219a249e2b131` spans 72.1 ms. The selected server batch combined four requests into 25 rows. The first request waited 15.691 ms for the batch and Treelite ran for 2.783 ms. The short server bar starts after batch collection.*

### Detection and delivery

I compared the [model counters](exports/lab5_comparison.csv) with [unique alerts](exports/observations.json) by run and event ID. All 11 runs matched, with zero duplicate rows. A late alert took over 1,000 ms from production to scoring. Recall uses only labelled attacks that reached the model. Precision was 100% on scored synthetic alerts in every run.

| Stage | Sent | Scored | Attacks scored | Detected | Missed | Recall | Late alerts |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 0 | 2,578 | 410 | 151 | 150 | 1 | 99.3% | 143 |
| 1 | 2,951 | 2,965 | 973 | 968 | 5 | 99.5% | 20 |
| 2 | 3,441 | 3,461 | 1,110 | 1,104 | 6 | 99.5% | 14 |
| 3 | 29,880 | 15,855 | 4,913 | 4,875 | 38 | 99.2% | 4,233 |
| 4 | 30,425 | 30,450 | 9,480 | 9,421 | 59 | 99.4% | 4 |
| 5 | 31,705 | 31,800 | 9,860 | 9,802 | 58 | 99.4% | 2,591 |

For example, the Stage 0 alert on `win-16` for `user_072` (T1110) spent 48,884.37 of its 48,966.65 ms waiting. In Stages 4 and 5, recall rounded to the same 99.4%, yet the late share rose from 4/9,421 (0.04%) to 2,591/9,802 (26.43%).

A final in-flight POST can reach the broker after Locust stops counting, so the scored total can slightly exceed the sent counter. A large shortfall at timeout leaves events without a measured verdict or latency. These differences cannot establish event loss.

## 4. Own experiment · Isolating the worker batch cap

**Question.** How much of the delay can I remove by changing the worker cap alone, while keeping the Stage 1 engine?

**Hypothesis.** Raising the cap from 1 to 64 will cut the mean of two peak lag measurements by at least 50%. The worker can spread the cost of one model call over several rows. In the offline benchmark, sklearn-batch needed 17.579 ms for one row and 13.724 ms for a full batch of 64.

**Load and change.** Both settings used `burst`, one event per POST, `secops.raw.1p`, one sklearn-batch worker, one thread, the same encoder and model, and no lookup. I changed only `batch_size` and assigned a fresh ID to each run. I ran pair 1 before → after and pair 2 after → before to reduce order bias. I set a ±5% tolerance for the difference in mean incoming EPS within each pair, separate from the course SLA.

| Run | Cap | Mean rows | Incoming EPS | Peak scored EPS | Peak lag | Peak busy | E2E p95 (ms) | SLA |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| custom_before_1 | 1 | 1.00 | 81.40 | 78.7 | 2,022 | 98.6% | 35,406.89 | FAIL |
| custom_after_1 | 64 | 12.24 | 80.54 | 204.6 | 36 | 31.3% | 210.30 | PASS |
| custom_before_2 | 1 | 1.00 | 78.77 | 43.7 | 2,457 | 98.5% | 45,765.80 | FAIL |
| custom_after_2 | 64 | 10.20 | 83.29 | 203.8 | 22 | 21.6% | 97.19 | PASS |

![ClickStack dashboard for custom_after_1 with matching produced and processed curves, 1,162 alerts and 30 hosts](report_assets/custom_experiment.png)

*Figure 3. In `custom_after_1`, the processed volume caught up with arrivals. The dashboard shows 211 ms p95 and 18% peak busy time at its displayed resolution. The table uses the export values of 210.30 ms and 31.3%.*

| Run | Sent | Scored | Attacks scored | Detected | Missed | Recall | Late | Drain |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| custom_before_1 | 3,675 | 3,112 | 967 | 962 | 5 | 99.5% | 837 | Timeout |
| custom_after_1 | 3,634 | 3,634 | 1,166 | 1,162 | 4 | 99.7% | 1 | 0.73 s |
| custom_before_2 | 3,565 | 1,452 | 466 | 464 | 2 | 99.6% | 325 | Timeout |
| custom_after_2 | 3,755 | 3,755 | 1,202 | 1,192 | 10 | 99.2% | 0 | 1.35 s |

**Conclusion.** The observed reduction met the 50% target. Mean peak lag fell from 2,239.5 to 29 events, a **98.71% reduction**. Mean peak utilization fell from 98.55% to 26.45%. Late alerts fell from 1,162 of 1,426 to one of 2,354 among logged detections. The one late alert on `win-20` in `custom_after_1` waited 1,000.98 ms and reached scoring at 1,042.47 ms.

Pair 1 stayed within the load tolerance (−1.05%) and peak lag fell **98.22%**. Pair 2 showed the same direction under a higher input rate (+5.73%), outside my tolerance. I would repeat that pair before treating the two-pair percentage as a precise estimate of the effect of batching alone. The before runs also timed out, so their latency estimates exclude unscored events.

## 5. Analysis questions

### 1. How could ingestion succeed while detection fell behind?

Stage 0 had **0 failures in 2,578 POSTs**, with HTTP p95 of 560 ms. Peak lag reached 2,301 events and end-to-end p95 reached 48,966.65 ms. Redpanda could acknowledge new messages while the worker was still scoring older ones. A monitor limited to HTTP failures would have missed 143 late alerts out of 150.

### 2. What does Little’s Law predict during warm-up?

I used three complete four-second intervals from 35.76 to 47.76 s, after the ramp to 40 users and the throughput window had settled. The [paired samples](exports/observations.json) had lags of 9, 7.5 and 28.5 events and scored rates of 194.745, 196.425 and 179.465 EPS.

**Mean wait ≈ 15 events / 190.212 EPS = 0.0789 s.** The measured mean for the full warm-up was 77.63 ms. The three rates were fairly close, but lag rose in the last interval, so this is a short-window estimate. Dividing peak lag by a whole-burst rate mixes different periods. Even under steady flow, Little’s Law estimates a mean and cannot recover p95.

### 3. Which improvement saved more inference time?

**Stage 0 → 1 saved 121.58 ms** (136.01 → 14.43 ms), compared with **13.79 ms** for Stage 1 → 2 (14.43 → 0.64 ms). The exporter averages batch inference time divided by batch size, weighting each batch equally. Offline inference per row went from 32.9100 to 0.2144 to 0.0425 ms at batch sizes 1, 64 and 64. The larger absolute saving came first in both tests. Stage 1 also introduced a fast encoder and removed a repeated model call, which motivated the separate cap experiment.

### 4. Where does Amdahl’s Law limit the gain?

For Treelite auto at 64 rows, preprocessing took **0.200 / 2.007 = 9.97%** of total time. With free inference the maximum speedup would be **2.007 / 0.200 ≈ 10.04×** using the rounded medians. In Stage 3 the blocking lookup alone limited a worker to 1,000 / 2 = 500 EPS, half the target peak. Eliminating the 0.31 ms inference cost would still leave the worker unable to keep up.

### 5. When is a shared model server worth the cost?

Stage 4 → 5 raised worker-side mean inference from **0.49 to 2.43 ms per row (+1.94 ms)**. That timer includes encoding the HTTP payload, transport, waiting to merge requests and receiving the result. The server did merge requests, but the small model was already fast in process. I would consider a shared server for a large model that must share scarce accelerator memory or when larger batches save enough compute time to cover the round trip.

### 6. Why do partitions and thread counts matter?

On `secops.raw.1p`, a consumer group can assign its one partition to only one worker. Three of four workers would be idle. With four partitions the workers can run concurrently. Setting `--threads 1` keeps each Treelite instance from trying to use all eight cores at once and leaves CPU time for the producer and telemetry.

### 7. What surprised me, and what would I change at ten times the traffic?

I expected the worker to need nearly full batches. It averaged only **12.24 and 10.20 rows** with a cap of 64, yet both runs drained in under 1.4 seconds. At ten times the target burst, about 2,000 EPS, I would first move to a four-partition topic and compare one worker with four on that same topic, keeping the cap at 64. I would raise the load in steps and track actual arrivals, recovery and late alerts. Stage 4 tested a different engine and workload, so it cannot establish capacity for this burst.

<details>
<summary>Earlier CPU pilot and scope</summary>

Before the streaming runs, I timed 64 fixed synthetic events in six alternating pairs. The median ratio of 64 separate calls to a batched call was 56.18×. This pilot used pandas 3.1.1 outside the course lock. I excluded it from all course tables and SLA decisions. [Timings](offline/paired.csv) · [Environment](offline/summary.json) · [Method](offline_cpu.py).

</details>
