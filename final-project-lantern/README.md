# Lantern — AI-Based Wi-Fi IDS

Final project for Introduction to AI-Based Cybersecurity at HIT.

Lantern is a Raspberry Pi-based Wi-Fi intrusion detection project designed to distinguish attacks, including Evil Twin, from legitimate network changes using Wi-Fi management-frame metadata.

**Current status:** Offline prototype with rule-based deauthentication/disassociation detection and a local event viewer. Live capture and real-world detection accuracy are not yet validated; ML is not yet implemented.

**Planned ML:** Collect Wi-Fi metadata, evaluate datasets such as AWID3, and compare unsupervised anomaly detection (Isolation Forest or autoencoders) with the rule-based baseline, measuring detection quality and false positives.

**Next milestone:** Validate Wi-Fi metadata collection on Raspberry Pi and prepare a dataset for the first ML model.

**Evaluation:** Compare rules and ML on held-out data using precision, recall, F1-score, and false positive rate.

**Research question:** Can ML help distinguish Wi-Fi attacks from legitimate network changes while reducing false alarms?
