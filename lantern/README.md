# Lantern · Wi-Fi intrusion detection

[Course home](../README.md) · Team 6 · Elizabetha Afonin · 24 December 2026

[Run the baseline](M3_BASELINE.md) · [Source package (ZIP)](Lantern_M3_Baseline.zip) · [Sample output](M3_SAMPLE_OUTPUT.json) · [Milestones](#milestones)

When a Wi-Fi client disconnects repeatedly, an analyst needs to see which frames triggered the alert. Lantern reads saved captures and links each indicator to the frames behind it. The research question is whether unsupervised learning can improve detection at the same false alarm rate when both methods see the same incomplete capture.

## One capture, two indicators

The [sample replay](M3_BASELINE.md#sample-input-and-output) uses `fixtures/mixed_subtypes.pcap`. Six synthetic frames alternate between two kinds of disconnect.

```mermaid
flowchart LR
    A["6 Wi-Fi frames"] --> B["Deauthentication · 1, 3, 5"]
    A --> C["Disassociation · 2, 4, 6"]
    B --> D["2 indicators"]
    C --> D
    D --> E["Analyst review"]
```

The detector found one series of each type. All six frames lack frequency information, so the viewer reports `coverage_unknown`. Marking an indicator as reviewed records that someone inspected it. Confirming an attack would require independent evidence.

## Milestones

| Stage | Evidence or next step | Status |
| --- | --- | --- |
| M1 · Scope | [Use case, roles and success criteria](M1_SCOPE_KICKOFF.md) | Topic listed, approval pending |
| M2 · Architecture and data | [Design, data sources and evaluation plan](M2_ARCHITECTURE_DATA.md) | Prepared for review |
| M3 · Working baseline | [Offline replay and software checks](M3_BASELINE.md) | 85 of 85 tests passed |
| M4 · AI integration | Run a detector on the same observations as the rules. Save the scores. | Planned |
| M5 · End-to-end integration | Trace a score through review and record what happens when evidence is missing. | Planned |
| M6 · Testing and evaluation | Compare misses and false alarms on independently labelled episodes. | Planned |
| M7 · Release candidate | Repeat the run from a clean copy and review the draft report. | Planned |
| M8 · Final submission | Deliver the reviewed code, report, presentation and demo. | Planned |

## What the tests establish

The offline suite checks parsing, grouping and evidence retrieval. Real-world precision and recall remain unknown. A separate pilot on access point logs favoured a simple rate rule over Isolation Forest. That result applies to access point logs. The comparison on radio frames is still open.

## Reproduce the example

Extract [the M3 package](Lantern_M3_Baseline.zip) and follow the [Python 3.13 setup](M3_BASELINE.md#reproduce-from-a-clean-extracted-baseline). It contains the source, test dependencies, nine synthetic captures with manifests and a local viewer. The offline replay runs as a regular user.

The baseline builds on [Benzine12/PI-IDS](https://github.com/benzine12/PI-IDS). The package retains the original MIT licence. Earlier [planning notes](docs/) describe the project as of 10 December.

Archive SHA-256<br>
`256e6c286c7ce27b007a43ce784e826e66b79e4b8ba4282964739e70b9fa5f7a`
