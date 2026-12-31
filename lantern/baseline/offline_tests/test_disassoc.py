"""Disassociation extension: raw metadata is not an attack verdict."""
import json
import pathlib
import sqlite3
import sys
import tempfile
import unittest
sys.dont_write_bytecode=True
ROOT=pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'backend'))
from scapy.layers.dot11 import Dot11,Dot11Deauth,Dot11Disas,RadioTap
from scapy.packet import Raw
from scapy.utils import wrpcap
from offline_deauth import DeauthPipeline,decode,replay
from deauth_store import DeauthStore

def packet(t,subtype=10,body='complete'):
    header=Dot11(type=0,subtype=subtype,addr1='02:aa:bb:cc:dd:ee',
                 addr2='02:11:22:33:44:55',addr3='02:11:22:33:44:55')
    payload=(Dot11Disas(reason=8) if subtype==10 else Dot11Deauth(reason=3))
    if body=='truncated':payload=Raw(b'\x08')
    if body=='empty':payload=Raw(b'')
    if body=='protected':header.FCfield=0x40
    p=RadioTap()/header/payload;p.time=t
    return p

class DisassocTests(unittest.TestCase):
    def run_packets(self,packets):
        store=DeauthStore();self.addCleanup(store.db.close)
        store.begin_session('s','synthetic','h');p=DeauthPipeline('s','h');out=[]
        for n,frame in enumerate(packets,1):
            event,flag=p.process(frame,n);store.record(event,flag);out.append((event,flag))
        return store,p,out

    def test_single_events_preserved_without_indicator(self):
        for subtype in (10,12):
            store,p,out=self.run_packets([packet(100,subtype)])
            event,flag=out[0]
            self.assertEqual((event.subtype,event.reason_code),(subtype,8 if subtype==10 else 3))
            self.assertFalse(flag);self.assertEqual(store.packets()['detected_attacks'],[])
            self.assertEqual(store.db.execute('select count(*) from frames').fetchone()[0],1)

    def test_three_disassoc_events_have_correct_evidence(self):
        store,p,out=self.run_packets([packet(t) for t in (100,100.05,100.1)])
        self.assertEqual([flag for _,flag in out],[False,False,True])
        event=store.packets()['detected_attacks'][0]
        self.assertEqual((event['subtype'],event['reason_code']),(10,8))
        self.assertEqual(event['evidence']['frame_numbers'],[1,2,3])
        self.assertEqual(event['attack_type'],'Disassociation regular-series indicator')
        self.assertEqual(p.quality['disassoc_frames'],3);self.assertEqual(p.quality['deauth_frames'],0)

    def test_mixed_two_plus_one_not_a_series(self):
        for types in [(12,10,12),(10,12,10)]:
            store,_,out=self.run_packets([packet(100+i*.05,t) for i,t in enumerate(types)])
            self.assertFalse(any(flag for _,flag in out))
            self.assertEqual(store.packets()['detected_attacks'],[])

    def test_interleaved_complete_series_separate_episodes_and_evidence(self):
        store,_,_=self.run_packets([packet(100+i*.05,t) for i,t in enumerate((12,10,12,10,12,10))])
        events={e['subtype']:e for e in store.packets()['detected_attacks']}
        self.assertEqual(set(events),{10,12})
        self.assertEqual(events[12]['evidence']['frame_numbers'],[1,3,5])
        self.assertEqual(events[10]['evidence']['frame_numbers'],[2,4,6])
        self.assertEqual(events[12]['reason_code'],3);self.assertEqual(events[10]['reason_code'],8)
        self.assertIsNone(events[10]['previous_id']);self.assertIsNone(events[12]['previous_id'])

    def test_incomplete_and_protected_frames_saved_not_counted(self):
        for body in ('truncated','empty','protected'):
            store,p,out=self.run_packets([packet(100+i*.05,body=body) for i in range(3)])
            self.assertFalse(any(flag for _,flag in out))
            for event,_ in out:
                self.assertIsNone(event.reason_code)
                self.assertEqual(event.reason_status,'protected' if body=='protected' else 'missing_or_truncated')
            self.assertEqual(p.quality['missing_reason'],3)
            self.assertEqual(store.db.execute('select count(*) from frames').fetchone()[0],3)

    def test_incomplete_frame_cannot_complete_valid_pair(self):
        store,_,out=self.run_packets([packet(100),packet(100.05,body='truncated'),packet(100.1)])
        self.assertFalse(any(flag for _,flag in out));self.assertEqual(store.packets()['detected_attacks'],[])

    def test_wide_time_gaps_do_not_trigger(self):
        store,_,out=self.run_packets([packet(t) for t in (100,200,300)])
        self.assertFalse(any(flag for _,flag in out))

    def test_disassoc_recurrence_does_not_close_or_link_deauth(self):
        store,p,_=self.run_packets([packet(100+i*.05,t) for i,t in enumerate((12,10,12,10,12,10))])
        old={e['subtype']:e['id'] for e in store.packets()['detected_attacks']}
        store.resolve(old[10]);event,flag=p.process(packet(100.35),7);store.record(event,flag)
        events={e['subtype']:e for e in store.packets()['detected_attacks']}
        self.assertEqual(events[12]['id'],old[12])
        self.assertEqual(events[10]['previous_id'],old[10])
        self.assertEqual(store.db.execute('select count(*) from reviews').fetchone()[0],1)

    def test_saved_pcap_roundtrip_mixed_and_truncated(self):
        with tempfile.TemporaryDirectory() as d,DeauthStore() as store:
            path=pathlib.Path(d)/'synthetic.pcap'
            wrpcap(str(path),[packet(100+i*.05,t) for i,t in enumerate((12,10,12,10,12,10))]
                    +[packet(101,body='truncated')])
            quality=replay(path,'s',store)
            self.assertEqual((quality['deauth_frames'],quality['disassoc_frames'],quality['missing_reason']),(3,4,1))
            events={e['subtype']:e for e in store.packets()['detected_attacks']}
            self.assertEqual(events[10]['evidence']['frame_numbers'],[2,4,6])
            row=store.db.execute('select event from frames where frame_number=7').fetchone()
            self.assertIsNone(json.loads(row[0])['reason_code'])

    def test_schema_v1_migration_preserves_existing_deauth(self):
        with tempfile.TemporaryDirectory() as d:
            path=pathlib.Path(d)/'pilot.sqlite'
            with DeauthStore(path) as store:
                store.begin_session('s','synthetic','h');p=DeauthPipeline('s','h')
                for i,t in enumerate((100,100.05,100.1),1):
                    e,flag=p.process(packet(t,12),i);store.record(e,flag)
                expected=store.packets()
                # Recreate the exact v1 episode column layout; frames schema was unchanged.
                store.db.execute('drop index episode_key')  # This index did not exist in v1.
                store.db.execute('alter table episodes drop column subtype')
                store.db.execute('update deauth_schema set version=1');store.db.commit()
            with DeauthStore(path) as store:
                self.assertEqual(store.db.execute('select version from deauth_schema').fetchone()[0],2)
                self.assertEqual(store.packets(),expected)

if __name__=='__main__':unittest.main(verbosity=2)
