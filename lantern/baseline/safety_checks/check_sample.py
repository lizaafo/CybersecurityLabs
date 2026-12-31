"""Match the published M3 example against a fresh, temporary offline replay."""
from contextlib import closing
import hashlib
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT.parent / "M3_SAMPLE_OUTPUT.json"
FIXTURE = "fixtures/mixed_subtypes.pcap"


def check(label, actual, expected):
    if actual != expected:
        raise SystemExit(f"{label} mismatch: expected {expected!r}, got {actual!r}")


def main():
    expected = json.loads(SAMPLE.read_text(encoding="utf-8"))
    check("Input", FIXTURE, expected["fixture"])
    digest = hashlib.sha256((ROOT / FIXTURE).read_bytes()).hexdigest()
    check("Input hash", digest, expected["fixture_sha256"])
    with tempfile.TemporaryDirectory(prefix="lantern-m3-") as directory:
        database = Path(directory) / "replay.sqlite"
        result = subprocess.run(
            [sys.executable, "-B", "backend/offline_deauth.py", FIXTURE,
             "--session", "synthetic-example", "--db", str(database)],
            cwd=ROOT, check=True, stdout=subprocess.PIPE, text=True,
        )
        check("Replay quality", json.loads(result.stdout), expected["cli_quality"])
        with closing(sqlite3.connect(database)) as db:
            counts = {
                table: db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                for table in ("sessions", "episodes", "evidence", "evaluation_members")
            }
            check("Row counts", counts, expected["database_counts"])
            # The example starts with deauthentication, then disassociation.
            groups = db.execute("SELECT id, subtype FROM episodes ORDER BY id").fetchall()
            check("Episode subtypes", groups, [(1, 12), (2, 10)])
            db.row_factory = sqlite3.Row
            indicators = db.execute(
                "SELECT subtype, COUNT(*) AS count FROM episodes GROUP BY subtype ORDER BY subtype"
            )
            check("Indicators", list(map(dict, indicators)), expected["episode_indicators"])
            for table in ("evidence", "evaluation_members"):
                rows = db.execute(
                    f"SELECT episode_id, frame_number FROM {table} ORDER BY episode_id, frame_number"
                )
                check(table, list(map(dict, rows)), expected["evidence_membership"])
    print("M3 sample matched: input hash, replay quality, indicators and frame membership.")


if __name__ == "__main__":
    main()
