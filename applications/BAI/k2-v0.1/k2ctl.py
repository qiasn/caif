"""Start and stop only the managed loopback K2 process."""
import argparse
import fcntl
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time
from urllib.request import urlopen

HERE=Path(__file__).resolve().parent


def owner(root,pidfile):
    if not pidfile.exists():return None
    data=json.loads(pidfile.read_text())
    pid=data["pid"]
    proc=Path("/proc")/str(pid)
    try:
        args=[x.decode() for x in (proc/"cmdline").read_bytes().split(b"\0") if x]
        if (proc.stat().st_uid==os.getuid() and str(HERE/"k2_server.py") in args
            and "--root" in args and Path(args[args.index("--root")+1]).resolve()==root
            and process_start(proc)==data["start"]):
            return data
    except (OSError,ValueError,IndexError):
        pass
    return None


def process_start(proc):
    return (proc/"stat").read_text().rsplit(")",1)[1].split()[19]


def listening(port):
    try:
        with urlopen(f"http://127.0.0.1:{port}/api/status",timeout=1) as r:return json.load(r)
    except (OSError,ValueError):
        return {}


def main():
    p=argparse.ArgumentParser()
    p.add_argument("op",choices=("status","start","stop","restart"))
    p.add_argument("--root",type=Path,required=True)
    p.add_argument("--k1-library",type=Path)
    p.add_argument("--books",type=Path)
    p.add_argument("--cache",type=Path)
    p.add_argument("--port",type=int,default=8783)
    p.add_argument("--live",action="store_true")
    a=p.parse_args()
    root=a.root.resolve()
    root.mkdir(mode=0o700,exist_ok=True)
    if root.stat().st_uid != os.getuid() or root.stat().st_mode&0o077:
        p.exit(1,"Private K2 directory required.\n")
    pidfile=root/"server.pid.json"
    fd=os.open(root/"manager.lock",os.O_RDWR|os.O_CREAT|os.O_NOFOLLOW,0o600)
    try:
        with os.fdopen(fd,"w") as lock:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            current=owner(root,pidfile)
            if a.op in ("stop","restart") and current:
                fd=os.pidfd_open(current["pid"])
                try:
                    if owner(root,pidfile)!=current:raise ValueError("K2 process identity changed.")
                    signal.pidfd_send_signal(fd,signal.SIGTERM)
                finally:os.close(fd)
                deadline=time.monotonic()+220
                while owner(root,pidfile):
                    if time.monotonic()>deadline:raise ValueError("K2 is still closing; no other process started.")
                    time.sleep(.2)
                current=None
            if a.op in ("start","restart") and not current:
                if not all((a.k1_library,a.books,a.cache)):raise ValueError("Start requires K1 library, books and cache paths.")
                if listening(a.port):raise ValueError("Port already serves a K2 process.")
                command=[sys.executable,"-B",str(HERE/"k2_server.py"),"--root",str(root),"--port",str(a.port),
                         "--k1-library",str(a.k1_library.resolve()),"--books",str(a.books.resolve()),"--cache",str(a.cache.resolve())]
                if a.live:command.append("--live")
                logfd=os.open(root/"server.log",os.O_WRONLY|os.O_CREAT|os.O_APPEND|os.O_NOFOLLOW,0o600)
                with os.fdopen(logfd,"a") as logfile:
                    child=subprocess.Popen(command,stdout=logfile,stderr=logfile,stdin=subprocess.DEVNULL,start_new_session=True)
                current=dict(pid=child.pid,port=a.port,start=process_start(Path("/proc")/str(child.pid)))
                tmp=root/"server.pid.tmp"
                tmp.write_text(json.dumps(current));os.replace(tmp,pidfile)
                deadline=time.monotonic()+15
                while listening(a.port).get("pid")!=child.pid:
                    if child.poll() is not None or time.monotonic()>deadline:raise ValueError("Startup failed; see private server.log.")
                    time.sleep(.2)
            print(json.dumps({**(current or {}),**(listening(current["port"]) if current else {}),
                              "managed":bool(current)},ensure_ascii=False))
    except (OSError,ValueError) as exc:p.exit(1,f"{exc}\n")


if __name__=="__main__":main()
