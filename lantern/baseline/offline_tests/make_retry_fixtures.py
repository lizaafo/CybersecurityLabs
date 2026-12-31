"""Synthetic management retries only; never capture or transmit."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend'))
import offline_runtime
offline_runtime.disable_packet_sockets()
from scapy.layers.dot11 import RadioTap, Dot11, Dot11Deauth, Dot11Disas
from scapy.utils import wrpcap


def packet(timestamp, sequence=1234, retry=False, fragment=0, subtype=12, reason=3, frequency=5180):
    radio = RadioTap(present='Channel', ChannelFrequency=frequency, ChannelFlags=0)
    dot = Dot11(type=0, subtype=subtype, addr1='02:aa:bb:cc:dd:ee',
                addr2='02:11:22:33:44:55', addr3='02:11:22:33:44:55',
                SC=(sequence << 4) | fragment, FCfield=8 if retry else 0)
    result = radio / dot / (Dot11Deauth(reason=reason) if subtype == 12 else Dot11Disas(reason=reason))
    result.time = timestamp
    return result


def generate(directory):
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / 'retry_burst.pcap'
    wrpcap(str(path), [packet(100 + i * .01, retry=i > 0) for i in range(10)])
    manifest = {'origin': 'synthetic', 'purpose': 'one observed original plus nine retry candidates; not an attack dataset',
                'files': [{'name': path.name, 'sha256': hashlib.sha256(path.read_bytes()).hexdigest(),
                           'frames': 10, 'retry_flagged_frames': 9, 'sequence_number': 1234}]}
    (directory / 'retry_manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=ROOT / 'fixtures')
    generate(parser.parse_args().output)
