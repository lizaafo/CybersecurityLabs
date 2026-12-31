"""Exercise import/upload/replay/evidence/review with hardware/network actions denied.
No real listening socket and no devices are opened by this check.
"""
import hashlib,io,json,os,pathlib,runpy,socket,sys,tempfile
from unittest.mock import patch
import fcntl
sys.dont_write_bytecode=True
ROOT=pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'backend'))
blocked=[];writes=[]
with tempfile.TemporaryDirectory(prefix='aegis-safety-') as temporary:
    allowed=pathlib.Path(temporary).resolve()
    def in_temporary(value):
        if isinstance(value,int):return True
        try:return pathlib.Path(value).resolve().is_relative_to(allowed)
        except (TypeError,ValueError):return False
    def audit(event,args):
        prohibited=event in ('subprocess.Popen','os.system','socket.connect','socket.bind','socket.sendto','socket.sendmsg')
        if event=='socket.__new__' and int(args[2]) & socket.SOCK_RAW == socket.SOCK_RAW:
            prohibited=True
        if prohibited:
            blocked.append(event);raise RuntimeError('Forbidden operation: '+event)
        if event=='open':
            path,mode,flags=args
            if isinstance(path,(str,bytes)) and os.fsdecode(path).startswith('/dev/'):
                blocked.append('device_open');raise RuntimeError('Device access forbidden')
            writing=bool(flags & (os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_TRUNC|os.O_APPEND))
            if writing:
                if not in_temporary(path):
                    blocked.append('outside_write');raise RuntimeError('Write outside temporary data')
                writes.append('file')
        if event=='sqlite3.connect':
            if str(args[0])!=':memory:' and not in_temporary(args[0]):
                blocked.append('outside_database');raise RuntimeError('Database outside temporary data')
    sys.addaudithook(audit)
    def no_ioctl(*args,**kwargs):
        blocked.append('ioctl');raise RuntimeError('Device ioctl forbidden')
    ioctl_guard=patch.object(fcntl,'ioctl',side_effect=no_ioctl)
    ioctl_guard.start()
    from local_viewer import create_viewer
    from deauth_store import DeauthStore
    assert 'main' not in sys.modules
    fixture=ROOT/'fixtures/mixed_subtypes.pcap'
    content=fixture.read_bytes();digest=hashlib.sha256(content).hexdigest()
    app=create_viewer(allowed/'data');app.testing=True
    client=app.test_client();assert client.get('/').status_code==200
    with client.session_transaction() as state:token=state['csrf']
    uploaded=client.post('/upload',data={'csrf':token,'pcap':(io.BytesIO(content),'synthetic.pcap')})
    assert uploaded.status_code==303
    assert client.get(uploaded.location).status_code==200
    assert client.get('/event/1').status_code==200
    assert client.get(uploaded.location+'/frame/1').status_code==200
    assert client.post('/event/1/close',data={'csrf':token}).status_code==303
    with DeauthStore(allowed/'data/results.sqlite') as store:
        assert store.db.execute('select resolved from episodes where id=1').fetchone()[0]==1
    assert hashlib.sha256(fixture.read_bytes()).hexdigest()==digest
    try:runpy.run_path(str(ROOT/'backend/main.py'),run_name='__main__')
    except SystemExit as error:assert 'disabled' in str(error)
    else:raise AssertionError('Legacy startup was not stopped')
    with patch('werkzeug.serving.make_server') as server:
        server.return_value.__enter__.return_value.server_port=8765
        with patch.object(sys,'argv',['local_viewer.py','--data-dir',str(allowed/'launch')]):
            # Evaluate the real main block while replacing only the server socket.
            import contextlib
            with contextlib.redirect_stdout(io.StringIO()):
                runpy.run_path(str(ROOT/'backend/local_viewer.py'),run_name='__main__')
        assert server.call_args.args[:2]==('127.0.0.1',8765)
    ioctl_guard.stop()
    assert not blocked,blocked
    result={'scenario':'import → upload → replay → evidence → review; legacy main guard',
            'prohibited_operations_attempted':blocked,'writes_confined_to_temporary_data':True,
            'source_fixture_unchanged':True,'real_devices_or_listening_socket_used':False}
    print(json.dumps(result,ensure_ascii=False,indent=2))
