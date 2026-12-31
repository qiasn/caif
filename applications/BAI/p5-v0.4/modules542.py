"""Mount established BAI handlers without secondary listening sockets."""
from dataclasses import dataclass
import importlib.util
import os
from pathlib import Path
import re
import sys
from threading import RLock
from types import SimpleNamespace
from urllib.parse import urlsplit

from server541 import Handler as PortalHandler
from resident import Resident

sys.path.insert(0,str(Path(__file__).resolve().parent.parent/"p6-v0.1"))
from seeker import SeekerRoom, Handler as SeekerHandler, AdminHandler as SeekerAdminHandler

BAI=Path(__file__).resolve().parent.parent
for name in ("p4-v0.7","k2-v0.1"):
    sys.path.insert(0,str(BAI/name))
# P4.1 uses a bare "server" import. Bind its version only during startup imports.
portal_server=sys.modules["server"]
spec=importlib.util.spec_from_file_location("server",BAI/"p4-v0.1/server.py")
legacy_server=importlib.util.module_from_spec(spec)
sys.modules["server"]=legacy_server
sys.path.insert(0,str(BAI/"p4-v0.1"))
try:
    spec.loader.exec_module(legacy_server)
    from longitudinal_server import LongitudinalApp, LongitudinalHandler, arm_record
    from k2_server import App as KnowledgeApp, Handler as KnowledgeHandler, propose
finally:
    sys.modules["server"]=portal_server


class SharedRuntime(Resident):
    def __init__(self):
        super().__init__()
        self.lock=RLock()

    def request(self,message):
        with self.lock:
            return super().request(message)


class LegacyAdapter:
    def __init__(self,runtime):
        self.runtime=runtime
        self.last_generation={}

    def generate(self,*,system_prompt,prompt,settings,seed):
        result=self.runtime.request({"system":system_prompt,"prompt":prompt,"settings":settings,"seed":seed})
        self.last_generation=result["generation"]
        return result["text"]


class SharedWorker:
    def __init__(self,runtime,kind):
        self.runtime=runtime
        self.kind=kind

    def run(self,request,receive):
        with self.runtime.lock:
            adapter=LegacyAdapter(self.runtime)
            if self.kind=="p45":
                for arm in request["order"]:
                    def send(field,value):
                        receive({"arm":arm,field:value})
                    result=arm_record(request["case"],arm,request["memory"],adapter,
                                      lambda p:send("progress",p),lambda r:send("raw_record",r))
                    send("result",result)
            else:
                case,evidence=request
                for arm in ("B","D"):
                    receive({"arm":arm,"progress":f"{arm} · 正在產生建議"})
                    receive({"arm":arm,"result":propose(case,arm,evidence,adapter)})

    def close(self):
        # The unified application owns the shared worker.
        pass


@dataclass
class Module:
    prefix: str
    handler: type
    app: object
    entry: str="/"
    external_url: str|None=None


class Registry:
    def __init__(self):
        self.modules={}

    def add(self,module):
        if module.prefix in self.modules:
            raise ValueError("Duplicate module route.")
        self.modules[module.prefix]=module

    def resolve(self,path):
        for prefix,module in self.modules.items():
            if path==prefix or path.startswith(prefix+"/"):
                suffix=path[len(prefix):]
                if module.entry=="/admin" and suffix=="/advisor":
                    return module,"/"
                return module,module.entry if suffix in ("","/") else suffix
        return None

    def close(self):
        for module in reversed(list(self.modules.values())):
            if module.app is not None:
                module.app.close()


