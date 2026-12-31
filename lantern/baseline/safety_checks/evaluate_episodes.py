"""Offline episode-level comparison. Reads completed replay DBs without changing them.

Ground truth must precede replay and come from an independent action log. A packet
subtype label cannot establish an attack. Synthetic schedules exercise mechanics only.
"""
import argparse
from contextlib import closing
from decimal import Decimal, InvalidOperation
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import sys

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend'))
from privilege_policy import require_unprivileged

VERSION = 'lantern-episode-evaluation-v1'
RULES = {'baseline': 'pi-ids-regular-series-separated-subtypes-v2',
         'exclude-matched': 'pi-ids-regular-series-separated-subtypes-v2+management-retry-body-match-v1'}
ROLES = ('transmitter', 'receiver', 'bssid')


def require(condition, message):
    if not condition:
        raise ValueError(message)


def seconds(value):
    require(isinstance(value, str), 'Times must be decimal strings')
    try:
        result = Decimal(value)
    except InvalidOperation:
        raise ValueError('Invalid time') from None
    require(result.is_finite(), 'Non-finite time')
    return result


def alias(value):
    require(isinstance(value, str) and re.fullmatch(r'[A-Za-z0-9_-]{1,64}', value), 'Invalid alias')
    return value


def has_reference(value):
    return isinstance(value, str) and bool(value.strip())


def target_key(value):
    require(isinstance(value, dict) and set(value) == set(ROLES), 'Explicit address roles required')
    result = []
    for role in ROLES:
        address = value[role]
        require(isinstance(address, str) and re.fullmatch(r'(?:[0-9a-fA-F]{2}:){5}[0-9a-fA-F]{2}', address),
                'Complete address roles required; no wildcard')
        result.append(address.lower())
    return tuple(result)


def prepare_labels(manifest):
    require(manifest.get('schema_version') == VERSION, 'Unsupported label schema')
    require(manifest.get('is_template') is False, 'An empty template is not ground truth')
    require(manifest.get('frozen_before_replay') is True, 'Labels must be frozen before replay')
    require(manifest.get('time_basis') == 'unix_seconds_utc', 'Explicit UTC epoch clock required')
    require(manifest.get('origin') in ('external', 'synthetic'), 'Unknown data origin')
    alias(manifest.get('capture_group_id'))
    require(isinstance(manifest.get('source_pcap_sha256'), str) and
            re.fullmatch(r'[0-9a-f]{64}', manifest['source_pcap_sha256']), 'Source hash required')
    require(isinstance(manifest.get('clock_verified'), bool), 'Explicit clock verification required')
    clock = seconds(manifest['clock_error_seconds']) if manifest.get('clock_error_seconds') is not None else None
    if clock is not None:
        require(clock >= 0, 'Negative clock uncertainty')
    limit = seconds(manifest['max_total_uncertainty_seconds'])
    grace = seconds(manifest['late_grace_seconds'])
    require(limit >= 0 and grace >= 0, 'Negative matching budget')
    rows = manifest.get('episodes')
    require(isinstance(rows, list) and 0 < len(rows) <= 1000, 'Supply 1..1000 episode labels')
    result, seen = [], set()
    for row in rows:
        eid = alias(row.get('episode_id'))
        require(eid not in seen, 'Duplicate episode label')
        seen.add(eid)
        label = row.get('label')
        require(label in ('attack', 'benign', 'unknown', 'conflict'), 'Invalid episode label')
        require(row.get('action_status') in ('confirmed', 'planned', 'unknown'), 'Action status required')
        require(row.get('coverage') in ('confirmed', 'unknown', 'absent'), 'Coverage status required')
        subtypes = row.get('subtypes')
        require(isinstance(subtypes, list) and subtypes and all(type(t) is int and t in (10, 12) for t in subtypes),
                'Explicit management subtypes required')
        targets = row.get('targets')
        require(isinstance(targets, list) and targets, 'At least one explicit target required')
        scopes = {(target_key(target), t) for target in targets for t in subtypes}
        start, end = seconds(row['start']), seconds(row['end'])
        require(start <= end, 'Reversed episode interval')
        uncertainty = seconds(row['time_uncertainty_seconds']) if row.get('time_uncertainty_seconds') is not None else None
        if uncertainty is not None:
            require(uncertainty >= 0, 'Negative action uncertainty')
        reasons = []
        if label not in ('attack', 'benign'):
            reasons.append('unknown_or_conflicting_label')
        if row['action_status'] != 'confirmed':
            reasons.append('action_not_confirmed')
        if label == 'benign' and row.get('benign_control_verified') is not True:
            reasons.append('benign_control_not_verified')
        allowed = {'independent_action_log', 'publisher_action_log'}
        if manifest['origin'] == 'synthetic':
            allowed.add('synthetic_schedule')
        if row.get('evidence_kind') not in allowed or not has_reference(row.get('evidence_reference')):
            reasons.append('no_independent_action_evidence')
        if row['coverage'] != 'confirmed' or not has_reference(row.get('coverage_reference')):
            reasons.append('coverage_not_confirmed')
        if (manifest['clock_verified'] is not True or not has_reference(manifest.get('clock_reference'))
                or clock is None or uncertainty is None):
            reasons.append('clock_not_verified')
            total = None
        else:
            total = clock + uncertainty
            if total > limit:
                reasons.append('time_uncertainty_exceeds_budget')
        result.append({'id': eid, 'label': label, 'scopes': scopes, 'start': start,
                       'window': (start - total, end + total + grace) if total is not None else None,
                       'uncertainty': total, 'reasons': reasons})
    # One first-trigger notification must never receive credit for two actions.
    # Reject ambiguous labels instead of choosing a convenient match after replay.
    eligible = [r for r in result if r['window'] is not None]
    for i, left in enumerate(eligible):
        for right in eligible[i + 1:]:
            if left['scopes'] & right['scopes']:
                a, b = left['window'], right['window']
                require(max(a[0], b[0]) > min(a[1], b[1]), 'Overlapping matching windows for the same scope')
    return result


