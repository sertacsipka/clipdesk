"""Türkçe yazım yardımcısı.

- Türkçeye özgü büyük/küçük harf (i/İ, ı/I)
- Sık yapılan yazım yanlışları sözlüğü (TDK Yazım Kılavuzu'na göre)
- Soru eki "mi"nin ayrı yazılması, noktalama boşlukları, cümle başı büyük harf
- Canlı yazımda kelime düzeltme
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Dict, List, Optional

# ------------------------------------------------------------------ harf dönüşümü
_UP = str.maketrans({"i": "İ", "ı": "I"})
_LOW = str.maketrans({"I": "ı", "İ": "i"})


def tr_upper(s: str) -> str:
    return s.translate(_UP).upper()


def tr_lower(s: str) -> str:
    return s.translate(_LOW).lower()


def tr_capitalize(word: str) -> str:
    return tr_upper(word[:1]) + tr_lower(word[1:]) if word else word


_SMALL_WORDS = {"ve", "ile", "veya", "ya", "da", "de", "ki", "mi", "mı", "mu", "mü", "ama", "fakat", "ancak", "için"}
_WORD_RE = re.compile(r"[^\W\d_]+(?:['’][^\W\d_]+)?", re.UNICODE)


def title_case(text: str) -> str:
    """Her kelimenin ilk harfi büyük; bağlaçlar (ilk kelime değilse) küçük."""
    out, first = [], True
    pos = 0
    for m in _WORD_RE.finditer(text):
        out.append(text[pos:m.start()])
        w = m.group()
        base = tr_lower(w)
        if not first and base in _SMALL_WORDS:
            out.append(base)
        else:
            # kesme işaretinden sonraki ek küçük kalır: "ankara'da" -> "Ankara'da"
            out.append(tr_capitalize(w))
        first = False
        pos = m.end()
    out.append(text[pos:])
    return "".join(out)


def sentence_case(text: str) -> str:
    low = tr_lower(text)
    return re.sub(r"(^\s*|[.!?…]\s+|\n\s*)([^\W\d_])",
                  lambda m: m.group(1) + tr_upper(m.group(2)), low, flags=re.UNICODE)


_ASCII = str.maketrans("çğıöşüÇĞİÖŞÜâîûÂÎÛ", "cgiosuCGIOSUaiuAIU")


def ascii_fold(text: str) -> str:
    return text.translate(_ASCII)


def slugify(text: str) -> str:
    s = ascii_fold(tr_lower(text))
    s = re.sub(r"[^a-z0-9]+", "-", s)
    return s.strip("-")


# ------------------------------------------------------------------ yazım sözlüğü
# yanlış -> doğru (küçük harfle). Kaynak: TDK Yazım Kılavuzu, sık karıştırılan sözcükler.
MISSPELLINGS: Dict[str, str] = {
    "herkez": "herkes", "herkezin": "herkesin", "herkeze": "herkese", "herkezi": "herkesi",
    "yanlız": "yalnız", "yanlızca": "yalnızca", "yalnış": "yanlış", "yalnışlık": "yanlışlık",
    "yanlışlıkla": "yanlışlıkla", "malesef": "maalesef", "maalesf": "maalesef",
    "şuan": "şu an", "birşey": "bir şey", "hiçbirşey": "hiçbir şey", "herşey": "her şey",
    "herşeyi": "her şeyi", "herşeyin": "her şeyin", "birşeyler": "bir şeyler", "birçoğu": "birçoğu",
    "hiç bir": "hiçbir", "bir çok": "birçok", "herhangibir": "herhangi bir",
    "orjinal": "orijinal", "orjinali": "orijinali", "eşortman": "eşofman", "kiprik": "kirpik",
    "kirbit": "kibrit", "yada": "ya da", "veyahut": "veyahut", "laboratuar": "laboratuvar",
    "laboratuarı": "laboratuvarı", "entellektüel": "entelektüel", "sürpriz": "sürpriz",
    "süpriz": "sürpriz", "sürprizi": "sürprizi", "kiloğram": "kilogram", "egsoz": "egzoz",
    "egzos": "egzoz", "eksoz": "egzoz", "meyva": "meyve", "yaşantı": "yaşantı",
    "tesbit": "tespit", "tesbiti": "tespiti", "pantalon": "pantolon",
    "makina": "makine", "makinası": "makinesi", "kirli": "kirli", "tıraş": "tıraş",
    "traş": "tıraş", "fiyakalı": "fiyakalı", "yanyana": "yan yana", "karşın": "karşın",
    "ünvan": "unvan", "ünvanı": "unvanı", "cımbız": "cımbız", "kılavuz": "kılavuz",
    "klavuz": "kılavuz", "kilavuz": "kılavuz", "yalnızlık": "yalnızlık", "katılımcı": "katılımcı",
    "akşamüstü": "akşamüstü", "öğle yemeği": "öğle yemeği", "öğlen yemeği": "öğle yemeği",
    "döküman": "doküman", "dökümanı": "dokümanı", "dökümanlar": "dokümanlar",
    "acaba": "acaba", "acep": "acep", "aşşağı": "aşağı",
    "yukarı": "yukarı", "eşek arısı": "eşek arısı", "deyil": "değil",
    "diil": "değil", "diyil": "değil", 
    "tamamdır": "tamamdır", "kaçta": "kaçta", "yanlızlık": "yalnızlık", "spot": "spot",
    "rasgele": "rastgele", "rastgele": "rastgele", "kazanova": "kazanova", "metod": "metot",
    "metodu": "metodu", "kontür": "kontür", "proğram": "program", "proğramı": "programı",
    "eksper": "eksper", "ekspres": "ekspres", "ekspress": "ekspres", "sanki": "sanki",
    "haftasonu": "hafta sonu", "haftaiçi": "hafta içi", "ay başı": "ay başı",
    "birkaç": "birkaç", "bir kaç": "birkaç", "herbiri": "her biri", "hergün": "her gün",
    "herzaman": "her zaman", "hiçkimse": "hiç kimse", "birgün": "bir gün", "bugün": "bugün",
    "yarın": "yarın", "öbürgün": "öbür gün", 
    "yinede": "yine de", "gerçi": "gerçi", "halbuki": "hâlbuki", "sözkonusu": "söz konusu",
    "pekçok": "pek çok", "çoğu zaman": "çoğu zaman", 
    "eyvallah": "eyvallah", "inşallah": "inşallah", "inşaallah": "inşallah", "maşallah": "maşallah",
    "geçmiş olsun": "geçmiş olsun",
    "kolaylıkla": "kolaylıkla", "mümkünse": "mümkünse", "mümküm": "mümkün", "mükemmel": "mükemmel",
    "mükkemmel": "mükemmel", "muhattap": "muhatap", "muhattab": "muhatap", "muhatab": "muhatap",
    "sağol": "sağ ol", "sağolun": "sağ olun", "sağolsun": "sağ olsun", "hoşçakal": "hoşça kal",
    "hoşçakalın": "hoşça kalın", "kolaygelsin": "kolay gelsin", "afedersiniz": "affedersiniz",
    "afedersin": "affedersin", "yalnızca": "yalnızca", 
    "bilimum": "bilumum", "kaliteli": "kaliteli", "kalitesiz": "kalitesiz", "ahçı": "aşçı",
    "aşcı": "aşçı", "kibrit": "kibrit", "zatürre": "zatürre", "zatürree": "zatürre",
    "antreman": "antrenman", "antremanı": "antrenmanı", "antranman": "antrenman",
    "yönetmelik": "yönetmelik", "hakkaten": "hakikaten", "hakketen": "hakikaten",
    "hiç birşey": "hiçbir şey", "tabiki": "tabii ki", "tabi ki": "tabii ki", "tabiî ki": "tabii ki",
    "yalnızca": "yalnızca", "kısaca": "kısaca", "pardon": "pardon", "fasulye": "fasulye",
    "fasülye": "fasulye", "kuaför": "kuaför", "küaför": "kuaför", "şöför": "şoför",
    "şöförü": "şoförü", "kafein": "kafein", "eşşek": "eşek", "kırmızı": "kırmızı",
    "yeşili": "yeşili", "pörtakal": "portakal", "sandoviç": "sandviç", "sandiviç": "sandviç",
    "mersi": "mersi", "dinazor": "dinozor", "kafatası": "kafatası", "ilaç": "ilaç",
}
# Kendisiyle aynı olan (yanlışlıkla eklenmiş) girdileri ayıkla.
MISSPELLINGS = {k: v for k, v in MISSPELLINGS.items() if k != v}

_Q_PERSONAL = re.compile(
    r"^(?P<stem>[^\W\d_]{3,}?)(?P<q>m[ıiuü](?:yım|yim|yum|yüm|sınız|siniz|sunuz|sünüz|sın|sin|sun|sün|yız|yiz|yuz|yüz))$",
    re.UNICODE,
)
_Q_BARE = re.compile(
    r"^(?P<stem>[^\W\d_]*(?:dı|di|du|dü|tı|ti|tu|tü|yor|acak|ecek|mış|miş|muş|müş|var|yok))(?P<q>m[ıiuü])$",
    re.UNICODE,
)


def question_split(word: str) -> Optional[str]:
    """“geldimi” -> “geldi mi”, “gelecekmisin” -> “gelecek misin”. Emin değilse None."""
    low = tr_lower(word)
    m = _Q_PERSONAL.match(low) if len(low) >= 7 else None
    if not m:
        m = _Q_BARE.match(low) if len(low) >= 5 else None
    if not m:
        return None
    return f"{m.group('stem')} {m.group('q')}"


def _match_case(original: str, replacement: str) -> str:
    if original.isupper() and len(original) > 1:
        return tr_upper(replacement)
    if original[:1].isupper():
        return tr_upper(replacement[:1]) + replacement[1:]
    return replacement


def autocorrect_word(word: str) -> Optional[str]:
    """Tek kelimelik düzeltme önerisi (canlı yazım için). Emin değilse None."""
    if not word or len(word) > 40:
        return None
    key = tr_lower(word)
    fix = MISSPELLINGS.get(key)
    if fix:
        return _match_case(word, fix)
    return None


@dataclass
class Issue:
    start: int
    end: int
    message: str
    suggestion: str
    kind: str = "rule"          # rule (TDK yazım kuralı) | question (soru eki) | punct (noktalama/boşluk) | spell (sözlük)
    alternatives: tuple = ()

    @property
    def length(self) -> int:
        return self.end - self.start


_TOKEN = re.compile(r"[^\W\d_]+", re.UNICODE)


def _spell_candidate(word: str) -> bool:
    if len(word) < 3 or len(word) > 40:
        return False
    if word.isupper():          # kısaltmalar: TDK, NPSP
        return False
    if any(ch.isupper() for ch in word[1:]):   # iPhone, McDonald gibi karışık yazımlar
        return False
    return True


def check_text(text: str, use_system: bool = True) -> List[Issue]:
    """Yazım önerileri. use_system: işletim sisteminin Türkçe sözlüğüyle de denetle (cihaz üzerinde)."""
    issues: List[Issue] = []
    speller = None
    if use_system:
        from . import spell
        speller = spell.get_speller()
    # 1) İki kelimelik kalıplar (örn. "hiç bir", "bir kaç", "tabi ki")
    for wrong, right in MISSPELLINGS.items():
        if " " in wrong:
            for m in re.finditer(r"(?<![^\W\d_])" + re.escape(wrong) + r"(?![^\W\d_])", text, re.IGNORECASE):
                issues.append(Issue(m.start(), m.end(), f"“{right}” yazılmalı", _match_case(m.group(), right)))
    # 2) Tek kelimeler
    for m in _TOKEN.finditer(text):
        w = m.group()
        fix = autocorrect_word(w)
        if fix:
            issues.append(Issue(m.start(), m.end(), f"“{tr_lower(fix)}” yazılmalı", fix))
            continue
        q = question_split(w)
        if q:
            issues.append(Issue(m.start(), m.end(), "Soru eki “mi” ayrı yazılır", _match_case(w, q), "question"))
            continue
        if speller is not None and _spell_candidate(w):
            try:
                ok = speller.is_correct(w)
            except Exception:
                ok = True
            if not ok:
                try:
                    alts = tuple(speller.suggestions(w))
                except Exception:
                    alts = ()
                issues.append(Issue(m.start(), m.end(),
                                    "Sözlükte yok" + (f" — “{alts[0]}” mi?" if alts else ""),
                                    alts[0] if alts else w, "spell", alts))
    # 3) Noktalama ve boşluk
    for m in re.finditer(r"[ \t]{2,}", text):
        issues.append(Issue(m.start(), m.end(), "Fazla boşluk", " ", "punct"))
    # "kelime ,sonraki" → "kelime, sonraki" (önceki boşluk silinir, sonrasına boşluk eklenir: tek öneri)
    for m in re.finditer(r"[ \t]+([,;!?])(?=[^\s\d\"'”’)\]])", text):
        issues.append(Issue(m.start(), m.end(), "Noktalamadan önce boşluk olmaz, sonra bırakılır", m.group(1) + " ",
                            "punct"))
    for m in re.finditer(r"[ \t]+([,.;:!?])(?!\d)", text):
        issues.append(Issue(m.start(), m.end(), "Noktalama işaretinden önce boşluk olmaz", m.group(1), "punct"))
    for m in re.finditer(r"([,;!?])(?=[^\s\d\"'”’)\]])", text):
        issues.append(Issue(m.start(), m.end(), "Noktalama işaretinden sonra boşluk bırakılır", m.group(1) + " ",
                            "punct"))
    for m in re.finditer(r"(?:^|[.!?]\s+)([a-zçğıöşü])", text):
        s = m.start(1)
        issues.append(Issue(s, s + 1, "Cümle büyük harfle başlar", tr_upper(m.group(1))))
    # Çakışanları ayıkla (öncekini tut)
    issues.sort(key=lambda i: (i.start, -i.length))
    out: List[Issue] = []
    last_end = -1
    for i in issues:
        if i.start >= last_end:
            out.append(i)
            last_end = i.end
    return out


def fix_text(text: str, include_questions: bool = False) -> str:
    """Güvenli düzeltmeleri uygular. Soru eki önerileri varsayılan olarak uygulanmaz."""
    # Sözlük önerileri (kind="spell") kendiliğinden uygulanmaz: özel adları ve terimleri bozabilir.
    issues = [i for i in check_text(text, use_system=False) if include_questions or i.kind != "question"]
    for i in sorted(issues, key=lambda i: i.start, reverse=True):
        text = text[:i.start] + i.suggestion + text[i.end:]
    return text


_DAT_UNITS = {1: "e", 2: "ye", 3: "e", 4: "e", 5: "e", 6: "ya", 7: "ye", 8: "e", 9: "a"}
_DAT_TENS = {1: "a", 2: "ye", 3: "a", 4: "a", 5: "ye", 6: "a", 7: "e", 8: "e", 9: "a"}


def dative(n: int) -> str:
    """Sayının yönelme eki, kesme işaretiyle: 3 → "'e", 6 → "'ya", 10 → "'a", 100 → "'e"."""
    n = abs(int(n))
    if n == 0:
        return "'a"                    # sıfıra
    if n % 10:
        return "'" + _DAT_UNITS[n % 10]
    if n % 100:
        return "'" + _DAT_TENS[(n // 10) % 10]
    if n % 1000:
        return "'e"                    # yüze
    return "'e"                        # bine


def pano_dat(n: int) -> str:
    """'Pano 3'e', 'Pano 6'ya'."""
    return f"Pano {n}{dative(n)}"
