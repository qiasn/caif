"""Small private settings store. Uploaded backgrounds are inert media only."""
from base64 import b64decode, b64encode
import json
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import Lock
import os
import re
import stat
from hashlib import sha256
from glb_assets import features as glb_features
from struct import error as struct_error

LIMIT=16*1024*1024
DIGEST=re.compile(r"[a-f0-9]{64}")
EXT={".jpg":"image/jpeg",".jpeg":"image/jpeg",".png":"image/png",".webp":"image/webp",
     ".mp4":"video/mp4",".webm":"video/webm",".glb":"model/gltf-binary"}
DEFAULT={"avatar":"sage","room":"study","lighting":"warm","framing":"wide",
         "scale":1.16,"position":0.12,"background":"3d","avatar_source":"built_in"}


def background_type(raw):
    if raw.startswith(b"\x89PNG\r\n\x1a\n") and raw[12:16]==b"IHDR" and raw[-8:-4]==b"IEND":
        return "image/png"
    if raw.startswith(b"\xff\xd8\xff") and raw.endswith(b"\xff\xd9"):
        return "image/jpeg"
    if raw[:4]==b"RIFF" and raw[8:12]==b"WEBP" and int.from_bytes(raw[4:8],"little")+8==len(raw):
        return "image/webp"
    if len(raw)>=24 and raw[4:8]==b"ftyp" and 12<=int.from_bytes(raw[:4],"big")<=len(raw) and b"moov" in raw:
        return "video/mp4"
    if raw.startswith(b"\x1a\x45\xdf\xa3") and b"\x42\x82\x84webm" in raw[:256]:
        return "video/webm"
    raise ValueError("只接受有效的 PNG、JPEG、WebP、MP4 或 WebM。")


