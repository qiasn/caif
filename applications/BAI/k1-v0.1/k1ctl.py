"""Manage only the local K1 process that owns the configured library."""
import argparse
from access import read_admin_token, reset_admin_token, token_path
from datetime import datetime,timezone
import fcntl
import json
import os
from pathlib import Path
import signal
import socket
import subprocess
import sys
import time
from urllib.request import urlopen

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
DEFAULT=Path("/mnt/ai-models/bai-evaluation/k1-private/champion.sqlite")


def field(args,key,default=None):
    return args[args.index(key)+1] if key in args and args.index(key)+1<len(args) else default


def local_process(library):
    for proc in Path("/proc").glob("[0-9]*"):
        try:
            if proc.stat().st_uid!=os.getuid():
                continue
            argv=[v.decode() for v in (proc/"cmdline").read_bytes().split(b"\0") if v]
            if len(argv)<2 or "--library" not in argv:
                continue
            cwd=(proc/"cwd").resolve()
            target=next((arg for arg in argv[1:4] if Path(arg).name=="k1_server.py"),None)
            path=field(argv,"--library")
            if not target or not path or (cwd/target).resolve()!=HERE/"k1_server.py" or (cwd/path).resolve()!=library:
                continue
            ticks=int((proc/"stat").read_text().rsplit(")",1)[1].split()[19])
            boot=int(next(l.split()[1] for l in Path("/proc/stat").read_text().splitlines() if l.startswith("btime ")))
            return dict(pid=int(proc.name),port=int(field(argv,"--port",8782)),mode="LIVE" if "--live" in argv else "FIXTURE",
                        started_at=datetime.fromtimestamp(boot+ticks/os.sysconf("SC_CLK_TCK"),timezone.utc).isoformat(),
                        library=str(library),ticks=ticks)
        except (OSError,ValueError,UnicodeError,IndexError):
            continue
    return None


def database_locked(path):
    if not path.exists():
        return False
    with path.open("rb") as handle:
        try:
            fcntl.flock(handle,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:
            return True
    return False


def status(path,port):
    info=local_process(path) or {"pid":None,"mode":None,"port":port,"started_at":None,"library":str(path)}
    info["database_locked"]=database_locked(path)
    info["listening"]=False
    if info["pid"]:
        try:
            with urlopen(f'http://127.0.0.1:{info["port"]}/api/status',timeout=1) as r:
                report=json.load(r)
            info["listening"]=report["pid"]==info["pid"] and report["library"]==str(path)
        except (OSError,ValueError,KeyError):
            # The prior K1 version has no status route. Verify its socket ownership.
            try:
                sockets={os.readlink(fd)[8:-1] for fd in Path(f'/proc/{info["pid"]}/fd').iterdir()
                         if os.readlink(fd).startswith("socket:[")}
                info["listening"]=any(row.split()[1].endswith(f':{info["port"]:04X}') and row.split()[3]=="0A"
                                      and row.split()[9] in sockets for row in Path("/proc/net/tcp").read_text().splitlines()[1:])
            except OSError:
                pass
    return info


def stop(path,timeout=240):
    current=local_process(path)
    if not current:
        if database_locked(path): raise ValueError("Library locked by an unidentified process; no signal sent.")
        return
    fd=os.pidfd_open(current["pid"])
    try:
        if local_process(path)!=current:
            raise ValueError("K1 identity changed; no signal sent.")
        signal.pidfd_send_signal(fd,signal.SIGTERM)
    finally:
        os.close(fd)
    deadline=time.monotonic()+timeout
    while time.monotonic()<deadline:
        if not local_process(path) and not database_locked(path):
            return
        time.sleep(.15)
    raise ValueError("K1 has not closed the library; no concurrent start attempted.")


def start(args):
    current=status(args.library,args.port)
    if current["pid"]:
        print("K1 already running.",json.dumps(current,ensure_ascii=False))
        return
    if current["database_locked"]:
        raise ValueError("Library locked by an unidentified process; no process started.")
    with socket.socket() as probe:
        probe.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
        try: probe.bind(("127.0.0.1",args.port))
        except OSError as exc: raise ValueError(f"Port {args.port} is already in use.") from exc
    command=[sys.executable,"-B",str(HERE/"k1_server.py"),"--library",str(args.library),"--port",str(args.port)]
    if args.mode=="live": command.append("--live")
    for d in args.discover_dir or []: command.extend(["--discover-dir",str(d)])
    if args.candidates: command.extend(["--candidates",str(args.candidates)])
    log=args.library.with_suffix(".server.log")
    fd=os.open(log,os.O_WRONLY|os.O_APPEND|os.O_CREAT|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,"a") as out:
        process=subprocess.Popen(command,cwd=ROOT,stdin=subprocess.DEVNULL,stdout=out,stderr=out,start_new_session=True)
    deadline=time.monotonic()+30
    while time.monotonic()<deadline:
        current=status(args.library,args.port)
        if current["pid"]==process.pid and current["listening"]:
            print(json.dumps(current,ensure_ascii=False))
            return
        if process.poll() is not None:
            raise ValueError(f"K1 did not start. See {log}.")
        time.sleep(.2)
    raise ValueError(f"K1 startup has not confirmed readiness. Check status and {log}.")


def main():
    p=argparse.ArgumentParser()
    p.add_argument("operation",choices=("status","start","stop","restart","admin-key"))
    p.add_argument("key_action",nargs="?",choices=("status","reset"))
    p.add_argument("--library",type=Path,default=DEFAULT)
    p.add_argument("--port",type=int,default=8782)
    p.add_argument("--mode",choices=("live","fixture"),default="live")
    p.add_argument("--discover-dir",type=Path,action="append")
    p.add_argument("--candidates",type=Path)
    args=p.parse_args()
    args.library=args.library.resolve()
    if args.operation=="admin-key":
        if args.key_action is None:
            p.error("specify admin-key status or reset")
        if args.key_action=="reset":
            try:
                reset_admin_token(args.library)
            except (OSError,ValueError) as exc:
                p.exit(1,f"Admin key reset failed: {exc}\n")
        try:
            read_admin_token(args.library)
            configured=True
        except FileNotFoundError:
            configured=False
        except (OSError,ValueError) as exc:
            p.exit(1,f"Admin key unavailable: {exc}\n")
        print(json.dumps({"configured":configured,"private_file":str(token_path(args.library))}))
        return
    if args.key_action is not None:
        p.error("extra argument is only allowed for admin-key")
    if args.operation=="status":
        print(json.dumps(status(args.library,args.port),ensure_ascii=False))
        return
    try:
        fd=os.open(args.library.with_suffix(".manager.lock"),os.O_RDWR|os.O_CREAT|os.O_NOFOLLOW,0o600)
        with os.fdopen(fd,"w") as lock:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            if args.operation in ("stop","restart"):
                stop(args.library)
            if args.operation in ("start","restart"):
                start(args)
            else:
                print(json.dumps(status(args.library,args.port),ensure_ascii=False))
    except (OSError,ValueError) as exc:
        p.exit(1,f"{exc}\n")


if __name__=="__main__":
    main()
