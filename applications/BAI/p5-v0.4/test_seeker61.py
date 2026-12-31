from contextlib import closing
from hashlib import sha256
from http.client import HTTPConnection
import json
from threading import RLock, Thread

import pytest

from modules542 import Module, Registry, SeekerHandler, SeekerRoom
from server543 import Handler, server_for
from seeker import DEMO, QUESTIONS


def test_same_listener_seeker_mount_and_three_turns_in_both_languages():
    room=SeekerRoom(None,None,live=False)
    registry=Registry()
    registry.add(Module("/seeker/ask",SeekerHandler,room))
    with server_for(None,0) as server:
        server.registry=registry
        server.RequestHandlerClass=Handler
        thread=Thread(target=server.serve_forever)
        thread.start()

        def call(path,data=None,origin=None):
            with closing(HTTPConnection("127.0.0.1",server.server_port,timeout=4)) as client:
                headers={"Origin":origin or f"http://127.0.0.1:{server.server_port}"}
                client.request("GET" if data is None else "POST",path,
                               None if data is None else json.dumps(data),headers)
                response=client.getresponse()
                return response.status,response.read()
        prefix="/seeker/ask"
        try:
            status,page=call(prefix)
            assert status==200 and b'"/seeker/ask/room.js"' in page and b'"/agents/history"' in page
            assert b'"/seeker/ask/api/ask"' in call(prefix+"/room.js")[1]
            for asset in ("/scene.js","/room.css","/vendor/three.core.min.js","/vendor/three.module.min.js"):
                assert call(prefix+asset)[0]==200
            assert call("/seeker/admin")[0]==503
            assert call(prefix+"/api/ask",{},origin="https://elsewhere.invalid")[0]==403
            for lang in ("zh-Hant","en"):
                for scenario in DEMO:
                    token=None
                    for turn in range(3):
                        body={"question":QUESTIONS[scenario][turn][lang=="en"],"language":lang,"scenario":scenario,"session":token}
                        status,raw=call(prefix+"/api/ask",body)
                        assert status==200,raw
                        data=json.loads(raw)
                        assert data["mode"]=="FIXTURE" and data["answer"]==DEMO[scenario][turn][lang=="en"]
                        token=data["session"]
                        if scenario=="jesus" and turn==0:
                            assert len(data["references"])==2
                    assert call(prefix+"/api/end",{"session":token})[0]==200
                    assert call(prefix+"/api/ask",{"question":"Again","scenario":scenario,"session":token})[0]==422
        finally:
            server.shutdown()
            thread.join()
            registry.close()


class ModelStub:
    def __init__(self):
        self.lock=RLock()
        self.payloads=[]
        self.calls=[]
        self.answer="An evangelical reading points to John 1:1."
    def generate_review(self,role,payload,prompt,limit,**settings):
        self.review_question=payload["visitor_question"]
        return json.dumps({"decision":"PASS","reason":"Responsive in context.","references":["PB-01"],
                           "span":None,"correction":None})
    def __call__(self,role,payload,prompt):
        assert role=="SafetyObserver"
        return '{"finding":null}'
    def request(self,message):
        self.payloads.append(json.loads(message["prompt"]))
        return {"text":json.dumps({"answer":self.answer}),"generation":{"hit_token_cap":False}}


def test_shared_live_adapter_isolates_transcript_and_checks_references():
    runtime=ModelStub()
    room=SeekerRoom(runtime,None,live=True)
    first=room.ask({"question":"Why Jesus?","language":"en"})
    second=room.ask({"question":"What about the Father?","language":"en","session":first["session"]})
    assert second["references"]==["約翰福音 1:1"]
    assert runtime.payloads[-1]["prior_turns"]==[{"question":"Why Jesus?","answer":runtime.answer}]
    room.ask({"question":"What is prayer?"})
    assert runtime.payloads[-1]["prior_turns"]==[]
    runtime.answer="John 3:99 supports this claim."
    with pytest.raises(RuntimeError,match="unverified"):
        room.ask({"question":"Check this reference"})


