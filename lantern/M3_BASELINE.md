# M3 · Working baseline

[Project](README.md) · [Replay source](baseline/backend/offline_deauth.py) · [Tests](baseline/offline_tests/) · [Input](baseline/fixtures/mixed_subtypes.pcap) · [Expected output](M3_SAMPLE_OUTPUT.json)

Lantern groups recurring Wi-Fi disconnect frames in a saved capture. The analyst can inspect each group and its source frames. The baseline runs offline as a regular user. It needs no capture adapter, credentials or model service.

## Run from the repository

Use Python 3.13 on macOS or Linux. The boundary check uses the Unix `fcntl` module. Start in the repository root. A fresh installation needs access to the pinned packages.

```sh
cd lantern/baseline
python3.13 -m venv .venv
.venv/bin/python -m pip install -r requirements-test-lock.txt
.venv/bin/python -B safety_checks/check_import.py
.venv/bin/python -B safety_checks/check_sample.py
```

The [sample check](baseline/safety_checks/check_sample.py) verifies the input hash, runs the CLI in a temporary directory and compares the replay summary and database rows with [the expected result](M3_SAMPLE_OUTPUT.json). A successful run prints `M3 sample matched` followed by the checks performed.

To inspect the CLI output and keep a temporary SQLite database, run the following from the same directory.

```sh
run_dir=$(mktemp -d)
.venv/bin/python -B backend/offline_deauth.py fixtures/mixed_subtypes.pcap --session synthetic-example --db "$run_dir/replay.sqlite"
```

## Sample input and output

The [example capture](baseline/fixtures/mixed_subtypes.pcap) contains six synthetic frames. The [generator](baseline/offline_tests/make_disassoc_fixtures.py) and [manifest](baseline/fixtures/disassoc_manifest.json) document their origin. The [rule](baseline/backend/modules.py) checks each transmitter and subtype separately for at least three eligible frames in five seconds. Every interval must differ from the mean interval by less than 0.1 seconds.

| Indicator | Subtype | Supporting frames |
| --- | --- | --- |
| Deauthentication | 12 | 1, 3, 5 |
| Disassociation | 10 | 2, 4, 6 |

The replay parsed all six frames without errors. The [store](baseline/backend/deauth_store.py) recorded two episodes, six evidence links and six evaluated frame memberships. Frequency is missing on all six frames. Observation coverage remains `coverage_unknown` without independent coverage information.

## Inspect the evidence

From `lantern/baseline`, start the local viewer.

```sh
.venv/bin/python -B backend/local_viewer.py --data-dir .offline-viewer
```

Open [the local viewer](http://127.0.0.1:8765), upload `fixtures/mixed_subtypes.pcap` and open either indicator. Compare its frame numbers with the table, then mark it reviewed. Review records the analyst's inspection. It does not confirm malicious intent. Keep the viewer on loopback and all runtime files local.

## Verification

Run these from `lantern/baseline` after setup.

```sh
.venv/bin/python -B safety_checks/run_offline_tests.py
.venv/bin/python -B safety_checks/check_offline_boundary.py
```

| Check | Result on 31 December 2026 |
| --- | --- |
| [Import check](baseline/safety_checks/check_import.py) | All nine generated PCAPs matched their manifest hashes. |
| [Offline suite](baseline/offline_tests/) | 85 of 85 tests passed on macOS with Python 3.13.2 and the [pinned dependencies](baseline/requirements-test-lock.txt). |
| [Replay check](baseline/safety_checks/check_sample.py) | The input hash, CLI quality fields, indicator counts and frame links matched the saved example. |
| [Boundary check](baseline/safety_checks/check_offline_boundary.py) | Upload, replay, evidence inspection and review matched the [recorded result](baseline/docs/M3_BOUNDARY_RESULT.json). The test client used temporary data and no listening socket or real device. |

The checks measure software behaviour. They cannot establish real-world attack recall, precision or live sensor safety. [M4](docs/status-and-roadmap.md#next-experiment) will add model scores to the replay.

## Archived release

The [24 December ZIP](Lantern_M3_Baseline.zip) retains the original code, tests and documentation. For that snapshot, extract it, run `cd lantern-baseline` and follow its bundled README. The repository adds the sample check and keeps the milestone documents one level above the baseline.

Archive SHA-256 was `256e6c286c7ce27b007a43ce784e826e66b79e4b8ba4282964739e70b9fa5f7a`.
