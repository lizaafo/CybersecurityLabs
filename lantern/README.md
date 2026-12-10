# Lantern — AI-Based Wi-Fi IDS

Final project for Introduction to AI-Based Cybersecurity at HIT.

Lantern is a Raspberry Pi-based Wi-Fi intrusion detection project designed to distinguish attacks, including Evil Twin, from legitimate network changes using Wi-Fi management-frame metadata.

**Current status:** Offline prototype with rule-based deauthentication/disassociation detection and a local event viewer. Limited capture/replay has been tested on Raspberry Pi; real-world detection accuracy is not yet measured, and ML is not yet implemented.

**Observation limits:** The planned decision policy will account for incomplete channel coverage and report "insufficient evidence" when observations cannot support a conclusion.

**Explainability:** The viewer links indicators to original frames for human review. Planned ML explanations will show relevant features and observation limits; an anomaly alone is not a confirmed attack.

**Planned ML:** Collect Wi-Fi metadata, evaluate datasets such as AWID3, and compare unsupervised anomaly detection (Isolation Forest or autoencoders) with the rule-based baseline, measuring detection quality and false positives.

**Next milestone:** Replay a confirmed attack episode with retransmissions and an independent action log, verifying alerts against the recorded events.

**Evaluation:** Compare rules and ML on held-out data using precision, recall, F1-score, and false positive rate.

**Research question:** Can ML help distinguish Wi-Fi attacks from legitimate network changes under incomplete observation while reducing false alarms?

## Project notes

This folder contains project documentation; the runnable offline prototype is maintained separately.

- [Architecture and component status](docs/architecture.md)
- [Research questions and scope](docs/research.md)
- [Evaluation plan](docs/evaluation.md)
- [Current status and roadmap](docs/status-and-roadmap.md)
