import hashlib
import json
import pathlib
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
ROOT=pathlib.Path(__file__).resolve().parents[1]
sys.dont_write_bytecode=True
sys.path.insert(0,str(ROOT/'backend'))
from scapy.layers.dot11 import RadioTap,Dot11,Dot11Deauth,Dot11Beacon
from scapy.packet import Raw
from scapy.utils import wrpcap,PcapReader
from offline_deauth import decode,frequency_channel,DeauthPipeline,replay
from deauth_store import DeauthStore
from modules import DeauthDetector
TA='02:11:22:33:44:55'; RA='02:aa:bb:cc:dd:ee'

def frame(t,reason=3,frequency=5180):
    radio=RadioTap() if frequency is None else RadioTap(present='Channel',ChannelFrequency=frequency,ChannelFlags=0)
    p=radio/Dot11(type=0,subtype=12,addr1=RA,addr2=TA,addr3=TA)/Dot11Deauth(reason=reason)
    p.time=t
    return p

def make_fixture(path,times=(100,100.05,100.1)):
    wrpcap(str(path),[frame(t) for t in times])

class DeauthTests(unittest.TestCase):
    def test_roles_channel_and_reason(self):
        e=decode(frame(100),'s','hash',1)
        self.assertEqual((e.transmitter,e.receiver,e.bssid,e.channel,e.reason_code),(TA,RA,TA,36,3))

    def test_frequency_table_and_unknown(self):
        for f,c in [(2412,1),(2472,13),(2484,14),(5180,36),(None,None),(0,None),(2413,None),(5955,None)]:
            self.assertEqual(frequency_channel(f),c)

    def test_missing_radio_and_body_stay_unknown(self):
        p=Dot11(type=0,subtype=12,addr1=RA,addr2=TA)/Raw(b'\x03');p.time=100
        e=decode(p,'s','h',1)
        self.assertEqual((e.frequency_mhz,e.channel,e.signal_dbm,e.reason_code),(None,None,None,None))
        self.assertEqual(e.reason_status,'missing_or_truncated')

    def test_protected_body_not_interpreted_or_detected(self):
        p=frame(100);p[Dot11].FCfield=0x40
        e=decode(p,'s','h',1);self.assertEqual((e.reason_code,e.reason_status),(None,'protected'))
        pipeline=DeauthPipeline('s','h')
        for i in range(3):
            q=p.copy();q.time=100+i*.05
            self.assertFalse(pipeline.process(q,i+1)[1])

    def test_event_time_and_processing_speed(self):
        def run(wall):
            p=DeauthPipeline('s','h'); result=[]
            packets=[frame(t) for t in [100,100.05,100.1,200,300,400]]
            with patch('time.time',side_effect=wall):
                for n,packet in enumerate(packets,1):
                    e,flag=p.process(packet,n); result.append((e,flag))
            return result
        self.assertEqual(run([1]*20),run(range(10000,10020)))
        self.assertEqual([flag for e,flag in run([1]*20)],[False,False,True,False,False,False])

    def test_session_state_isolated(self):
        a=DeauthPipeline('a','h'); b=DeauthPipeline('b','h')
        a.process(frame(100),1);a.process(frame(100.05),2)
        self.assertFalse(b.process(frame(100.1),1)[1])

    def test_reverse_time_explicit_error(self):
        p=DeauthPipeline('s','h');p.process(frame(100),1)
        with self.assertRaises(ValueError):p.process(frame(99),2)
        self.assertEqual(p.quality['errors'],1)

    def test_replay_and_direct_identical_with_evidence(self):
        with tempfile.TemporaryDirectory() as d,DeauthStore() as a,DeauthStore() as b:
            path=pathlib.Path(d)/'synthetic.pcap';make_fixture(path)
            quality=replay(path,'s',a)
            digest=hashlib.sha256(path.read_bytes()).hexdigest()
            b.begin_session('s',str(path.resolve()),digest)
            pipeline=DeauthPipeline('s',digest)
            with PcapReader(str(path)) as reader:
                for n,p in enumerate(reader,1):
                    e,flag=pipeline.process(p,n);b.record(e,flag)
            b.finish_session('s',pipeline.quality,'complete')
            self.assertEqual(a.packets(),b.packets())
            event=a.packets()['detected_attacks'][0]
            self.assertEqual(event['evidence']['frame_numbers'],[1,2,3])
            self.assertEqual(event['evidence']['sha256'],digest)
            self.assertEqual(event['reason_code'],3)
            self.assertEqual(quality['observation'],'coverage_unknown')

    def test_recurrence_keeps_review_and_links_previous(self):
        with DeauthStore() as store:
            store.begin_session('s','synthetic','h');p=DeauthPipeline('s','h')
            for n,t in enumerate([100,100.05,100.1],1):
                e,flag=p.process(frame(t),n);store.record(e,flag)
            first=store.packets()['detected_attacks'][0]['id'];self.assertTrue(store.resolve(first))
            e,flag=p.process(frame(100.15),4);store.record(e,flag)
            second=store.packets()['detected_attacks'][0]
            self.assertNotEqual(second['id'],first);self.assertEqual(second['previous_id'],first)
            self.assertEqual(store.db.execute('select verdict from reviews where episode_id=?',(first,)).fetchone()[0],'acknowledged')
            self.assertEqual(store.db.execute('select resolved from episodes where id=?',(first,)).fetchone()[0],1)

    def test_gap_creates_new_episode(self):
        with DeauthStore() as store:
            store.begin_session('s','synthetic','h');p=DeauthPipeline('s','h')
            for n,t in enumerate([100,100.05,100.1,200,200.05,200.1],1):
                e,flag=p.process(frame(t),n);store.record(e,flag)
            self.assertEqual(len(store.packets()['detected_attacks']),2)

    def test_api_auth_csrf_reason_and_resolve(self):
        from offline_app import create_offline_app
        from flask_jwt_extended import create_access_token,get_csrf_token
        with DeauthStore() as store:
            store.begin_session('s','synthetic','h');p=DeauthPipeline('s','h')
            for n,t in enumerate([100,100.05,100.1],1):
                e,flag=p.process(frame(t),n);store.record(e,flag)
            app=create_offline_app(store,'test-secret-only-'*4);client=app.test_client()
            self.assertEqual(client.get('/packets').status_code,401)
            with app.app_context(): token=create_access_token(identity='test');csrf=get_csrf_token(token)
            client.set_cookie('access_token_cookie',token)
            response=client.get('/packets');self.assertEqual(response.status_code,200)
            event=response.json['detected_attacks'][0]
            self.assertEqual((event['src_mac'],event['dst_mac'],event['reason_code'],event['channel']),(TA,RA,3,36))
            url='/resolve_attack/'+str(event['id'])
            self.assertEqual(client.put(url).status_code,401)
            self.assertEqual(client.put(url,headers={'X-CSRF-TOKEN':csrf}).status_code,200)
            self.assertEqual(client.get('/packets').json['detected_attacks'],[])

    def test_missing_reason_survives_store_and_api_adapter(self):
        with DeauthStore() as store:
            store.begin_session('s','synthetic','h')
            e=decode(frame(100),'s','h',1)
            from dataclasses import replace
            store.record(replace(e,reason_code=None,reason_status='missing_or_truncated'),True)
            event=store.packets()['detected_attacks'][0]
            self.assertIsNone(event['reason_code']);self.assertEqual(event['reason_status'],'missing_or_truncated')

    def test_legacy_database_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            path=pathlib.Path(d)/'legacy.db'
            db=sqlite3.connect(path)
            try:
                with db: db.execute('create table attacks(id integer)')
            finally: db.close()
            with self.assertRaises(ValueError):DeauthStore(path)

    def test_duplicate_session_rejected_without_overwrite(self):
        with DeauthStore() as store:
            store.begin_session('s','a','h')
            with self.assertRaises(sqlite3.IntegrityError):store.begin_session('s','b','other')
            self.assertEqual(store.db.execute('select path from sessions').fetchone()[0],'a')

    def test_bounded_state(self):
        detector=DeauthDetector(max_sources=2,max_per_source=3)
        for i in range(10):
            p=frame(100+i*.01);p[Dot11].addr2=f'02:00:00:00:00:{i:02x}'
            detector.detect_pattern(p)
        self.assertLessEqual(len(detector.deauth_history),2);self.assertGreater(detector.evictions,0)
        for i in range(10):detector.detect_pattern(frame(101+i*.01))
        self.assertLessEqual(len(detector.deauth_history[TA]),3)

    def test_failed_replay_is_not_no_indicators(self):
        with tempfile.TemporaryDirectory() as d,DeauthStore() as store:
            path=pathlib.Path(d)/'synthetic.pcap';make_fixture(path,[100,99])
            with self.assertRaises(ValueError):replay(path,'s',store)
            row=store.db.execute('select status,quality from sessions').fetchone()
            self.assertEqual(row['status'],'failed');self.assertGreater(json.loads(row['quality'])['errors'],0)

    def test_store_survives_reopen_and_source_mismatch_rejected(self):
        from dataclasses import replace
        with tempfile.TemporaryDirectory() as d:
            path=pathlib.Path(d)/'pilot.db'
            with DeauthStore(path) as store:
                store.begin_session('s','synthetic','h');p=DeauthPipeline('s','h')
                for n,t in enumerate([100,100.05,100.1],1):
                    e,flag=p.process(frame(t),n);store.record(e,flag)
                with self.assertRaises(ValueError):store.record(replace(e,frame_number=4,file_id='wrong'),True)
                before=store.packets()
            with DeauthStore(path) as store:self.assertEqual(store.packets(),before)

    def test_empty_and_nondeauth_are_not_claimed_safe(self):
        with tempfile.TemporaryDirectory() as d,DeauthStore() as store:
            path=pathlib.Path(d)/'synthetic.pcap'
            packet=RadioTap()/Dot11(type=0,subtype=8)/Dot11Beacon();packet.time=100
            wrpcap(str(path),[packet])
            replay(path,'s',store)
            response=store.packets()
            self.assertEqual(response['total_packets'],1)
            self.assertEqual(response['detected_attacks'],[])
            self.assertEqual(response['sessions'][0]['quality']['observation'],'coverage_unknown')

    def test_missing_reason_over_http_is_null(self):
        from dataclasses import replace
        from offline_app import create_offline_app
        from flask_jwt_extended import create_access_token
        with DeauthStore() as store:
            store.begin_session('s','synthetic','h')
            e=decode(frame(100),'s','h',1)
            store.record(replace(e,reason_code=None,reason_status='missing_or_truncated'),True)
            app=create_offline_app(store,'test-secret-only-'*4)
            with app.app_context():token=create_access_token(identity='test')
            client=app.test_client();client.set_cookie('access_token_cookie',token)
            self.assertIsNone(client.get('/packets').json['detected_attacks'][0]['reason_code'])

    def test_pure_pipeline_imports_without_web_or_db(self):
        code='''import builtins,sys
sys.path.insert(0,sys.argv[1])
original=builtins.__import__
def guard(name,*args,**kwargs):
 if name.split('.')[0] in {'flask','flask_sqlalchemy','sqlite3','data','models','routes'}: raise RuntimeError(name)
 return original(name,*args,**kwargs)
builtins.__import__=guard
import offline_deauth
'''
        subprocess.run([sys.executable,'-B','-c',code,str(ROOT/'backend')],check=True,capture_output=True)

if __name__=='__main__':unittest.main(verbosity=2)
