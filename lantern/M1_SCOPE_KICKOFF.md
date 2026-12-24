# M1 — Scope & kickoff

**Project:** Lantern — AI-assisted Wi-Fi intrusion detection (research prototype)  
**Course:** Introduction to AI-Based Cybersecurity, HIT, Fall 2026  
**Team:** 6 · Elizabetha Afonin (individual project)  
**Topic in the course tracker:** WiFi intrusion detection  
**Status:** scope and kickoff evidence prepared; the course tracker lists the topic and repository. Formal milestone acceptance is for the instructor to record; no approval date is asserted.

## Use case and research question

An analyst in an authorized wireless lab receives a replayed Wi-Fi management-frame recording. Lantern extracts frame metadata, identifies suspicious disconnect sequences, and shows supporting frame numbers and observation limitations. The analyst reviews the evidence before deciding whether further investigation is necessary.

Can an unsupervised ML model using temporal metadata improve detection and the false-alarm trade-off compared with a strong rule-based detector when both have the same observations? A negative result is a valid scientific outcome; AI is not assumed to outperform rules. Deauthentication/disassociation is the first implemented family. Evil Twin, KARMA/MANA, beacon flooding and other families are research scope candidates, not demonstrated detectors.

## Roles and boundaries

| Responsibility | Owner |
|---|---|
| Scope, literature and threat model | Elizabetha Afonin |
| Prototype, data provenance and reproducibility | Elizabetha Afonin |
| Experimental design, analysis, human review and documentation | Elizabetha Afonin |
| Milestone review and acceptance | Course instructor |

The hardware target is a Raspberry Pi with a monitor-mode adapter. The M3 release is an unprivileged, offline PCAP replay prototype. No live capture, network manipulation, payload decryption or claim of malicious intent from a frame is in scope for this release. Only generated fixtures are distributed; any future capture needs explicit authorization and a reviewed privilege/coverage design.

## Success criteria

| Criterion | How it will be assessed |
|---|---|
| Reproducible baseline | Fresh installation using the dependency lock; replay supplied synthetic PCAP; tests and sample result reproduce. |
| Evidence & human oversight | Output separates deauthentication/disassociation, reports missing context and links indicators to frame numbers; review is acknowledgement, not attack confirmation. |
| Fair AI comparison | Freeze features, groups, thresholds, rules and metric definitions before held-out tests; use the same observation windows and group splits; compare precision, recall, F1, false alarms (including coverage-qualified false alarms per observed hour where justified), and misses by family/episode. |
| Generalization | Independent authorized observation and action labels with clock/coverage checks; disclose domain shift, unknown labels, limitations and negative results. Do not claim added value unless observed on the held-out comparison. |
| Safe release | No privileged execution or transmission in the submitted baseline. No real PCAP, secrets, logs, personal identifiers or runtime databases in Git. |

## Repository plan

The course repository is [lizaafo/CybersecurityLabs](https://github.com/lizaafo/CybersecurityLabs), project folder `lantern/`. Keep the milestone index and the tested offline baseline there. The baseline contains source-attributed implementation, dependency lock, synthetic fixtures, runnable tests and sample output. Keep subsequent AI experiments and independent evaluation separate until checked; publish only reviewed code and aggregate or authorized/sanitized data artifacts. Use incremental commits with milestone notes and preserve evidence; instructor acceptance remains a separate decision.

- [M2 — Architecture & data](M2_ARCHITECTURE_DATA.md)
- [M3 — Working baseline](M3_BASELINE.md)
