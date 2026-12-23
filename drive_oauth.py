"""Explicit owner-triggered Google desktop OAuth via official gcloud, isolated from other Google credentials."""
from pathlib import Path
import json,os,re,shutil,stat,subprocess,threading,uuid
from artifact_export import private_directory,DriveAdapter,DriveAuthError
SCOPE="https://www.googleapis.com/auth/drive.file"
LOCK=threading.Lock()
RUNS={}
def validate_client(config):
    if not isinstance(config,dict) or set(config)!={"installed"} or not isinstance(config["installed"],dict):raise ValueError("Выберите JSON OAuth клиента типа Desktop app, не токен и не сервисный аккаунт")
    c=config["installed"];cid=c.get("client_id");secret=c.get("client_secret")
    if not isinstance(cid,str) or not re.fullmatch(r"[A-Za-z0-9_.-]{5,250}\.apps\.googleusercontent\.com",cid) or not isinstance(secret,str) or not 1<=len(secret)<=250:
        raise ValueError("Некорректный OAuth клиент")
    if c.get("auth_uri")!="https://accounts.google.com/o/oauth2/auth" or c.get("token_uri")!="https://oauth2.googleapis.com/token":
        raise ValueError("Разрешён только официальный Google OAuth")
    if not isinstance(c.get("redirect_uris"),list) or not any(x in ("http://localhost","http://127.0.0.1") for x in c["redirect_uris"]):raise ValueError("Нужен Desktop OAuth с loopback redirect")
    return {"installed":{k:c[k] for k in ("client_id","client_secret","auth_uri","token_uri")}|{"redirect_uris":[x for x in c["redirect_uris"] if x in ("http://localhost","http://127.0.0.1")]}}
def credentials_path(root):
    return Path(root)/"drive-auth"/"application_default_credentials.json"
def status(root):
    key=str(Path(root).resolve())
    with LOCK:r=RUNS.get(key)
    if r and r["state"]=="authorizing":return {"status":"authorizing","message":"Завершите вход и согласие Google в открывшемся браузере."}
    p=credentials_path(root)
    if os.path.lexists(p):
        try:
            st=p.lstat()
            if not stat.S_ISREG(st.st_mode) or p.is_symlink() or st.st_uid!=os.getuid() or st.st_mode&0o077:raise ValueError()
            if r and r["state"]=="connected":return {"status":"connected","message":r["message"]}
            return {"status":"configured_unverified","message":"Локальное разрешение сохранено; проверьте связь."}
        except Exception:return {"status":"blocked","message":"Небезопасный файл авторизации. Не используется."}
    return {"status":r["state"] if r else "not_connected","message":r["message"] if r else "Нужен OAuth клиент Desktop app и разрешение Google Drive."}
def check(root):
    p=credentials_path(root)
    if not os.path.lexists(p):return status(root)
    adapter=DriveAdapter(credentials_path=p)
    try:
        session=adapter.connect()
        r=session.get("https://www.googleapis.com/drive/v3/files",params={"fields":"nextPageToken","pageSize":1},timeout=12)
        if r.status_code!=200:return {"status":"blocked","message":"Google не подтвердил доступ drive.file."}
        return {"status":"connected","message":"Google Drive доступен: только файлы, созданные или открытые этим приложением."}
    except Exception:return {"status":"blocked","message":"Не удалось подтвердить разрешение Google Drive."}
    finally:adapter.close()
def start(root,config):
    config=validate_client(config);directory=private_directory(Path(root)/"drive-auth");p=credentials_path(root)
    if os.path.lexists(p):raise ValueError("Уже есть локальная авторизация. Проверьте связь; не перезаписываем действующие учётные данные.")
    cli=shutil.which("gcloud") or str(Path.home()/"google-cloud-sdk/bin/gcloud")
    if not Path(cli).is_file():raise ValueError("Не установлен официальный Google Cloud CLI")
    key=str(Path(root).resolve())
    with LOCK:
        if RUNS.get(key,{}).get("state")=="authorizing":raise ValueError("Вход уже выполняется")
        RUNS[key]={"state":"authorizing","message":"Ожидается согласие Google"}
    file=directory/("client-"+uuid.uuid4().hex+".json")
    try:
        fd=os.open(file,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
        with os.fdopen(fd,"w") as f:json.dump(config,f)
    except Exception:
        with LOCK:RUNS[key]={"state":"blocked","message":"Не удалось подготовить локальную авторизацию."}
        raise
    def work():
        try:
            env=dict(os.environ);env["CLOUDSDK_CONFIG"]=str(directory)
            env.pop("GOOGLE_APPLICATION_CREDENTIALS",None);env.pop("CLOUDSDK_AUTH_CREDENTIAL_FILE_OVERRIDE",None)
            proc=subprocess.run([cli,"auth","application-default","login","--client-id-file="+str(file),"--scopes="+SCOPE,"--disable-quota-project","--quiet"],cwd=directory,env=env,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=300,umask=0o077)
            if proc.returncode or not os.path.lexists(p):raise ValueError()
            fd=os.open(p,os.O_RDONLY|os.O_NOFOLLOW)
            try:
                st=os.fstat(fd)
                if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.getuid():raise ValueError()
                os.fchmod(fd,0o600)
            finally:os.close(fd)
            result=check(root);state=result["status"];message=result["message"]
        except Exception:state="blocked";message="Вход отменён или не подтверждён. Повторите после проверки OAuth клиента."
        finally:
            try:file.unlink()
            except FileNotFoundError:pass
            with LOCK:RUNS[key]={"state":state,"message":message}
    threading.Thread(target=work,daemon=True,name="jarvis-drive-oauth").start()
    return status(root)
