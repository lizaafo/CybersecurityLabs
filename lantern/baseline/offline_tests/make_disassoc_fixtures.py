"""Synthetic fixtures only, with no capture/transmission."""
import hashlib,json,pathlib,sys
sys.dont_write_bytecode=True
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/'backend'))
import offline_runtime
offline_runtime.disable_packet_sockets()
from test_disassoc import packet
from scapy.utils import wrpcap
ROOT=pathlib.Path(__file__).resolve().parents[1]
fixtures={
 'disassoc_single.pcap':[packet(100)],
 'disassoc_series.pcap':[packet(t) for t in (100,100.05,100.1)],
 'disassoc_incomplete.pcap':[packet(100,body='truncated'),packet(100.05,body='empty'),packet(100.1,body='protected')],
 'mixed_subtypes.pcap':[packet(100+i*.05,t) for i,t in enumerate((12,10,12,10,12,10))],
}
manifest={'origin':'synthetic','purpose':'implementation checks, not detection effectiveness','files':[]}
for name,frames in fixtures.items():
    path=ROOT/'fixtures'/name;wrpcap(str(path),frames)
    manifest['files'].append({'name':name,'sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'frames':len(frames)})
(ROOT/'fixtures/disassoc_manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
