"""Explicit file intake, bounded metadata and reviewed excerpts."""
from contextlib import closing
from email import policy
from email.parser import BytesParser
import hashlib
import json
import os
from pathlib import Path
import re
from tempfile import NamedTemporaryFile

from library import HERE, extract

MAX_UPLOAD = 50 * 1024 * 1024
TYPES = {".pdf",".docx",".txt",".md"}


def file_hash(path):
    with path.open("rb") as source:
        return hashlib.file_digest(source,"sha256").hexdigest()


def safe_name(name):
    base = name.replace("\\","/").split("/")[-1]
    base = re.sub(r"[^\w. -]","_",base).strip(" .")
    if not base or len(base)>180 or Path(base).suffix.lower() not in TYPES:
        raise ValueError("不支援的檔名或類型。")
    return base


def pdf(path):
    try:
        from pypdf import PdfReader
    except ImportError as exc:
        raise ValueError("本機未載入 PDF 工具。請用 README 的 PDF 啟動設定。") from exc
    with path.open("rb") as f:
        if f.read(5)!=b"%PDF-":
            raise ValueError("PDF 檔頭無效。")
    return PdfReader(path,strict=False)


def inspect(path, name=None):
    suffix=Path(name or path.name).suffix.lower()
    st=path.stat()
    if not st.st_size or st.st_size>MAX_UPLOAD:
        raise ValueError("檔案大小上限為 50 MiB。")
    details=dict(filename=name or path.name,size=st.st_size,path=str(path),sha256=file_hash(path),
                 title=None,author=None,edition=None,date=None,modified=None,language=None,
                 toc=[],headings=[],pages=None,extraction="sampled",filesystem_modified=st.st_mtime)
    if suffix==".pdf":
        r=pdf(path)
        if r.is_encrypted: raise ValueError("加密 PDF 不支援。")
        meta=r.metadata or {}
        opening=" ".join((r.pages[i].extract_text() or "") for i in range(min(2,len(r.pages))))
        edition=re.search(r"\b(?:first|second|third|fourth) edition\b",opening,re.I)
        details.update(title=meta.get("/Title"),author=meta.get("/Author"),date=meta.get("/CreationDate"),
                       modified=meta.get("/ModDate"),pages=len(r.pages),edition=edition.group(0) if edition else None,
                       toc=[str(x.title) for x in r.outline[:30] if hasattr(x,"title")],
                       extraction="sampled" if (r.pages[0].extract_text() or "").strip() else "ocr_required")
    elif suffix==".docx":
        from zipfile import ZipFile
        from xml.etree import ElementTree
        extract(details["filename"],path.read_bytes())
        with ZipFile(path) as z:
            if "docProps/core.xml" in z.namelist() and z.getinfo("docProps/core.xml").file_size<=65536:
                xml=z.read("docProps/core.xml")
                if b"<!DOCTYPE" not in xml.upper() and b"<!ENTITY" not in xml.upper():
                    root=ElementTree.fromstring(xml)
                    prop={x.tag.split("}")[-1]:x.text for x in root}
                    details.update(title=prop.get("title"),author=prop.get("creator"),date=prop.get("created"),
                        modified=prop.get("modified"),language=prop.get("language"))
    else:
        text=extract(details["filename"],path.read_bytes())
        details["headings"]=[line.lstrip("# ").strip() for line in text.splitlines() if line.startswith("# ")][:30]
    return details


def excerpt(path,start,end):
    if type(start) is not int or type(end) is not int or not 1<=start<=end<=start+3:
        raise ValueError("一次只可選擇一至四頁。")
    if path.suffix.lower()==".pdf":
        r=pdf(path)
        if end>len(r.pages): raise ValueError("頁碼超出文件。")
        text="\n".join(r.pages[i].extract_text() or "" for i in range(start-1,end))
    else:
        if (start,end)!=(1,1): raise ValueError("非 PDF 請選第 1 頁，並縮短選段。")
        text=extract(path.name,path.read_bytes())
    text=text.strip()
    if not text: raise ValueError("選段沒有可讀文字。")
    return text[:1800]


def multipart(content_type,body):
    if not content_type.startswith("multipart/form-data;"):
        raise ValueError("須上傳 multipart 文件。")
    message=BytesParser(policy=policy.default).parsebytes(
        b"Content-Type: "+content_type.encode("ascii")+b"\r\nMIME-Version: 1.0\r\n\r\n"+body)
    parts=list(message.iter_parts())
    if message.defects or len(parts)!=1 or parts[0].get_param("name",header="content-disposition")!="file":
        raise ValueError("每次只可上傳一份文件。")
    return safe_name(parts[0].get_filename() or ""),parts[0].get_payload(decode=True)


class Staging:
    def __init__(self,root,discover=()):
        if root.resolve().is_relative_to(HERE.parents[1]):
            raise ValueError("上傳目錄必須放在 Git 專案之外。")
        root.mkdir(mode=0o700,exist_ok=True)
        if root.is_symlink() or root.stat().st_uid!=os.getuid() or root.stat().st_mode & 0o077:
            raise ValueError("上傳目錄必須為本人專用（0700）。")
        self.root=root
        self.items={}
        self.errors=[]
        paths=[p for d in discover for p in sorted(d.glob("*"))
               if p.is_file() and not p.is_symlink() and p.suffix.lower() in TYPES
               and re.search("champion|paperback|冠軍|講章|講道|sermon|discipleship",p.name,re.I)]
        for path in [*(p for p in root.glob("*") if p.suffix.lower() in TYPES),*paths][:30]:
            try:
                self.register(path, path.name.split("--",1)[1] if path.parent==root and "--" in path.name else None)
            except (OSError,ValueError) as exc:
                self.errors.append({"filename":path.name,"error":str(exc)})

    def register(self,path,name=None):
        meta=inspect(path,name)
        key="K1-"+meta["sha256"]
        self.items.setdefault(key,meta)
        return {"id":key,**self.items[key]}

    def upload(self,name,data):
        if not data or len(data)>MAX_UPLOAD:raise ValueError("檔案大小上限為 50 MiB。")
        suffix=Path(name).suffix
        with NamedTemporaryFile(dir=self.root,suffix=suffix) as pending:
            pending.write(data);pending.flush()
            meta=inspect(Path(pending.name),name)
        path=self.root/(meta["sha256"]+"--"+name)
        if not path.exists():
            with path.open("xb") as f:
                os.fchmod(f.fileno(),0o600)
                f.write(data)
        return self.register(path,name)
