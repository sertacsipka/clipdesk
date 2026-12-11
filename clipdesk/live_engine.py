"""Canlı yazım motoru (platformdan bağımsız, test edilebilir).

Klavye kancası her tuşu buraya iletir; motor yalnızca o an yazılan *son kelimeyi*
(en fazla 48 karakter) bellekte tutar. Kelime biter bitmez (boşluk/noktalama)
düzeltme ya da kısaltma açılımı gerekip gerekmediğine bakılır ve tampon silinir.
Hiçbir tuş diske, günlüğe ya da ağa yazılmaz.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Dict, List, Optional

from . import turkish

MAX_WORD = 48
MAX_LINE = 400       # öneri kartı için tutulan son satır (yalnız bellekte; Enter, tıklama ve odak değişince silinir)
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
        # Canlı yazım denetimi (3 katman: TDK kuralları, noktalama/boşluk, sistem sözlüğü)
        self.checker: Optional[Callable[[str], List[turkish.Issue]]] = None
        self.line = ""
        self.issues: List[turkish.Issue] = []
        self.ignored = set()

    def reset(self) -> None:
        self._buf = ""
        self.last = None
        self.line = ""
        self.issues = []

    @property
    def buffer_length(self) -> int:
        return len(self._buf)

    def backspace(self) -> None:
        self._buf = self._buf[:-1]
        self.line = self.line[:-1]
        self.last = None
        self.issues = [i for i in self.issues if i.end <= len(self.line)]

    def feed(self, ch: str) -> Optional[Replacement]:
        """Yazılan bir karakteri işler; gerekiyorsa yapılacak değişikliği döndürür."""
        if not ch:
            return None
        if ch == "\n":
            self.line, self.issues = "", []
        elif ch.isprintable():
            self.line = (self.line + ch)[-MAX_LINE:]
        if ch in DELIMITERS:
            word, self._buf = self._buf, ""
            if not word:
                self._check()
                return None
            rep = self._decide(word, ch)
            self.last = rep
            self._last_original = word + ch if rep else ""
            if rep:
                self.line = (self.line[:len(self.line) - rep.backspaces] + rep.text)[-MAX_LINE:]
            self._check()
            return rep
        if not ch.isprintable():
            self.reset()
            return None
        self._buf += ch
        if len(self._buf) > MAX_WORD:
            self._buf = ""        # çok uzun kelime: büyük olasılıkla bir kod/parola, izleme
        return None

    # ------------------------------------------------------------------ öneri kartı
    def _check(self) -> None:
        if self.checker is None or not self.line.strip():
            self.issues = []
            return
        found = []
        for i in self.checker(self.line):
            if i.start == 0 and i.message.startswith("Cümle büyük"):
                continue            # satırın gerçek başını bilmiyoruz (imleç ortadan başlamış olabilir)
            if self.line[i.start:i.end] in self.ignored or i.suggestion == self.line[i.start:i.end]:
                continue
            found.append(i)
        self.issues = found

    def ignore(self, issue: turkish.Issue) -> None:
        self.ignored.add(self.line[issue.start:issue.end])
        self.issues = [i for i in self.issues if i is not issue]

    def fix(self, issues: Optional[List[turkish.Issue]] = None, suggestion: Optional[str] = None) -> Optional[Replacement]:
        """Seçilen hataları (varsayılan: en sondaki) satırda düzeltir.

        İmleç satırın sonunda olduğundan, ilk hatanın başına kadar silinir ve düzeltilmiş kuyruk yeniden
        yazılır; pano kullanılmaz.
        """
        if issues is None:
            issues = self.issues[-1:]
        issues = sorted((i for i in issues if i.end <= len(self.line)), key=lambda i: i.start)
        if not issues:
            return None
        new = self.line
        for i in reversed(issues):
            text = suggestion if (suggestion is not None and len(issues) == 1) else i.suggestion
            new = new[:i.start] + text + new[i.end:]
        first = issues[0].start
        rep = Replacement(len(self.line) - first, new[first:])
        self.line = new[-MAX_LINE:]
        self._buf = ""
        self._check()
        return rep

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
