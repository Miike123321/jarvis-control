import json,platform,subprocess,time,threading,re
from pathlib import Path
BASE=Path(__file__).parent
CONFIG=BASE.parent/'.jarvis-control'/'devices.json'
NODES={'air':('MacBook Air','Darwin'),'pro':('MacBook Pro','Darwin'),'office':('Офисный Windows','Windows'),'hetzner':('Hetzner','Linux')}
status={}
def config():
    try:
        data=json.loads(CONFIG.read_text())
        if isinstance(data,dict):return data
    except (ValueError,OSError): pass
    return {}
def remote(key,op,**kw):
    alias=config().get(key)
    if key=='air' or not isinstance(alias,str) or not re.fullmatch('[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,79}',alias):raise ValueError()
    system=NODES[key][1]
    code=(BASE/'device_probe.py').read_text()+'\nprint(json.dumps(probe(json.loads('+ascii(json.dumps(dict(system=system,op=op,**kw)))+'))))\n'
    cmd=['/usr/bin/ssh','-oBatchMode=yes','-oStrictHostKeyChecking=yes','-oConnectTimeout=4','-oClearAllForwardings=yes','-oForwardAgent=no','-T',alias,'python -' if system=='Windows' else 'python3 -']
    return json.loads(subprocess.run(cmd,input=code,text=True,capture_output=True,timeout=10,check=True).stdout)
def monitor(key,j,ff):
    prior=None
    while True:
        try:
            if not config().get(key):
                status.pop(key,None)
                prior=None
                time.sleep(6)
                continue
            info=remote(key,'tasks')
            port=info['ports'][0] if len(info['ports'])==1 else None
            tasks=[]
            seen=set()
            with ff.lock:
                for row in info.get('tasks',[]) if port else []:
                    k=(key,port,int(row['task_id']))
                    seen.add(k)
                    outcome=row.get('outcome')
                    if prior is not None and k not in prior and outcome: ff.record(j,k,None)
                    ff.record(j,k,outcome)
                    tasks.append([str(k[-1]),outcome or row['state']])
                for k in list(ff.active):
                    if len(k)==3 and k[0]==key and k not in seen: ff.record(j,k,'lost')
                prior=seen
                status[key]=dict(up=True,arch=info['arch'],port=port,tasks=tasks[-15:],stamp=time.time())
        except Exception:
            status[key]=dict(up=False,stamp=time.time())
        time.sleep(5 if status.get(key,{}).get('port') else 30)
def start(j,ff):
    for key in list(NODES)[1:]:
        threading.Thread(target=monitor,args=(key,j,ff),daemon=True).start()
def permissions():
    try:
        d=json.loads((Path.home()/'Library/Application Support/Freefall/readiness.json').read_text())
        return dict(screen=bool(d.get('screen_recording') or d.get('screen_frames_seen')),access=d.get('accessibility') is True,chatgpt=d.get('provider')=='ChatGPT plan',mic=d.get('microphone')=='granted')
    except (ValueError,OSError): return dict(screen=False,access=False)
def inventory(ff):
    nodes=[]
    cfg=config()
    for key,(name,system) in NODES.items():
        if key=='air': s=dict(up=True,arch=platform.machine(),port=ff.snapshot.get('port') if ff.snapshot['online'] else None,tasks=ff.snapshot['tasks'])
        else: s=status.get(key,{}) if cfg.get(key) else {}
        fresh=key=='air' or time.time()-s.get('stamp',0)<45
        port=s.get('port') if fresh else None
        arch=s.get('arch','')
        ok=bool(port and (system=='Windows' or (system=='Darwin' and arch=='arm64')))
        rights=permissions() if key=='air' else {}
        nodes.append(dict(rights=rights,id=key,name=name,os={'Darwin':'macOS'}.get(system,system),arch=arch,connected=bool(fresh and s.get('up')),configured=key=='air' or bool(cfg.get(key)),ready=ok,port=port,tasks=s.get('tasks',[]) if fresh else []))
    return nodes
def choose(nodes,target,system,mode="dry-run"):
    return next((n for n in nodes if n['ready'] and n['rights'].get('screen',True) and (mode=='dry-run' or n['rights'].get('access',True)) and target in ('auto',n['id']) and system in ('any',n['os']) and not any(t[1] in ('active','queued') for t in n['tasks'])),None)
def dispatch(data,j,ff):
    nodes=inventory(ff)
    key=data.get('device')
    op=data.get('op')
    node=next((n for n in nodes if n['id']==key),None)
    if not node or not node['port'] or data.get('port')!=node['port']:return {'ok':False}
    if op=='run':
        if data.get('mode')=='drive' and (key!='air' or data.get('confirmDrive') is not True):return {'ok':False,'error':'confirmDrive'}
        if not choose(nodes,key,data.get('os','any'),data.get('mode')) or not next(x for x in j.profiles() if x['id']=='it')['enabled']:return {'ok':False}
    elif op!='stop':return {'ok':False}
    if key=='air':return ff.action(data,j)
    try:
        if op=='stop':return {'ok':remote(key,'stop',port=node['port'])['stopped']}
        text=data['text'].strip()
        if not 0<len(text)<=1500 or data['mode'] not in ('background','dry-run'):return {'ok':False}
        task=remote(key,'run_task',port=node['port'],text=text,mode=data['mode'])
        with ff.lock:ff.record(j,(key,node['port'],task['task_id']),None)
        return dict(ok=True,id=str(task['task_id']))
    except Exception:return {'ok':False}
