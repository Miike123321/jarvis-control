"""Separate delivery worker for the owner's verified bot; never touches user session."""
import sys,time,signal
from pathlib import Path
from watch_runtime import WatchStore
from friday_bot_api import credential,verify_bot,send_alert
stop=False
def stopping(*_):
    global stop;stop=True
def main(db,config):
    s=WatchStore(db);last_verify=0;verified=False;delay=2
    while not stop:
        try:
            c=credential(config)
            if s.meta("delivery_mode")!="friday":time.sleep(3);continue
            if not c["enabled"] or not s.enabled():s.set_meta("delivery","Пауза");time.sleep(3);continue
            if time.time()-last_verify>300 or not verified:
                verified=verify_bot(c);last_verify=time.time()
            if not verified:s.set_meta("delivery","Бот не подтверждён");time.sleep(30);continue
            s.set_meta("delivery","Пятница @"+c["username"]);s.set_meta("delivery_heartbeat",str(time.time()));delay=2
            for alert in s.claim(1):
                result=send_alert(c,alert)
                s.ack(alert["id"],alert["token"],result["state"])
                if result.get("blocked"):
                    s.set_meta("delivery","Бот заблокирован или нет авторизации");verified=False;delay=300
                else:delay=result.get("retry",2)
            time.sleep(delay)
        except (OSError,ValueError,PermissionError):
            s.set_meta("delivery","Бот не настроен");time.sleep(15)
if __name__=="__main__":
    signal.signal(signal.SIGTERM,stopping);signal.signal(signal.SIGINT,stopping)
    main(Path(sys.argv[1]),Path(sys.argv[2]))
