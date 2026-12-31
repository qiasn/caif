"""Build the pinned eBible Traditional Chinese CUV index from the VPL ZIP."""
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import sys
from zipfile import ZipFile

SOURCE = "https://ebible.org/Scriptures/cmn-cu89t_vpl.zip"
DETAILS = "https://ebible.org/bible/details.php?id=cmn-cu89t"
ARCHIVE_SHA = "d20c9c66e077a5ffc6a932fe331d9efc35b28cd0a89bb833beb50b88fdc13985"
TEXT_SHA = "61db81955db55845a2f3e44fbdfc59b96f92fa7502f507b1d21e5c56d3f1ccae"
ID = "cmn-cu89t@2026-11-09"
RESOURCES = Path(__file__).resolve().parents[3] / "capabilities/bible-reference-normalization/resources"


def build(archive, destination):
    if hashlib.sha256(archive.read_bytes()).hexdigest() != ARCHIVE_SHA:
        raise ValueError("Unrecognized source archive")
    with ZipFile(archive) as z:
        raw = z.read("cmn-cu89t_vpl.txt")
    if hashlib.sha256(raw).hexdigest() != TEXT_SHA:
        raise ValueError("Unrecognized verse export")
    registry = json.loads((RESOURCES / "books.json").read_text())["books"]
    codes = {row["source_ids"]["usfm"]: book for book, row in registry.items()}
    for source, standard in {"SOL":"SNG","JOE":"JOL","PHI":"PHP","JAM":"JAS","EZE":"EZK","NAH":"NAM","MAR":"MRK","JOH":"JHN","1JO":"1JN","2JO":"2JN","3JO":"3JN"}.items():
        codes[source] = codes[standard]
    rows = []
    for line in raw.decode("utf-8").splitlines():
        code, chapter, verse, text = re.fullmatch(r"(\w{3}) (\d+):(\d+) (.+)", line).groups()
        rows.append((codes[code], int(chapter), int(verse), text))
    if len(rows) != 31021 or {row[0] for row in rows} != set(registry):
        raise ValueError("Unexpected export coverage")
    with destination.open("xb"):
        pass
    try:
        with sqlite3.connect(destination) as db:
            db.execute("CREATE TABLE edition (translation_id TEXT, source_id TEXT, attribution TEXT, provenance TEXT, license TEXT)")
            db.execute("INSERT INTO edition VALUES (?,?,?,?,?)",
                       (ID, "eBible.org/cmn-cu89t", "新標點和合本（繁體） · eBible.org", DETAILS, "Public Domain"))
            db.execute("CREATE TABLE verses (book_id TEXT, chapter INTEGER, verse INTEGER, text TEXT NOT NULL, "
                       "PRIMARY KEY(book_id, chapter, verse)) WITHOUT ROWID")
            db.executemany("INSERT INTO verses VALUES (?,?,?,?)", rows)
    except Exception:
        destination.unlink()
        raise


if __name__ == "__main__":
    build(Path(sys.argv[1]), Path(sys.argv[2]))
