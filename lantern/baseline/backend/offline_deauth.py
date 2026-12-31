"""Offline deauth metadata branch. No capture or transmission functions."""
from dataclasses import dataclass
from decimal import Decimal
from hashlib import file_digest
from pathlib import Path
from time import monotonic
from dataclasses import asdict
from processing_policy import ProcessingLimits, ProcessingLimit, EventTimeError, safe_failure
import offline_runtime
from scapy.layers.dot11 import Dot11, Dot11Deauth, Dot11Disas, RadioTap
from scapy.utils import PcapReader
from modules import DeauthDetector
from retry_accounting import RetryAccounting, RETRY_POLICIES, RETRY_MATCH_VERSION

RULE_VERSION = 'pi-ids-regular-series-separated-subtypes-v2'

def rule_version(retry_policy):
    if retry_policy not in RETRY_POLICIES:
        raise ValueError('Unknown retry policy')
    return RULE_VERSION if retry_policy == 'baseline' else RULE_VERSION + '+' + RETRY_MATCH_VERSION

def frequency_channel(freq):
    if freq == 2484:
        return 14
    if isinstance(freq, int) and 2412 <= freq <= 2472 and (freq-2407) % 5 == 0:
        return (freq-2407)//5
    if isinstance(freq, int) and 5000 < freq <= 5895 and (freq-5000) % 5 == 0:
        return (freq-5000)//5
    return None

@dataclass(frozen=True)
class DeauthEvent:
    session_id: str
    file_id: str
    frame_number: int
    timestamp: str
    transmitter: str | None
    receiver: str | None
    bssid: str | None
    frequency_mhz: int | None
    channel: int | None
    reason_code: int | None
    reason_status: str
    signal_dbm: int | None
    subtype: int = 12
    retry: bool | None = None
    sequence_number: int | None = None
    fragment_number: int | None = None
    retry_status: str | None = None
    retry_of_frame: int | None = None
    retry_match_version: str | None = None


def decode(packet, session_id, file_id, frame_number):
    if not packet.haslayer(Dot11) or packet[Dot11].type != 0 or packet[Dot11].subtype not in (10, 12):
        return None
    timestamp = Decimal(str(packet.time))
    if not timestamp.is_finite():
        raise ValueError('Non-finite timestamp')
    dot = packet[Dot11]
    # Do not replace absent captured header bytes with Scapy's default SC=0.
    # Authored in-memory packets have no original buffer; their complete header is
    # represented by fields. Avoid rebuilding it (which also samples Scapy wall time).
    header_length = len(dot.original) if dot.original else 24
    retry = bool(int(dot.FCfield) & 0x08) if header_length >= 2 else None
    sequence = int(dot.SC) if header_length >= 24 and dot.SC is not None else None
    protected = bool(int(dot.FCfield) & 0x40)
    reason = None
    status = 'protected' if protected else 'missing_or_truncated'
    body_layer = Dot11Deauth if dot.subtype == 12 else Dot11Disas
    if not protected and packet.haslayer(body_layer):
        # Validate actual body length rather than trusting a default field value.
        if len(bytes(packet[body_layer])) >= 2:
            reason = int(packet[body_layer].reason)
            status = 'observed'
    freq = packet[RadioTap].ChannelFrequency if packet.haslayer(RadioTap) else None
    signal = getattr(packet[RadioTap], 'dBm_AntSignal', None) if packet.haslayer(RadioTap) else None
    return DeauthEvent(session_id,file_id,frame_number,str(timestamp),dot.addr2,dot.addr1,dot.addr3,
                       freq,frequency_channel(freq),reason,status,signal,subtype=int(dot.subtype),
                       retry=retry, sequence_number=sequence >> 4 if sequence is not None else None,
                       fragment_number=sequence & 15 if sequence is not None else None)

