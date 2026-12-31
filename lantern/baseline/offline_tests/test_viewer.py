import io
import pathlib
import re
import sys
import tempfile
import unittest
sys.dont_write_bytecode=True
ROOT=pathlib.Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'backend'))
from local_viewer import create_viewer
from deauth_store import DeauthStore
from scapy.layers.dot11 import Dot11,Dot11Beacon,Dot11Elt,RadioTap
from scapy.utils import wrpcap

class ViewerTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.data=pathlib.Path(self.temp.name)
        self.app=create_viewer(self.data);self.app.testing=True;self.client=self.app.test_client()
    def csrf(self):
        self.client.get('/')
        with self.client.session_transaction() as session:return session['csrf']
    def upload(self,name):
        token=self.csrf()
        return self.client.post('/upload',data={'csrf':token,'pcap':(io.BytesIO((ROOT/'fixtures'/name).read_bytes()),name)})
    def test_full_upload_event_evidence_close_and_persistence(self):
        response=self.upload('mixed_subtypes.pcap');self.assertEqual(response.status_code,303)
        page=self.client.get(response.location).get_data(as_text=True)
        self.assertIn('Деаутентификация',page);self.assertIn('Разрыв ассоциации',page)
        self.assertIn('Качество данных',page)
        urls=re.findall(r'href="(/event/\d+)"',page);self.assertEqual(len(urls),2)
        for url in urls:
            page=self.client.get(url).get_data(as_text=True)
            self.assertIn('Evidence: исходные кадры',page)
            frame_url=re.search(r'href="(/session/[^\"]+/frame/\d+)"',page)[1]
            frame_page=self.client.get(frame_url).get_data(as_text=True)
            self.assertIn('Исходные байты (hex)',frame_page);self.assertIn('Код причины (reason):',frame_page)
            self.assertEqual(self.client.post(url+'/close',data={'csrf':self.csrf()}).status_code,303)
            self.assertIn('Просмотрено',self.client.get(url).get_data(as_text=True))
            self.assertEqual(self.client.post(url+'/close',data={'csrf':self.csrf()}).status_code,303)
        with DeauthStore(self.data/'results.sqlite') as store:
            self.assertEqual(store.db.execute('select count(*) from reviews').fetchone()[0],2)
            self.assertEqual(store.db.execute('select count(*) from episodes where resolved=1').fetchone()[0],2)
        second=create_viewer(self.data).test_client()
        self.assertIn('Просмотрено',second.get(urls[0]).get_data(as_text=True))
    def test_unevaluated_and_reason_absence_visible(self):
        response=self.upload('disassoc_incomplete.pcap')
        page=self.client.get(response.location).get_data(as_text=True)
        self.assertIn('Не оценён этим правилом',page)
        self.assertIn('Тело защищено',page);self.assertIn('Тело отсутствует или неполное',page)
        self.assertNotIn('href="/event/',page)
    def test_mutations_require_csrf_and_same_origin(self):
        self.assertEqual(self.client.post('/upload').status_code,403)
        self.assertEqual(self.client.post('/upload',data={'csrf':self.csrf()},headers={'Origin':'https://evil.example'}).status_code,403)
        self.assertEqual(self.client.get('/',headers={'Host':'evil.example'}).status_code,403)
    def test_source_hash_checked_before_evidence(self):
        response=self.upload('regular.pcap')
        with DeauthStore(self.data/'results.sqlite') as store:
            row=store.db.execute('select id,path from sessions').fetchone();sid=row['id'];path=row['path']
        pathlib.Path(path).write_bytes(b'tampered')
        self.assertEqual(self.client.get(f'/session/{sid}/frame/1').status_code,409)
    def test_invalid_capture_has_failed_session_not_safe(self):
        token=self.csrf()
        response=self.client.post('/upload',data={'csrf':token,'pcap':(io.BytesIO(b'not pcap'),'bad.pcap')})
        page=self.client.get(response.location).get_data(as_text=True)
        self.assertIn('failed',page);self.assertIn('результаты могут быть частичными',page)
    def test_untrusted_packet_content_is_escaped_and_no_old_js(self):
        fixture=self.data/'xss.pcap'
        p=RadioTap()/Dot11(type=0,subtype=8)/Dot11Beacon()/Dot11Elt(ID=0,info=b'<script>alert(1)</script>')
        p.time=100;wrpcap(str(fixture),[p])
        token=self.csrf()
        response=self.client.post('/upload',data={'csrf':token,'pcap':(io.BytesIO(fixture.read_bytes()),'<img onerror=alert(1)>.pcap')})
        frame_page=self.client.get(response.location+'/frame/1').get_data(as_text=True)
        self.assertIn('&lt;script&gt;',frame_page);self.assertNotIn('<script>',frame_page)
        home=self.client.get('/')
        self.assertIn("script-src 'none'",home.headers['Content-Security-Policy'])
        self.assertNotIn('scripts.js',home.get_data(as_text=True))
    def test_original_download_is_byte_identical_and_frame_selection(self):
        response=self.upload('mixed_subtypes.pcap');url=response.location
        download=self.client.get(url+'/pcap')
        try:self.assertEqual(download.data,(ROOT/'fixtures/mixed_subtypes.pcap').read_bytes())
        finally:download.close()
        selected=self.client.get(url+'/frame?number=2')
        self.assertEqual(selected.status_code,302)
        frame=self.client.get(selected.location).get_data(as_text=True)
        self.assertIn('subtype 10',frame);self.assertIn('Код причины (reason): <strong>8</strong>',frame)
        self.assertEqual(self.client.get(url+'/frame?number=0').status_code,400)
        self.assertEqual(self.client.get(url+'/frame/9999').status_code,404)

    def test_missing_and_oversized_upload(self):
        self.assertEqual(self.client.post('/upload',data={'csrf':self.csrf()}).status_code,400)
        self.app.config['MAX_CONTENT_LENGTH']=100
        self.assertEqual(self.client.post('/upload',data={'csrf':'x','pcap':(io.BytesIO(b'x'*101),'big.pcap')}).status_code,413)

if __name__=='__main__':unittest.main(verbosity=2)