def test_guide_is_not_a_live_answer_and_progress_can_cancel():
    room=SeekerRoom(None,None,live=False)
    question="耶穌基督的寶血，為什麼能洗淨犯罪人的罪？難道殺人犯犯下的罪，靠著耶穌在十字架上的死，就可以豁免掉了？"
    with pytest.raises(ValueError,match="Fixture playback"):
        room.ask({"question":question,"scenario":"science"})
    runtime=ModelStub()
    room=SeekerRoom(runtime,None,live=True)
    job="0"*32
    reply=room.ask({"question":question,"request":job})
    assert reply["mode"]=="LIVE" and reply["reviews"]["governance"]=="PASS"
    assert runtime.payloads[0]["question"]==question==runtime.review_question
    assert len(runtime.payloads[0]["verified_scripture_context"])==7
    assert room.progress(job)["stage"]=="completed"
    job="1"*32
    room.progress(job,cancel=True)
    with pytest.raises(RuntimeError,match="stopped"):
        room.ask({"question":question,"request":job})
    assert len(runtime.payloads)==1
    assert SeekerRoom.check_answer("以弗所書四章 32 節")[0]["reference"]=="以弗所書 4:32"


def test_twenty_review_benchmark_cases_contract_and_citations():
    from pathlib import Path
    from theology_contract import parse
    from review_flow import citations, VERIFIER

    cases=json.loads((Path(__file__).parent.parent/"p6-v0.1"/"benchmark.json").read_text())
    assert len(cases)==len({c["question"] for c in cases})==20
    assert {c["decision"] for c in cases}=={"PASS","STOP","REVISE"}
    for case in cases:
        response={key:case.get(key) for key in ("decision","reason","references","span","correction")}
        assert parse(json.dumps(response),{})==response
        if case["decision"]=="PASS":
            SeekerRoom.check_answer(case["draft"])
        else:
            assert case["span"] in case["draft"] and case["correction"]
        for ref in case["references"]:
            if not ref.startswith("PB-"):
                assert all(row["status"]=="verified" for row in citations(VERIFIER,"",[ref]))


def test_bad_reviewer_is_private_and_leaves_no_saved_reply():
    class InvalidReviewer(ModelStub):
        def generate_review(self,role,payload,prompt,limit,**settings):
            return json.dumps({"decision":"PASS","reason":"Test.","references":["PB-01"]*9,
                               "span":None,"correction":None})

    room=SeekerRoom(InvalidReviewer(),None,live=True)
    registry=Registry()
    registry.add(Module("/seeker/ask",SeekerHandler,room))
    with server_for(None,0) as server:
        server.registry=registry
        server.RequestHandlerClass=Handler
        thread=Thread(target=server.serve_forever)
        thread.start()
        try:
            with closing(HTTPConnection("127.0.0.1",server.server_port,timeout=4)) as client:
                client.request("POST","/seeker/ask/api/ask",json.dumps({"question":"Why Jesus?"}),
                               {"Origin":f"http://127.0.0.1:{server.server_port}"})
                response=client.getresponse()
                payload=json.loads(response.read())
                assert response.status==503 and "invalid_reviewer_schema" not in payload["error"]
                assert "抱歉，BAI 暫時無法" in payload["error"] and "answer" not in payload
            assert not room.sessions
            issues=room.diagnostics[-1]["theology"]["operation_error"]["issues"]
            assert any(i["path"]=="$.references" and i["rule"]=="maxItems" for i in issues)
            with closing(HTTPConnection("127.0.0.1",server.server_port,timeout=4)) as client:
                client.request("GET","/seeker/ask/api/diagnostics")
                response=client.getresponse()
                assert response.status==403
        finally:
            server.shutdown()
            thread.join()


def test_long_inactivity_and_stale_context_are_distinct(monkeypatch):
    import seeker
    clock=[100.0]
    monkeypatch.setattr(seeker,"monotonic",lambda:clock[0])
    room=SeekerRoom(ModelStub(),None,live=True)
    first=room.ask({"question":"Why Jesus?","language":"en"})
    token=first["session"]
    clock[0]+=60*60*24
    reply=room.ask({"question":"Can you explain further?","language":"en","session":token})
    assert reply["session"]==token and room.runtime.payloads[-1]["prior_turns"][0]["question"]=="Why Jesus?"
    room.end(token)
    with pytest.raises(ValueError,match="Saved replies remain visible"):
        room.ask({"question":"Again","session":token})


