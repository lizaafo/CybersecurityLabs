"""Regression tests for explanations, incremental evidence, limits and safe errors."""
import io,json,pathlib,re,sys,tempfile,unittest
from dataclasses import replace
from unittest.mock import patch
sys.dont_write_bytecode=True
ROOT=pathlib.Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'backend'))
from test_deauth import frame
from test_disassoc import packet
from scapy.utils import wrpcap
from scapy.packet import Raw
from offline_deauth import replay
from deauth_store import DeauthStore
from local_viewer import create_viewer
from explanation import explain_support
from processing_policy import ProcessingLimits,ProcessingLimit

class RevisionTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.directory=pathlib.Path(self.temp.name)
    def capture(self,packets,name='synthetic.pcap'):
        path=self.directory/name;wrpcap(str(path),packets);return path
    def app_upload(self,content):
        app=create_viewer(self.directory/'viewer');app.testing=True;client=app.test_client();client.get('/')
        with client.session_transaction() as state:token=state['csrf']
        response=client.post('/upload',data={'csrf':token,'pcap':(io.BytesIO(content),'capture.pcap')})
        return app,client,response
    def test_mixed_explanation_real_first_series_not_first_trigger(self):
        with DeauthStore() as store:
            replay(ROOT/'fixtures/mixed_subtypes.pcap','s',store)
            for row in store.db.execute('select * from episodes'):
                support=store.db.execute('select * from episode_support where episode_id=?',(row['id'],)).fetchone()
                result=explain_support(support,row['subtype'])
                self.assertTrue(result['exact']);self.assertEqual(result['count'],3)
                self.assertEqual(result['duration'],'0,2');self.assertEqual(result['intervals'],['0,1','0,1'])
                self.assertNotEqual(result['start'],row['start'])
                self.assertEqual(result['first_frames'],[1,3,5] if row['subtype']==12 else [2,4,6])
    def test_nonuniform_intervals_and_context_not_invented(self):
        packets=[packet(100),packet(100.04,body='protected'),packet(100.1),packet(100.21),packet(100.32)]
        with DeauthStore() as store:
            replay(self.capture(packets),'s',store)
            row=store.db.execute('select * from episodes').fetchone()
            support=store.db.execute('select * from episode_support').fetchone()
            result=explain_support(support,10)
            self.assertEqual(result['intervals'],['0,1','0,11']);self.assertEqual(result['duration'],'0,21')
            self.assertEqual(result['first_frames'],[1,3,4]);self.assertEqual(row['count'],2)
            members=[r[0] for r in store.db.execute('select frame_number from evaluation_members order by frame_number')]
            self.assertEqual(members,[1,3,4,5])
            evidence=[r[0] for r in store.db.execute('select frame_number from evidence order by frame_number')]
            self.assertEqual(evidence,[1,2,3,4,5])
    def test_dense_evidence_linear_and_capped_with_visible_quality(self):
        count=2000
        with DeauthStore() as store:
            quality=replay(self.capture([frame(100+i*.001) for i in range(count)]),'s',store,
                           limits=replace(ProcessingLimits(),max_seconds=60))
            self.assertEqual(store.db.execute('select count(*) from evidence').fetchone()[0],512)
            self.assertLessEqual(quality['evidence_rows_examined'],513)
            self.assertEqual(store.db.execute('select count(*) from frames').fetchone()[0],count)
            self.assertEqual(store.db.execute('select count from episodes').fetchone()[0],count-2)
            self.assertTrue(quality['evidence_limited']);self.assertFalse(quality['analysis_complete'])
            self.assertGreater(quality['state_evictions'],0)
        app,client,response=self.app_upload((self.directory/'synthetic.pcap').read_bytes())
        self.assertIn('Результат неполный',client.get(response.location).get_data(as_text=True))
        self.assertIn('Evidence этой карточки ограничен',client.get('/event/1').get_data(as_text=True))
    def test_processing_frame_budget_persists_partial_source_and_reason(self):
        path=self.capture([frame(100+i*.1) for i in range(8)])
        with DeauthStore() as store:
            with self.assertRaises(ProcessingLimit):
                replay(path,'s',store,limits=replace(ProcessingLimits(),max_frames=4))
            row=store.db.execute('select * from sessions').fetchone();q=json.loads(row['quality'])
            self.assertEqual(row['status'],'limited');self.assertEqual(q['frames'],4)
            self.assertFalse(q['analysis_complete']);self.assertEqual(q['error_code'],'resource_limit')
            self.assertTrue(path.exists());self.assertNotIn(str(self.directory),q['error_message'])
    def test_other_budgets_and_evidence_session_cap(self):
        path=self.capture([packet(100+i*.05,t) for i,t in enumerate((10,12,10,12,10,12))])
        with DeauthStore() as store:
            with self.assertRaises(ProcessingLimit):replay(path,'s',store,replace(ProcessingLimits(),max_episodes=1))
            self.assertEqual(store.db.execute('select status from sessions').fetchone()[0],'limited')
        with DeauthStore() as store:
            q=replay(path,'s',store,replace(ProcessingLimits(),max_evidence_per_session=4))
            self.assertLessEqual(store.db.execute('select count(*) from evidence').fetchone()[0],4)
            self.assertTrue(q['evidence_limited'])
        with DeauthStore() as store:
            with self.assertRaises(ProcessingLimit):replay(path,'s',store,replace(ProcessingLimits(),max_seconds=-1))
    def test_very_large_or_invalid_page_gets_clear_400(self):
        app,client,response=self.app_upload((ROOT/'fixtures/mixed_subtypes.pcap').read_bytes())
        for value in (str(10**30),'0','-1','abc','2','9'*5000):
            result=client.get(response.location+'?page='+value)
            self.assertEqual(result.status_code,400,value[:40]);self.assertIn('Номер страницы',result.get_data(as_text=True))
        result=client.get('/event/1?evidence_page='+str(10**30));self.assertEqual(result.status_code,400)
    def test_failure_reason_visible_and_paths_redacted(self):
        app,client,response=self.app_upload(b'not a capture')
        page=client.get(response.location).get_data(as_text=True)
        self.assertIn('формат или данные повреждены',page);self.assertNotIn('Traceback',page)
        self.assertNotIn(str(self.directory),page)
        with DeauthStore(self.directory/'viewer/results.sqlite') as store:
            q=json.loads(store.db.execute('select quality from sessions').fetchone()[0])
            self.assertEqual(q['error_code'],'capture_format')
        with DeauthStore() as store:
            with patch('pathlib.Path.open',side_effect=OSError('/private/secret.txt')):
                with self.assertRaises(OSError):replay(self.directory/'hidden.pcap','s',store)
            q=json.loads(store.db.execute('select quality from sessions').fetchone()[0])
            self.assertEqual(q['error_code'],'file_io');self.assertNotIn('secret',q['error_message'])
    def test_time_error_and_unknown_error_are_safe(self):
        path=self.capture([frame(100),frame(99)])
        with DeauthStore() as store:
            with self.assertRaises(ValueError):replay(path,'s',store)
            q=json.loads(store.db.execute('select quality from sessions').fetchone()[0])
            self.assertEqual(q['error_code'],'event_time');self.assertIn('временные метки',q['error_message'])
        from processing_policy import safe_failure
        self.assertNotIn('private',safe_failure(RuntimeError('/private/internal/path'))[1])
    def test_layout_explanation_review_and_saved_state(self):
        app,client,response=self.app_upload((ROOT/'fixtures/mixed_subtypes.pcap').read_bytes())
        page=client.get(response.location).get_data(as_text=True)
        self.assertLess(page.index('Индикаторы и ручное рассмотрение'),page.index('Качество данных'))
        self.assertNotIn('<h1>Сессия',page)
        page=client.get('/event/1').get_data(as_text=True)
        self.assertIn('за 0,2 секунды',page);self.assertIn('интервалы по 0,1',page)
        self.assertLess(page.index('Почему сработало правило'),page.index('Отметить как просмотренное'))
        self.assertNotIn('Закрыть карточку',page)
        with client.session_transaction() as state:token=state['csrf']
        client.post('/event/1/close',data={'csrf':token})
        again=create_viewer(self.directory/'viewer').test_client().get('/event/1').get_data(as_text=True)
        self.assertIn('Просмотрено',again);self.assertIn('Она не подтверждает атаку',again)
    def test_evidence_pagination_and_legacy_unknown_provenance(self):
        path=self.capture([frame(100+i*.01) for i in range(160)])
        app,client,response=self.app_upload(path.read_bytes())
        first=client.get('/event/1').get_data(as_text=True)
        self.assertEqual(len(re.findall(r'>Кадр \d+</a>',first)),100)
        self.assertIn('Следующие evidence-кадры',first)
        second=client.get('/event/1?evidence_page=2').get_data(as_text=True)
        self.assertEqual(len(re.findall(r'>Кадр \d+</a>',second)),60)
        with DeauthStore(self.directory/'viewer/results.sqlite') as store:
            store.db.execute('delete from episode_support');store.db.execute('delete from evaluation_members');store.db.commit()
        page=client.get('/event/1').get_data(as_text=True)
        self.assertIn('точный состав оценённой серии',page);self.assertNotIn('Первая оценённая серия</td>',page)
    def test_raw_output_limit_explicit(self):
        big=frame(100)/Raw(b'x'*20000);big.time=100
        app,client,response=self.app_upload(self.capture([big]).read_bytes())
        page=client.get(response.location+'/frame/1').get_data(as_text=True)
        self.assertIn('Вывод кадра ограничен',page);self.assertLess(len(page),25000)

if __name__=='__main__':unittest.main(verbosity=2)
