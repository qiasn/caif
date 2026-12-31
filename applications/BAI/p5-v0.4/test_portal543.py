from contextlib import closing
from http.client import HTTPConnection
import json
from threading import Thread

from modules542 import Registry, Module, KnowledgeApp, KnowledgeHandler, LongitudinalApp, LongitudinalHandler
from server543 import Handler, UnifiedApp, ReviewLedger, server_for
from access import admin_token
from test_p54 import Runtime


def test_one_cookie_roles_and_navigation(tmp_path):
    k1=tmp_path/"champion.sqlite"
    key=admin_token(k1)
    p45=LongitudinalApp(checkpoint=tmp_path/"p45.sqlite")
    k2=KnowledgeApp(tmp_path/"k2",k1,tmp_path,tmp_path)
    registry=Registry()
    registry.add(Module("/christian/ask",LongitudinalHandler,p45))
    registry.add(Module("/christian/admin",KnowledgeHandler,k2,"/admin"))
    app=UnifiedApp(Runtime(),ReviewLedger(tmp_path/"audit"),None,"fixture phrase")
    with server_for(app,0) as server:
        server.RequestHandlerClass=Handler
        server.registry=registry
        thread=Thread(target=server.serve_forever)
        thread.start()
        host=f"127.0.0.1:{server.server_port}"
        def call(method,path,body=None,headers=None):
            with closing(HTTPConnection("127.0.0.1",server.server_port,timeout=4)) as client:
                client.request(method,path,json.dumps(body) if body else None,
                               {"Origin":"http://"+host,"Content-Type":"application/json",**(headers or {})})
                response=client.getresponse()
                return response.status,response.read()
        try:
            status,page=call("GET","/")
            assert status==200 and b"/christian/ask" in page and b"18781" not in page
            assert b"/christian/ask/app.js" in call("GET","/christian/ask")[1]
            assert b"/christian/ask/api/change" in call("GET","/christian/ask/app.js")[1]
            assert call("POST","/christian/ask/api/change",{"operation":"run","case":"w20"})[0]==200
            p45.thread.join(3)
            assert p45.records["w20"]["status"]=="complete"
            assert all(row["proposal"] for row in p45.records["w20"]["results"].values())
            assert b'id="owner-login"' in call("GET","/christian/admin")[1]
            assert call("POST","/login",{"phrase":"wrong"})[0]==409
            assert call("POST","/login",{"phrase":"fixture phrase"},{"Origin":"http://unrelated.invalid"})[0]==403
            assert b"/christian/admin/api/admin" in call("GET","/christian/admin/admin.js")[1]
            assert call("GET","/christian/admin/api/admin")[0]==403
            assert call("GET","/christian/admin/api/admin",headers={"Origin":"http://unrelated.invalid","X-K1-Admin":key})[0]==403
            assert call("GET","/christian/admin/api/admin",headers={"X-K1-Admin":key})[0]==403
            with closing(HTTPConnection("127.0.0.1",server.server_port,timeout=4)) as client:
                client.request("POST","/login",json.dumps({"phrase":"fixture phrase"}),{"Origin":"http://"+host})
                login=client.getresponse()
                assert login.status==200
                owner={"Cookie":login.getheader("Set-Cookie").split(";")[0]}
                login.read()
            assert b'id="owner-login"' not in call("GET","/christian/admin",headers=owner)[1]
            assert call("GET","/christian/admin/api/admin",headers=owner)[0]==200
            assert json.loads(call("GET","/state54",headers=owner)[1])["authenticated"]
            assert key.encode() not in call("GET","/christian/admin/admin.js",headers=owner)[1]
            for page in ("/","/christian/ask","/christian/admin","/seeker/ask","/seeker/admin","/agents/history","/agents/admin"):
                _,html=call("GET",page)
                for entry in ("/christian/ask","/christian/admin","/seeker/ask","/seeker/admin","/agents/history","/agents/admin"):
                    assert ('href="'+entry+'"').encode() in html, (page,entry)
            app.expires=0
            assert call("GET","/christian/admin/api/admin",headers=owner)[0]==403
            assert call("POST","/christian/admin/api/index",{"operation":"index"})[0]==403
            assert call("GET","/christian/admin/advisor")[0]==200
            for path in ("/agents/history","/agents/admin","/admin","/report"):
                assert call("GET",path)[0]==200
            for path in ("/seeker/ask","/seeker/admin"):
                assert call("GET",path)[0]==503
            assert call("POST","/publisher-send",{"text":"fixture"})[0]==404
        finally:
            server.shutdown()
            thread.join()
            registry.close()



def test_private_password_setup_and_restart(tmp_path,monkeypatch):
    import pytest
    import owner_password
    directory=tmp_path/"private"
    directory.mkdir(mode=0o700)
    path=directory/"bai-owner.password"
    password="test-only password 123"
    monkeypatch.setattr(owner_password,"getpass",lambda _:password)
    owner_password.setup_password(path)
    assert path.stat().st_mode & 0o777 == 0o600
    monkeypatch.setattr(owner_password,"getpass",lambda _:pytest.fail("Unexpected password prompt"))
    assert owner_password.load_password(path)==password
    path.chmod(0o644)
    with pytest.raises(ValueError):
        owner_password.load_password(path)
    path.chmod(0o600)
    link=directory/"link"
    link.symlink_to(path)
    with pytest.raises(OSError):
        owner_password.load_password(link)
    directory.chmod(0o755)
    with pytest.raises(ValueError):
        owner_password.load_password(path)
