"""Dedicated schema for the offline pilot; never migrates the upstream demo DB."""
import json
import sqlite3
from dataclasses import asdict
from decimal import Decimal
from offline_deauth import RULE_VERSION
from processing_policy import ProcessingLimits, ProcessingLimit
from privilege_policy import require_unprivileged

class DeauthStore:
    def __init__(self,path=':memory:'):
        require_unprivileged()
        self.limits = ProcessingLimits()
        self._link_counts = {}
        self.db=sqlite3.connect(path)
        self.db.row_factory=sqlite3.Row
        self.db.execute('PRAGMA foreign_keys=ON')
        # Refuse accidental use of a legacy or unrelated database.
        names={r[0] for r in self.db.execute("select name from sqlite_master where type='table'")}
        if names and 'deauth_schema' not in names:
            self.db.close(); raise ValueError('Use a new pilot database, not the legacy database')
        if 'deauth_schema' in names:
            version = self.db.execute('select version from deauth_schema').fetchone()
            if not version or version[0] not in (1,2):
                self.db.close(); raise ValueError('Unsupported pilot schema')
            if version[0] == 1:
                with self.db:
                    self.db.execute('alter table episodes add column subtype INTEGER NOT NULL DEFAULT 12')
                    self.db.execute('update deauth_schema set version=2')
        self.db.executescript('''
        CREATE TABLE IF NOT EXISTS deauth_schema(version INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS sessions(id TEXT PRIMARY KEY, path TEXT NOT NULL, sha256 TEXT NOT NULL,
          status TEXT NOT NULL, quality TEXT);
        CREATE TABLE IF NOT EXISTS frames(session_id TEXT REFERENCES sessions(id), frame_number INTEGER,
          event TEXT NOT NULL, event_time REAL NOT NULL, transmitter TEXT, PRIMARY KEY(session_id,frame_number));
        CREATE INDEX IF NOT EXISTS frame_window ON frames(session_id,transmitter,event_time);
        CREATE TABLE IF NOT EXISTS episodes(id INTEGER PRIMARY KEY, session_id TEXT REFERENCES sessions(id),
          transmitter TEXT, receiver TEXT, bssid TEXT, start TEXT, last TEXT, count INTEGER,
          resolved INTEGER NOT NULL DEFAULT 0, previous_id INTEGER REFERENCES episodes(id), rule_version TEXT,
          subtype INTEGER NOT NULL DEFAULT 12 CHECK(subtype IN (10,12)));
        CREATE TABLE IF NOT EXISTS evidence(episode_id INTEGER REFERENCES episodes(id), session_id TEXT,
          frame_number INTEGER, PRIMARY KEY(episode_id,session_id,frame_number),
          FOREIGN KEY(session_id,frame_number) REFERENCES frames(session_id,frame_number));
        CREATE INDEX IF NOT EXISTS frame_delta ON frames(session_id,transmitter,frame_number);
        CREATE INDEX IF NOT EXISTS episode_key ON episodes(session_id,subtype,transmitter,receiver,bssid,id);
        CREATE TABLE IF NOT EXISTS episode_support(episode_id INTEGER PRIMARY KEY REFERENCES episodes(id),
          highwater INTEGER NOT NULL DEFAULT 0, eval_highwater INTEGER NOT NULL DEFAULT 0,
          evidence_limited INTEGER NOT NULL DEFAULT 0, witness TEXT, rows_examined INTEGER NOT NULL DEFAULT 0);
        CREATE TABLE IF NOT EXISTS evaluation_members(episode_id INTEGER REFERENCES episodes(id),
          frame_number INTEGER NOT NULL, PRIMARY KEY(episode_id,frame_number));
        CREATE TABLE IF NOT EXISTS reviews(id INTEGER PRIMARY KEY, episode_id INTEGER REFERENCES episodes(id),
          verdict TEXT NOT NULL);
        ''')
        version=self.db.execute('select version from deauth_schema').fetchone()
        if version and version[0] != 2:
            self.db.close(); raise ValueError('Unsupported pilot schema')
        if not version: self.db.execute('insert into deauth_schema values(2)')
        self.db.commit()

    def __enter__(self): return self
    def __exit__(self,*args): self.db.close()

    def begin_session(self,session,path,digest):
        with self.db:
            self.db.execute('insert into sessions values(?,?,?,?,?)',(session,path,digest,'processing',None))

    def finish_session(self,session,quality,status):
        quality.setdefault('analysis_complete',True)
        quality.setdefault('limits',asdict(self.limits))
        quality.update(self.evidence_quality(session))
        if quality.get('state_evictions') or quality['evidence_limited'] or status!='complete':
            quality['analysis_complete']=False
        with self.db:
            self.db.execute('update sessions set status=?,quality=? where id=?',
                            (status,json.dumps(quality,sort_keys=True),session))

    def record(self,event,indicator,evaluated_frames=None,rule_version=RULE_VERSION):
        data=asdict(event)
        with self.db:
            session=self.db.execute('select sha256,status from sessions where id=?',(event.session_id,)).fetchone()
            if not session or session['sha256'] != event.file_id or session['status'] != 'processing':
                raise ValueError('Event must belong to its active source session')
            self.db.execute('insert into frames values(?,?,?,?,?)',
                            (event.session_id,event.frame_number,json.dumps(data,sort_keys=True),
                             float(event.timestamp),event.transmitter))
            if not indicator: return
            old=self.db.execute('''select * from episodes where session_id=? and transmitter IS ?
              and receiver IS ? and bssid IS ? and subtype=? order by id desc limit 1''',
              (event.session_id,event.transmitter,event.receiver,event.bssid,event.subtype)).fetchone()
            if old and old['rule_version'] != rule_version:
                raise ValueError('Do not mix rule versions in one episode')
            # Gap is a policy for this indicator, not a learned attack threshold.
            fresh=not old or old['resolved'] or Decimal(event.timestamp)-Decimal(old['last'])>5
            if fresh:
                count=self.db.execute('select count(*) from episodes where session_id=?',(event.session_id,)).fetchone()[0]
                if count >= self.limits.max_episodes:
                    raise ProcessingLimit('Episode budget')
                cursor=self.db.execute('''insert into episodes(session_id,transmitter,receiver,bssid,start,last,
                  count,previous_id,rule_version,subtype) values(?,?,?,?,?,?,1,?,?,?)''',
                  (event.session_id,event.transmitter,event.receiver,event.bssid,event.timestamp,event.timestamp,
                   old['id'] if old else None,rule_version,event.subtype))
                episode_id=cursor.lastrowid
            else:
                episode_id=old['id']
                self.db.execute('update episodes set last=?,count=count+1 where id=?',(event.timestamp,episode_id))
            self.db.execute('insert or ignore into episode_support(episode_id) values(?)',(episode_id,))
            support=self.db.execute('select * from episode_support where episode_id=?',(episode_id,)).fetchone()
            existing=self.db.execute('select count(*) from evidence where episode_id=?',(episode_id,)).fetchone()[0]
            if event.session_id not in self._link_counts:
                self._link_counts[event.session_id]=self.db.execute(
                    'select count(*) from evidence where session_id=?',(event.session_id,)).fetchone()[0]
            slots=max(0,min(self.limits.max_evidence_per_episode-existing,
                            self.limits.max_evidence_per_session-self._link_counts[event.session_id]))
            # Delta only: each candidate is decoded at most once for this episode.
            # Once capped, subsequent positives require no window SELECT/JSON decoding.
            rows=[]
            if not support['evidence_limited']:
                rows=self.db.execute('''select frame_number,event from frames where session_id=?
                  and transmitter IS ? and frame_number>? and frame_number<=?
                  and event_time between ? and ? and coalesce(json_extract(event,'$.subtype'),12)=?
                  order by frame_number limit ?''',
                  (event.session_id,event.transmitter,support['highwater'],event.frame_number,
                   float(event.timestamp)-5-1e-6,float(event.timestamp)+1e-6,event.subtype,slots+1)).fetchall()
            limited=bool(support['evidence_limited']) or len(rows)>slots
            candidates=[]
            for row in rows[:slots]:
                candidate=json.loads(row['event'])
                if 0<=Decimal(event.timestamp)-Decimal(candidate['timestamp'])<=5:
                    candidates.append(candidate)
                    self.db.execute('insert or ignore into evidence values(?,?,?)',
                                    (episode_id,event.session_id,row['frame_number']))
                    self._link_counts[event.session_id]+=1
            # Exact first evaluation is bounded by the existing detector's 256-frame state.
            # Direct callers without a trace get a marked reconstruction, never a claimed exact trace.
            if evaluated_frames is None:
                evaluation=[c['frame_number'] for c in candidates if c['reason_status']=='observed'][-256:]
                exact=False
            else:
                evaluation=list(evaluated_frames)
                exact=True
            if not support['witness']:
                data=[]
                if evaluation:
                    marks=','.join('?' for _ in evaluation)
                    data=[json.loads(r['event']) for r in self.db.execute(
                        f'select event from frames where session_id=? and frame_number in ({marks}) order by frame_number',
                        [event.session_id,*evaluation])]
                witness={'trigger_frame':event.frame_number,'frame_numbers':evaluation,'exact':exact,
                         'timestamps':[c['timestamp'] for c in data]}
                self.db.execute('update episode_support set witness=? where episode_id=?',
                                (json.dumps(witness),episode_id))
            # A frame can enter a later evaluation only after the last evaluated frame.
            # Preserve role membership without re-reading/re-writing the old window.
            retained_numbers={c['frame_number'] for c in candidates}
            for number in evaluation:
                if number>support['eval_highwater'] and number in retained_numbers:
                    self.db.execute('insert or ignore into evaluation_members values(?,?)',(episode_id,number))
            self.db.execute('''update episode_support set highwater=?,eval_highwater=?,evidence_limited=?,
                rows_examined=rows_examined+? where episode_id=?''',
                (event.frame_number,max(evaluation,default=support['eval_highwater']),int(limited),len(rows),episode_id))

    def evidence_quality(self,session_id):
        row=self.db.execute('''select coalesce(sum(s.evidence_limited),0),coalesce(sum(s.rows_examined),0)
          from episode_support s join episodes e on e.id=s.episode_id where e.session_id=?''',(session_id,)).fetchone()
        return {'evidence_limited':bool(row[0]),'evidence_limited_episodes':row[0],
                'evidence_rows_examined':row[1]}

    def resolve(self,episode_id):
        with self.db:
            found=self.db.execute('select id from episodes where id=?',(episode_id,)).fetchone()
            if not found: return False
            changed=self.db.execute('update episodes set resolved=1 where id=? and resolved=0',(episode_id,))
            if changed.rowcount:
                self.db.execute('insert into reviews(episode_id,verdict) values(?,?)',(episode_id,'acknowledged'))
        return True

    def retry_evidence_summary(self, episode_id):
        row=self.db.execute('''select count(*) as frames,
          count(json_extract(f.event,'$.retry')) as with_metadata,
          coalesce(sum(json_extract(f.event,'$.retry')=1),0) as retry_flagged,
          coalesce(sum(json_extract(f.event,'$.retry_status')='retry_match'),0) as matched,
          count(json_extract(f.event,'$.retry_status')) as assessed
          from evidence e join frames f using(session_id,frame_number) where e.episode_id=?''',
          (episode_id,)).fetchone()
        result=dict(row)
        if not result['assessed']:
            result['matched']=None
        return result

    def packets(self):
        result=[]
        for row in self.db.execute('select * from episodes where resolved=0 order by id desc limit 100'):
            evidence=[dict(r) for r in self.db.execute('''select e.frame_number,f.event from evidence e
              join frames f using(session_id,frame_number) where episode_id=? order by e.frame_number''',(row['id'],))]
            latest=json.loads(evidence[-1]['event'])
            session=self.db.execute('select * from sessions where id=?',(row['session_id'],)).fetchone()
            result.append(dict(id=row['id'],src_mac=row['transmitter'],dst_mac=row['receiver'],
                bssid=row['bssid'],essid='Unknown',channel=latest['channel'],signal_strength=latest['signal_dbm'],
                reason_code=latest['reason_code'],reason_status=latest['reason_status'],
                subtype=row['subtype'],
                retry=latest.get('retry'),sequence_number=latest.get('sequence_number'),
                fragment_number=latest.get('fragment_number'),retry_status=latest.get('retry_status'),
                retry_of_frame=latest.get('retry_of_frame'),retry_accounting=self.retry_evidence_summary(row['id']),
                attack_type=('Deauth' if row['subtype']==12 else 'Disassociation')+' regular-series indicator',count=row['count'],time=row['last'],
                session_id=row['session_id'],previous_id=row['previous_id'],rule_version=row['rule_version'],
                evidence={'sha256':session['sha256'],'path':session['path'],
                          'frame_numbers':[r['frame_number'] for r in evidence]},
                observation='coverage_unknown',session_status=session['status']))
        sessions=[dict(r) for r in self.db.execute('select id,status,quality from sessions order by id')]
        for session in sessions:
            session['quality']=json.loads(session['quality']) if session['quality'] else None
        total=sum(s['quality']['frames'] if s['quality'] else
                  self.db.execute('select count(*) from frames where session_id=?',(s['id'],)).fetchone()[0]
                  for s in sessions)
        return {'detected_attacks':result,'total_packets':total,'sessions':sessions,
                'threats':len(result),'protected_aps':0,'mode':'offline_deauth_pilot'}
