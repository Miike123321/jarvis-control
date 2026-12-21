"""Single request over SSH stdin. No listener or persistent service."""
import json,os,platform,socket,sys
from pathlib import Path

def probe(request):
    system=platform.system()
    if system!=request['system']: raise ValueError()
    result=dict(system=system,arch=platform.machine(),ports=[])
    if system=='Linux': return result
    root=Path.home()/'.freefall'
    for port in range(8765,8776):
        if request.get('port',port)!=port: continue
        try:
            msg=dict(op=request['op'])
            if msg['op']=='run_task':
                if request['mode'] not in ('dry-run','background'): raise ValueError()
                msg.update(text=request['text'],mode=request['mode'])
            elif msg['op'] not in ('tasks','stop'): raise ValueError()
            if system=='Windows':
                cfg=json.loads((root/f'control-{port}.json').read_text())
                msg['token']=cfg['token']
                sock=socket.create_connection(('127.0.0.1',int(cfg['port'])),timeout=3)
            else:
                path=root/f'control-{port}.sock'
                if not path.is_socket() or any(x.is_symlink() or x.stat().st_uid!=os.getuid() or x.stat().st_mode&0o022 for x in (root,path)): continue
                sock=socket.socket(socket.AF_UNIX)
                sock.settimeout(3)
                sock.connect(str(path))
            with sock:
                sock.sendall(json.dumps(msg).encode()+b'\n')
                with sock.makefile('rb') as f: val=json.loads(f.readline(4194304))['value']
            if msg['op']=='tasks':
                result['ports'].append(port)
                result['tasks']=[dict(task_id=int(t['task_id']),state=t['state'],outcome=t.get('outcome')) for t in val]
            else:
                return {'task_id':int(val['task_id'])} if msg['op']=='run_task' else {'stopped':bool(val['stopped'])}
        except (OSError,ValueError,KeyError):
            if request['op']!='tasks': raise
    return result
