"""Turn user input (pasted text, .txt or .pdf) into a list of verses ready for the chant renderer.

Pure Python: no torch, no model. Everything here is safe to import and unit-test anywhere.
"""
from __future__ import annotations

import io
import re
import unicodedata
from dataclasses import dataclass

# Unicode blocks of the Indic scripts the Vāgdhenu text front end understands (it transliterates
# all of them to Devanagari internally). Daṇḍa (U+0964) and double daṇḍa (U+0965) sit inside the
# Devanagari block.
_INDIC_BLOCKS = [
    (0x0900, 0x097F),  # Devanagari
    (0x0980, 0x09FF),  # Bengali
    (0x0A00, 0x0A7F),  # Gurmukhi
    (0x0A80, 0x0AFF),  # Gujarati
    (0x0B00, 0x0B7F),  # Oriya
    (0x0B80, 0x0BFF),  # Tamil
    (0x0C00, 0x0C7F),  # Telugu
    (0x0C80, 0x0CFF),  # Kannada
    (0x0D00, 0x0D7F),  # Malayalam
    (0x11300, 0x1137F),  # Grantha
]

DANDA = "।"
DOUBLE_DANDA = "॥"
_DIGITS = "0-9०-९೦-೯౦-౯"

# Longest common vṛtta (sragdharā) has 84 syllables; more than this is almost surely 2+ verses.
MAX_AKSHARAS_PER_VERSE = 100

SPLIT_AUTO = "auto"
SPLIT_LINES = "lines"
SPLIT_WHOLE = "whole"


@dataclass
class Verse:
    index: int
    text: str  # pādas separated by newlines (that is how the renderer splits a verse)

    @property
    def aksharas(self) -> int:
        return count_aksharas(self.text)


# ── character helpers ───────────────────────────────────────────────────────────────────────
def is_indic_char(c: str) -> bool:
    o = ord(c)
    return any(lo <= o <= hi for lo, hi in _INDIC_BLOCKS)


def is_indic_letter(c: str) -> bool:
    """An Indic letter or sign, but not a daṇḍa or a digit."""
    return is_indic_char(c) and c not in (DANDA, DOUBLE_DANDA) and not c.isdigit()


def indic_ratio(text: str) -> float:
    """Share of non-space characters that are Indic. Low values on a PDF usually mean the PDF
    uses a legacy (non-Unicode) font and its text layer is not real Devanagari."""
    chars = [c for c in text if not c.isspace()]
    if not chars:
        return 0.0
    return sum(is_indic_char(c) for c in chars) / len(chars)


def count_aksharas(s: str) -> int:
    """Approximate syllable count for Devanagari/Kannada (same rule the upstream limits use)."""
    n = 0
    for i, c in enumerate(s):
        o = ord(c)
        indep = (0x0905 <= o <= 0x0914) or (0x0C85 <= o <= 0x0C94)
        cons = (0x0915 <= o <= 0x0939) or (0x0C95 <= o <= 0x0CB9)
        if indep:
            n += 1
        elif cons:
            nxt = s[i + 1] if i + 1 < len(s) else ""
            if nxt not in ("्", "್"):
                n += 1
    return n


# ── reading files ───────────────────────────────────────────────────────────────────────────
def read_text_bytes(data: bytes) -> str:
    """Decode an uploaded text file: UTF-8 (with or without BOM), then UTF-16, then latin-1."""
    for enc in ("utf-8-sig", "utf-16"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("latin-1")


def pdf_page_count(data: bytes) -> int:
    from pypdf import PdfReader

    return len(PdfReader(io.BytesIO(data)).pages)


def read_pdf_bytes(data: bytes, first_page: int = 1, last_page: int | None = None) -> str:
    """Extract the text layer of a PDF (1-based, inclusive page range).

    Uses PyMuPDF (it keeps Indic conjuncts and vowel signs far better than pypdf, which often
    drops them), falling back to pypdf if PyMuPDF is missing. Scanned PDFs have no text layer and return an empty string: they
    need OCR first.
    """
    try:
        try:
            import pymupdf as fitz
        except ImportError:
            import fitz  # older PyMuPDF

        doc = fitz.open(stream=data, filetype="pdf")
        last = min(last_page or doc.page_count, doc.page_count)
        pages = [doc.load_page(i).get_text("text") for i in range(max(first_page, 1) - 1, last)]
        doc.close()
    except ImportError:
        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(data))
        last = min(last_page or len(reader.pages), len(reader.pages))
        pages = [(reader.pages[i].extract_text() or "") for i in range(max(first_page, 1) - 1, last)]
    return "\n".join(pages)


