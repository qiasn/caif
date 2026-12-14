"""Question and answer reference diagnostics for P2 v0.5.1."""
from contextlib import closing
from functools import cached_property
import re
import sqlite3

from scripture_verification import REF_PUNCT, ScriptureVerification, normalizer

# Only report unknown book names in a citation-shaped, explicitly marked
# location or a standalone reference. Ordinary text like "Meeting 3:15" in
# a sentence is not evidence of an intended Bible citation.
ADDRESS = r"[0-9０-９]+[：:][0-9０-９]+(?:[-–—][0-9０-９]+)?"
UNKNOWN = re.compile(
    r"(?:(?<=\[)|(?<=【)|(?<=（)|(?<=\()|(?<=經文[:：])|^)"
    rf"[ \t]*(?P<reference>(?:[1-3] )?(?:[A-Z][a-z]+(?: [A-Z][a-z]+)*|[\u3400-\u9fff]{{2,12}}(?:書|記|福音))"
    rf"[ \t]*{ADDRESS})(?=[ \t]*(?:[\]】）)]|$))",
    re.MULTILINE,
)


class ScriptureContext(ScriptureVerification):
    @cached_property
    def aliases(self):
        return normalizer._load()[1]["aliases"]["aliases"]

    def verify(self, text):
        try:
            expression, display, books = self.catalog
            matches = list(expression.finditer(text))
            found = []
            for match in matches:
                item = self._reference(text, match, display, books)
                cleaned = self._clean(match[0])
                try:
                    ref = normalizer.normalize_reference(cleaned)
                except (normalizer.InvalidReference, normalizer.UnsupportedSyntax):
                    issue = self._structural_issue(cleaned, display, books)
                    if issue:
                        item.update(status="invalid", issue=issue, reference=issue["reference"])
                except normalizer.AmbiguousReference:
                    pass
                else:
                    item["context"] = self._context(ref, books, item)
                found.append((match.start(), item))

            for candidate in UNKNOWN.finditer(text):
                overlaps = [m for m in matches if m.start() < candidate.end() and m.end() > candidate.start()]
                if any(m.start() == candidate.start("reference") or
                       len(re.split(r"[0-9０-９]+[：:]", m[0], maxsplit=1)[0].strip()) > 1 for m in overlaps):
                    continue
                citation = candidate["reference"]
                title = re.split(r"[0-9０-９]+[：:]", citation, maxsplit=1)[0].strip()
                if any(normalizer._token(title, a["language"]) ==
                       normalizer._token(a["text"], a["language"]) for a in self.aliases):
                    continue
                # Common English prose/time expressions are only considered
                # in explicit brackets, not as an unmarked standalone line.
                marked = text[candidate.start()-1:candidate.start()] in ("[", "【", "（", "(", ":", "：")
                if not marked and title.isascii():
                    continue
                overlap_starts = {m.start() for m in overlaps}
                found = [entry for entry in found if entry[0] not in overlap_starts]
                found.append((candidate.start(), {"reference": citation, "status": "invalid",
                    "issue": {"kind": "invalid_book"}, "quotation_status": "not_quoted", "verses": []}))
        except (OSError, ValueError, KeyError, normalizer.ResourceConfigurationError):
            return [{"reference": "", "status": "unavailable", "quotation_status": "inconclusive", "verses": []}]

        deduplicated = {}
        for _, item in sorted(found, key=lambda entry: entry[0]):
            issue = item.get("issue", {})
            identity = (item["reference"], item["status"], issue.get("kind"))
            existing = deduplicated.setdefault(identity, item)
            statuses = existing.setdefault("quotation_statuses", [])
            status = item["quotation_status"]
            if status != "not_quoted" and status not in statuses:
                statuses.append(status)
        return list(deduplicated.values())

    @staticmethod
    def _clean(original):
        return re.sub(r"[ \t]*([:-])[ \t]*", r"\1", original.translate(REF_PUNCT))

    def _structural_issue(self, text, display, books):
        interpretations = set()
        for alias in self.aliases:
            name, language = alias["text"], alias["language"]
            if normalizer._token(text[:len(name)], language) != normalizer._token(name, language):
                continue
            for book in alias["book_ids"]:
                counts = books[book]["verse_counts"]
                try:
                    coords = normalizer._coordinates(text[len(name):], language != "en", len(counts) == 1)
                except normalizer.UnsupportedSyntax:
                    continue
                interpretations.add((book, *coords))
        if len(interpretations) != 1:
            return None
        book, cs, vs, ce, ve = interpretations.pop()
        counts = books[book]["verse_counts"]
        label = display.get(book, book)
        first = str(cs) if vs is None else f"{cs}:{vs}"
        last = str(ce) if ve is None else str(ve) if cs == ce else f"{ce}:{ve}"
        reference = f"{label} {first}" + (f"–{last}" if (cs, vs) != (ce, ve) else "")
        detail = {"book": label, "chapter_max": len(counts), "reference": reference}
        for chapter in (cs, ce):
            if chapter < 1 or chapter > len(counts):
                return dict(detail, kind="invalid_chapter", chapter=chapter)
        for chapter, verse in ((cs, vs), (ce, ve)):
            if verse is not None and not 1 <= verse <= counts[chapter - 1]:
                return dict(detail, kind="invalid_verse", chapter=chapter,
                            verse=verse, verse_max=counts[chapter - 1])
        if cs > ce or (vs is not None and cs == ce and vs > ve):
            return dict(detail, kind="reversed_range")
        return None

    def _context(self, ref, books, passage):
        book = ref["book"]
        counts = books[book]["verse_counts"]
        cs, vs = ref["chapter_start"], ref["verse_start"] or 1
        ce = ref["chapter_end"]
        ve = ref["verse_end"] or counts[ce - 1]
        neighbors = []
        if vs > 1:
            neighbors.append((cs, vs - 1))
        elif cs > 1:
            neighbors.append((cs - 1, counts[cs - 2]))
        if ve < counts[ce - 1]:
            neighbors.append((ce, ve + 1))
        elif ce < len(counts):
            neighbors.append((ce + 1, 1))
        try:
            with closing(sqlite3.connect(self.database.resolve().as_uri() + "?mode=ro", uri=True)) as db:
                db.row_factory = sqlite3.Row
                edition, = db.execute("SELECT * FROM edition").fetchall()
                verses = []
                for chapter, verse in neighbors:
                    row = db.execute("SELECT text FROM verses WHERE book_id=? AND chapter=? AND verse=?",
                                     (book, chapter, verse)).fetchone()
                    verses.append({"chapter": chapter, "verse": verse,
                                   "text": row["text"] if row and row["text"].strip() else None})
        except (OSError, ValueError, sqlite3.Error):
            return {"status": "unavailable", "verses": []}
        context = sorted(verses + passage["verses"], key=lambda v: (v["chapter"], v["verse"]))
        missing = passage["status"] == "missing" or any(v["text"] is None for v in verses)
        return {"status": "missing" if missing else "verified",
                "edition": dict(edition), "verses": context}
