"""Unicode-safe text normalization and script-aware keyword matching.

Handles:
- NFKC normalization (full-width Latin/CJK characters, compatibility forms)
- Turkish dotted/dotless I/i/İ/ı folding
- Diacritic stripping for Latin scripts
- Arabic tashkeel stripping and alef/ta-marbuta/ya normalization
- Word-boundary matching for spaced scripts (Latin, Cyrillic, Greek, Arabic, Devanagari, etc.)
- Substring matching for spaceless/agglutinative scripts (Japanese, Chinese, Thai, Korean, Lao, Khmer, Burmese)
"""

from __future__ import annotations

import functools
import re
import unicodedata
from dataclasses import dataclass

_LATIN_REPLACEMENTS = str.maketrans(
    {
        "ı": "i",
        "ß": "ss",
        "ø": "o",
        "æ": "ae",
        "œ": "oe",
        "ł": "l",
        "đ": "d",
        "ð": "d",
        "þ": "th",
    }
)

_ARABIC_REPLACEMENTS = str.maketrans(
    {
        "أ": "ا",
        "إ": "ا",
        "آ": "ا",
        "ٱ": "ا",
        "ة": "ه",
        "ى": "ي",
        "ؤ": "و",
        "ئ": "ي",
        "ـ": "",  # tatweel
    }
)

_ASCII_PUNCT_TABLE = str.maketrans(
    {
        chr(i): " "
        for i in range(128)
        if unicodedata.category(chr(i))[0] in ("P", "S", "Z", "C")
    }
)

_ARABIC_TASHKEEL_RE = re.compile(r"[\u0610-\u061a\u064b-\u065f\u0670\u06d6-\u06ed]")
_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_SPACE_RE = re.compile(r"\s+")


def sanitize_untrusted_text(text: str | None, max_len: int = 1000) -> str:
    """Strip control characters and bound length for untrusted input."""
    if not text:
        return ""
    cleaned = _CONTROL_RE.sub("", str(text))
    cleaned = cleaned.replace("\r\n", "\n").replace("\r", "\n").strip()
    if len(cleaned) > max_len:
        cleaned = cleaned[:max_len].rstrip()
    return cleaned


def has_spaceless_script(text: str) -> bool:
    """Return True if text contains characters from scripts without word spaces (CJK, Thai, Korean, etc.)."""
    if text.isascii():
        return False
    for ch in text:
        cp = ord(ch)
        if (
            0x3040 <= cp <= 0x30FF  # Hiragana & Katakana
            or 0x3400 <= cp <= 0x4DBF  # CJK Extension A
            or 0x4E00 <= cp <= 0x9FFF  # CJK Unified Ideographs
            or 0xF900 <= cp <= 0xFAFF  # CJK Compatibility Ideographs
            or 0xAC00 <= cp <= 0xD7AF  # Hangul Syllables
            or 0x0E00 <= cp <= 0x0E7F  # Thai
            or 0x0E80 <= cp <= 0x0EFF  # Lao
            or 0x1000 <= cp <= 0x109F  # Myanmar
            or 0x1780 <= cp <= 0x17FF  # Khmer
        ):
            return True
    return False


def _turkish_safe_lower(text: str) -> str:
    """Lowercase while handling Turkish dotted capital İ and combining dot above."""
    # U+0130 (İ) lowers in Python to 'i\u0307'; replace before lowercasing.
    if not text.isascii():
        text = text.replace("\u0130", "i").replace("I\u0307", "i")
    return text.lower()


def _punct_to_spaces(text: str) -> str:
    """Replace punctuation, symbols, and separators with ASCII spaces while keeping letters, digits, and marks."""
    if text.isascii():
        return _SPACE_RE.sub(" ", text.translate(_ASCII_PUNCT_TABLE)).strip()
    out: list[str] = []
    for ch in text:
        cat = unicodedata.category(ch)
        if cat and cat[0] in ("P", "S", "Z", "C"):
            out.append(" ")
        else:
            out.append(ch)
    return _SPACE_RE.sub(" ", "".join(out)).strip()


def normalize_exact(text: str) -> str:
    """NFKC + Turkish-safe lowercase + Arabic normalization + punctuation-to-space."""
    if not text:
        return ""
    if text.isascii():
        return _SPACE_RE.sub(" ", text.lower().translate(_ASCII_PUNCT_TABLE)).strip()
    s = unicodedata.normalize("NFKC", text)
    s = _turkish_safe_lower(s)
    s = _ARABIC_TASHKEEL_RE.sub("", s).translate(_ARABIC_REPLACEMENTS)
    return _punct_to_spaces(s)


