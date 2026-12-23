"""Cooperative exclusive Telegram session access, used by existing bridge and Watch."""
import fcntl,os,stat,time
from contextlib import contextmanager
from pathlib import Path
def _open(path,flags):
    fd=os.open(path,flags|os.O_NOFOLLOW,0o600);s=os.fstat(fd)
    if not stat.S_ISREG(s.st_mode) or s.st_uid!=os.getuid() or s.st_mode&0o077:os.close(fd);raise PermissionError("unsafe_session_lock")
    return fd
def pause_requested(root):
    root=Path(root)
    for p in root.glob("watch-pause-*"):
        suffix=p.name.removeprefix("watch-pause-")
        if not suffix.isdigit():continue
        try:os.kill(int(suffix),0);return True
        except ProcessLookupError:
            try:p.unlink()
            except FileNotFoundError:pass
        except PermissionError:return True
    return False
@contextmanager
def bridge_access(root,timeout=90):
    root=Path(root);mark=root/("watch-pause-"+str(os.getpid()))
    fd=_open(mark,os.O_WRONLY|os.O_CREAT|os.O_EXCL);os.close(fd)
    lock=None
    try:
        lock=_open(root/"telegram-session.lock",os.O_RDWR|os.O_CREAT)
        end=time.monotonic()+timeout
        while True:
            try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB);break
            except BlockingIOError:
                if time.monotonic()>end:raise TimeoutError("Watch did not release Telegram session")
                time.sleep(.25)
        yield
    finally:
        if lock is not None:os.close(lock)
        try:mark.unlink()
        except FileNotFoundError:pass
@contextmanager
def watch_access(root):
    root=Path(root);fd=_open(root/"telegram-session.lock",os.O_RDWR|os.O_CREAT)
    acquired=False
    try:
        if not pause_requested(root):
            try:
                fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
                if pause_requested(root):fcntl.flock(fd,fcntl.LOCK_UN)
                else:acquired=True
            except BlockingIOError:pass
        yield acquired
    finally:os.close(fd)
