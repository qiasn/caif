"""Deterministic Scripture lookup over the CAIF address profile and a local edition."""
from contextlib import closing
from functools import cached_property
import importlib.util
import json
from pathlib import Path
import re
import sqlite3
import unicodedata

CAPABILITY = Path(__file__).resolve().parents[2] / "capabilities/bible-reference-normalization"
SPEC = importlib.util.spec_from_file_location(
    "bai_reference_normalizer", CAPABILITY / "bible_reference_normalization.py"
)
normalizer = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(normalizer)

NUM = r"[0-9０-９一二三四五六七八九十百零]+"
DASH = r"[-－–—]"
COLON = "[:：]"
COORDINATES = (
    rf"{NUM}[ \t]*{COLON}[ \t]*{NUM}(?:[ \t]*{DASH}[ \t]*{NUM}(?:{COLON}{NUM})?)?"
    rf"|{NUM}章(?:{NUM}(?:{DASH}{NUM})?[節节])?"
    rf"|chapter[ \t]+[0-9]+(?:[ \t]+verses?[ \t]+[0-9]+(?:{DASH}[0-9]+)?)?"
)
QUOTES = r'(?:「([^」\n]+)」|『([^』\n]+)』|“([^”\n]+)”|"([^"\n]+)")'
AFTER = re.compile(r"^\s*(?:[說说]道?|記載|寫道|原文|經文)?\s*[:：]?\s*" + QUOTES)
BEFORE = re.compile(QUOTES + r"\s*[（(：:]?\s*$")
PARAPHRASE = re.compile(r"^\s*[:：，,]?\s*(?:意譯|大意|轉述|意思是|概述)(?:[：:]|\b)?")
REF_PUNCT = str.maketrans("０１２３４５６７８９：－–—", "0123456789:---")


def wording(text):
    """Ignore punctuation and layout, with no character or translation substitution."""
    return "".join(c for c in unicodedata.normalize("NFC", text)
                   if not c.isspace() and not unicodedata.category(c).startswith("P"))


def quotation(text, match):
    # Only direct adjacency within the same line links quoted words to a citation.
    after = text[match.end():].split("\n", 1)[0]
    before = text[:match.start()].rsplit("\n", 1)[-1]
    if PARAPHRASE.match(after):
        return "paraphrase", None
    candidates = [q for q in (AFTER.match(after), BEFORE.search(before)) if q]
    if len(candidates) == 1:
        return "quoted", next(g for g in candidates[0].groups() if g is not None)
    return ("inconclusive" if candidates else "not_quoted"), None


def quotation_status(kind, quote, verses, complete):
    if kind != "quoted":
        return kind
    if not complete:
        return "inconclusive"
    quoted = wording(quote)
    expected = wording("".join(row["text"] for row in verses))
    if not quoted or not expected:
        return "inconclusive"
    if quoted == expected:
        return "exact"
    return "partial" if len(quoted) >= 4 and quoted in expected else "mismatch"


class ScriptureVerification:
    def __init__(self, database):
        self.database = Path(database)

    @cached_property
    def catalog(self):
        path = CAPABILITY / "resources"
        aliases = json.loads((path / "book-aliases.json").read_text())["aliases"]
        display = {}
        names = []
        for alias in aliases:
            name = alias["text"]
            names.append(name)
            if alias["language"] == "zh-Hant" and len(alias["book_ids"]) == 1:
                display.setdefault(alias["book_ids"][0], name)
        english = [re.escape(n) for n in sorted(set(names), key=lambda n: (-len(n), n)) if n.isascii()]
        chinese = [re.escape(n) for n in sorted(set(names), key=lambda n: (-len(n), n)) if not n.isascii()]
        # Latin book names need a word boundary; Han abbreviations often adjoin prose.
        shorthand = r"(?:約|约)[一二三四五六七八九十百零]+[0-9]+"
        expression = re.compile(
            r"(?:" + shorthand + r"|(?:(?<![A-Za-z0-9_])(?:" + "|".join(english) + r")(?=[ \t])|(?:"
            + "|".join(chinese) + rf"))[ \t]*(?:{COORDINATES}))(?![0-9０-９A-Za-z]|{DASH}|{COLON}[0-9０-９]|[,，]\s*[0-9０-９])",
            re.IGNORECASE,
        )
        profiles = json.loads((path / "canon-profiles.json").read_text())
        structure = json.loads((path / "bible-structure.json").read_text())
        books = structure["profiles"][profiles["default_profile"]]["books"]
        return expression, display, books

    def verify(self, text):
        try:
            expression, display, books = self.catalog
            return [self._reference(text, m, display, books) for m in expression.finditer(text)]
        except (OSError, ValueError, KeyError, normalizer.ResourceConfigurationError):
            return [{"reference": "", "status": "unavailable", "quotation_status": "inconclusive", "verses": []}]

    def _reference(self, text, match, display, books):
        original = match[0]
        kind, quote = quotation(text, match)
        result = {"reference": original, "status": "unresolved", "quotation_status":
                  "inconclusive" if kind == "quoted" else kind, "verses": []}
        cleaned = re.sub(r"[ \t]*([:-])[ \t]*", r"\1", original.translate(REF_PUNCT))
        try:
            ref = normalizer.normalize_reference(cleaned)
        except normalizer.InvalidReference:
            return dict(result, status="invalid")
        except (normalizer.UnsupportedSyntax, normalizer.AmbiguousReference):
            return result
        book = ref["book"]
        cs, vs, ce, ve = (ref[k] for k in ("chapter_start", "verse_start", "chapter_end", "verse_end"))
        first = str(cs) if vs is None else f"{cs}:{vs}"
        last = str(ce) if ve is None else str(ve) if ce == cs else f"{ce}:{ve}"
        result["reference"] = f"{display.get(book, book)} {first}" + (f"–{last}" if (cs, vs) != (ce, ve) else "")
        counts = books[book]["verse_counts"]
        lo, hi = (cs, vs or 1), (ce, ve or counts[ce - 1])
        expected = {(ch, v) for ch in range(cs, ce+1)
                    for v in range(lo[1] if ch == cs else 1, (hi[1] if ch == ce else counts[ch-1])+1)}
        try:
            with closing(sqlite3.connect(self.database.resolve().as_uri() + "?mode=ro", uri=True)) as db:
                db.row_factory = sqlite3.Row
                edition, = db.execute("SELECT * FROM edition").fetchall()
                verses = [dict(row) for row in db.execute(
                    "SELECT chapter, verse, text FROM verses WHERE book_id=? "
                    "AND (chapter, verse) >= (?, ?) AND (chapter, verse) <= (?, ?) ORDER BY chapter, verse",
                    (book, *lo, *hi),
                )]
        except (sqlite3.Error, OSError, ValueError):
            return dict(result, status="unavailable")
        complete = expected <= {(row["chapter"], row["verse"]) for row in verses if row["text"].strip()}
        return dict(result, edition=dict(edition), verses=verses, status="verified" if complete else "missing",
                    quotation_status=quotation_status(kind, quote, verses, complete))