def fix_i_matra_order(text: str) -> str:
    """Repair the short-i sign (ि) that many PDFs emit in *visual* order, before its consonant
    cluster ("िक" instead of "कि", "िस्थ" instead of "स्थि"). A ि that does not follow a consonant
    is always invalid Unicode, so moving it after the next cluster is safe."""
    return re.sub(r"(?<![\u0915-\u0939\u0958-\u095F\u093C])\u093F((?:[\u0915-\u0939\u0958-\u095F]\u093C?\u094D)*"
                  r"[\u0915-\u0939\u0958-\u095F]\u093C?)", "\\1\u093F", text)


# ── normalisation ───────────────────────────────────────────────────────────────────────────
def normalize(text: str) -> str:
    """Canonicalise daṇḍas and strip verse numbers, keeping line structure.

    - NFC normalisation (PDF text often comes out decomposed).
    - '।।', '||' -> '॥';  a single '|' -> '।'.
    - Verse numbers such as '॥ १ ॥', '॥१.२३॥', '|| 12 ||', '॥ ६/१७॥' collapse to a single '॥'.
    - Zero-width joiners/non-joiners and soft hyphens are dropped.
    """
    t = unicodedata.normalize("NFC", text)
    t = t.replace("\r\n", "\n").replace("\r", "\n")
    t = re.sub(r"[\u00ad\u200b\u200c\u200d\ufeff\x00]", "", t)
    # A doubled vowel sign (e.g. "ाा", a PDF-extraction glitch around conjuncts) is never valid.
    t = re.sub(r"([\u093E-\u094C\u0962\u0963])\1+", r"\1", t)
    t = t.replace("।।", DOUBLE_DANDA).replace("||", DOUBLE_DANDA).replace("|", DANDA)
    num = rf"[{_DIGITS}]+(?:\s*[./:\-]\s*[{_DIGITS}]+)*"
    # ॥ 12 ॥  /  ॥१.२॥  -> ॥
    t = re.sub(rf"{DOUBLE_DANDA}\s*{num}\s*{DOUBLE_DANDA}", DOUBLE_DANDA, t)
    # ॥ 12  (number after a closing daṇḍa, no closing pair)
    t = re.sub(rf"([{DANDA}{DOUBLE_DANDA}])[ \t]*{num}(?=\s|$)", r"\1", t)
    # 12 ॥  (number right before a closing daṇḍa)
    t = re.sub(rf"(?:(?<=\s)|^){num}[ \t]*(?={DOUBLE_DANDA})", "", t, flags=re.M)
    t = re.sub(rf"{DOUBLE_DANDA}(?:\s*{DOUBLE_DANDA})+", DOUBLE_DANDA, t)
    t = re.sub(r"[ \t]+", " ", t)
    return t


def clean_line(line: str) -> str:
    """Keep only Indic text, daṇḍas, spaces and the avagraha-style marks the renderer copes with."""
    out = []
    for c in line:
        if is_indic_char(c) and not c.isdigit():
            out.append(c)
        elif c in " ':-":  # ':' is a common stand-in for visarga; prep_text fixes it
            out.append(c)
        else:
            out.append(" ")
    return re.sub(r"\s+", " ", "".join(out)).strip(" -")


def _indic_lines(block: str) -> list[str]:
    """Lines of a block that actually carry Indic letters (drops headers, page numbers, English)."""
    lines = []
    for raw in block.split("\n"):
        line = clean_line(raw)
        if sum(is_indic_letter(c) for c in line) >= 2:
            lines.append(line)
    return lines


def _as_padas(lines: list[str]) -> str:
    """One pāda per line: split lines further on single daṇḍas, drop stray marks."""
    padas = []
    for line in lines:
        for seg in line.replace(DOUBLE_DANDA, DANDA).split(DANDA):
            seg = seg.strip()
            if seg and any(is_indic_letter(c) for c in seg):
                padas.append(seg)
    if not padas:
        return ""
    # Put the daṇḍas back the traditional way: । after odd pādas, ॥ at the end.
    out = []
    for i, p in enumerate(padas):
        last = i == len(padas) - 1
        out.append(p + (f" {DOUBLE_DANDA}" if last else f" {DANDA}"))
    return "\n".join(out)


# ── segmentation ────────────────────────────────────────────────────────────────────────────
def split_verses(text: str, mode: str = SPLIT_AUTO) -> list[Verse]:
    """Split free text into verses.

    mode='auto'  : a verse ends at '॥'. If the text has no '॥' at all, blank lines separate verses.
    mode='lines' : every non-empty line is its own verse.
    mode='whole' : the whole text is one verse.
    """
    t = normalize(text)
    if mode == SPLIT_WHOLE:
        blocks = [t]
    elif mode == SPLIT_LINES:
        blocks = [ln for ln in t.split("\n") if ln.strip()]
    else:
        if DOUBLE_DANDA in t:
            blocks = t.split(DOUBLE_DANDA)
        else:
            blocks = re.split(r"\n\s*\n", t)

    verses = []
    for block in blocks:
        v = _as_padas(_indic_lines(block))
        if v:
            verses.append(Verse(index=len(verses) + 1, text=v))
    return verses
