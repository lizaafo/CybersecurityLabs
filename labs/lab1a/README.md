# Lab 1a — Raw Security Logs to MITRE ATT&CK

**Student:** Elizabetha Afonin<br>
**Date:** 4 November 2026

- **[Report with screenshots (PDF)](lab1a-report.pdf)**
- [Supporting evidence (ZIP)](evidence/results.zip) — logs, detector results, Docker verification, original screenshots and a TXT copy of the report. Extract into `evidence/` to resolve the evidence paths cited in the PDF.

| State | Baseline | C1 | C2 | C3 | C4 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Findings | 2 | 1 | 1 | 2 | 3 |

The laboratory was run locally on macOS using zsh and Docker Desktop instead of Windows PowerShell, using the unchanged [course project at commit 1c8bf0a](https://github.com/melofon/HIT-ai-cybersecurity-labs/tree/1c8bf0a75b42660988794b5df4a0001d0579632c/labs/lab1a-mitre-soc). The simulator was unused in the original 4 November run. The baseline was restored and containers were stopped after collection.

## Activity D follow-up - 28 November 2026

The supplied simulator was observed for approximately one minute from a clean baseline. It added 9 synthetic log records, increasing findings from **2 to 5**. Three failures from 172.18.0.22 added one T1110 finding. Scan-labelled records from 172.18.0.31 and 172.18.0.33 added two T1046 findings. Four successful logins added no findings.

Page 6 of the PDF documents this follow-up. The ZIP includes the original evidence and a new `simulator/` folder with the observed records and results. After collection, the six-record baseline was restored, findings returned to **2**, and the laboratory containers were removed.
