# Lab 5 · Can a larger worker batch keep security alerts on time?

Elizabetha Afonin · HIT · Introduction to AI-Based Cybersecurity

The controlled experiment changes the maximum worker batch from 1 to 64 while keeping the encoder, model, event source and consumer count fixed. This separates the effect of the batch cap from the other changes between the first two reference stages.

## Environment and method

Apple M3, eight cores, 16 GiB RAM, macOS 27.2.1, Python 3.13.2. The [course environment](uv.lock) uses scikit-learn 1.10.0, Treelite 4.8.1 and Locust 2.48.0. The [reproduction steps](README.md) use the [HIT implementation](https://github.com/melofon/HIT-ai-cybersecurity-labs/blob/7107014f98397cccfb4ff2c35374a6cb1da566b8/labs/lab5%20Accelerated%20AI/STUDENT_GUIDE.md).

The course generator produced 4,000 normal and 350 anomalous examples. A stratified split assigned 3,262 examples to training and 1,088 to testing. Training used seed 42, 250 trees and contamination 0.08. The held-out synthetic F1 was 1.0000. The largest absolute difference between sklearn and Treelite scores in the conversion check was 2.98 × 10⁻⁹. The generator uses distinct device and city lists for some anomalies. This score cannot establish performance on real traffic or the timeliness of alerts.

The [run plan](run_plan.json) fixes five POSTs per user per second, a 30% compromised-user weight, one inference thread, 10% trace sampling and a 15-second drain limit. Each run starts a new consumer group at the end of the topic. The course SLA requires both end-to-end p95 ≤ 1,000 ms and peak lag ≤ 500 events.

| Reference run | Load and scoring change | Reason |
| --- | --- | --- |
| exp0_baseline | Burst, one event per POST, one partition, one sklearn-single worker | Measure the queue when the full pipeline scores one event at a time. |
| exp1_batch | Same burst, sklearn-batch, cap 64 | Share a model call across rows and use the fast encoder. |
| exp2_treelite | Same cap and encoder, single-thread Treelite | Isolate the change in model runtime. |
| exp3_one_worker | Longer surge, five events per POST, four partitions, cap 16, one worker, 2 ms lookup per event | Test a blocking operation at a target peak of 1,000 EPS. |
| exp4_scaled | Four workers with the same lookup and surge | Overlap lookups on separate partitions. |
| exp5_dynbatch | Four workers, shared server, 64 rows or 15 ms per server batch | Compare request merging with the cost of a round trip. |

The burst uses 5, 40 and 5 users for 10, 15 and 20 seconds. The surge extends the middle phase to 30 seconds and ends with 15 seconds at five users. A POST can carry several events. The producer rate, consumer cap and server batch size refer to different points in the pipeline.

## Controlled experiment design

**Hypothesis.** Sharing a scoring call across multiple events will reduce the mean of the two peak lag measurements by at least 50% when the cap rises from 1 to 64.

Both settings use the Stage 1 engine and burst. The first pair runs `custom_before_1` then `custom_after_1`. The second runs `custom_after_2` then `custom_before_2` to reduce bias from run order. I compare mean peak lag, observed batch size, p95 and busy time. I check that admitted EPS differs by at most 5% within each pair. That tolerance is my experimental choice. A zero baseline makes percentage reduction undefined. Two repeats per setting give a descriptive comparison.

## A late alert during warm-up

The manual run started with five users and switched to 40 after 20.02 s. Tile 5 of the course dashboard showed **13.96% busy time** and **11% CPU** in the peak interval beginning at 09:31:15 local time. The warm-up dashboard showed 275 ms end-to-end p95. One of its 1,738 logged alerts still arrived late.

At 09:31:31.791, the detector flagged a synthetic login by `user_079` on `win-10`. The event carried the attack label, a T1110 Brute Force tag and an anomaly score of 0.09558. The tag describes the scenario assigned by the teaching pipeline.

| ClickStack measurement | Time |
| --- | ---: |
| Producer timestamp to worker receipt, including transport and batch collection | 1,434.68 ms |
| End to end, from production to scoring | 1,444.16 ms |
| Worker span for the 40-event batch | 14.646 ms |
| Inference inside that span | 7.176 ms |

The event exceeded one second before the worker even received it. The worker span includes telemetry after scoring, so adding its whole duration to queue wait would overstate the event’s end-to-end latency.

<details>
<summary>Match this synthetic alert to its worker batch</summary>

Search Logs for event `1f1194b4-f9e6-4051-a0bb-dcfce20af0b4` in `warmup`. The matching trace is `8acaae5fe5fbad7702faae818d047230` and the worker span ID is `1685fbd933bfb83a`. All dashboard times are from 31 December 2026, UTC+2.

</details>

## Results

<!-- BEGIN LAB5 STREAM RESULTS -->

**Partial results.** The CPU benchmark, warm-up and Stages 0–4 finished. Stage 5, the two controlled pairs and the full ClickHouse comparison are pending.

### Tools warm-up

The [full offline benchmark](offline/course.csv) used the course timing loop with seed 123, two repeats for sklearn-single and five for the other engines. Throughput uses the sum of median preparation and median inference times for each batch.

| Engine | Rows | Preparation (ms) | Inference (ms) | Events/s |
| --- | ---: | ---: | ---: | ---: |
| sklearn-single | 1 | 0.474 | 32.910 | 30.0 |
| sklearn-batch | 64 | 0.198 | 13.724 | 4,597.0 |
| Treelite, one thread | 64 | 0.140 | 2.723 | 22,358.1 |
| Treelite, automatic | 64 | 0.200 | 1.807 | 31,881.1 |

The one-thread Treelite benchmark reached 23,337.8 EPS with 16 rows, slightly above its throughput at 64 rows. Throughput depends on batch size, and a larger cap does not guarantee a larger actual batch.

The manual run used Treelite with one worker and a cap of 64. All 5,618 POSTs succeeded. The worker scored 5,618 events. The alerts covered 30 synthetic hosts.

| Users | Interval after start | POSTs | RPS | HTTP p95 |
| ---: | --- | ---: | ---: | ---: |
| 5 | 5–18 s | 325 | 25.00 | 29 ms |
| 40 | 32–49 s | 3,083 | 181.35 | 270 ms |

The 40-user phase reached 90.7% of the 200 RPS target. Each user waits for a response before issuing the next POST. The HTTP p95 at this setting exceeded the 200 ms request interval.

### Reference runs through Stage 4

| Run | Load (s) | POSTs | Failures | Admitted EPS | HTTP p95 (ms) | Drain |
| --- | --- | --- | --- | --- | --- | --- |
| warmup | 50.266 | 5618 | 0 | 111.77 | 230 | 1.52 s |
| exp0_baseline | 45.05 | 2578 | 0 | 57.23 | 560 | timeout (15 s) |
| exp1_batch | 45.397 | 2951 | 0 | 65.0 | 400 | 1.23 s |
| exp2_treelite | 45.171 | 3441 | 0 | 76.18 | 240 | 1.30 s |
| exp3_one_worker | 55.968 | 5976 | 0 | 533.88 | 290 | timeout (15 s) |
| exp4_scaled | 55.431 | 6085 | 0 | 548.88 | 280 | 1.88 s |

Admitted EPS is the number of successful POSTs times events per POST, divided by the measured load duration. The second and third bursts achieved higher arrival rates than Stage 0 and still drained in under 1.4 seconds. The baseline timed out after 15 seconds. For the surge with a blocking lookup, four workers drained in 1.88 seconds at a slightly higher input rate than the one-worker run, which timed out.

![Stage 0 dashboard with all three filters set to exp0_baseline](report_assets/clickstack_dashboard.png)

The blue processed series stayed below arrivals during the burst. The last worker status still showed a lag of 2,206. The line reaching zero at the chart boundary cannot establish that the queue drained. Locust recorded a timeout.

### Analysis

1. **Asynchronous ingestion.** Stage 0 recorded zero failures in 2,578 POSTs. HTTP p95 was 560 ms. ClickStack showed an end-to-end p95 of 55,568 ms and a backlog of more than 2,000 events. The broker acknowledged the writes while the worker was still scoring older events.
2. **Little’s Law.** During a stable interval at 40 users, use mean lag divided by mean scored EPS over the same four-second bins, including zeros. A burst peak divided by a run-wide rate mixes different times and cannot estimate a percentile.
3. **Batching and compilation.** Offline inference per row fell from 32.9100 ms to 0.2144 ms, then 0.0425 ms for the first three configurations above. The first transition also changes encoding and removes a repeated model call. Streaming data must establish which step saves more under load.
4. **Amdahl’s Law.** For Treelite auto at 64 rows, preparation occupied 0.200 / 2.007 ≈ 9.97% of the batch. Eliminating all inference would give at most 2.007 / 0.200 ≈ 10.04× speedup. In Stage 3 the blocking lookup alone caps one worker at 1,000 / 2 = 500 EPS, half the target peak, even with instant inference.
5. **Model server.** The remote timer includes serialization, HTTP and the server batching window. A shared model can be useful when combining requests offsets those costs or workers share scarce accelerator memory.
6. **Partitions and threads.** One partition can feed only one active consumer in a group. Three of four workers would be idle. One thread per worker limits CPU oversubscription.
7. **Scaling.** The next change at ten times the traffic depends on measured queue recovery, late alerts and realized batch size in both pairs.

<!-- END LAB5 STREAM RESULTS -->

## Earlier CPU pilot

Before the streaming study, I timed 64 fixed synthetic events in six alternating pairs. One batched call was faster than 64 separate calls in all six pairs. The median within-pair ratio was 56.18×. This pilot used pandas 3.1.1 outside the course lock. It motivated the hypothesis and is excluded from the course measurements and SLA decisions. [Timings](offline/paired.csv) · [Environment](offline/summary.json) · [Method](offline_cpu.py).
