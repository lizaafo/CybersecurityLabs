"""Retry metadata, conservative matching, versioned comparison and retained evidence."""
from dataclasses import replace
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend'))
from make_retry_fixtures import packet, generate
from scapy.layers.dot11 import Dot11, Dot11Deauth
from scapy.packet import Raw
from scapy.utils import wrpcap, PcapReader
from offline_deauth import decode, DeauthPipeline, replay, RULE_VERSION, rule_version
from retry_accounting import RetryAccounting
from deauth_store import DeauthStore
from local_viewer import create_viewer


class RetryTests(unittest.TestCase):
    def observe(self, packets, policy='baseline'):
        pipeline = DeauthPipeline('s', 'h', retry_policy=policy)
        result = [pipeline.process(p, n) for n, p in enumerate(packets, 1)]
        return pipeline, result

    def test_header_bits_roundtrip_including_zero_and_wrap(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / 'synthetic.pcap'
            wrpcap(str(path), [packet(100, sequence=4095, retry=True, fragment=15),
                               packet(101, sequence=0)])
            with PcapReader(str(path)) as reader:
                events = [decode(p, 's', 'h', n) for n, p in enumerate(reader, 1)]
            self.assertEqual((events[0].retry, events[0].sequence_number, events[0].fragment_number), (True,4095,15))
            self.assertEqual((events[1].retry, events[1].sequence_number, events[1].fragment_number), (False,0,0))

    def test_absent_sequence_never_becomes_zero(self):
        p = packet(100)
        # Emulate a parsed short header with Scapy defaults still available.
        p[Dot11].original = bytes(p[Dot11])[:22]
        event = decode(p, 's', 'h', 1)
        self.assertIsNone(event.sequence_number)
        self.assertIsNone(event.fragment_number)
        self.assertFalse(event.retry)

    def test_original_and_nine_retries_keep_all_events(self):
        packets = [packet(100 + i*.01, retry=i>0) for i in range(10)]
        baseline, raw = self.observe(packets)
        variant, filtered = self.observe(packets, 'exclude-matched')
        self.assertEqual(len(raw), 10)
        self.assertEqual([e.retry_of_frame for e, _ in raw], [None]+[1]*9)
        self.assertEqual(sum(flag for _,flag in raw), 8)
        self.assertEqual(sum(flag for _,flag in filtered), 0)
        counts=variant.quality['retry_accounting']
        self.assertEqual((counts['observed_frames'],counts['retry_flagged_frames'],counts['matched_retry_frames'],counts['frames_after_matches_removed']), (10,9,9,1))
        self.assertEqual(baseline.rule_version, RULE_VERSION)
        self.assertNotEqual(variant.rule_version, RULE_VERSION)

    def test_retry_without_original_is_retained_and_can_anchor_later_retry(self):
        _, events = self.observe([packet(100,retry=True), packet(100.01,retry=True)], 'exclude-matched')
        self.assertEqual([e.retry_status for e,_ in events], ['retry_unmatched','retry_match'])
        self.assertEqual(events[1][0].retry_of_frame,1)

    def test_same_sequence_without_retry_starts_new_occurrence(self):
        _, events = self.observe([packet(100),packet(100.01),packet(100.02,retry=True)])
        self.assertEqual([e.retry_status for e,_ in events], ['not_retry','not_retry','retry_match'])
        self.assertEqual(events[2][0].retry_of_frame,2)

    def test_sequence_wrap_and_new_sequences_are_not_removed(self):
        pipeline, events = self.observe([packet(100,sequence=4095),packet(100.05,sequence=0),packet(100.1,sequence=1)],'exclude-matched')
        self.assertEqual(pipeline.quality['retry_accounting']['matched_retry_frames'],0)
        self.assertTrue(events[-1][1])

    def test_match_key_separates_reason_receiver_bssid_transmitter_frequency_subtype(self):
        for field in ('reason','receiver','bssid','transmitter','frequency','subtype'):
            with self.subTest(field=field):
                q=packet(100.01,retry=True,reason=8 if field=='reason' else 3,
                         frequency=5200 if field=='frequency' else 5180,
                         subtype=10 if field=='subtype' else 12)
                if field in ('receiver','bssid','transmitter'):
                    setattr(q[Dot11], {'receiver':'addr1','bssid':'addr3','transmitter':'addr2'}[field], '02:00:00:00:00:01')
                _, events=self.observe([packet(100),q])
                self.assertEqual(events[-1][0].retry_status,'retry_unmatched')

    def test_same_reason_but_different_body_is_not_a_match(self):
        q=packet(100.01,retry=True)/Raw(b'changed-body')
        q.time=100.01
        _,events=self.observe([packet(100),q])
        self.assertEqual(events[-1][0].retry_status,'retry_unmatched')

    def test_fragmented_protected_incomplete_or_missing_frequency_unassessed(self):
        for mode in ('fragment','more_fragments','protected','incomplete','frequency'):
            with self.subTest(mode=mode):
                q=packet(100.01,retry=True,fragment=1 if mode=='fragment' else 0)
                if mode=='more_fragments':q[Dot11].FCfield=12
                if mode=='protected':q[Dot11].FCfield=0x48
                if mode=='incomplete':q[Dot11].remove_payload();q=q/Raw(b'\x03');q.time=100.01
                if mode=='frequency':q.ChannelFrequency=None
                _,events=self.observe([packet(100),q])
                self.assertEqual(events[-1][0].retry_status,'retry_unassessed')
                self.assertIsNone(events[-1][0].retry_of_frame)

    def test_window_is_not_extended_by_retry_chain(self):
        _, events=self.observe([packet(100),packet(100.8,retry=True),packet(101.1,retry=True)])
        self.assertEqual([e.retry_status for e,_ in events], ['not_retry','retry_match','retry_unmatched'])

    def test_exact_window_boundary_and_session_isolation(self):
        _,events=self.observe([packet(100),packet(101,retry=True)])
        self.assertEqual(events[-1][0].retry_of_frame,1)
        _,other=self.observe([packet(101,retry=True)])
        self.assertEqual(other[0][0].retry_status,'retry_unmatched')

    def test_capacity_and_missing_header_metadata_are_explicit(self):
        tracker=RetryAccounting(max_entries=1)
        for n in (1,2):
            p=packet(100+n*.01,sequence=n)
            tracker.observe(decode(p,'s','h',n),bytes(p[Dot11Deauth]))
        e=tracker.observe(replace(decode(packet(100.03,retry=True),'s','h',3),retry=None),None)
        self.assertEqual(e.retry_status,'metadata_missing')
        self.assertEqual(len(tracker.recent),1)
        self.assertTrue(tracker.summary()['state_capacity_limited'])
        self.assertEqual(tracker.summary()['missing_retry_metadata_frames'],1)
        with self.assertRaises(ValueError):tracker.observe(replace(e,timestamp='99'),None)

    def test_variant_capacity_loss_marks_analysis_incomplete(self):
        with tempfile.TemporaryDirectory() as temporary, DeauthStore() as store:
            path=Path(temporary)/'synthetic.pcap'
            wrpcap(str(path),[packet(100+i*.05,sequence=i) for i in range(3)])
            with patch('offline_deauth.RetryAccounting',return_value=RetryAccounting(max_entries=1)):
                quality=replay(path,'s',store,retry_policy='exclude-matched')
            self.assertTrue(quality['retry_accounting']['state_capacity_limited'])
            self.assertFalse(quality['analysis_complete'])

    def test_saved_variant_retains_retries_in_context_and_exact_unique_witness(self):
        packets=[packet(100),packet(100.01,retry=True),packet(100.05,sequence=1235),
                 packet(100.06,sequence=1235,retry=True),packet(100.1,sequence=1236)]
        with tempfile.TemporaryDirectory() as temporary, DeauthStore() as store:
            path=Path(temporary)/'synthetic.pcap';wrpcap(str(path),packets)
            replay(path,'s',store,retry_policy='exclude-matched')
            self.assertEqual(store.db.execute('select count(*) from frames').fetchone()[0],5)
            self.assertEqual([r[0] for r in store.db.execute('select frame_number from evidence order by frame_number')],[1,2,3,4,5])
            witness=json.loads(store.db.execute('select witness from episode_support').fetchone()[0])
            self.assertEqual(witness['frame_numbers'],[1,3,5])
            self.assertEqual(store.db.execute('select rule_version from episodes').fetchone()[0],rule_version('exclude-matched'))
            self.assertEqual(store.packets()['detected_attacks'][0]['retry_accounting']['matched'],2)

    def test_storage_reopen_and_legacy_viewer_unknowns(self):
        with tempfile.TemporaryDirectory() as temporary:
            directory=Path(temporary);generate(directory)
            app=create_viewer(directory/'viewer');client=app.test_client();client.get('/')
            with client.session_transaction() as state:token=state['csrf']
            response=client.post('/upload',data={'csrf':token,'pcap':(io.BytesIO((directory/'retry_burst.pcap').read_bytes()),'synthetic.pcap')})
            sid=response.location.rsplit('/',1)[1]
            self.assertIn('Совпавших повторов',client.get(response.location).get_data(as_text=True))
            self.assertIn('исходным кадром 1',client.get('/event/1').get_data(as_text=True))
            with DeauthStore(directory/'viewer/results.sqlite') as store:
                event=json.loads(store.db.execute('select event from frames where frame_number=2').fetchone()[0])
                self.assertEqual((event['retry'],event['sequence_number'],event['retry_of_frame']),(True,1234,1))
                for row in store.db.execute('select frame_number,event from frames').fetchall():
                    old=json.loads(row['event'])
                    for key in ('retry','sequence_number','fragment_number','retry_status','retry_of_frame','retry_match_version'):old.pop(key,None)
                    store.db.execute('update frames set event=? where frame_number=?',(json.dumps(old),row['frame_number']))
                q=json.loads(store.db.execute('select quality from sessions').fetchone()[0]);q.pop('retry_accounting')
                store.db.execute('update sessions set quality=?',(json.dumps(q),));store.db.commit()
            self.assertIn('значения неизвестны',client.get(response.location).get_data(as_text=True))
            self.assertIn('метаданные повторов неизвестны',client.get('/event/1').get_data(as_text=True))
            self.assertIn('Sequence: неизвестен',client.get(f'/session/{sid}/frame/2').get_data(as_text=True))

    def test_synthetic_generator_is_reproducible_and_policies_validated(self):
        with tempfile.TemporaryDirectory() as temporary:
            directory=Path(temporary);generate(directory)
            before={p.name:p.read_bytes() for p in directory.iterdir()}
            generate(directory)
            self.assertEqual(before,{p.name:p.read_bytes() for p in directory.iterdir()})
        with self.assertRaises(ValueError):DeauthPipeline('s','h','typo')
        with self.assertRaises(ValueError):RetryAccounting(window_seconds=float('nan'))
