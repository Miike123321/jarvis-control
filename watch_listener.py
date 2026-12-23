"""JARVIS Watch only receives allowlisted incoming events. No Telegram send operations."""
import asyncio,json,signal,sys,time,os
from pathlib import Path
from telethon import TelegramClient,events
from watch_runtime import WatchStore,read_allowed,EXCLUDED
from watch_session_lock import pause_requested,watch_access
async def serve(root,db):
    s=WatchStore(db);stop=asyncio.Event();loop=asyncio.get_running_loop()
    for sig in (signal.SIGINT,signal.SIGTERM):
        try:loop.add_signal_handler(sig,stop.set)
        except NotImplementedError:pass
    async def nap(seconds):
        try:await asyncio.wait_for(stop.wait(),timeout=seconds)
        except asyncio.TimeoutError:pass
    last_sync=0;backoff=5
    while not stop.is_set():
        try:allowed,excluded=read_allowed(root)
        except Exception as exc:
            s.health("blocked",error=type(exc).__name__);await nap(30);continue
        if not s.enabled():
            s.health("paused",allowed=len(allowed),excluded=excluded);await nap(4);continue
        if pause_requested(root):
            s.health("paused_for_collector",allowed=len(allowed),excluded=excluded);await nap(2);continue
        with watch_access(root) as acquired:
            if not acquired:s.health("paused_for_collector",allowed=len(allowed),excluded=excluded);await nap(2);continue
            client=None
            try:
                c=json.loads((root/"config.json").read_text())
                client=TelegramClient(str(root/"telegram"),c["api_id"],c["api_hash"],sequential_updates=True,auto_reconnect=False,connection_retries=1,request_retries=1,timeout=10)
                # Only inspect text after scope and direction are verified; no private chat fetches.
                username=""
                async def on_message(event):
                    cid=str(event.chat_id);m=event.message
                    if cid not in allowed or event.out or not s.enabled() or getattr(m,"fwd_from",None):return
                    try:
                        decision=s.ingest(allowed,cid,int(m.id),m.date.timestamp(),m.raw_text or "",mentioned=bool(m.mentioned),username=username)
                        if decision=="candidate":s.set_meta("last_candidate",str(time.time()))
                    except Exception as exc:s.health("error",error=type(exc).__name__,allowed=len(allowed),excluded=excluded)
                client.add_event_handler(on_message,events.NewMessage(incoming=True,chats=[int(x) for x in allowed]))
                await asyncio.wait_for(client.connect(),timeout=20)
                if not await asyncio.wait_for(client.is_user_authorized(),timeout=15):raise PermissionError("authorization_required")
                me=await asyncio.wait_for(client.get_me(),timeout=15);username=getattr(me,"username","") or ""
                s.set_meta("owner_username",username)
                # Register handlers before catching up. The initial start watermark suppresses history.
                await asyncio.wait_for(client.catch_up(),timeout=20)
                backoff=5; s.reconcile(root/"sync.sqlite3",allowed,username)
                while not stop.is_set() and client.is_connected() and s.enabled() and not pause_requested(root):
                    fresh,excluded=read_allowed(root)
                    if fresh!=allowed:break
                    if time.time()-last_sync>=60:
                        s.reconcile(root/"sync.sqlite3",allowed,username);last_sync=time.time()
                    s.health("listening",allowed=len(allowed),excluded=excluded,event_connection=True)
                    await nap(3)
            except Exception as exc:
                s.health("authorization_required" if isinstance(exc,PermissionError) else "disconnected",error=type(exc).__name__,allowed=len(allowed),excluded=excluded);backoff=min(300,max(30,backoff*2))
            finally:
                if client:
                    try:await asyncio.wait_for(client.disconnect(),timeout=20)
                    except Exception:
                        s.health("blocked",error="disconnect_unconfirmed",allowed=len(allowed),excluded=excluded);os._exit(2)
        await nap(2 if pause_requested(root) else backoff)
    s.health("stopped")
if __name__=="__main__":asyncio.run(serve(Path(sys.argv[1]).expanduser(),Path(sys.argv[2]).expanduser()))
