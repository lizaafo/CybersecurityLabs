# Evaluation plan

Proposed methodology, summarized on 10 December 2026. Model performance has not yet been measured.

## Data and labels

For each session, record its source, permitted use, capture group, scenario, available fields, file hash, listening intervals, and clock uncertainty. Keep planned actions, independently confirmed actions, sensor observations, consequences, and IDS outputs separate.

Use AP/client logs or another independent action record to establish episode labels. Labels are **confirmed**, **probable**, **unknown**, or **conflicting** according to their evidence. Detector output and frame subtype alone cannot establish an attack label. Freeze labels and matching rules before replaying the detector.

Initial normal scenarios are stable operation (N01), ordinary load (N02), and legitimate reconnection (N03). AWID3 is a candidate source; access and suitability remain unconfirmed. Synthetic fixtures support software checks and do not replace independent real-world evaluation.

## Comparison procedure

1. Group related sessions and duplicate captures before creating windows. Keep groups separate across training, validation, and test sets.
2. Fit preprocessing and the first model on verified normal training data. Isolation Forest is the first candidate; autoencoders remain an alternative.
3. Select thresholds and model settings on validation data. Compare rules and ML on identical sessions, including diverse legitimate changes.
4. Freeze settings before the final held-out test. Report insufficient data, abstentions, exclusions, and negative results explicitly.

Evaluation-only labels and action logs must not enter the model features. Record software versions, feature definitions, model settings, seeds where applicable, and data split identifiers.

## Metrics

| Measure | Reporting rule |
| --- | --- |
| Precision, recall, F1 | State whether the unit is a window or an independently confirmed episode; repeated frames are not separate attack episodes |
| False alarms | Report false alerts per observed hour; report false positive rate only with a defined negative unit |
| Detection delay | Separate attack onset, first observable evidence, first alert, and human review; retain missed episodes in the report |
| Coverage and abstention | Separate radio listening coverage from the fraction of cases receiving a decision; show errors and misses among all relevant episodes |
| Resources | Measure CPU, RAM, and storage on the device performing each operation |

Undefined metrics, including zero-denominator cases, remain undefined. Unknown radio loss or clock accuracy must remain explicit. Completing replay does not establish complete radio coverage.

For episode matching, specify time bounds and uncertainty, relevant devices and subtypes, first-trigger behavior, and how duplicate alerts are handled before scoring. Report unassigned alerts and excluded episodes separately.

## Data handling

Publish aggregate results and reviewed, non-identifying examples. Keep real captures, completed device logs, runtime databases, credentials, and identifying mappings outside the public repository. New collection requires an agreed test scope and resolution of the capture issues listed in the [roadmap](status-and-roadmap.md).
