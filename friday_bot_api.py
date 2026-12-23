"""Private Telegram Bot API delivery, no paid broadcasts, no message reads or replies."""
from __future__ import annotations
import json,os,re,stat,time,urllib.request,urllib.error,ssl
from pathlib import Path
TOKEN=re.compile(r"^[0-9]{6,16}:[A-Za-z0-9_-]{25,100}$")
BOTNAME=re.compile(r"^[A-Za-z][A-Za-z0-9_]{4,31}$")
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):return None
def bot_call(token,method,data=None):
    if not TOKEN.fullmatch(token or "") or method not in ("getMe","sendMessage","getUpdates","setMyCommands"):raise ValueError("invalid_bot_request")
    req=urllib.request.Request("https://api.telegram.org/bot"+token+"/"+method,data=json.dumps(data or {},ensure_ascii=False).encode(),headers={"Content-Type":"application/json"},method="POST")
    opener=urllib.request.build_opener(NoRedirect(),urllib.request.HTTPSHandler(context=ssl.create_default_context()))
    try:
        with opener.open(req,timeout=10) as r:
            out=json.loads(r.read(100000))
            return {"ok":True,"result":out.get("result")} if out.get("ok") is True else {"ok":False,"defined":True,"code":out.get("error_code",0),"retry":out.get("parameters",{}).get("retry_after",0)}
    except urllib.error.HTTPError as err:
        code=err.code
        try:retry=json.loads(err.read(20000)).get("parameters",{}).get("retry_after",0)
        except Exception:retry=0
        return {"ok":False,"defined":code in (400,401,403,429),"code":code,"retry":retry}
    except Exception:return {"ok":False,"defined":False,"code":0}
def credential(path):
    p=Path(path);fd=os.open(p,os.O_RDONLY|os.O_NOFOLLOW)
    try:
        st=os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode&0o077 or st.st_size>5000:raise PermissionError("unsafe_bot_credentials")
        with os.fdopen(fd,"r",closefd=False) as f:c=json.load(f)
    finally:os.close(fd)
    if set(c)!={"token","owner_id","username","bot_id","enabled"} or not TOKEN.fullmatch(c["token"]) or type(c["owner_id"]) is not int or c["owner_id"]<=0 or not BOTNAME.fullmatch(c["username"]) or type(c["bot_id"]) is not int or type(c["enabled"]) is not bool:raise ValueError("invalid_bot_credentials")
    return c
def save_credential(path,c):
    p=Path(path);p.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
    if p.is_symlink():raise PermissionError("unsafe_config")
    tmp=p.with_name(p.name+".new");fd=os.open(tmp,os.O_CREAT|os.O_EXCL|os.O_WRONLY|os.O_NOFOLLOW,0o600)
    try:
        with os.fdopen(fd,"w") as f:json.dump(c,f);f.flush();os.fsync(f.fileno())
        os.replace(tmp,p)
    finally:
        if tmp.exists():tmp.unlink()
def verify_bot(c,call=bot_call):
    r=call(c["token"],"getMe")
    x=r.get("result") or {}
    return r.get("ok") and x.get("is_bot") is True and x.get("id")==c["bot_id"] and str(x.get("username","")).lower()==c["username"].lower()
def send_alert(c,alert,call=bot_call):
    if not c.get("enabled"):return {"state":"rejected","retry":60}
    text="⚠️ Пятница · Watch\n"+alert["chat_name"]+"\n\n"+alert["excerpt"]+"\n\nПочему срочно: "+alert["reason"]+"\nДействие: "+alert["action"]
    if alert.get("source_url"):text+="\n"+alert["source_url"]
    return send_private(c,text,call)
def send_private(c,text,call=bot_call):
    # Never trust a candidate or message to select the recipient.
    if type(c.get("owner_id")) is not int or c["owner_id"]<=0:return {"state":"uncertain"}
    r=call(c["token"],"sendMessage",{"chat_id":c["owner_id"],"text":str(text)[:3000],"disable_web_page_preview":True,"allow_paid_broadcast":False})
    if r.get("ok"):
        x=r.get("result") or {}
        if x.get("chat",{}).get("id")==c["owner_id"] and x.get("chat",{}).get("type")=="private" and type(x.get("message_id")) is int:return {"state":"sent","message_id":x["message_id"]}
        return {"state":"uncertain"}
    if r.get("defined") and r.get("code")==429:return {"state":"rejected","retry":max(2,min(300,int(r.get("retry") or 30)))}
    # A definite auth failure means no message sent; stop the delivery worker without
    # repeatedly issuing requests to a disconnected bot. Unknown outcomes never retry.
    if r.get("defined") and r.get("code") in (400,401,403):return {"state":"rejected","blocked":True,"retry":300}
    return {"state":"uncertain"}
