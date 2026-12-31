# M2 — Architecture & data

The 30 December 2026 course review marked M2 complete. [Browse the M3 implementation](baseline/) or [run the example](M3_BASELINE.md).

## Architecture

```mermaid
flowchart TD
    A[Generated PCAP / separately authorized recording] --> B[Unprivileged offline replay and input limits]
    B --> C[Parse management-frame metadata and quality flags]
    C --> D[Deterministic subtype-specific series rules]
    C --> E[Retry accounting / optional evaluated policy]
    E --> D
    D --> F[(Local SQLite: sessions, frames, indicators, evidence)]
    F --> G[Loopback Flask evidence viewer / CLI result]
    G --> H[Human acknowledgement and follow-up]
    C -. planned .-> I[Window features and unsupervised anomaly scoring]
    I -. evaluation only .-> J[Compare with frozen rules at matched observation scope]
    J -. future integration .-> G
```

Text fallback: PCAP → bounded offline parsing → frame metadata and missing-field flags → separate deauth/disassoc series rules (optional evaluated retry-accounting policy) → SQLite → local evidence viewer / CLI → human review. Dashed AI branch is **not integrated** into the M3 pipeline. A future Pi acquisition helper is outside the unprivileged viewer and is not released here.

| Component | Evidence / implementation | State |
|---|---|---|
| Input & processing | [Replay](baseline/backend/offline_deauth.py), [runtime](baseline/backend/offline_runtime.py), [privileges](baseline/backend/privilege_policy.py), [limits](baseline/backend/processing_policy.py) | Offline, bounded replay; no live capture or sudo |
| Metadata & deterministic rules | [Series rules](baseline/backend/modules.py), [retry accounting](baseline/backend/retry_accounting.py) | Implementation baseline; retry-aware matching is an evaluated alternative, not a default change |
| Storage & evidence | [Evidence store](baseline/backend/deauth_store.py), [explanations](baseline/backend/explanation.py) | Session/frame/indicator references, bounded evidence, local database |
| Human interface | [Viewer](baseline/backend/local_viewer.py), [template](baseline/frontend/templates/offline_view.html) | Loopback-only, single local reviewer; acknowledging review is not confirmation |
| ML & XAI | Windowed feature/Isolation Forest experiments conducted separately | Not integrated; feature-level explanation and generalization remain research tasks |

## Data sources and provenance

| Source | Use / status | Distribution |
|---|---|---|
| Nine generated [synthetic PCAP fixtures](baseline/fixtures/) with hashed manifests | Reproduce software behavior and controlled edge cases (regular/gapped/missing/protected, disassoc/mixed, retry) | Included; no real captured traffic |
| UMass Wireshark 802.11 educational trace ([lab](https://www-net.cs.umass.edu/wireshark-labs/Wireshark_802.11_v9.pdf)) | Publisher-described disconnect/reconnect context and independent parser control; no attack ground truth | Raw data not redistributed |
| [WPA3 Attacks Dataset V3](https://doi.org/10.17632/cxx5t5nw7z.3), CC BY 4.0 | Prior offline retention/ML pilot; publisher labels and related captures are not independent action-level truth | Raw captures and identifying rows not included |
| [ESP-IDF issue #2324](https://github.com/espressif/esp-idf/issues/2324) | Separate documented benign EAP-timeout and disconnect observations; 2,246 frames, zero baseline and retry-policy cards; no positive attack episode | Summary only, no capture or logs |
| [Wi-Fi Association/Disassociation Dataset](https://github.com/samsonkg/Wi-Fi-Association_Disassociation-Dataset), [paper](https://doi.org/10.3390/electronics12173731) | 110,592 sampled publisher AP log rows, 3,443 valid windows; external modality diagnostic, not raw RF or independently verified action labels | Aggregate results only |
| AWID3 / independent authorized radio episode data | Candidate; AWID3 not acquired. No assertion of access or labels. | Pending permission/review, independent action labels, clock and coverage |

Data minimization: record only the required metadata; no decrypted payload content, unnecessary identifiers, live traffic, private logs or database are distributed. The included fixture manifests declare synthetic origin and exact SHA-256. Session protocol templates are empty. Any future measurement requires explicitly authorized lab scope, documented lineage, coverage and timestamp uncertainty; unobserved data stays unobserved. Do not treat a missing packet as a negative observation.

## Threat model

**Assets:** wireless availability, legitimate AP association, trustworthy observation/evidence, sensor integrity. **Adversarial capabilities:** forged or repeated management frames, impersonation and traffic-pattern manipulation, ambiguous/missing coverage; malicious PCAP input to the analyst tool. Observable metadata alone does not demonstrate intent or authorization.

| Scenario | Candidate observable evidence | Legitimate confounder / current coverage |
|---|---|---|
| Deauth/disassoc series | Frame subtype, timing, addresses and retry/protection metadata where available | Roaming, reboot, EAP timeout, retry duplicates; **implemented observation indicator**, not attack label |
| Evil Twin / downgrade | AP identity/inventory, advertised security and simultaneous or temporal changes | Authorized AP replacement, multiple APs; **planned** |
| KARMA/MANA or beacon flood | Candidate probe/beacon relationships and temporal diversity | Dense authorized network, hidden SSID, discovery behavior; **planned** |
| Partial or poisoned observation | Missing frequency/reason, observation gaps, manipulated counts | Channel hopping or recording limits; qualify results, do not infer completeness |
| Untrusted input and sensor boundary | Input size/time/evidence limits, unprivileged execution, isolated local UI | Regression-tested offline; live sensor privilege separation and platform safety not verified |

## Evaluation plan

1. Define an episode with independently reviewed expected action labels, time bounds and coverage. Keep groups split by capture/session/site before fit (normal groups for training/calibration, separate normal/attack test groups); exclude unlabelled/partial/out-of-coverage observations when computing label-dependent metrics. Require documented permission/provenance, verified radio observation, clock bounds and coverage. Current AWID3/independent attack intake gate is blocked.
2. Freeze the rule-only baseline, features/windows, thresholds calibrated only on validation normal/labelled data, and unsupervised Isolation Forest. Compare on the same held-out groups and observation scope. Use rules and normalized/simple count controls; ablate retry/context features. No target-test tuning.
3. Report event-level TP/FP/FN, precision, recall, F1 and false-positive rate where labels support them. Report false alarms per coverage-qualified observed time and missed/unknown/ambiguous episodes separately; quantify delay only with reliable clock/action logs. Examine false alarms and misses, not solely aggregate F1. The viewer exposes evidence for review; do not claim a security verdict based on model score alone.
4. Assess whether the ML result is reproducibly better than strong rules on independent data. **Existing negative evidence:** on a held-out external AP-log subset, IF F1 0.9687 (572 TP, 37 FP); rate rule F1 0.9778 (572 TP, 26 FP). The protocol specified the rate rule before scoring. Validation F1 selected the disassociation fraction rule (test F1 0.9642, 566 TP, 36 FP). The rate rule's higher test F1 did not change that selection. See the [pilot comparison](docs/status-and-roadmap.md#what-the-pilot-measured). In a separate ESP-IDF RF control, all 41 observed complete windows are beyond both training ranges for observed/control frame counts; only one benign-labelled episode overlaps a window, so RF FPR/recall cannot be estimated. These findings motivate domain-aware evaluation; they are not M4 integration or proof of robust ML advantage.

**M2 acceptance evidence:** the architecture diagram, actual and planned component boundary, data source/provenance table, threat model and evaluation protocol above. The separate [M3 baseline](M3_BASELINE.md) provides the runnable software and synthetic evidence.
