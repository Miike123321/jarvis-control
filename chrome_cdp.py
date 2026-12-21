"""JARVIS Chrome controller. JSON stdin for local agents, no TCP debugging."""
from pathlib import Path
import json,os,socket,subprocess,sys,time,threading,uuid,urllib.parse
HERE=Path(__file__).resolve().parent
ROOT=HERE.parent/'.jarvis-control'
HOME=Path.home()/'Library/Application Support/JARVIS-CDP'
SOCK=HOME/'control.sock'
PYTHON=ROOT/'cdp-env/bin/python'
LOCK=threading.Lock()
def rpc(data):
    with socket.socket(socket.AF_UNIX) as s:
        s.settimeout(25 if data['op']!='status' else 2)
        s.connect(str(SOCK))
        s.sendall(json.dumps(data).encode()+b'\n')
        return json.loads(s.makefile('rb').readline(500000))
def request(data):
    op=data.get('op')
    try:return rpc(data)
    except (FileNotFoundError,ConnectionRefusedError):
        if op in ('status','stop'):return dict(ok=True,online=False)
        if op not in ('start','test','open'):return dict(ok=False,error='offline')
    except Exception:return dict(ok=False,error='busy')
    with LOCK:
        try:return rpc(data)
        except (FileNotFoundError,ConnectionRefusedError):pass
        HOME.mkdir(parents=True,exist_ok=True,mode=0o700)
        if HOME.is_symlink() or HOME.stat().st_uid!=os.getuid():return dict(ok=False,error='profile')
        HOME.chmod(0o700)
        proc=subprocess.Popen([str(PYTHON),str(Path(__file__).resolve()),'--worker'],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,start_new_session=True)
        for _ in range(120):
            time.sleep(.1)
            if proc.poll() is not None:break
            try:return rpc(data)
            except (FileNotFoundError,ConnectionRefusedError):continue
            except Exception:return dict(ok=False,error='busy')
        return dict(ok=False,error='startup')