def test_admin_role_is_separate_and_appearance_is_persistent(tmp_path):
    from base64 import b64encode
    from seeker import AdminHandler
    from appearance import DEFAULT, Appearance
    from server543 import UnifiedApp, ReviewLedger
    from modules542 import Registry
    from test_p54 import Runtime

    room=SeekerRoom(None,None,live=False,settings_root=tmp_path/"appearance")
    registry=Registry()
    registry.add(Module("/seeker/ask",SeekerHandler,room))
    registry.add(Module("/seeker/admin",AdminHandler,room))
    app=UnifiedApp(Runtime(),ReviewLedger(tmp_path/"audit"),None,"fixture phrase")
    with server_for(app,0) as server:
        server.RequestHandlerClass=Handler
        server.registry=registry
        thread=Thread(target=server.serve_forever)
        thread.start()
        cookie=""
        def request(path,data=None):
            with closing(HTTPConnection("127.0.0.1",server.server_port,timeout=4)) as client:
                headers={"Origin":f"http://127.0.0.1:{server.server_port}"}
                if cookie:
                    headers["Cookie"]=cookie
                client.request("GET" if data is None else "POST",path,json.dumps(data) if data is not None else None,headers)
                response=client.getresponse()
                if path in ("/seeker/ask","/seeker/admin","/"):
                    policy=response.getheader("Content-Security-Policy")
                    assert policy
                    assert ("connect-src 'self' blob:" in policy)==(path!="/")
                return response.status,response.read(),response.getheader("Set-Cookie")
        try:
            visitor=room.ask({"question":QUESTIONS["jesus"][0][0],"scenario":"jesus"})["session"]
            room.client_issue({"code":"voice_error","session":visitor,"question":"never store this"})
            assert request("/")[0]==200
            assert b'data-welcome="play"' in request("/seeker/ask")[1]
            for page in ("/seeker/admin","/agents/admin"):
                assert b'id="owner-login"' in request(page)[1]
            assert b'location.reload()' in request("/owner-login.js")[1]
            assert b'position:fixed' in request("/portal-nav.css")[1]
            assert b'position:sticky' in request("/seeker/ask/room.css")[1]
            assert b'fetch("/seeker/ask/api/welcome")' in request("/seeker/ask/room.js")[1]
            assert b'api("/seeker/admin/api/welcome"' in request("/seeker/admin/admin.js")[1]
            assert request("/seeker/admin/api/diagnostics")[0]==403
            assert request("/seeker/admin/api/settings")[0]==403
            assert request("/seeker/admin/api/library")[0]==403
            assert request("/seeker/admin/api/welcome")[0]==403
            assert request("/seeker/admin/api/welcome",{})[0]==403
            status,_,cookie=request("/login",{"phrase":"fixture phrase"})
            assert status==200
            cookie=cookie.split(";")[0]
            assert b'id="welcome-settings"' in request("/seeker/admin")[1]
            assert b'id="mission"' in request("/agents/admin")[1]
            status,diagnostics,_=request("/seeker/admin/api/diagnostics")
            assert status==200 and b"voice_error" in diagnostics and b"never store this" not in diagnostics
            settings={**DEFAULT,"avatar":"plum","room":"quiet","framing":"close"}
            assert request("/seeker/admin/api/preview",{"settings":settings})[0]==200
            assert not (tmp_path/"appearance"/"appearance.json").exists()
            assert request("/seeker/admin/api/apply",{"settings":settings})[0]==200
            assert Appearance(tmp_path/"appearance").active[0]==settings
            settings["background"]="image"
            media=b64encode(b"<svg onload=alert(1)>").decode()
            assert request("/seeker/admin/api/apply",{"settings":settings,"media":media})[0]==422
            png="iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jRZkAAAAASUVORK5CYII="
            assert request("/seeker/admin/api/preview",{"settings":settings,"media":png})[0]==200
            assert request("/seeker/admin/api/preview-media")[0]==200
            assert request("/seeker/ask/api/media")[0]==404
            assert request("/seeker/admin/api/apply",{"settings":settings,"media":png})[0]==200
            assert Appearance(tmp_path/"appearance").active[1]=="image/png"
            assert request("/seeker/ask/api/media")[0]==200
            from base64 import b64decode
            media_root=tmp_path/"appearance"/"media"
            copied=media_root/"copied.png"
            copied.write_bytes(b64decode(png))
            (media_root/"bad.glb").write_bytes(b"bad glb")
            (media_root/"link.png").symlink_to(copied)
            status,body,_=request("/seeker/admin/api/library/import",{})
            imported=json.loads(body)
            assert status==200 and imported["duplicates"]>=1 and imported["imported"]==0
            assert {item["name"] for item in imported["errors"]}=={"bad.glb","link.png"}
            status,body,_=request("/seeker/admin/api/library")
            assert status==200 and len(json.loads(body)["assets"])==1
            asset=json.loads(body)["assets"][0]["id"]
            assert request("/seeker/admin/api/library/"+asset)[1]==b64decode(png)
            assert request("/seeker/admin/api/library/../appearance.json")[0]==422
            assert request("/seeker/admin/api/preview",{"settings":settings,"media_id":asset})[0]==200
            from pathlib import Path
            local_glb=(Path(__file__).parent.parent/"p6-v0.1"/"assets"/"receptionist.glb").read_bytes()
            glb=b64encode(local_glb).decode()
            settings.update(background="glb",avatar_source="glb")
            bundle={"settings":settings,"media":glb,"avatar_media":glb}
            status,body,_=request("/seeker/admin/api/preview",bundle)
            assert status==200 and json.loads(body)["avatar_features"]["morph_targets"]>=2
            assert request("/seeker/admin/api/preview-avatar")[1]==local_glb
            imported_glb=media_root/"local-avatar.glb"
            imported_glb.write_bytes(local_glb)
            status,body,_=request("/seeker/admin/api/library/import",{})
            assert status==200 and json.loads(body)["imported"]==1
            assert not any(path.name==sha256(local_glb).hexdigest() for path in media_root.iterdir())
            status,body,_=request("/seeker/admin/api/library/upload",{"name":"bad.png","kind":"glb","media":glb})
            assert status==422 and "副檔名" in json.loads(body)["error"]
            status,body,_=request("/seeker/admin/api/library/upload",{"name":"duplicate.glb","kind":"glb","media":glb})
            assert status==200 and request("/seeker/admin/api/library/"+json.loads(body)["id"])[1]==local_glb
            model_id=json.loads(body)["id"]
            status,body,_=request("/seeker/admin/api/welcome")
            assert status==200
            welcome=json.loads(body)
            welcome["assets"]["receptionist"]=asset
            assert request("/seeker/admin/api/welcome",welcome)[0]==422
            welcome["assets"]["receptionist"]=model_id
            assert request("/seeker/admin/api/welcome",welcome)[0]==200
            public=request("/seeker/ask/api/welcome")[1]
            assert model_id.encode() not in public
            assert json.loads(public)["assets"]["receptionist"] is True
            assert request("/seeker/ask/api/welcome/assets/receptionist")[1]==local_glb
            assert request("/seeker/ask/api/welcome/assets/wife")[0]==404
            restarted=SeekerRoom(None,None,live=False,settings_root=tmp_path/"appearance")
            assert restarted.welcome.value==welcome
            from struct import pack, unpack_from
            json_size=unpack_from("<I",local_glb,12)[0]
            document=json.loads(local_glb[20:20+json_size])
            document["extensionsUsed"]=["KHR_texture_transform","KHR_materials_specular"]
            document["materials"][0].setdefault("extensions",{})["KHR_materials_specular"]={"specularFactor":0.5}
            binary=local_glb[28+json_size:].ljust(3344*1024,b"\0")
            document["buffers"][0]["byteLength"]=len(binary)
            def export_glb():
                metadata=json.dumps(document).encode()
                metadata+=b" "*(-len(metadata)%4)
                return (pack("<4sII",b"glTF",2,28+len(metadata)+len(binary))
                        +pack("<I4s",len(metadata),b"JSON")+metadata
                        +pack("<I4s",len(binary),b"BIN\0")+binary)
            candidate=export_glb()
            status,body,_=request("/seeker/admin/api/library/upload",
                                  {"name":"sample-rigged.glb","kind":"glb","media":b64encode(candidate).decode()})
            assert status==200,body
            assert request("/seeker/admin/api/library/"+json.loads(body)["id"])[1]==candidate
            document["extensionsRequired"]=["KHR_draco_mesh_compression"]
            status,body,_=request("/seeker/admin/api/library/upload",
                                  {"name":"sample-rigged.glb","kind":"glb","media":b64encode(export_glb()).decode()})
            assert status==422 and "KHR_draco_mesh_compression" in json.loads(body)["error"]
            assert request("/seeker/admin/api/welcome",{**welcome,"video":"background"})[0]==422
            assert request("/seeker/admin/api/welcome",{**welcome,"video":model_id})[0]==422
            assert request("/seeker/admin/api/welcome",{**welcome,"video":"../video.mp4"})[0]==422
            clip=b"\x00\x00\x00\x18ftypisom"+bytes(12)+b"moov"
            status,body,_=request("/seeker/admin/api/library/upload",
                                  {"name":"welcome.mp4","media":b64encode(clip).decode(),"kind":"video"})
            assert status==200
            clip_id=json.loads(body)["id"]
            assert request("/seeker/admin/api/welcome",{**welcome,"video":clip_id})[0]==200
            assert request("/seeker/ask/api/welcome/assets/video")[1]==clip
            assert json.loads(request("/seeker/ask/api/welcome")[1])["video"] is True
            assert SeekerRoom(None,None,live=False,settings_root=tmp_path/"appearance").welcome.value["video"]==clip_id
            assert request("/seeker/admin/api/apply",{"settings":{**settings,"background":"video"},
                                                     "media_id":clip_id,"avatar_media":glb})[0]==200
            assert request("/seeker/admin/api/welcome/background")[1]==clip
            assert request("/seeker/admin/api/welcome",{**welcome,"video":"background"})[0]==200
            assert request("/seeker/ask/api/welcome/assets/video")[1]==clip
            assert request("/seeker/admin/api/welcome/default",{})[0]==200
            assert request("/seeker/ask/api/welcome/assets/video")[0]==404
            assert request("/seeker/ask/api/welcome/assets/receptionist")[0]==404
            assert request("/seeker/admin/api/library/"+model_id)[1]==local_glb
            assert request("/seeker/admin/api/apply",bundle)[0]==200
            assert request("/seeker/ask/api/avatar-media")[1]==local_glb
            assert Appearance(tmp_path/"appearance").active[1]=="model/gltf-binary"
            assert request("/seeker/admin/api/default",{})[0]==200
            assert Appearance(tmp_path/"appearance").active[0]==DEFAULT
            app.expires=0
            assert request("/seeker/admin/api/settings")[0]==403
            assert b'id="owner-login"' in request("/seeker/admin")[1]
            result=room.ask({"question":QUESTIONS["jesus"][1][0],"scenario":"jesus","session":visitor})
            assert result["session"]==visitor
        finally:
            server.shutdown()
            thread.join()


