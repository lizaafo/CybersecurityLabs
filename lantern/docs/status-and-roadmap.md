# Earlier status and roadmap · 10 December 2026

For the 24 December release, see the [milestone index](../README.md) and [runnable M3 baseline](../M3_BASELINE.md).

Documentation snapshot: 10 December 2026. The results below summarize the engineering record dated 6 December 2026; this documentation update did not rerun the prototype or perform new capture.

## Recorded implementation status

| Area | Recorded result and limitation |
| --- | --- |
| Offline pipeline | Deauth/disassoc processing, frame evidence, local viewer, retry accounting, and an episode evaluator implemented |
| Software checks | The recorded offline suite passed 85/85 tests; this is software verification, not a detection-accuracy result |
| Raspberry Pi | Limited monitor/capture/replay and hopping on channels 44/60 tested; the latest offline changes have not been verified on Pi |
| Data | Development captures and external replay controls available; independently logged attack-plus-Retry control and AWID3 access still missing |
| ML and explanations | No trained ML model or validated model explanations; real-world detection accuracy unmeasured |

The offline baseline is derived from [Benzine12/PI-IDS](https://github.com/benzine12/PI-IDS). On 10 December, the course folder contained only documentation. The original MIT license and attribution must accompany any code distribution.

## One real benign control

The recorded replay used a published EAP reauthentication failure from [Espressif ESP-IDF issue #2324](https://github.com/espressif/esp-idf/issues/2324), with AP and client logs providing independent context.

| Whole-recording result | Baseline | Optional matched-retry exclusion |
| --- | --- | --- |
| Frames processed | 2,246 | 2,246 |
| Deauth/disassoc observations retained | 2 / 1 | 2 / 1 |
| Alert cards | 0 | 0 |

The result was repeated. Two observations were linked to the independently logged EAP-timeout episode; the later third observation remained unlabelled. There were no management Retry frames or confirmed attack episodes.

This example does not establish attack recall, precision, or a general false-alarm rate. Episode timing used an inferred clock alignment with an explicit one-second uncertainty assumption; strict scoring without accepting that assumption left the episode unscored. The baseline remains the default.

## Next steps

1. **Confirm an attack control:** Obtain a confirmed management-frame attack episode containing Retry, an independent action log, and usable timing. Freeze labels, replay both policies, and check retained evidence and alerts.
2. **Complete capture preparation:** Resolve privileged writes into user-controlled directories, verify the fix and restoration on Pi, and confirm the allowed devices, data handling, and course requirements before new capture.
3. **Prepare comparable sessions:** Collect verified normal scenarios and independently labelled suspicious episodes; document observation gaps and group sessions before splitting data.
4. **Measure ML contribution:** Establish rule/statistical baselines, train one normal-only model, and compare it on held-out sessions under the [evaluation plan](evaluation.md).
5. **Demonstrate and report:** Connect scores and explanations to frame evidence, test insufficient-evidence behavior, measure resources, and report errors and limitations.

## Completion target

A reproducible comparison, traceable evidence, documented observation limits, and a demonstration clearly identifying live versus replayed components. Final scope and deadlines remain to be confirmed; additional attack families and multi-sensor work are extensions.