def read_replay(path, session_id, policy, expected_hash):
    require_unprivileged()
    path = Path(path).resolve(strict=True)
    with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)) as db:
        db.row_factory = sqlite3.Row
        db.execute('PRAGMA query_only=ON')
        require(db.execute('pragma integrity_check').fetchone()[0] == 'ok', 'Corrupt replay database')
        require(not db.execute('pragma foreign_key_check').fetchall(), 'Broken replay references')
        session = db.execute('select * from sessions where id=?', (session_id,)).fetchone()
        require(session is not None and session['sha256'] == expected_hash, 'Wrong replay session/source hash')
        quality = json.loads(session['quality'] or '{}')
        require(quality.get('retry_policy') == policy and quality.get('rule_version') == RULES[policy],
                'Wrong policy/version')
        complete = session['status'] == 'complete' and quality.get('analysis_complete') is True and quality.get('errors') == 0
        cards = []
        for episode in db.execute('select * from episodes where session_id=? order by id', (session_id,)):
            require(episode['rule_version'] == RULES[policy], 'Mixed rule versions')
            support = db.execute('select witness from episode_support where episode_id=?', (episode['id'],)).fetchone()
            require(support is not None, 'Missing first-trigger witness')
            witness = json.loads(support['witness'])
            require(witness.get('exact') is True and witness.get('trigger_frame') in witness.get('frame_numbers', [])
                    and len(set(witness['frame_numbers'])) >= 3, 'Incomplete trigger witness')
            frame = db.execute('select event from frames where session_id=? and frame_number=?',
                               (session_id, witness['trigger_frame'])).fetchone()
            require(frame is not None, 'Missing trigger frame')
            event = json.loads(frame['event'])
            require(event['session_id'] == session_id and event['file_id'] == expected_hash and
                    event['frame_number'] == witness['trigger_frame'], 'Wrong trigger source')
            key = target_key({role: event[role] for role in ROLES})
            require(key == target_key({role: episode[role] for role in ROLES}) and
                    event['subtype'] == episode['subtype'] and seconds(event['timestamp']) == seconds(episode['start']),
                    'First-trigger metadata mismatch')
            cards.append({'id': episode['id'], 'time': seconds(event['timestamp']),
                          'scope': (key, event['subtype'])})
        return {'complete': complete, 'cards': cards}