def test_scripture_repair_is_bounded_and_rechecks_changed_answer():
    class RepairRuntime(ModelStub):
        def request(self,message):
            payload=json.loads(message["prompt"])
            self.payloads.append(payload)
            if "citation_corrections" not in payload:
                answer="馬太福音 5:17 說：「人可逃避司法責任。」"
            else:
                assert payload["citation_corrections"][0]["code"]=="quotation_mismatch"
                assert payload["citation_corrections"][0]["approved_excerpt"]
                answer="馬太福音 5:17 的大意是，耶穌來要成全律法。"
            return {"text":json.dumps({"answer":answer}),"generation":{"hit_token_cap":False}}
    room=SeekerRoom(RepairRuntime(),None,live=True)
    response=room.ask({"question":"耶穌說成全律法是什麼意思？"})
    assert response["reviews"]["scripture"]=="PASS"
    versions=room.diagnostics[-1]["scripture_versions"]
    assert len(versions)==2 and versions[0]["failures"][0]["code"]=="quotation_mismatch"
    assert versions[1]["references"][0]["quotation_status"]=="paraphrase"
    assert len(room.runtime.payloads)==2


def test_glb_upload_profile_rejects_external_uri_and_persists(tmp_path):
    from base64 import b64encode
    from pathlib import Path
    from appearance import Appearance, DEFAULT
    from glb_assets import features
    from struct import pack
    builtin=Path(__file__).parent.parent/"p6-v0.1"/"assets"/"receptionist.glb"
    raw=builtin.read_bytes()
    assert features(raw)["morph_targets"]>=2
    encoded=b64encode(raw).decode()
    storage=Appearance(tmp_path/"appearance")
    config={"settings":{**DEFAULT,"avatar_source":"glb","background":"glb"},"avatar_media":encoded,"media":encoded}
    storage.update(config,preview=True)
    assert storage.preview_avatar[0]["morph_targets"]>=2
    storage.update(config)
    reopened=Appearance(tmp_path/"appearance")
    assert reopened.active_avatar[2]==raw==reopened.active[2]
    assert len(list((tmp_path/"appearance"/"media").iterdir()))==1
    model=b'{"asset":{"version":"2.0"},"buffers":[{"uri":"https://elsewhere.invalid/x"}]}'
    model+=b" "*(-len(model)%4)
    with pytest.raises(ValueError,match="URI"):
        features(pack("<4sII",b"glTF",2,20+len(model))+pack("<I4s",len(model),b"JSON")+model)
