# Lantern · Status and roadmap

31 December 2026 · [Milestones](../README.md#milestones) · [Run the baseline](../M3_BASELINE.md) · [Evaluation plan](evaluation.md)

The 30 December course review placed Lantern on schedule as a research project. M1 and M2 were complete. M3 needed browsable source, and M4 had a separate pilot with no model in the replay.

## Working baseline

The [source](../baseline/backend/offline_deauth.py), [offline tests](../baseline/offline_tests/), [generated inputs](../baseline/fixtures/) and [MIT license](../baseline/LICENSE) are now available directly in the repository. The [example](../M3_BASELINE.md#sample-input-and-output) reproduced two indicators from six frames and retained the exact frame links. All 85 [software checks](../M3_BASELINE.md#verification) passed.

The analyst can follow an indicator to the relevant frames and record a review. The current detector uses rules. Coverage can remain unknown even when every frame in the file parses correctly.

## What the pilot measured

The [access point log pilot](../M2_ARCHITECTURE_DATA.md#evaluation-plan) used disjoint windows of 32 events with dates separated across training, validation and test sets. The test set included 572 positive and 573 normal windows. The protocol specified all three rules before scoring.

| Method | True positives | False positives | F1 |
| --- | ---: | ---: | ---: |
| Disassociation fraction (selected on validation) | 566 | 36 | 0.9642 |
| Simple rate rule | 572 | 26 | 0.9778 |
| Combined rule | 572 | 42 | 0.9646 |
| Isolation Forest | 572 | 37 | 0.9687 |

Isolation Forest flagged six more positive windows than the rule selected on validation, with one additional false positive. The rate rule matched Isolation Forest on true positives with 11 fewer false positives. Its higher test F1 did not change the validation choice. These results concern access point logs. The comparison on radio frames remains open.

## Next experiment

1. **M4 · Integrate Isolation Forest.** Build windows from the same eligible observations as the rule, including windows where the rule stays silent. Save the model version, score, threshold, rule outcome, frame references and coverage status.
2. **M4 · Check difficult cases.** Replay slow and irregular series alongside regular bursts and legitimate reconnects. Use generated inputs to verify the pipeline. Document disagreements and retain negative results.
3. **M5 · Connect the viewer.** Let the analyst trace each score to its supporting frames. Show missing evidence and keep review separate from attack confirmation.
4. **M6 · Evaluate on independent episodes.** Split by recording or session before fitting. Train on verified normal data, calibrate thresholds on validation data at a common false alarm budget, then compare locked methods on the same held-out episodes. Report misses, false alarms and uncertain coverage separately.
5. **M7–M8 · Release.** Repeat the documented workflow from a clean copy and tie the report, slides, demo and code to one revision.

## Evidence still needed

A reliable attack comparison needs independent action labels, bounded clock uncertainty and observation logs. A confirmed attack episode with management retries is still needed to test the optional retry policy. Earlier Raspberry Pi trials covered limited capture and channel switching on channels 44 and 60. This release has only been checked offline. Before new collection, review device permissions, privileged writes and interface recovery on the Pi.

## One real benign control

The recorded replay used a published EAP reauthentication failure from [Espressif ESP-IDF issue #2324](https://github.com/espressif/esp-idf/issues/2324), with AP and client logs providing independent context.

| Whole-recording result | Baseline | Optional matched-retry exclusion |
| --- | --- | --- |
| Frames processed | 2,246 | 2,246 |
| Deauth/disassoc observations retained | 2 / 1 | 2 / 1 |
| Alert cards | 0 | 0 |

The result was repeated. Two observations were linked to the independently logged EAP-timeout episode; the later third observation remained unlabelled. There were no management Retry frames or confirmed attack episodes.

This example does not establish attack recall, precision, or a general false-alarm rate. Episode timing used an inferred clock alignment with an explicit one-second uncertainty assumption; strict scoring without accepting that assumption left the episode unscored. The baseline remains the default.