def worker():
    import fcntl
    from playwright.sync_api import sync_playwright
    from server import Journal
    os.umask(0o077)
    guard=open(HOME/'worker.lock','a')
    fcntl.flock(guard,fcntl.LOCK_EX|fcntl.LOCK_NB)
    journal=Journal(ROOT/'state.sqlite',Path.home()/'.jarvis-telegram')
    ctx=None
    tabs={}
    checked=None
    def live():
        return ctx is not None and ctx.browser is not None and ctx.browser.is_connected()
    def tabid(p):
        if p not in tabs:tabs[p]=uuid.uuid4().hex[:12]
        return tabs[p]
    def execute(d,op):
        nonlocal ctx,checked
        if live():
            try:
                ping=ctx.browser.new_browser_cdp_session()
                ping.send('Browser.getVersion')
                ping.detach()
            except Exception:
                ctx=None
                checked=None
        result={}
        if op in ('start','open','test') and not live():
            ctx=pw.chromium.launch_persistent_context(str(HOME/'Chrome'),channel='chrome',headless=False,chromium_sandbox=True,no_viewport=True,accept_downloads=False,timeout=14000,args=['--no-first-run','--no-default-browser-check'])
            ctx.set_default_timeout(4500)
            ctx.set_default_navigation_timeout(12000)
            checked=None
            if ctx.pages and ctx.pages[0].url=='about:blank':
                ctx.pages[0].set_content('<title>JARVIS Chrome</title><main style="font:20px system-ui;padding:10%;color:#d9e5ec;background:#111927;height:80vh"><h1>JARVIS · Chrome</h1><p>Отдельный профиль MacBook Air</p><p>Откройте нужный сайт и войдите в аккаунт в этом окне.</p></main>')
        if op=='stop':
            if live():ctx.close()
            return dict(ok=True,online=False)
        if not live():return dict(ok=op=='status',online=False,error='offline')
        if op=='test':
            checked=None
            p=ctx.new_page()
            try:
                p.set_content("""<title>JARVIS CDP test</title><form><input aria-label="Test input"><button type="button">Test click</button></form><output></output><script>
                let trusted=false,clicked=false
                const field=document.querySelector('input')
                field.oninput=e=>{trusted=e.isTrusted}
                document.querySelector('button').onclick=e=>{clicked=e.isTrusted&&e.detail===1}
                field.onkeydown=e=>{if(e.key==='Enter'){e.preventDefault();if(e.isTrusted&&clicked&&trusted)document.querySelector('output').textContent=field.value}}
                </script>""")
                session=ctx.new_cdp_session(p)
                product=session.send('Browser.getVersion')['product']
                session.detach()
                nonce='JARVIS-'+uuid.uuid4().hex[:8]
                field=p.get_by_label('Test input')
                field.press_sequentially(nonce)
                p.get_by_role('button',name='Test click').click()
                field.press('Enter')
                if p.locator('output').text_content()!=nonce:raise ValueError()
                checked=int(time.time())
                result.update(product=product,verified=['type','click','Enter'])
            finally:p.close()
        elif op=='tabs':
            result['tabs']=[dict(id=tabid(p),host=urllib.parse.urlsplit(p.url).hostname) for p in ctx.pages]
        elif op=='open':
            url=d['url']
            u=urllib.parse.urlsplit(url)
            if u.scheme!='https' or not u.hostname or u.username or u.password:raise ValueError()
            p=ctx.new_page()
            result['tab']=tabid(p)
            p.goto(url,wait_until='domcontentloaded')
            result['host']=urllib.parse.urlsplit(p.url).hostname
        elif op in ('read','click','fill','press','check'):
            p=next(p for p in ctx.pages if tabid(p)==d['tab'])
            u=urllib.parse.urlsplit(p.url)
            if u.scheme!='https' or not u.hostname or u.hostname!=d['host']:raise ValueError()
            el=p.locator(d['selector'])
            if el.count()!=1 or not el.is_visible():raise ValueError()
            if el.evaluate("e=>e.matches('input[type=password],input[type=file],[autocomplete=one-time-code],[autocomplete^=cc-]')"):raise ValueError()
            if op=='read':result['text']=el.inner_text()[:3000]
            if op=='click':el.click()
            if op=='fill':el.fill(d['value'])
            if op=='press':
                if d['key'] not in ('Tab','Enter','Escape','Space','ArrowDown','ArrowUp'):raise ValueError()
                el.press(d['key'])
            if op=='check':result['matches']=d['expected'] in el.inner_text()
        elif op not in ('start','status'):raise ValueError()
        return dict(ok=True,online=live(),pages=len(ctx.pages),version=ctx.browser.version,checked=checked,**result)
    def handle(d):
        op=d['op']
        if op=='status':return execute(d,op)
        if op not in ('start','stop','test','tabs','open','read','click','fill','press','check'):return dict(ok=False,error='invalid')
        if op!='stop' and not next(p['enabled'] for p in journal.profiles() if p['id']=='it'):return dict(ok=False,error='disabled')
        run='cdp-'+uuid.uuid4().hex
        def log(k):
            journal.emit(dict(run=run,kind=k,source='Chrome CDP',message='Chrome CDP · '+op,agent=None if k.startswith('run') else 'it',resource='chrome-cdp' if k.startswith('plugin') else None,verification='Проверены ввод, клик и Enter по событиям DOM' if op=='test' and k=='run_finished' else None))
        for k in ('run_started','agent_started','plugin_started'):log(k)
        try:r=execute(d,op)
        except Exception as e:r=dict(ok=False,error=type(e).__name__)
        suffix='finished' if r['ok'] else 'failed'
        for prefix in ('plugin','agent','run'):log(prefix+'_'+suffix)
        return r
    with sync_playwright() as pw,socket.socket(socket.AF_UNIX) as listener:
        SOCK.unlink(missing_ok=True)
        listener.bind(str(SOCK));SOCK.chmod(0o600);listener.listen(6)
        try:
            while True:
                conn,_=listener.accept()
                with conn:
                    conn.settimeout(4)
                    try:
                        d=json.loads(conn.makefile('rb').readline(65536))
                        answer=handle(d)
                        conn.sendall(json.dumps(answer).encode()+b'\n')
                        if d['op']=='stop' and answer.get('ok'):break
                    except Exception:continue
        finally:SOCK.unlink(missing_ok=True)
if __name__=='__main__':
    if sys.argv[1:]==['--worker']:worker()
    else:print(json.dumps(request(json.load(sys.stdin)),ensure_ascii=False))
