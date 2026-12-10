# Architecture

Documentation snapshot: 10 December 2026. Implementation facts refer to the engineering record dated 6 December 2026.

Lantern is designed for passive analysis of Wi-Fi management-frame metadata. The current implementation supports offline replay; the full architecture below includes planned components.

```mermaid
flowchart TD
    A[Recorded Wi-Fi frames] --> B[Offline decoder and evidence store]
    B --> C[Rule-based indicators]
    C --> D[Local event viewer]
    B -.-> E[Windowed features: planned]
    E -.-> F[Normal-only ML: planned]
    Q[Observation quality and sensor trust: planned] -.-> G[Decision policy: planned]
    C -.-> G
    F -.-> G
    G -.-> D
    D --> H[Human review]
```

Solid arrows describe the existing offline path. Dashed arrows describe planned integration.

| Component | Status |
| --- | --- |
| Raspberry Pi capture | Limited monitor/capture/replay and channel hopping tested on channels 44 and 60; broader reliability unverified |
| Decoder and evidence store | Offline deauthentication/disassociation processing and links to original frames implemented |
| Rules and viewer | Baseline indicators, retry accounting, and local event inspection implemented; attack accuracy unmeasured |
| Features and ML | Feature selection and normal-only anomaly detection planned; no trained model |
| Observation quality, sensor trust, decision policy | Planned checks for missing observations, source integrity, and insufficient evidence |

## Meaning of a result

An anomaly score describes unusual behavior; it is not automatically an attack probability. Observation quality, confidence in a conclusion, and potential severity are separate concepts.

The planned decision policy may return **insufficient evidence** when coverage, metadata, or source trust cannot support a conclusion. Available suspicious evidence should remain visible for review.

The viewer already supports tracing indicators to frames. Model feature explanations and their validation remain planned. Human review governs conclusions and changes to the normal-behavior profile.

Capture is intended for Raspberry Pi; initial training and evaluation are planned on a laptop. Moving inference to the Pi depends on resource measurements.
