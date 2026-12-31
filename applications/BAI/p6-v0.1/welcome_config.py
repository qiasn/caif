"""Owner-controlled welcome play configuration. Only assigned media are served."""
from pathlib import Path
from threading import Lock
import json

from appearance import DIGEST

ROLES=("elder","wife","receptionist")
SLOTS=(*ROLES,"room")
DEFAULT={
    "video":None,
    "assets":{slot:None for slot in SLOTS},
    "lines":{
        "zh-Hant":{"elder":"您好，歡迎來到我們的團契。","wife":"請坐。很高興與您一起讀聖經。",
                   "receptionist":"我是 BAI 接待助理。您可以自由提出查經問題。"},
        "en":{"elder":"Hello. Welcome to our fellowship.","wife":"Please have a seat. We’re glad to study with you.",
              "receptionist":"I’m the BAI assistant. Ask any Bible study question you’d like."}
    },
}


def default_config():
    return json.loads(json.dumps(DEFAULT,ensure_ascii=False))


class WelcomeConfig:
    def __init__(self,appearance):
        self.appearance=appearance
        self.lock=Lock()
        self.value=default_config()
        self.path=Path(appearance.root)/"welcome-play.json" if appearance.root else None
        if self.path and self.path.is_file() and not self.path.is_symlink():
            try:
                data=json.loads(self.path.read_text())
                self.value=self.validate(data,verify_assets=False)
            except (OSError,ValueError,TypeError,KeyError):
                pass

    def validate(self,data,*,verify_assets=True):
        if isinstance(data,dict) and data.keys()=={"assets","lines"}:
            data={**data,"video":None}
        if not isinstance(data,dict) or data.keys()!=DEFAULT.keys():
            raise ValueError("迎賓劇設定不完整。")
        assets,lines=data["assets"],data["lines"]
        if not isinstance(assets,dict) or assets.keys()!=DEFAULT["assets"].keys():
            raise ValueError("請使用既有的角色和房間欄位。")
        for digest in assets.values():
            if digest is None:
                continue
            if not isinstance(digest,str) or not DIGEST.fullmatch(digest):
                raise ValueError("媒體識別碼無效。")
            if verify_assets and self.appearance.read_registered(digest)[0]!="model/gltf-binary":
                raise ValueError("迎賓劇角色和場景須使用已登錄的 GLB。")
        if not isinstance(lines,dict) or lines.keys()!=DEFAULT["lines"].keys():
            raise ValueError("請填寫繁體中文和英文台詞。")
        for lang,script in lines.items():
            if not isinstance(script,dict) or script.keys()!=DEFAULT["lines"][lang].keys():
                raise ValueError("迎賓劇台詞不完整。")
            limit=32 if lang=="zh-Hant" else 100
            if any(not isinstance(line,str) or not 0<len(line.strip())<=limit or "\n" in line
                   for line in script.values()):
                raise ValueError("台詞須為一行，中文最多 32 字，英文最多 100 字元。")
        video=data["video"]
        if video is not None:
            if not isinstance(video,str) or (video!="background" and not DIGEST.fullmatch(video)):
                raise ValueError("請選擇已登錄的 MP4 影片。")
            if verify_assets:
                self.video(video)
        return {"video":video,"assets":dict(assets),"lines":{lang:dict(script) for lang,script in lines.items()}}

    def update(self,data):
        with self.lock:
            value=self.validate(data)
            if not self.path:
                raise ValueError("此服務未啟用設定儲存。")
            self.appearance.media_root(create=True)
            self.appearance.atomic_write(self.path,json.dumps(value,ensure_ascii=False).encode())
            self.value=value
            return value

    def public(self):
        value=self.value
        return {"video":bool(value["video"]),"lines":value["lines"],"assets":{slot:bool(value["assets"][slot]) for slot in SLOTS}}

    def video(self,selection):
        if selection=="background":
            _,mime,raw=self.appearance.active
            if mime!="video/mp4":
                raise ValueError("目前套用的背景不是 MP4，請改選媒體庫中的影片。")
        else:
            mime,raw=self.appearance.read_registered(selection)
        if mime!="video/mp4":
            raise ValueError("迎賓影片須為 MP4。")
        return mime,raw

    def asset(self,slot):
        if slot=="video" and self.value["video"]:
            return self.video(self.value["video"])
        digest=self.value["assets"].get(slot)
        if not digest:
            raise ValueError("未指派迎賓劇素材。")
        mime,raw=self.appearance.read_registered(digest)
        if mime!="model/gltf-binary":
            raise ValueError("迎賓劇素材不是 GLB。")
        return mime,raw
