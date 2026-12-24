# Lantern — AI-assisted Wi-Fi intrusion detection

Final project · Introduction to AI-Based Cybersecurity, HIT · Team 6 (Elizabetha Afonin)

**Instructor review: M1–M3 — 24 December 2026.**

Lantern investigates whether machine learning improves Wi-Fi intrusion detection over deterministic rules under incomplete observation. The runnable baseline processes offline management-frame metadata, detects deauthentication/disassociation series, and allows the analyst to inspect evidence. The prototype does not equate an anomaly with a confirmed attack.

| Milestone | Evidence for review | Status |
|---|---|---|
| M1 — Scope & kickoff | [Topic, roles, use case, success criteria and repository plan](M1_SCOPE_KICKOFF.md) | Topic recorded in course tracker; formal acceptance pending instructor |
| M2 — Architecture & data | [Architecture diagram, sources, threat model and evaluation plan](M2_ARCHITECTURE_DATA.md) | Prepared for review |
| M3 — Working baseline | [Setup and test evidence](M3_BASELINE.md) · [runnable source package](Lantern_M3_Baseline.zip) · [sample output](M3_SAMPLE_OUTPUT.json) | Offline implementation verified (85/85 tests) |

## Run the prototype

Download and extract [Lantern_M3_Baseline.zip](Lantern_M3_Baseline.zip). Its `lantern-baseline/` folder contains the reviewed code, pinned Python dependencies, nine generated/manifested PCAPs, test suite and documentation. Follow [M3 setup instructions](M3_BASELINE.md), then run the loopback-only local viewer or CLI. No real captures, settings, logs, credentials or runtime databases are distributed. SHA-256 of ZIP: `256e6c286c7ce27b007a43ce784e826e66b79e4b8ba4282964739e70b9fa5f7a`.

**AI research status:** ML pilots have been evaluated separately, but they do not establish a robust RF-level advantage. On one external AP-log test a simple rate rule surpassed Isolation Forest; this is a different observation modality, not raw-radio IDS performance. Actual AI integration, independent attack-action labels and deployment remain open (M4+).

Earlier project planning documents remain under [docs/](docs/); the milestone documents above supersede earlier preliminary status statements for this review.