def mount(handler,module,path,mutation):
    # Handlers retain their established application logic and admin checks.
    # The original listener's Host/Origin check runs once on the outer request.
    if not handler.allowed(mutation):
        return
    origins=handler.headers.get_all("Origin",[])
    if origins and origins!=["http://"+handler.headers["Host"]]:
        return handler.json(403,{"error":"僅接受同源本機存取。"})
    if ((module.prefix=="/seeker/ask" and path=="/api/diagnostics")
        or (module.prefix=="/seeker/admin" and path.startswith("/api/"))):
        if "seeker_admin" not in getattr(handler.server.session,"roles",lambda _:())(handler.token()):
            return handler.json(403,{"error":"Owner sign-in required."})
    prefix=module.prefix
    base_reply=handler.reply

    class Mounted(module.handler):
        def permitted(self,mutation=False):
            return True

        def admin_permitted(self):
            if not getattr(handler,"unified_owner_roles",False):
                return super().admin_permitted()
            if "knowledge_admin" not in handler.server.session.roles(handler.token()):
                self.json(403,{"error":"請先在智能體管理員以擁有者身分登入。"})
                return False
            from copy import deepcopy
            from access import read_admin_token
            original=self.headers
            try:
                self.headers=deepcopy(original)
                del self.headers["X-K1-Admin"]
                self.headers["X-K1-Admin"]=read_admin_token(module.app.admin_library)
                return super().admin_permitted()
            except (OSError,ValueError):
                self.json(403,{"error":"K2 管理憑證無法驗證。"})
                return False
            finally:
                self.headers=original

        def reply(self,status,body,kind="application/json"):
            if kind=="text/html":
                page=body.decode()
                page=re.sub(r'(href|src)="(/[^"]*)"',lambda m:f'{m[1]}="{prefix}{m[2]}"',page)
                if module.entry=="/admin":
                    page=page.replace(f'href="{prefix}/"',f'href="{prefix}/advisor"')
                if module.entry=="/admin" and path=="/admin" and getattr(handler,"unified_owner_roles",False):
                    page=re.sub(r'<section><label>既有 K1.*?</section>',
                                '<section><a href="/christian/admin">重新登入管理員</a></section>',page)
                body=page.encode()
            elif kind=="text/javascript":
                script=body.decode()
                script=re.sub(r'(["\'])(/api/)',lambda m:m[1]+prefix+m[2],script)
                script=script.replace('location.pathname==="/admin"',f'location.pathname==="{prefix}/admin"')
                script=script.replace('location.assign("/")',f'location.assign("{prefix}/advisor")')
                script=script.replace('location.assign("/admin")',f'location.assign("{prefix}/admin")')
                if module.entry=="/admin" and path=="/admin.js" and getattr(handler,"unified_owner_roles",False):
                    script=script.replace('const options={headers:{"X-K1-Admin":sessionStorage.getItem("k1-admin")||""}};',
                                          'const options={headers:{}};')
                    script=re.sub(r'\$\("unlock"\)\.onclick=.*', "", script)
                    script=script.replace('sessionStorage.getItem("k1-admin")', "true")
                body=script.encode()
            return base_reply(status,body,kind)

    child=object.__new__(Mounted)
    child.__dict__=handler.__dict__.copy()
    child.server=SimpleNamespace(app=module.app,server_port=handler.server.server_port)
    child.path=path
    (child.do_POST if mutation else child.do_GET)()


class Handler(PortalHandler):
    def dispatch(self,mutation=False):
        path=urlsplit(self.path).path
        if path in ("/seeker/admin","/seeker/ask") and not self.server.registry.resolve(path):
            if self.allowed(mutation):
                self.reply(503,"<!doctype html><html lang='zh-Hant'><meta charset='utf-8'><title>P6 規劃中</title><h1>P6 規劃中</h1><p>慕道友功能尚未開放。</p><a href='/'>返回 BAI 入口</a>".encode(),"text/html")
            return
        match=self.server.registry.resolve(path)
        if match:
            module,suffix=match
            if module.external_url:
                if self.allowed(mutation) and not mutation:
                    self.send_response(302)
                    self.send_header("Location",module.external_url)
                    self.send_header("Content-Length","0")
                    self.end_headers()
                elif mutation:
                    self.json(405,{"error":"External application link."})
                return
            return mount(self,module,suffix,mutation)
        if path=="/agents/admin":
            self.path="/admin"
        elif path=="/agents/history":
            self.path="/report"
        return super().do_POST() if mutation else super().do_GET()

    def do_GET(self):
        return self.dispatch()

    def do_POST(self):
        return self.dispatch(True)


def established(runtime,storage,books,cache,*,live=True,p45_checkpoint=True):
    registry=Registry()
    try:
        p45=LongitudinalApp(live,storage/"p42-session.wfqg8T/progress.sqlite",
                            storage/"p45-longitudinal.sqlite" if p45_checkpoint else None)
        registry.add(Module("/christian/ask",LongitudinalHandler,p45))
        k2=KnowledgeApp(storage/"k2-private",storage/"k1-private/champion.sqlite",books,cache,live)
        registry.add(Module("/christian/admin",KnowledgeHandler,k2,"/admin"))
        seeker=SeekerRoom(runtime,k2,live=live,settings_root=Path(os.environ.get("BAI_SEEKER_MEDIA_ROOT",storage/"p6-private")))
        registry.add(Module("/seeker/ask",SeekerHandler,seeker))
        registry.add(Module("/seeker/admin",SeekerAdminHandler,seeker))
        if live:
            p45.worker=SharedWorker(runtime,"p45")
            k2.worker=SharedWorker(runtime,"k2")
        return registry
    except BaseException:
        registry.close()
        raise
