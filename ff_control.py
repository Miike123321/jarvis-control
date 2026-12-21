import os, socket, json, threading, time, subprocess, uuid
from pathlib import Path
ROOT=Path.home()/'.freefall'
APP=Path.home()/'Applications/JARVIS/Freefall JARVIS.app'
ports=range(8765,8776)
active={}
lock=threading.Lock()
previous=None
snapshot={'online':False,'tasks':[]}
def call(port,op,**kw):
    p=ROOT/f'control-{port}.sock'
    if port not in ports or not p.is_socket() or any(x.is_symlink() or x.stat().st_uid!=os.getuid() or x.stat().st_mode&0o022 for x in [ROOT,p]):
        raise OSError()
    with socket.socket(socket.AF_UNIX) as s:
        s.settimeout(4)
        s.connect(str(p))
        s.sendall(json.dumps(dict(op=op,**kw)).encode()+b'\n')
        with s.makefile('rb') as f:
            reply=json.loads(f.readline(4194304))
    if 'error' in reply:
        reason=reply['error']
        if reason in ('mode unavailable on this client','drive requires explicit app consent','busy, stop the active task first'):
            raise ValueError(reason)
        raise ValueError('unavailable')
    return reply['value']

def record(j,key,outcome):
    if key not in active:
        if outcome: return
        active[key]='ff-'+uuid.uuid4().hex
        events=['run_started','agent_started','plugin_started']
    elif outcome:
        end='finished' if outcome=='completed' else 'failed'
        events=['plugin_'+end,'agent_'+end,'run_'+end]
    else: return
    for k in events:
        j.emit(dict(run=active[key],kind=k,agent=None if k.startswith('run') else 'it',
            resource='freefall' if k.startswith('plugin') else None,source='Freefall',
            message='Freefall · '+('MacBook Air' if len(key)==2 else {'pro':'MacBook Pro','office':'Windows'}.get(key[0],'Remote'))+' · '+{None:'Начало задачи','completed':'Выполнено по данным Freefall','stopped':'Остановлено','needs_input':'Требуется ответ'}.get(outcome,'Связь потеряна')))
    if outcome: active.pop(key)

def setup_step():
    if not APP.exists(): return None
    try:
        step=subprocess.run(['/usr/bin/defaults','read','local.jarvis.freefall','onboardingStep'],capture_output=True,timeout=1).stdout.strip().decode()
        return step if step in ('agent','share','permissions','voice','practice') else None
    except (OSError,UnicodeError,subprocess.TimeoutExpired): return None

def scan(j):
    global snapshot,previous
    found=[]
    for n in ports:
        try: rows=call(n,'tasks')
        except (OSError,KeyError,ValueError): continue
        if isinstance(rows,list): found.append((n,rows))
    online=len(found)==1
    port,rows=found[0] if online else (None,[])
    tasks=[]
    seen=set()
    for t in rows:
        key=(port,int(t['task_id']))
        seen.add(key)
        state=t.get('outcome') or t.get('state')
        if previous is not None and key not in previous and t.get('outcome'): record(j,key,None)
        record(j,key,t.get('outcome') or (state if state=='stopped' else None))
        tasks.append([str(key[1]),state if state in ('completed','stopped','needs_input','queued','active','done') else 'active'])
    for key in list(active):
        if len(key)==2 and key not in seen: record(j,key,'lost')
    previous=seen if online else None
    snapshot=dict(step=None if online else setup_step(),online=online,port=port,tasks=tasks[-15:],installed=APP.exists(),multiple=len(found)>1)

def watch(j):
    while True:
        try:
            with lock: scan(j)
        except Exception as e:
            snapshot.update(online=False,port=None)
            print('Freefall:',type(e).__name__,flush=True)
        time.sleep(2)

def action(data,j):
    try:
        op=data['op']
        if op=='open' and APP.exists():
            subprocess.run(['/usr/bin/open',str(APP)],check=True,timeout=5)
            return {'ok':True}
        port=snapshot['port']
        if not port or data.get('port')!=port: raise ValueError()
        if op=='stop': return {'ok':call(port,'stop')['stopped']}
        if op=='run' and data.get('mode') in ('dry-run','background','drive'):
            if data['mode']=='drive' and (data.get('device')!='air' or data.get('confirmDrive') is not True):
                return {'ok':False,'error':'confirmDrive'}
            text=data['text'].strip()
            if 0<len(text)<=1500:
                with lock:
                    task=call(port,'run_task',text=text,mode=data['mode'])
                    record(j,(port,int(task['task_id'])),None)
                return {'ok':True,'id':str(int(task['task_id']))}
    except ValueError as e:
        return {'ok':False,'error':'mode' if 'mode unavailable' in str(e) or 'drive requires' in str(e) else 'refused'}
    except Exception: pass
    return {'ok':False}