class DeauthPipeline:
    """One ordered source/session per instance; reject mixed sessions and time reversal."""
    def __init__(self, session_id, file_id, retry_policy='baseline'):
        self.rule_version = rule_version(retry_policy)
        self.retry_policy = retry_policy
        self.retries = RetryAccounting()
        self.session_id, self.file_id = session_id, file_id
        self.detectors = {subtype: DeauthDetector(subtype=subtype) for subtype in (10,12)}
        self.detector = self.detectors[12]  # compatibility for the deauth pilot
        self.last_evaluation = None
        self.last_timestamp = None
        self.last_frame = 0
        self.quality = {'frames':0,'deauth_frames':0,'disassoc_frames':0,'missing_reason':0,'missing_frequency':0,
                        'errors':0,'state_evictions':0,'observation':'coverage_unknown'}
        self.quality.update(rule_version=self.rule_version, retry_policy=retry_policy,
                            retry_accounting=self.retries.summary())

    def process(self, packet, frame_number):
        if frame_number <= self.last_frame:
            raise ValueError('Frame numbers must increase')
        timestamp = Decimal(str(packet.time))
        if not timestamp.is_finite() or (self.last_timestamp is not None and timestamp < self.last_timestamp):
            self.quality['errors'] += 1
            raise EventTimeError('Invalid/out-of-order event time')
        self.last_timestamp, self.last_frame = timestamp, frame_number
        self.quality['frames'] += 1
        event = decode(packet,self.session_id,self.file_id,frame_number)
        if event is None:
            return None,False
        self.quality['deauth_frames' if event.subtype == 12 else 'disassoc_frames'] += 1
        self.quality['missing_reason'] += event.reason_code is None
        self.quality['missing_frequency'] += event.frequency_mhz is None
        layer = Dot11Deauth if event.subtype == 12 else Dot11Disas
        # Fragmented management bodies are not eligible for this candidate matcher.
        body = bytes(packet[layer]) if (event.reason_status == 'observed'
                and event.fragment_number == 0 and not int(packet[Dot11].FCfield) & 0x04) else None
        event = self.retries.observe(event, body)
        self.quality['retry_accounting'] = self.retries.summary()
        use_frame = self.retry_policy == 'baseline' or event.retry_status != 'retry_match'
        indicator = (self.detectors[event.subtype].detect_pattern(packet,float(timestamp),frame_number=frame_number)
                     if event.reason_status == 'observed' and use_frame else False)
        self.last_evaluation = self.detectors[event.subtype].last_window_ids if indicator else None
        self.quality['state_evictions'] = sum(d.evictions for d in self.detectors.values())
        return event,indicator

def replay(path, session_id, store, limits=None, retry_policy='baseline'):
    limits = limits or ProcessingLimits()
    path = Path(path)
    pipeline = DeauthPipeline(session_id,'',retry_policy=retry_policy)
    pipeline.quality.update(analysis_complete=True, limits=asdict(limits), evidence_limited=False)
    started = monotonic()
    try:
        with path.open('rb') as source:
            digest = file_digest(source,'sha256').hexdigest()
    except Exception as error:
        store.begin_session(session_id,str(path.resolve()),'')
        code,message = safe_failure(error)
        pipeline.quality.update(errors=1,error_code=code,error_message=message,analysis_complete=False)
        store.finish_session(session_id,pipeline.quality,'failed')
        raise
    store.begin_session(session_id,str(path.resolve()),digest)
    pipeline.file_id = digest
    store.limits = limits
    try:
        with path.open('rb') as source, PcapReader(source) as reader:
            for number,packet in enumerate(reader,1):
                if number > limits.max_frames or monotonic()-started > limits.max_seconds:
                    raise ProcessingLimit('Replay budget')
                if len(packet.original or bytes(packet)) > limits.max_packet_bytes:
                    raise ProcessingLimit('Single packet budget')
                event,indicator = pipeline.process(packet,number)
                if event:
                    store.record(event,indicator,evaluated_frames=pipeline.last_evaluation,
                                 rule_version=pipeline.rule_version)
        state = 'complete'
    except Exception as error:
        code,message = safe_failure(error)
        pipeline.quality.update(errors=max(1,pipeline.quality['errors']),error_code=code,
                                error_message=message,analysis_complete=False)
        state = 'limited' if isinstance(error,ProcessingLimit) else 'failed'
        raise
    finally:
        pipeline.quality.update(store.evidence_quality(session_id))
        if pipeline.quality['state_evictions'] or pipeline.quality['evidence_limited']:
            pipeline.quality['analysis_complete'] = False
        if retry_policy != 'baseline' and pipeline.quality['retry_accounting']['state_capacity_limited']:
            pipeline.quality['analysis_complete'] = False
        store.finish_session(session_id,pipeline.quality,locals().get('state','failed'))
    return pipeline.quality

if __name__ == '__main__':
    import argparse,json
    from deauth_store import DeauthStore
    parser=argparse.ArgumentParser(description='Offline deauth/disassociation replay only')
    parser.add_argument('pcap'); parser.add_argument('--session',required=True)
    parser.add_argument('--db',required=True)
    parser.add_argument('--retry-policy',choices=RETRY_POLICIES,default='baseline')
    args=parser.parse_args()
    with DeauthStore(args.db) as store:
        print(json.dumps(replay(args.pcap,args.session,store,retry_policy=args.retry_policy),sort_keys=True))
