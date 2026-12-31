"""Episode truth stays separate from packet labels and detector/card output."""
from copy import deepcopy
from contextlib import closing
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'safety_checks'))
from check_episode_control import generate_inputs, run_control
from evaluate_episodes import compare, main, prepare_labels, read_replay, target_key


class EpisodeEvaluationTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.directory = Path(self.temporary.name)
        _, self.manifest = generate_inputs(self.directory)

    def card(self, timestamp='100', subtype=12, targets=None, cid=1):
        targets = targets or self.manifest['episodes'][0]['targets'][0]
        return {'id': cid, 'time': Decimal(timestamp), 'scope': (target_key(targets), subtype)}

    def evaluate(self, baseline=(), variant=(), manifest=None, complete=True):
        return compare(manifest or self.manifest, {
            'baseline': {'cards': list(baseline), 'complete': True},
            'exclude-matched': {'cards': list(variant), 'complete': complete}})

    def test_end_to_end_short_and_single_originals_remain_in_miss_denominator(self):
        result = run_control(self.directory)
        self.assertEqual(result['lost_attack_episode_ids'], ['S2'])
        self.assertEqual(result['both_missed_attack_episode_ids'], ['S4'])
        self.assertEqual(result['results']['baseline']['counts'],
                         {'detected': 2, 'missed': 1, 'false_alert': 1, 'quiet': 0, 'not_evaluated': 1})
        self.assertEqual(result['results']['exclude-matched']['counts'],
                         {'detected': 1, 'missed': 2, 'false_alert': 0, 'quiet': 1, 'not_evaluated': 1})
        self.assertFalse(result['real_accuracy_established'])
        self.assertFalse(result['default_policy_changed'])
        self.assertEqual(result['retention_status'], 'has_losses')
        self.assertEqual((result['scored_attack_episodes'], result['scored_benign_control_episodes']), (3, 1))
        for row in result['results'].values():
            self.assertEqual(len(row['unassigned_card_ids']), 1)

    def test_packet_subtypes_and_detector_labels_do_not_establish_episode_truth(self):
        for kind in ('packet_subtype', 'detector_output', 'synthetic_schedule'):
            manifest = deepcopy(self.manifest)
            manifest['origin'] = 'external'
            for row in manifest['episodes']:
                row['evidence_kind'] = kind
            result = self.evaluate([self.card()], manifest=manifest)
            counts = result['results']['baseline']['counts']
            self.assertEqual(counts['not_evaluated'], 5)
            self.assertEqual(counts['false_alert'], 0)
            self.assertEqual(result['retention_status'], 'not_evaluated')

    def test_wrong_target_or_subtype_cannot_credit_action(self):
        target = dict(self.manifest['episodes'][0]['targets'][0])
        target['receiver'] = '02:00:00:00:00:01'
        for card in (self.card('110', subtype=10), self.card('110', targets=target)):
            result = self.evaluate([card])
            self.assertEqual(result['results']['baseline']['episodes'][1]['status'], 'missed')
            self.assertEqual(result['results']['baseline']['unassigned_card_ids'], [1])

    def test_first_trigger_cannot_credit_a_later_action_or_multiple_actions(self):
        result = self.evaluate([self.card('100')])
        rows = result['results']['baseline']['episodes']
        self.assertEqual(rows[0]['status'], 'false_alert')
        self.assertEqual(rows[1]['status'], 'missed')
        self.assertEqual(sum(bool(r['card_ids']) for r in rows), 1)

    def test_multiple_cards_for_one_action_are_counted_once_with_extra_count(self):
        result = self.evaluate([self.card('110', cid=1), self.card('110.1', cid=2)])
        row = result['results']['baseline']['episodes'][1]
        self.assertEqual((row['status'], row['additional_cards']), ('detected', 1))
        self.assertEqual(row['card_ids'], [1, 2])

    def test_exact_time_budgets_without_posthoc_grace(self):
        manifest = deepcopy(self.manifest)
        manifest['episodes'] = [manifest['episodes'][1]]
        row = manifest['episodes'][0]
        row.update(start='110', end='110', time_uncertainty_seconds='0.05')
        manifest.update(clock_error_seconds='0.05', late_grace_seconds='0.05')
        for time, expected in (('109.9', 'detected'), ('110.15', 'detected'), ('110.150001', 'missed'), ('109.899999', 'missed')):
            result = self.evaluate([self.card(time)], manifest=manifest)
            self.assertEqual(result['results']['baseline']['episodes'][0]['status'], expected)

    def test_excessive_or_unknown_clock_excludes_both_policies(self):
        for changes in ({'clock_verified': False}, {'clock_error_seconds': None}, {'clock_error_seconds': '1'}):
            manifest = deepcopy(self.manifest); manifest.update(changes)
            result = self.evaluate([self.card()], manifest=manifest)
            self.assertTrue(all(r['counts']['not_evaluated'] == 5 for r in result['results'].values()))

    def test_planned_action_unknown_coverage_or_unverified_benign_is_not_scored(self):
        for changes in ({'action_status': 'planned'}, {'coverage': 'unknown'}, {'coverage_reference': ''},
                        {'benign_control_verified': False}, {'evidence_reference': ''}):
            manifest = deepcopy(self.manifest);manifest['episodes'][0].update(changes)
            result = self.evaluate([self.card()], manifest=manifest)
            self.assertEqual(result['results']['baseline']['episodes'][0]['status'], 'not_evaluated')

    def test_one_incomplete_replay_excludes_the_pair_instead_of_claiming_misses(self):
        result = self.evaluate([self.card()], complete=False)
        self.assertEqual(result['lost_attack_episode_ids'], [])
        self.assertEqual(result['retention_status'], 'not_evaluated')
        for row in result['results'].values():
            self.assertEqual(row['counts']['not_evaluated'], 5)
            self.assertEqual(row['counts']['missed'], 0)

    def test_overlapping_labels_fail_before_replay_matching(self):
        manifest = deepcopy(self.manifest)
        manifest['episodes'][1].update(start='100.5', end='101')
        with self.assertRaisesRegex(ValueError, 'Overlapping'):
            prepare_labels(manifest)

    def test_templates_unfrozen_nonfinite_negative_or_duplicate_labels_fail(self):
        for changes in ({'is_template': True}, {'frozen_before_replay': False}, {'clock_error_seconds': 'NaN'},
                        {'late_grace_seconds': '-1'}, {'clock_error_seconds': 0}, {'source_pcap_sha256': 'bad'}):
            manifest = deepcopy(self.manifest);manifest.update(changes)
            with self.assertRaises(ValueError):prepare_labels(manifest)
        manifest = deepcopy(self.manifest);manifest['episodes'].append(deepcopy(manifest['episodes'][0]))
        with self.assertRaisesRegex(ValueError, 'Duplicate'):prepare_labels(manifest)

    def test_replay_source_policy_and_root_guard_with_no_db_creation_or_mutation(self):
        run_control(self.directory)
        path = self.directory / 'baseline.sqlite'
        original = hashlib.sha256(path.read_bytes()).hexdigest()
        for policy, digest in (('baseline', '0' * 64), ('exclude-matched', self.manifest['source_pcap_sha256'])):
            with self.assertRaises(ValueError):read_replay(path, 'synthetic', policy, digest)
        missing = self.directory / 'missing.sqlite'
        with self.assertRaises(FileNotFoundError):read_replay(missing, 's', 'baseline', '0' * 64)
        self.assertFalse(missing.exists())
        with patch('privilege_policy.os.geteuid', return_value=0):
            with self.assertRaises(PermissionError):read_replay(path, 'synthetic', 'baseline', self.manifest['source_pcap_sha256'])
        self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), original)

    def test_trigger_witness_tampering_is_not_silently_matched(self):
        run_control(self.directory)
        path = self.directory / 'baseline.sqlite'
        with closing(sqlite3.connect(path)) as db:
            with db:
                db.execute("update episode_support set witness='{}' where episode_id=1")
        with self.assertRaisesRegex(ValueError, 'witness'):
            read_replay(path, 'synthetic', 'baseline', self.manifest['source_pcap_sha256'])

    def test_cli_never_overwrites_existing_inputs_or_reports(self):
        run_control(self.directory)
        target = self.directory / 'baseline.sqlite'
        original = target.read_bytes()
        args = ['evaluate_episodes', '--labels', str(self.directory / 'labels-before-replay.json'),
                '--baseline-db', str(target), '--baseline-session', 'synthetic',
                '--comparison-db', str(self.directory / 'exclude-matched.sqlite'),
                '--comparison-session', 'synthetic', '--output', str(target)]
        with patch.object(sys, 'argv', args), self.assertRaises(FileExistsError):
            main()
        self.assertEqual(target.read_bytes(), original)


if __name__ == '__main__':
    unittest.main()
