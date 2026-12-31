"""Generate synthetic offline fixtures; never transmit them."""
import hashlib,json,pathlib,sys
sys.dont_write_bytecode=True
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/'backend'))
import offline_runtime
offline_runtime.disable_packet_sockets()
from scapy.layers.dot11 import RadioTap,Dot11,Dot11Deauth
from scapy.packet import Raw
from scapy.utils import wrpcap
ROOT=pathlib.Path(__file__).resolve().parents[1]
TA='02:11:22:33:44:55';RA='02:aa:bb:cc:dd:ee'
def packet(t,mode='regular'):
    radio=RadioTap(present='Channel',ChannelFrequency=5180,ChannelFlags=0)
    dot=Dot11(type=0,subtype=12,addr1=RA,addr2=TA,addr3=TA)
    body=Dot11Deauth(reason=3)
    if mode=='missing': radio=RadioTap();body=Raw(b'\x03')
    if mode=='protected':dot.FCfield=0x40
    p=radio/dot/body;p.time=t;return p
specs={'regular.pcap':([100,100.05,100.1],'regular'),
       'gaps.pcap':([100,200,300],'regular'),
       'missing.pcap':([100,100.05,100.1],'missing'),
       'protected.pcap':([100,100.05,100.1],'protected')}
manifest={'origin':'synthetic','purpose':'implementation checks only; no IDS effectiveness claim','files':[]}
for name,(times,mode) in specs.items():
    path=ROOT/'fixtures'/name;wrpcap(str(path),[packet(t,mode) for t in times])
    manifest['files'].append({'name':name,'sha256':hashlib.sha256(path.read_bytes()).hexdigest(),
                              'timestamps':times,'scenario':mode})
(ROOT/'fixtures/manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
