"""Canlı yazım motoru (platformdan bağımsız, test edilebilir).

Klavye kancası her tuşu buraya iletir; motor yalnızca o an yazılan *son kelimeyi*
(en fazla 48 karakter) bellekte tutar. Kelime biter bitmez (boşluk/noktalama)
düzeltme ya da kısaltma açılımı gerekip gerekmediğine bakılır ve tampon silinir.
Hiçbir tuş diske, günlüğe ya da ağa yazılmaz.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Dict, Optional

from . import turkish

MAX_WORD = 48
DELIMITERS = set(" \t\n.,;:!?)]}\"'")


@dataclass
class Replacement:
    backspaces: int      # silinecek karakter sayısı (kelime + ayraç)
    text: str            # yerine yazılacak metin (ayraç dahil)


class LiveEngine:
    def __init__(self, autocorrect: bool = True, expand: bool = True,
                 snippet_lookup: Optional[Callable[[str], Optional[str]]] = None):
        self.autocorrect = autocorrect
        self.expand = expand
        self.snippet_lookup = snippet_lookup
        self._buf = ""
        self.last: Optional[Replacement] = None
        self._last_original = ""

    def reset(self) -> None:
        self._buf = ""
        self.last = None

    @property
    def buffer_length(self) -> int:
        return len(self._buf)

    def backspace(self) -> None:
        self._buf = self._buf[:-1]
        self.last = None

    def feed(self, ch: str) -> Optional[Replacement]:
        """Yazılan bir karakteri işler; gerekiyorsa yapılacak değişikliği döndürür."""
        if not ch:
            return None
        if ch in DELIMITERS:
            word, self._buf = self._buf, ""
            if not word:
                return None
            rep = self._decide(word, ch)
            self.last = rep
            self._last_original = word + ch if rep else ""
            return rep
        if not ch.isprintable():
            self.reset()
            return None
        self._buf += ch
        if len(self._buf) > MAX_WORD:
            self._buf = ""        # çok uzun kelime: büyük olasılıkla bir kod/parola, izleme
        return None

    def _decide(self, word: str, delimiter: str) -> Optional[Replacement]:
        if self.expand and self.snippet_lookup and len(word) >= 2:
            expansion = self.snippet_lookup(word)
            if expansion is not None:
                # kısaltma açılımında ayraç olarak yazılan boşluk korunmaz (imza vb. çok satırlı olabilir)
                tail = "" if delimiter == " " else delimiter
                return Replacement(len(word) + 1, expansion + tail)
        if self.autocorrect:
            fix = turkish.autocorrect_word(word)
            if fix and fix != word:
                return Replacement(len(word) + 1, fix + delimiter)
        return None


def build_snippet_index(snippets) -> Dict[str, str]:
    return {s.abbreviation: s.text for s in snippets if s.abbreviation and len(s.abbreviation) >= 2}
