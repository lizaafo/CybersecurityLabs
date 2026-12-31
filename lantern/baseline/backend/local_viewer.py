"""Loopback-only, file-upload viewer. No live capture path is imported."""
import argparse
from hashlib import file_digest
import json
import os
from pathlib import Path
import secrets
import uuid
from flask import Flask, abort, g, redirect, render_template, request, session, url_for, send_file
import offline_runtime
from scapy.utils import PcapReader
from deauth_store import DeauthStore
from offline_deauth import replay
from processing_policy import safe_failure, ProcessingLimits
from explanation import explain_support
from privilege_policy import require_unprivileged
from retry_accounting import RETRY_POLICIES
from offline_deauth import rule_version

ROOT=Path(__file__).resolve().parents[1]
REASONS={'observed':'Наблюдён в доступном теле', 'protected':'Тело защищено; reason недоступен',
         'missing_or_truncated':'Тело отсутствует или неполное; reason недоступен'}

def create_viewer(data_dir,retry_policy='baseline'):
    require_unprivileged()
    rule_version(retry_policy)
    data=Path(data_dir).resolve(); data.mkdir(parents=True,exist_ok=True,mode=0o700)
    uploads=data/'uploads';uploads.mkdir(exist_ok=True,mode=0o700)
    with DeauthStore(data/'results.sqlite') as initial:
        initial.db.execute('CREATE TABLE IF NOT EXISTS viewer_uploads(session_id TEXT PRIMARY KEY, filename TEXT NOT NULL)')
        initial.db.commit()
    app=Flask(__name__,template_folder=str(ROOT/'frontend/templates'),static_folder=str(ROOT/'frontend/static'))
    app.config.update(SECRET_KEY=secrets.token_hex(32),MAX_CONTENT_LENGTH=16*1024*1024,
                      SESSION_COOKIE_HTTPONLY=True,SESSION_COOKIE_SAMESITE='Strict')
    app.jinja_env.globals.update(reason_text=REASONS,kind=lambda subtype:'Деаутентификация' if subtype==12 else 'Разрыв ассоциации')

    def page_number(value,total):
        # Bound before int conversion/SQLite OFFSET (including arbitrarily long digit strings).
        if not value.isascii() or not value.isdecimal() or len(value)>7:
            abort(400,description='Номер страницы должен быть целым числом в допустимом диапазоне.')
        number=int(value)
        if not 1<=number<=max(1,(total+99)//100):
            abort(400,description=f'Номер страницы должен быть от 1 до {max(1,(total+99)//100)}.')
        return number
    def store():
        if 'store' not in g:g.store=DeauthStore(data/'results.sqlite')
        return g.store
    @app.teardown_appcontext
    def close(error):
        connection=g.pop('store',None)
        if connection:connection.db.close()
    @app.before_request
    def local_only():
        # Reject DNS rebinding / cross-site mutations, even on a loopback listener.
        host=request.host.split(':')[0]
        if host not in ('localhost','127.0.0.1'):abort(403)
        if request.remote_addr not in ('127.0.0.1','::1'):abort(403)
        session.setdefault('csrf',secrets.token_hex(32))
        if request.method=='POST':
            if request.headers.get('Origin') not in (None,request.host_url.rstrip('/')):abort(403)
            if not secrets.compare_digest(request.form.get('csrf',''),session['csrf']):abort(403)
    @app.after_request
    def headers(response):
        response.headers['Content-Security-Policy']="default-src 'self'; script-src 'none'; style-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
        response.headers['X-Content-Type-Options']='nosniff'
        response.headers['Cache-Control']='no-store'
        return response
    def session_row(sid):
        row=store().db.execute('select * from sessions where id=?',(sid,)).fetchone()
        if not row:abort(404)
        result=dict(row)
        label=store().db.execute('select filename from viewer_uploads where session_id=?',(sid,)).fetchone()
        result['filename']=label['filename'] if label else 'Исходная запись'
        return result
    def source(row):
        path=Path(row['path']).resolve()
        if path.parent!=uploads or not path.is_file():abort(410,description='Исходный PCAP отсутствует')
        with path.open('rb') as f:digest=file_digest(f,'sha256').hexdigest()
        if digest!=row['sha256']:abort(409,description='Хеш PCAP изменился; evidence нельзя считать подтверждённым')
        return path
    def episode_row(eid):
        row=store().db.execute('select * from episodes where id=?',(eid,)).fetchone()
        if not row:abort(404)
        return dict(row)
    @app.get('/')
    def home():
        rows=[dict(r) for r in store().db.execute('select * from sessions order by rowid desc')]
        return render_template('offline_view.html',page='home',sessions=rows)
    @app.post('/upload')
    def upload():
        file=request.files.get('pcap')
        if not file or not file.filename:abort(400,description='Выберите сохранённый PCAP/PCAPNG')
        sid=uuid.uuid4().hex;path=uploads/(sid+'.pcap')
        try:
            with path.open('xb') as f:
                os.chmod(path,0o600);file.save(f)
        except OSError as error:
            abort(400,description=safe_failure(error)[1])
        try:replay(path,sid,store(),retry_policy=retry_policy)
        except Exception as error:
            # Failed sessions retain partial observations and explicit quality/status.
            row=store().db.execute('select id from sessions where id=?',(sid,)).fetchone()
            if not row:
                path.unlink(missing_ok=True);abort(400,description=safe_failure(error)[1])
        with store().db:
            store().db.execute('insert into viewer_uploads values(?,?)',(sid,file.filename))
        return redirect(url_for('view_session',sid=sid),code=303)
    @app.get('/session/<sid>')
    def view_session(sid):
        row=session_row(sid);quality=json.loads(row['quality'] or '{}')
        episodes=[dict(r) for r in store().db.execute('select * from episodes where session_id=? order by id',(sid,))]
        count=store().db.execute('select count(*) from frames where session_id=?',(sid,)).fetchone()[0]
        page=page_number(request.args.get('page','1'),count)
        frames=[json.loads(r['event']) for r in store().db.execute(
            'select event from frames where session_id=? order by frame_number limit 100 offset ?', (sid,(page-1)*100))]
        quality.setdefault('error_message','Причина сбоя не сохранена в старой записи.' if row['status']=='failed' else '')
        return render_template('offline_view.html',page='session',record=row,quality=quality,episodes=episodes,
                               frames=frames,more=page*100<count,number=page)
    @app.get('/event/<int:eid>')
    def view_event(eid):
        event=episode_row(eid);row=session_row(event['session_id']);source(row)
        support=store().db.execute('select * from episode_support where episode_id=?',(eid,)).fetchone()
        explanation=explain_support(support,event['subtype'])
        total=store().db.execute('select count(*) from evidence where episode_id=?',(eid,)).fetchone()[0]
        number=page_number(request.args.get('evidence_page','1'),total)
        evidence=[json.loads(r['event']) for r in store().db.execute('''select f.event from evidence e
            join frames f using(session_id,frame_number) where e.episode_id=?
            order by e.frame_number limit 100 offset ?''',(eid,(number-1)*100))]
        members={r[0] for r in store().db.execute('select frame_number from evaluation_members where episode_id=?',(eid,))}
        for frame in evidence:
            frame['role']=('Первая оценённая серия' if frame['frame_number'] in explanation['first_frames'] else
                           'Участвовал в последующей оценке' if frame['frame_number'] in members else
                           'Дополнительный контекст')
        reviews=[dict(r) for r in store().db.execute('select * from reviews where episode_id=? order by id',(eid,))]
        quality=json.loads(row['quality'] or '{}')
        return render_template('offline_view.html',page='event',record=row,event=event,frames=evidence,reviews=reviews,
                               explanation=explanation,support=support,quality=quality,
                               retry_evidence=store().retry_evidence_summary(eid),
                               evidence_total=total,number=number,more=number*100<total)
    @app.post('/event/<int:eid>/close')
    def close_event(eid):
        event=episode_row(eid)
        if not event['resolved']:store().resolve(eid)
        return redirect(url_for('view_event',eid=eid),code=303)
    @app.get('/session/<sid>/frame')
    def select_frame(sid):
        session_row(sid)
        try:number=int(request.args.get('number','1'))
        except ValueError:abort(400)
        if not 1<=number<=ProcessingLimits().max_frames:abort(400,description='Номер исходного кадра должен быть от 1 до 50000.')
        return redirect(url_for('view_frame',sid=sid,number=number))
    @app.get('/session/<sid>/frame/<int:number>')
    def view_frame(sid,number):
        row=session_row(sid);path=source(row)
        if not 1<=number<=ProcessingLimits().max_frames:abort(400,description='Номер исходного кадра должен быть от 1 до 50000.')
        try:
            with path.open('rb') as source_file, PcapReader(source_file) as reader:
                packet=next((p for i,p in enumerate(reader,1) if i==number),None)
        except Exception as error:
            abort(400,description=safe_failure(error)[1])
        if packet is None:abort(404)
        saved=store().db.execute('select event from frames where session_id=? and frame_number=?',(sid,number)).fetchone()
        event=json.loads(saved['event']) if saved else None
        raw=packet.original or bytes(packet)
        output_limited=len(raw)>16384
        decoded=packet.show(dump=True) if not output_limited else 'Полный текстовый разбор скрыт: кадр больше 16 KiB. Доступен исходный файл.'
        return render_template('offline_view.html',page='frame',record=row,frame=event,frame_number=number,
                               raw_hex=raw[:4096].hex(' '),decoded=decoded,output_limited=output_limited or len(raw)>4096)
    @app.get('/session/<sid>/pcap')
    def download(sid):
        row=session_row(sid);return send_file(source(row),as_attachment=True,download_name=sid+'.pcap')
    @app.errorhandler(400)
    @app.errorhandler(403)
    @app.errorhandler(404)
    @app.errorhandler(409)
    @app.errorhandler(410)
    @app.errorhandler(413)
    def error(err):
        return render_template('offline_view.html',page='error',error=str(err)),err.code
    return app

if __name__=='__main__':
    from werkzeug.serving import make_server
    parser=argparse.ArgumentParser(description='Local offline PCAP viewer (no capture)')
    parser.add_argument('--port',type=int,default=8765)
    parser.add_argument('--data-dir',type=Path,default=ROOT/'.offline-viewer')
    parser.add_argument('--retry-policy',choices=RETRY_POLICIES,default='baseline')
    args=parser.parse_args()
    os.umask(0o077)
    app=create_viewer(args.data_dir,retry_policy=args.retry_policy)
    with make_server('127.0.0.1',args.port,app,threaded=True) as server:
        print(f'Offline viewer: http://127.0.0.1:{server.server_port}',flush=True)
        server.serve_forever()