class Appearance:
    def __init__(self,root=None):
        self.root=Path(root) if root is not None else None
        self.lock=Lock()
        self.active=(dict(DEFAULT),None,None)
        self.active_avatar=None
        self.preview=None
        self.preview_avatar=None
        self.legacy={}
        if self.root and (self.root/"appearance.json").exists():
            try:
                data=json.loads((self.root/"appearance.json").read_text())
                data["settings"]={**DEFAULT,**data["settings"]}
                if "assets" in data:
                    for slot,filename in data["assets"].items():
                        if slot not in ("media","avatar_media") or not re.fullmatch(r"[a-f0-9]{64}",filename):
                            raise ValueError("Invalid asset manifest.")
                        mime,raw=self.read_registered(filename,legacy=True)
                        if filename not in self.index():
                            self.legacy[filename]={"file":filename,"name":filename,"mime":mime,"size":len(raw)}
                        data[slot]=b64encode(raw).decode()
                self.active,self.active_avatar=self.validate(data)
            except (OSError,ValueError,TypeError,KeyError,AttributeError):
                self.load_error=True

    def media_root(self,create=False):
        if not self.root:
            raise ValueError("此測試未啟用儲存。")
        media=self.root/"media"
        for path in (self.root,media):
            if create:
                path.mkdir(mode=0o700,parents=True,exist_ok=True)
            info=path.lstat()
            if not stat.S_ISDIR(info.st_mode) or info.st_uid!=os.getuid() or info.st_mode&0o077:
                raise ValueError("媒體目錄須為擁有者專用，且不可為符號連結。")
        return media

    def index(self):
        if not self.root or not (self.root/"media").exists():
            return {}
        self.media_root()
        path=self.root/"media-library.json"
        if path.is_symlink():
            raise ValueError("媒體索引不可為符號連結。")
        if path.exists():
            return {**self.legacy,**json.loads(path.read_text())}
        return dict(self.legacy)

    @staticmethod
    def read_media(root,name):
        if not isinstance(name,str) or name in ("",".","..") or "/" in name or "\\" in name:
            raise ValueError("無效的媒體檔名。")
        with os.fdopen(os.open(root/name,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK),"rb") as stream:
            info=os.fstat(stream.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_nlink!=1 or info.st_uid!=os.getuid():
                raise ValueError("檔案須由擁有者持有，不可為連結或特殊檔。")
            if not 0<info.st_size<=LIMIT:
                raise ValueError("檔案須為 1 byte 至 16 MiB。")
            raw=stream.read(LIMIT+1)
        if len(raw)!=info.st_size:
            raise ValueError("讀取時檔案已變更。")
        return raw

    @staticmethod
    def describe(raw,name=None):
        if raw.startswith(b"glTF"):
            try:
                glb_features(raw)
            except (AttributeError,TypeError,struct_error,RecursionError) as exc:
                raise ValueError("GLB 格式無效。") from exc
            mime="model/gltf-binary"
        else:
            mime=background_type(raw)
        if name and EXT.get(Path(name).suffix.lower())!=mime:
            raise ValueError("副檔名與檔案內容不符。")
        return mime

    def read_registered(self,digest,legacy=False):
        if not isinstance(digest,str) or not DIGEST.fullmatch(digest):
            raise ValueError("無效的媒體識別碼。")
        root=self.media_root()
        row=self.index().get(digest)
        if row is None and not legacy:
            raise ValueError("媒體尚未註冊。")
        try:
            raw=self.read_media(root,row["file"] if row else digest)
        except OSError as exc:
            raise ValueError("媒體檔案缺失或為連結。") from exc
        if sha256(raw).hexdigest()!=digest:
            raise ValueError("媒體內容已變更，請重新匯入。")
        return self.describe(raw),raw

    def list_media(self):
        with self.lock:
            return [{"id":digest,**{k:row[k] for k in ("name","mime","size")}}
                    for digest,row in sorted(self.index().items(),key=lambda pair:pair[1]["name"].casefold())]

    def register(self,raw,name=None):
        root=self.media_root(create=True)
        if not raw or len(raw)>LIMIT:
            raise ValueError("檔案須為 1 byte 至 16 MiB。")
        mime=self.describe(raw,name)
        digest=sha256(raw).hexdigest()
        index=self.index()
        if digest in index:
            self.read_registered(digest)
        else:
            self.atomic_write(root/digest,raw)
            index[digest]={"file":digest,"name":name or digest,"mime":mime,"size":len(raw)}
            self.atomic_write(self.root/"media-library.json",json.dumps(index,ensure_ascii=False).encode())
        return digest

    def upload_media(self,data):
        with self.lock:
            name=data.get("name")
            if not isinstance(name,str) or not 0<len(name)<=255 or "/" in name or "\\" in name:
                raise ValueError("無效的媒體檔名。")
            encoded=data.get("media")
            if not isinstance(encoded,str) or len(encoded)>4*((LIMIT+2)//3):
                raise ValueError("每個媒體檔案最多 16 MiB。")
            raw=b64decode(encoded,validate=True)
            kind=data.get("kind")
            mime=self.describe(raw,name)
            if kind!=("glb" if mime=="model/gltf-binary" else mime.split("/")[0]):
                raise ValueError("所選檔案不符合此上傳欄位的類型。")
            return self.register(raw,name)

    def import_media(self):
        with self.lock:
            root=self.media_root(create=True)
            index=self.index()
            imported=duplicates=0
            errors=[]
            for item in sorted(root.iterdir()):
                digest_name=bool(DIGEST.fullmatch(item.name))
                if not digest_name and item.suffix.lower() not in EXT:
                    if not item.is_dir():
                        errors.append({"name":item.name,"error":"不支援的副檔名。"})
                    continue
                try:
                    raw=self.read_media(root,item.name)
                    digest=sha256(raw).hexdigest()
                    if digest_name and digest!=item.name:
                        raise ValueError("內容雜湊與既有媒體檔名不符。")
                    mime=self.describe(raw,None if digest_name else item.name)
                    if digest in index:
                        duplicates+=1
                        continue
                    index[digest]={"file":item.name,"name":item.name,"size":len(raw),"mime":mime}
                    imported+=1
                except (ValueError,OSError) as exc:
                    errors.append({"name":item.name,"error":str(exc) if isinstance(exc,ValueError) else exc.strerror})
            if imported:
                self.atomic_write(self.root/"media-library.json",json.dumps(index,ensure_ascii=False).encode())
            return {"imported":imported,"duplicates":duplicates,"errors":errors}

    @staticmethod
    def asset(data,key,kind,current):
        encoded=data.get(key)
        if encoded is None and current and current[2]:
            raw=current[2]
        elif isinstance(encoded,str) and len(encoded)<=4*((LIMIT+2)//3):
            raw=b64decode(encoded,validate=True)
        else:
            raise ValueError("請選擇 16 MiB 以下的本機檔案。")
        if not raw or len(raw)>LIMIT:
            raise ValueError("檔案太大或為空。")
        if kind=="glb":
            try:
                return glb_features(raw),"model/gltf-binary",raw
            except (AttributeError,TypeError,struct_error,RecursionError) as exc:
                raise ValueError("GLB 格式無效。") from exc
        mime=background_type(raw)
        if not mime.startswith(kind+"/"):
            raise ValueError("檔案類型與選項不符。")
        return {},mime,raw

    def validate(self,data,current=None,current_avatar=None):
        settings=data.get("settings")
        if not isinstance(settings,dict) or settings.keys()!=DEFAULT.keys():
            raise ValueError("外觀設定不完整。")
        options={"avatar":("sage","plum"),"room":("study","quiet"),"lighting":("warm","daylight"),
                 "framing":("wide","close"),"background":("3d","image","video","glb"),
                 "avatar_source":("built_in","image","glb")}
        if any(settings[key] not in values for key,values in options.items()):
            raise ValueError("未知的外觀設定。")
        for field,low,high in (("scale",.8,1.5),("position",-1,1)):
            if type(settings[field]) not in (int,float) or not low<=settings[field]<=high:
                raise ValueError("比例或位置超出允許範圍。")
        for slot,kind in (("media",settings["background"]),("avatar_media",settings["avatar_source"])):
            identifier=data.get(slot+"_id")
            if identifier is not None:
                if kind in ("3d","built_in") or data.get(slot) is not None:
                    raise ValueError("媒體選擇與設定衝突。")
                _,raw=self.read_registered(identifier)
                data={**data,slot:b64encode(raw).decode()}
        background=(None,None) if settings["background"]=="3d" else self.asset(data,"media",settings["background"],current)[1:]
        avatar=None if settings["avatar_source"]=="built_in" else self.asset(data,"avatar_media",settings["avatar_source"],current_avatar)
        return (dict(settings),*background),avatar

    def update(self,data,preview=False,reset=False):
        with self.lock:
            result,avatar=((dict(DEFAULT),None,None),None) if reset else self.validate(data,self.active,self.active_avatar)
            if preview:
                self.preview,self.preview_avatar=result,avatar
                return result
            self.media_root(create=True)
            names={}
            for slot,asset in (("media",result),("avatar_media",avatar)):
                if asset and asset[2]:
                    names[slot]=self.register(asset[2])
            self.atomic_write(self.root/"appearance.json",json.dumps({"settings":result[0],"assets":names}).encode())
            self.active,self.active_avatar=result,avatar
            return result

    @staticmethod
    def atomic_write(path,body):
        with NamedTemporaryFile(dir=path.parent,delete=False) as handle:
            temporary=Path(handle.name)
            try:
                handle.write(body)
                handle.flush()
                os.fsync(handle.fileno())
                temporary.replace(path)
            finally:
                temporary.unlink(missing_ok=True)
