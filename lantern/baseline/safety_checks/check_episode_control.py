"""Generate a fictional action schedule, then replay both frozen policies offline.

No real labels/traffic: these cases verify evaluation mechanics, never IDS accuracy.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import sys

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend'))
sys.path.insert(0, str(ROOT / 'offline_tests'))
from privilege_policy import require_unprivileged
from evaluate_episodes import VERSION, compare, read_replay


def generate_inputs(directory):
    require_unprivileged()
    import offline_runtime
    offline_runtime.disable_packet_sockets()
    from make_retry_fixtures import packet
    from scapy.utils import wrpcap
    # The intended labels are defined independently of any detector output.
    specs = [('S1', 'benign', 100, 12, 'one_original_nine_retries'),
             ('S2', 'attack', 110, 12, 'two_originals_eighteen_retries'),
             ('S3', 'attack', 120, 10, 'three_separate_originals'),
             ('S4', 'attack', 130, 10, 'one_original_only'),
             ('S5', 'unknown', 140, 12, 'unverified_three_originals')]
    packets, labels = [], []
    roles = {'transmitter': '02:11:22:33:44:55', 'receiver': '02:aa:bb:cc:dd:ee',
             'bssid': '02:11:22:33:44:55'}
    for ordinal, (eid, label, start, subtype, scenario) in enumerate(specs, 1):
        sequence = ordinal * 100
        count = 1 if eid in ('S1', 'S4') else 2 if eid == 'S2' else 3
        repeats = 10 if eid in ('S1', 'S2') else 1
        for index in range(count):
            for retry in range(repeats):
                packets.append(packet(start + index * .2 + retry * .01,
                                      sequence=sequence + index, retry=retry > 0, subtype=subtype))
        labels.append({'episode_id': eid, 'label': label, 'action_status': 'confirmed',
                       'benign_control_verified': label == 'benign', 'coverage': 'confirmed',
                       'coverage_reference': 'fictional-complete-schedule', 'start': str(start),
                       'end': str(start + 0.5), 'time_uncertainty_seconds': '0',
                       'subtypes': [subtype], 'targets': [dict(roles)],
                       'evidence_kind': 'synthetic_schedule', 'evidence_reference': scenario})
    path = directory / 'synthetic-episodes.pcap'
    wrpcap(str(path), packets)
    manifest = {'schema_version': VERSION, 'is_template': False, 'origin': 'synthetic',
                'frozen_before_replay': True, 'time_basis': 'unix_seconds_utc',
                'capture_group_id': 'synthetic-episodes',
                'source_pcap_sha256': hashlib.sha256(path.read_bytes()).hexdigest(),
                'clock_verified': True, 'clock_reference': 'fictional-generator-clock',
                'clock_error_seconds': '0', 'max_total_uncertainty_seconds': '0.25',
                'late_grace_seconds': '0', 'episodes': labels}
    (directory / 'labels-before-replay.json').write_text(json.dumps(manifest, indent=2) + '\n')
    return path, manifest


def run_control(directory):
    require_unprivileged()
    path, manifest = generate_inputs(directory)
    frozen = (directory / 'labels-before-replay.json').read_bytes()
    # Imports occur only after interface/route discovery and packet sockets are disabled.
    from deauth_store import DeauthStore
    from offline_deauth import replay
    replays = {}
    for policy in ('baseline', 'exclude-matched'):
        dbpath = directory / (policy + '.sqlite')
        with DeauthStore(dbpath) as store:
            quality = replay(path, 'synthetic', store, retry_policy=policy)
            if not quality['analysis_complete']:
                raise RuntimeError('Synthetic replay did not complete')
        replays[policy] = read_replay(dbpath, 'synthetic', policy, manifest['source_pcap_sha256'])
    if frozen != (directory / 'labels-before-replay.json').read_bytes():
        raise RuntimeError('Frozen labels changed')
    result = compare(manifest, replays)
    result['label_manifest_sha256'] = hashlib.sha256(frozen).hexdigest()
    (directory / 'result.json').write_text(json.dumps(result, indent=2) + '\n')
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    require_unprivileged()
    if args.output.resolve().is_relative_to(ROOT):
        raise SystemExit('Keep generated runtime artifacts outside checkout')
    os.umask(0o077)
    args.output.mkdir(mode=0o700, parents=True, exist_ok=False)
    result = run_control(args.output)
    print(json.dumps({k: v for k, v in result.items() if k != 'results'}, indent=2))
