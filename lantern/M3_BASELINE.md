# M3 — Working baseline

**Verified scope:** a runnable, unprivileged offline PCAP replay and local evidence viewer for deauthentication/disassociation management frames. This milestone is for implementation reproducibility, not measured attack detection accuracy. The default detector is rule-based; optional retry accounting and separate ML pilots are not integrated production AI.

## Reproduce from a clean extracted baseline

Python 3.13; ordinary user only. The first installation requires access to the dependency registry. No capture adapter, sudo, external service, model API or live traffic is needed for replay.

```sh
cd lantern-baseline
python3.13 -m venv .venv
.venv/bin/python -m pip install -r requirements-test-lock.txt
.venv/bin/python -B safety_checks/check_import.py
.venv/bin/python -B safety_checks/run_offline_tests.py
.venv/bin/python -B safety_checks/check_offline_boundary.py
```

Then run a supplied example, keeping its SQLite output outside the project:

```sh
run_dir=$(mktemp -d)
.venv/bin/python -B backend/offline_deauth.py fixtures/mixed_subtypes.pcap --session synthetic-example --db "$run_dir/replay.sqlite"
```

For visual inspection, start the loopback-only viewer and open `http://127.0.0.1:8765`:

```sh
.venv/bin/python -B backend/local_viewer.py --data-dir .offline-viewer
```

Upload `fixtures/mixed_subtypes.pcap`, inspect the deauthentication and disassociation indicators and supporting frames; acknowledge review. This acknowledgement does not classify an attack. Keep runtime files local and do not make the viewer remotely accessible. No new visual browser walkthrough is asserted for this release; the test-client viewer workflows were verified by the suite.

## Sample input and output

**Input:** `fixtures/mixed_subtypes.pcap`, generated synthetic 6-frame recording (3 subtype 12 deauthentication, 3 subtype 10 disassociation), with manifest-bound SHA-256. The supplied [sample output](M3_SAMPLE_OUTPUT.json) was produced by executing the CLI and reading its local SQLite evidence tables.

| Observable result | Verified result |
|---|---:|
| Parsed frames | 6 |
| Deauthentication / disassociation | 3 / 3 |
| Rule-series indicators | 2 (1 per subtype) |
| Stored evidence / evaluated member rows | 6 / 6 |
| Parsing errors | 0 |
| Missing frequency | 6 (explicitly reported) |
| Observation coverage | `coverage_unknown` |

The actual output includes bounded-processing limits and retry accounting. The indicators reference frames 1, 3, 5 and 2, 4, 6 respectively; these are source-frame evidence, not six independent attack actions. Synthetic coverage is not evidence of real radio completeness.

## Verified release checks (24 December 2026)

| Check | Result |
|---|---|
| Offline regression suite (Python 3.13.2, local pinned packages) | **85/85 passed** in the isolated course snapshot |
| Standalone offline boundary | Passed — no prohibited operations attempted; temporary-data-only writes, unchanged source fixture; no real devices/listening socket used by instrumented check |
| Input provenance | 9 generated PCAPs with SHA-256 manifests; no real or labelled private capture |
| Sample CLI run | Complete, 0 parse errors; evidence and indicators as above |

The boundary check is not an OS security proof. The tests verify implementation behavior, case handling and local viewer paths; they do not estimate real-world precision/recall/FPR. Real RF observation, secure Pi capture/recovery and live deployment remain outside this package.

See [M1 scope](M1_SCOPE_KICKOFF.md) and [M2 architecture, sources and evaluation plan](M2_ARCHITECTURE_DATA.md). M4 will cover actual AI integration, then M5–M6 workflow and evaluation on qualifying independent labelled data.
