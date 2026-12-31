"""BAI portal and reliable local P5 administrator."""
from getpass import getpass
import json
import os
from pathlib import Path
import sqlite3

from server54 import Handler as PriorHandler, ReviewLedger, Resident, PublicReader, server_for, STORAGE, TTL, Archive
from dashboard import report
from reliability import ReliableApp, VERSION

HERE=Path(__file__).resolve().parent


class Handler(PriorHandler):
    def do_GET(self):
        pages={"/":"portal.html","/portal":"portal.html","/admin":"admin541.html","/admin541.js":"admin541.js","/report":"report.html",
               "/report.js":"report.js"}
        if self.path not in (*pages,"/report-data"):
            return super().do_GET()
        if not self.allowed():
            return
        if self.path=="/report-data":
            try:
                app=self.server.session
                data=report(Archive("p5-autonomous-v54").all()+app.publish_ledger.all(),
                            Archive("p5-publisher-c").all()+Archive("p5-publication-v545").all())
                return self.json(200,data)
            except (ValueError,OSError,sqlite3.Error):
                return self.json(409,{"error":"Audit integrity check failed."})
        return self.reply(200,(HERE/pages[self.path]).read_bytes(),
                          "text/javascript" if self.path.endswith(".js") else "text/html")

    def do_POST(self):
        if self.path not in ("/mission","/cycle","/stop","/recover","/job-view"):
            return super().do_POST()
        if not self.allowed(True):
            return
        app=self.server.session
        try:
            lengths=self.headers.get_all("Content-Length",[])
            if self.headers.get("Transfer-Encoding") or len(lengths)!=1 or not 0<=int(lengths[0])<=2048:
                raise ValueError("Invalid local request.")
            data=json.loads(self.rfile.read(int(lengths[0])) or b"{}")
            if not isinstance(data,dict):
                raise ValueError("Invalid local request.")
            token=self.token()
            result={}
            if self.path=="/mission":
                app.mission_once(token,data)
            elif self.path=="/cycle":
                result["job_id"]=app.cycle(token)
            elif self.path=="/stop":
                app.emergency_stop(token)
            elif self.path=="/recover":
                app.recover(token)
            else:
                app.browser_update(token,data.get("job_id"),data.get("updated_at"),data.get("displayed_at"))
        except (ValueError,OSError,sqlite3.Error) as exc:
            return self.json(409,{"error":str(exc)})
        return self.json(202,{"ok":True,**result})

    def log_request(self,code="-",size="-"):
        if self.path=="/job-view" and str(code)=="202":
            return
        super().log_request(code,size)


def main():
    for name in tuple(os.environ):
        if name.startswith("MOLTBOOK_"):
            os.environ.pop(name,None)
    phrase=getpass("Set a local BAI owner phrase: ")
    if len(phrase)<12:
        raise SystemExit("The local owner phrase must be at least 12 characters.")
    app=ReliableApp(Resident(),ReviewLedger(STORAGE/"p5-autonomous-v541"),PublicReader(),phrase)
    try:
        with server_for(app,8785) as server:
            server.RequestHandlerClass=Handler
            app.recover_interrupted_job()
            app.warm_start()
            print(f"{VERSION} http://127.0.0.1:8785/ · Publisher DISABLED",flush=True)
            server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        app.close()


if __name__=="__main__":
    main()