def _fold_exact(exact: str) -> str:
    """Apply Latin diacritic & Turkish ı/ğ/ş/ç/ö/ü folding to an already exact-normalized string."""
    if not exact:
        return ""
    if exact.isascii():
        return exact
    s = exact.translate(_LATIN_REPLACEMENTS)
    out: list[str] = []
    for ch in s:
        # Decompose Latin and Greek characters so accents/tonoi fold cleanly while
        # Devanagari/Thai/Arabic/Hangul stay intact.
        cp = ord(ch)
        if cp < 0x0400 or (0x1E00 <= cp <= 0x1FFF):
            decomposed = unicodedata.normalize("NFD", ch)
            for dch in decomposed:
                if unicodedata.category(dch) != "Mn":
                    out.append(dch)
        else:
            out.append(ch)
    return _SPACE_RE.sub(" ", "".join(out)).strip()


def normalize_fold(text: str) -> str:
    """Exact normalization plus Latin diacritic & Turkish ı/ğ/ş/ç/ö/ü folding."""
    return _fold_exact(normalize_exact(text))


@dataclass(frozen=True, slots=True)
class CompiledKeyword:
    """Pre-normalized keyword ready for O(1)/O(n) boundary matching without re-normalizing."""

    raw: str
    exact: str
    fold: str
    padded_exact: str
    padded_fold: str
    spaceless: bool
    single_token: bool
    first_token: str


def compile_keyword(keyword: str) -> CompiledKeyword | None:
    """Compile a keyword once for fast repeated matching."""
    if not keyword:
        return None
    exact = normalize_exact(keyword)
    if not exact:
        return None
    spaceless = has_spaceless_script(exact)
    if spaceless:
        return CompiledKeyword(
            raw=keyword,
            exact=exact,
            fold=exact,
            padded_exact=exact,
            padded_fold=exact,
            spaceless=True,
            single_token=False,
            first_token=exact[0],
        )
    fold = _fold_exact(exact)
    target = fold or exact
    single_token = " " not in target
    first_token = target if single_token else target.split(" ", 1)[0]
    return CompiledKeyword(
        raw=keyword,
        exact=exact,
        fold=fold,
        padded_exact=f" {exact} ",
        padded_fold=f" {fold} " if fold else "",
        spaceless=False,
        single_token=single_token,
        first_token=first_token,
    )


@functools.lru_cache(maxsize=8192)
def _compile_keyword_cached(keyword: str) -> CompiledKeyword | None:
    return compile_keyword(keyword)


class NormalizedText:
    """Pre-normalized pair (exact + folded) with token index for fast boundary matching."""

    __slots__ = (
        "raw",
        "exact",
        "fold",
        "padded_exact",
        "padded_fold",
        "fold_tokens",
        "exact_tokens",
        "has_spaceless",
        "exact_chars",
    )

    def __init__(self, text: str) -> None:
        self.raw = text or ""
        self.exact = normalize_exact(self.raw)
        self.fold = _fold_exact(self.exact)
        self.padded_exact = f" {self.exact} " if self.exact else ""
        self.padded_fold = f" {self.fold} " if self.fold else ""
        self.fold_tokens: frozenset[str] = frozenset(self.fold.split()) if self.fold else frozenset()
        self.exact_tokens: frozenset[str] = (
            self.fold_tokens
            if self.exact == self.fold
            else (frozenset(self.exact.split()) if self.exact else frozenset())
        )
        self.has_spaceless = has_spaceless_script(self.exact) if self.exact else False
        self.exact_chars: frozenset[str] = frozenset(self.exact) if self.has_spaceless else frozenset()

    def matches_compiled(self, kw: CompiledKeyword) -> bool:
        """Match a pre-compiled keyword without performing any normalization."""
        if not self.exact:
            return False
        if kw.spaceless:
            return self.has_spaceless and kw.exact in self.exact
        if kw.single_token:
            if kw.fold:
                return kw.fold in self.fold_tokens
            return kw.exact in self.exact_tokens
        if kw.fold:
            return kw.first_token in self.fold_tokens and kw.padded_fold in self.padded_fold
        return kw.padded_exact in self.padded_exact

    def matches_keyword(self, keyword: str) -> bool:
        """Match keyword with script-appropriate boundaries.

        Spaceless scripts (CJK, Japanese, Korean, Thai, etc.) use substring matching.
        Spaced scripts (Latin, Cyrillic, Arabic, Devanagari, Greek, etc.) require full word boundaries
        so 'bar' never matches 'barber', 'sub' never matches 'subway', and 'deli' never matches 'Delhi'.
        """
        if not self.exact or not keyword:
            return False
        ckw = _compile_keyword_cached(keyword)
        if ckw is None:
            return False
        return self.matches_compiled(ckw)
