"""Safety boundary checks; never use live hardware."""
import json,pathlib,subprocess,sys,unittest
ROOT=pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'backend'))

class OfflineRuntimeTests(unittest.TestCase):
    def test_fresh_import_and_viewer_are_file_only(self):
        result=subprocess.run([sys.executable,'-B',str(ROOT/'safety_checks/check_offline_boundary.py')],
                              capture_output=True,text=True,check=True,timeout=20)
        data=json.loads(result.stdout)
        self.assertEqual(data['prohibited_operations_attempted'],[])
        self.assertTrue(data['writes_confined_to_temporary_data'])
        self.assertTrue(data['source_fixture_unchanged'])
    def test_packet_socket_constructors_refuse_live_use(self):
        import modules
        from scapy.config import conf
        for name in ('L2socket','L2listen','L3socket','L3socket6'):
            with self.assertRaisesRegex(RuntimeError,'disabled'):
                getattr(conf,name)()

if __name__=='__main__':unittest.main(verbosity=2)
