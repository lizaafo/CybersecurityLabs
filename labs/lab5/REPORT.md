# Lab 5 · Can a larger worker batch keep security alerts on time?

Elizabetha Afonin · HIT · Introduction to AI-Based Cybersecurity

I changed the maximum worker batch from 1 to 64 while keeping the encoder, model, event source and consumer count fixed. This separates the effect of the batch cap from the other changes between the first two reference stages.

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

## Results

<!-- BEGIN LAB5 STREAM RESULTS -->

**Partial results.** The course CPU benchmark is complete. The streaming measurements, ClickStack figures and conclusions about queue performance are pending.

### Tools warm-up

The [full offline benchmark](offline/course.csv) used the course timing loop with seed 123, two repeats for sklearn-single and five for the other engines. Throughput uses the sum of median preparation and median inference times for each batch.

| Engine | Rows | Preparation (ms) | Inference (ms) | Events/s |
| --- | ---: | ---: | ---: | ---: |
| sklearn-single | 1 | 0.474 | 32.910 | 30.0 |
| sklearn-batch | 64 | 0.198 | 13.724 | 4,597.0 |
| Treelite, one thread | 64 | 0.140 | 2.723 | 22,358.1 |
| Treelite, automatic | 64 | 0.200 | 1.807 | 31,881.1 |

The one-thread Treelite benchmark reached 23,337.8 EPS with 16 rows, slightly above its throughput at 64 rows. Throughput depends on batch size, and a larger cap does not guarantee a larger actual batch.

### Analysis

1. **Asynchronous ingestion.** A successful POST means that the broker accepted a write. Queueing, processing and alert logging follow. A fast HTTP response can coincide with a late alert.
2. **Little’s Law.** During a stable interval at 40 users, use mean lag divided by mean scored EPS over the same four-second bins, including zeros. A burst peak divided by a run-wide rate mixes different times and cannot estimate a percentile.
3. **Batching and compilation.** Offline inference per row fell from 32.9100 ms to 0.2144 ms, then 0.0425 ms for the first three configurations above. The first transition also changes encoding and removes a repeated model call. Streaming data must establish which step saves more under load.
4. **Amdahl’s Law.** For Treelite auto at 64 rows, preparation occupied 0.200 / 2.007 ≈ 9.97% of the batch. Eliminating all inference would give at most 2.007 / 0.200 ≈ 10.04× speedup. In Stage 3 the blocking lookup alone caps one worker at 1,000 / 2 = 500 EPS, half the target peak, even with instant inference.
5. **Model server.** The remote timer includes serialization, HTTP and the server batching window. A shared model can be useful when combining requests offsets those costs or workers share scarce accelerator memory.
6. **Partitions and threads.** One partition can feed only one active consumer in a group. Three of four workers would be idle. One thread per worker limits CPU oversubscription.
7. **Scaling.** The next change at ten times the traffic depends on measured queue recovery, late alerts and realized batch size in both pairs.

<!-- END LAB5 STREAM RESULTS -->

## Earlier CPU pilot

Before the streaming study, I timed 64 fixed synthetic events in six alternating pairs. One batched call was faster than 64 separate calls in all six pairs. The median within-pair ratio was 56.18×. This pilot used pandas 3.1.1 outside the course lock. It motivated the hypothesis and is excluded from the course measurements and SLA decisions. [Timings](offline/paired.csv) · [Environment](offline/summary.json) · [Method](offline_cpu.py).