def compare(manifest, replays):
    labels = prepare_labels(manifest)
    require(set(replays) == set(RULES), 'Both policies required')
    # Symmetric eligibility: never compare a full run with a truncated one.
    complete = all(r['complete'] for r in replays.values())
    output = {}
    for policy, replay in replays.items():
        rows, assigned = [], set()
        for label in labels:
            reasons = label['reasons'] + ([] if complete else ['incomplete_replay_pair'])
            matches = []
            if not reasons:
                a, b = label['window']
                matches = [c for c in replay['cards'] if c['scope'] in label['scopes'] and a <= c['time'] <= b]
                assigned.update(c['id'] for c in matches)
            status = 'not_evaluated' if reasons else (
                ('detected' if matches else 'missed') if label['label'] == 'attack'
                else ('false_alert' if matches else 'quiet'))
            first = min((c['time'] for c in matches), default=None)
            rows.append({'episode_id': label['id'], 'label': label['label'], 'status': status,
                         'exclusion_reasons': reasons, 'card_ids': [c['id'] for c in matches],
                         'additional_cards': max(0, len(matches) - 1),
                         'first_trigger_delay_bounds_seconds':
                         [str(first - label['start'] - label['uncertainty']),
                          str(first - label['start'] + label['uncertainty'])] if first is not None else None})
        output[policy] = {'episodes': rows, 'counts': {s: sum(r['status'] == s for r in rows)
                          for s in ('detected', 'missed', 'false_alert', 'quiet', 'not_evaluated')},
                          'unassigned_card_ids': [c['id'] for c in replay['cards'] if c['id'] not in assigned]}
    a = {r['episode_id']: r['status'] for r in output['baseline']['episodes']}
    b = {r['episode_id']: r['status'] for r in output['exclude-matched']['episodes']}
    lost = [eid for eid in a if a[eid] == 'detected' and b[eid] == 'missed']
    attacks = sum(s in ('detected', 'missed') for s in a.values())
    benign = sum(s in ('false_alert', 'quiet') for s in a.values())
    retention = ('not_evaluated' if not attacks else 'has_losses' if lost else
                 'no_losses_among_baseline_detections' if 'detected' in a.values() else 'no_baseline_detections')
    return {'schema_version': VERSION, 'origin': manifest['origin'],
            'capture_group_id': manifest['capture_group_id'], 'source_pcap_sha256': manifest['source_pcap_sha256'],
            'matching': 'First trigger only; explicit address roles/subtype; bounded time window; one action per card',
            'results': output,
            'scored_attack_episodes': attacks, 'scored_benign_control_episodes': benign,
            'unscored_episode_ids': [eid for eid in a if a[eid] == 'not_evaluated'],
            'retention_status': retention,
            'lost_attack_episode_ids': lost,
            'both_missed_attack_episode_ids': [eid for eid in a if a[eid] == b[eid] == 'missed'],
            'real_accuracy_established': False, 'default_policy_changed': False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--labels', type=Path, required=True)
    parser.add_argument('--baseline-db', type=Path, required=True)
    parser.add_argument('--baseline-session', required=True)
    parser.add_argument('--comparison-db', type=Path, required=True)
    parser.add_argument('--comparison-session', required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    require_unprivileged()
    require(all(not p.resolve().is_relative_to(ROOT) for p in
                (args.labels, args.baseline_db, args.comparison_db)), 'Completed inputs must stay outside git checkout')
    require(not args.output.resolve().is_relative_to(ROOT), 'Evaluation outputs must stay outside git checkout')
    raw = args.labels.read_bytes()
    manifest = json.loads(raw)
    prepare_labels(manifest)  # Refuse blank/invalid labels before reading any DB.
    replays = {policy: read_replay(path, sid, policy, manifest['source_pcap_sha256'])
               for policy, path, sid in (('baseline', args.baseline_db, args.baseline_session),
                                        ('exclude-matched', args.comparison_db, args.comparison_session))}
    result = compare(manifest, replays)
    result['label_manifest_sha256'] = hashlib.sha256(raw).hexdigest()
    # Create exclusively; never overwrite labels, a database or an earlier result.
    import os
    fd = os.open(args.output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, 'w') as stream:
        stream.write(json.dumps(result, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps({'lost_attack_episode_ids': result['lost_attack_episode_ids'],
                      'both_missed_attack_episode_ids': result['both_missed_attack_episode_ids'],
                      'scored_attack_episodes': result['scored_attack_episodes'],
                      'scored_benign_control_episodes': result['scored_benign_control_episodes'],
                      'retention_status': result['retention_status'],
                      'origin': result['origin'], 'real_accuracy_established': False}))


if __name__ == '__main__':
    main()
