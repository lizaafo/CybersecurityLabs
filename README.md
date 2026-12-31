# Introduction to AI-Based Cybersecurity

[Elizabetha Afonin](https://github.com/lizaafo) · Holon Institute of Technology · Fall 2026<br>
Instructor Viacheslav Nefedov · [Course assignments](https://github.com/melofon/HIT-ai-cybersecurity-labs)

## Final project · [Lantern](lantern/)

Can machine learning detect more suspicious Wi-Fi disconnects than fixed rules at the same false alarm rate?

The current prototype reads a saved Wi-Fi capture and groups disconnect frames for review. In the [sample replay](lantern/README.md#one-capture-two-indicators), **six synthetic frames produced two indicators**. The comparison with machine learning is still open.

[Run the prototype](lantern/M3_BASELINE.md) · [View the output](lantern/M3_SAMPLE_OUTPUT.json) · [Project milestones](lantern/README.md#milestones)

## Lab submissions

| Lab | Topic | Materials |
| --- | --- | --- |
| [1](labs/lab1/) | PHP2Shell investigation and MITRE ATT&CK mapping | [Report](labs/lab1/lab1.md) · [Attack flow](labs/lab1/attack_flow.png) |
| [1a](labs/lab1a/) | From security logs to SOC alerts | [Report (PDF)](labs/lab1a/lab1a-report.pdf) · [Evidence (ZIP)](labs/lab1a/evidence/results.zip) |
| [2](labs/lab2/) | Login anomalies · Isolation Forest vs. autoencoder | [Notebook](labs/lab2/AnomalyDetectionComparison.ipynb) · [Colab](https://colab.research.google.com/github/lizaafo/CybersecurityLabs/blob/main/labs/lab2/AnomalyDetectionComparison.ipynb) |
| [2a](labs/lab2a/) | Morpheus Lite · Human review of a login alert | [Report (PDF)](labs/lab2a/Lab2A_Morpheus_Lite_Report.pdf) |
| [4](labs/lab4/) | Campus Compass · Two-agent student assistant | [Agent design](labs/lab4/AGENT.md) · [Live dialogues](labs/lab4/evidence/codex-live-transcripts.json) |
| [5](labs/lab5/) | Accelerated AI · Alert latency under load | [Report](labs/lab5/REPORT.md) · [Run comparison (CSV)](labs/lab5/exports/lab5_comparison.csv) |
