# Lantern · Wi-Fi intrusion detection

[Course home](../README.md) · Team 6 · Elizabetha Afonin · Research project

[Run the example](M3_BASELINE.md) · [Source](baseline/backend/offline_deauth.py) · [Tests](baseline/offline_tests/) · [Sample output](M3_SAMPLE_OUTPUT.json) · [Roadmap](docs/status-and-roadmap.md)

**Can unsupervised learning detect more suspicious Wi-Fi disconnects than a fixed rule at the same false alarm rate?** Lantern reads saved Wi-Fi captures and shows an analyst which frames triggered each indicator. The current replay uses rules. The model comparison on radio frames is still open.

## One capture, two indicators

The [synthetic input](baseline/fixtures/mixed_subtypes.pcap) contains six alternating disconnect frames. Its [manifest](baseline/fixtures/disassoc_manifest.json) records the frame count and file hash.

```mermaid
flowchart TD
    A["Replay six frames"] --> B["Deauthentication · 1, 3, 5"]
    A --> C["Disassociation · 2, 4, 6"]
    B --> D["Review two indicators"]
    C --> D
    D --> E["Inspect the supporting frames"]
    E --> F["Record analyst review"]
```

The [replay result](M3_SAMPLE_OUTPUT.json) links each indicator to three frames. All six lack frequency information. Without a separate observation log, coverage remains `coverage_unknown`. The [viewer](baseline/backend/local_viewer.py) records whether the analyst inspected an indicator. Confirming an attack requires independent evidence.

## Milestones

The 30 December 2026 course review marked M1 and M2 complete. The table includes the subsequent M3 source update.

| Stage | Evidence or next step | Status |
| --- | --- | --- |
| M1 · Scope | [Use case, roles and success criteria](M1_SCOPE_KICKOFF.md) | Complete |
| M2 · Architecture and data | [Threat model, sources and evaluation plan](M2_ARCHITECTURE_DATA.md) | Complete |
| M3 · Working baseline | [Runnable source](baseline/) and [85 passing tests](M3_BASELINE.md#verification) | Ready for review |
| M4 · AI integration | [Pilot results](docs/status-and-roadmap.md#what-the-pilot-measured). Add Isolation Forest to replay and save its scores. | In progress |
| M5 · End-to-end integration | Trace a score to its frames and show where evidence is missing. | Planned |
| M6 · Testing and evaluation | Compare misses and false alarms on [independently labelled episodes](docs/evaluation.md). | Planned |
| M7 · Release candidate | Repeat the run from a clean copy and review the draft report. | Planned |
| M8 · Final submission | Deliver the reviewed code, report, slides and demo from one revision. | Planned |

## Scope

The offline tests cover parsing, grouping and evidence retrieval. Real-world precision and recall remain unknown. In a separate pilot on access point logs, a simple rate rule produced fewer false alarms than Isolation Forest.

The [baseline](baseline/) builds on [Benzine12/PI-IDS](https://github.com/benzine12/PI-IDS) under the [MIT license](baseline/LICENSE). The [24 December ZIP](Lantern_M3_Baseline.zip) preserves the earlier release.
