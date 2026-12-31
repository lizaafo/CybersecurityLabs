"""Bounded, session-local candidate matching; never infer physical identity."""
from collections import OrderedDict
from dataclasses import replace
from decimal import Decimal
from hashlib import sha256

RETRY_MATCH_VERSION = 'management-retry-body-match-v1'
RETRY_POLICIES = ('baseline', 'exclude-matched')


class RetryAccounting:
    def __init__(self, window_seconds=1, max_entries=1024):
        self.window = Decimal(str(window_seconds))
        if not self.window.is_finite() or self.window <= 0 or max_entries < 1:
            raise ValueError('Positive finite retry window and capacity required')
        self.max_entries = max_entries
        self.recent = OrderedDict()
        self.last_time = None
        self.counts = dict(observed_frames=0, retry_flagged_frames=0, matched_retry_frames=0,
                           unmatched_retry_frames=0, unassessed_retry_frames=0,
                           missing_retry_metadata_frames=0, state_evictions=0)

    def observe(self, event, body):
        now = Decimal(event.timestamp)
        if not now.is_finite() or (self.last_time is not None and now < self.last_time):
            raise ValueError('Retry accounting requires ordered finite event time')
        self.last_time = now
        # Anchor time never slides forward with retries: a chain cannot bridge the window.
        while self.recent and now - next(iter(self.recent.values()))[0] > self.window:
            self.recent.popitem(last=False)
        self.counts['observed_frames'] += 1
        self.counts['retry_flagged_frames'] += event.retry is True
        self.counts['missing_retry_metadata_frames'] += event.retry is None
        complete = (event.retry is not None and event.sequence_number is not None
                    and event.fragment_number == 0 and event.frequency_mhz is not None
                    and all((event.transmitter, event.receiver, event.bssid))
                    and event.reason_status == 'observed' and body is not None)
        anchor = None
        if not complete:
            status = 'retry_unassessed' if event.retry is True else ('not_retry' if event.retry is False else 'metadata_missing')
        else:
            key = (event.transmitter, event.receiver, event.bssid, event.subtype,
                   event.sequence_number, event.fragment_number, event.frequency_mhz,
                   sha256(body).digest())
            anchor = self.recent.get(key) if event.retry else None
            if anchor is not None:
                status = 'retry_match'
            else:
                status = 'retry_unmatched' if event.retry else 'not_retry'
                # A new non-retry occurrence starts a fresh generation, even if sequence repeats.
                self.recent.pop(key, None)
                if len(self.recent) >= self.max_entries:
                    self.recent.popitem(last=False)
                    self.counts['state_evictions'] += 1
                self.recent[key] = (now, event.frame_number)
        for name, label in (('matched_retry_frames', 'retry_match'),
                            ('unmatched_retry_frames', 'retry_unmatched'),
                            ('unassessed_retry_frames', 'retry_unassessed')):
            self.counts[name] += status == label
        return replace(event, retry_status=status, retry_of_frame=anchor[1] if anchor else None,
                       retry_match_version=RETRY_MATCH_VERSION)

    def summary(self):
        return dict(self.counts, policy_version=RETRY_MATCH_VERSION,
                    window_seconds=float(self.window), max_entries=self.max_entries,
                    state_capacity_limited=bool(self.counts['state_evictions']),
                    frames_after_matches_removed=self.counts['observed_frames'] - self.counts['matched_retry_frames'])
