"""Metin üzerinde çalışan araçlar (yerel; hiçbiri internete bağlanmaz)."""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from typing import Callable, List, Optional

from . import turkish as tr


@dataclass
class TextAction:
    id: str
    title: str
    func: Callable[[str], str]
    group: str = "Dönüştür"


def _join_lines(t: str) -> str:
    return re.sub(r"\s*\n\s*", " ", t).strip()


def _trim(t: str) -> str:
    lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in t.splitlines()]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def _unique_lines(t: str) -> str:
    seen, out = set(), []
    for ln in t.splitlines():
        if ln not in seen:
            seen.add(ln)
            out.append(ln)
    return "\n".join(out)


def _sort_lines(t: str) -> str:
    return "\n".join(sorted(t.splitlines(), key=lambda s: tr.ascii_fold(tr.tr_lower(s))))


_URL = re.compile(r"(?:https?://|www\.)[^\s<>\"']+", re.I)
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_PHONE = re.compile(r"(?:\+?90[\s-]?)?\(?0?5\d{2}\)?[\s-]?\d{3}[\s-]?\d{2}[\s-]?\d{2}")
_NUMBER = re.compile(r"-?\d+(?:[.,]\d+)*")


def _extract(pattern):
    return lambda t: "\n".join(dict.fromkeys(m.group().rstrip(".,;)") for m in pattern.finditer(t)))


def _strip_formatting(t: str) -> str:
    # akıllı tırnak ve görünmez karakterleri sadeleştir
    t = t.replace(" ", " ").replace("​", "").replace("﻿", "")
    return t.translate(str.maketrans({"“": '"', "”": '"', "‘": "'", "’": "'"}))


ACTIONS: List[TextAction] = [
    TextAction("fix", "Yazımı düzelt", tr.fix_text, "Türkçe"),
    TextAction("upper", "BÜYÜK HARF", tr.tr_upper, "Türkçe"),
    TextAction("lower", "küçük harf", tr.tr_lower, "Türkçe"),
    TextAction("title", "Başlık Düzeni", tr.title_case, "Türkçe"),
    TextAction("sentence", "Cümle düzeni", tr.sentence_case, "Türkçe"),
    TextAction("ascii", "Türkçe harfleri kaldır", tr.ascii_fold, "Türkçe"),
    TextAction("slug", "bağlantı-adı-yap", tr.slugify, "Türkçe"),
    TextAction("trim", "Boşlukları temizle", _trim),
    TextAction("join", "Satırları birleştir", _join_lines),
    TextAction("plain", "Düz metne çevir", _strip_formatting),
    TextAction("unique", "Tekrarlayan satırları sil", _unique_lines),
    TextAction("sort", "Satırları sırala", _sort_lines),
    TextAction("urls", "Bağlantıları ayıkla", _extract(_URL), "Ayıkla"),
    TextAction("emails", "E-postaları ayıkla", _extract(_EMAIL), "Ayıkla"),
    TextAction("phones", "Telefonları ayıkla", _extract(_PHONE), "Ayıkla"),
    TextAction("numbers", "Sayıları ayıkla", _extract(_NUMBER), "Ayıkla"),
]

ACTIONS_BY_ID = {a.id: a for a in ACTIONS}


def expand_placeholders(text: str, clipboard_text: str = "") -> str:
    """Hazır metinlerdeki {tarih}, {saat}, {gün}, {pano} yer tutucularını doldurur."""
    now = datetime.now()
    days = ["Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar"]
    values = {
        "{tarih}": now.strftime("%d.%m.%Y"),
        "{saat}": now.strftime("%H:%M"),
        "{gün}": days[now.weekday()],
        "{yıl}": str(now.year),
        "{pano}": clipboard_text,
    }
    for k, v in values.items():
        text = text.replace(k, v)
    return text


# ---------------------------------------------------------------- doldurmalı alanlar
_FIELD = re.compile(r"\{\?([^{}\n]{1,40})\}")


def find_fields(text: str) -> List[str]:
    """“Sayın {?Ad},” gibi metinlerdeki doldurulacak alan adları (sırayla, tekrarsız)."""
    return list(dict.fromkeys(m.group(1).strip() for m in _FIELD.finditer(text)))


def fill_fields(text: str, values: dict) -> str:
    return _FIELD.sub(lambda m: values.get(m.group(1).strip(), ""), text)


# ---------------------------------------------------------------- tekrarlayan hatırlatıcı
REPEATS = {"": "Tekrarlama", "daily": "Her gün", "weekly": "Her hafta", "monthly": "Her ay"}


def next_occurrence(ts: float, repeat: str, now: float) -> float:
    """Bir sonraki hatırlatma zamanı (now'dan sonraki ilk tekrar)."""
    import calendar
    if repeat not in ("daily", "weekly", "monthly"):
        return 0.0
    current = datetime.fromtimestamp(ts)
    while current.timestamp() <= now:
        if repeat == "daily":
            current = current.fromtimestamp(current.timestamp() + 86400)
        elif repeat == "weekly":
            current = current.fromtimestamp(current.timestamp() + 7 * 86400)
        else:
            y, m = (current.year + 1, 1) if current.month == 12 else (current.year, current.month + 1)
            day = min(current.day, calendar.monthrange(y, m)[1])
            current = current.replace(year=y, month=m, day=day)
    return current.timestamp()


# ---------------------------------------------------------------- bağlantı arıtma
_TRACKING_PARAMS = {
    "fbclid", "gclid", "dclid", "gbraid", "wbraid", "msclkid", "yclid", "twclid", "ttclid", "igshid", "igsh",
    "mc_cid", "mc_eid", "_hsenc", "_hsmi", "hsctatracking", "mkt_tok", "oly_anon_id", "oly_enc_id", "vero_id",
    "rb_clickid", "s_cid", "ref_src", "ref_url", "spm", "scm", "trk", "trkcampaign", "srsltid",
}
_YOUTUBE_SI = re.compile(r"(^|\.)(youtube\.com|youtu\.be)$")


def clean_url(text: str) -> Optional[str]:
    """Tek bir bağlantıdan izleme parametrelerini (utm_*, fbclid, gclid…) çıkarır; değişmezse None."""
    from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
    t = text.strip()
    if not t or len(t) > 4000 or any(ch.isspace() for ch in t) or not re.match(r"^https?://", t, re.I):
        return None
    parts = urlsplit(t)
    if not parts.query:
        return None
    host = (parts.hostname or "").lower()
    params = parse_qsl(parts.query, keep_blank_values=True)
    kept = [(k, v) for k, v in params
            if not k.lower().startswith("utm_") and k.lower() not in _TRACKING_PARAMS
            and not (k == "si" and _YOUTUBE_SI.search(host))]
    if len(kept) == len(params):
        return None
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(kept, doseq=True), parts.fragment))


# ---------------------------------------------------------------- hazır metin aktarımı
SNIPPET_EXPORT_VERSION = 1
MAX_IMPORT_ITEMS = 2000
MAX_SNIPPET_TEXT = 200_000


def snippets_to_json(snippets) -> str:
    import json
    items = []
    for s in snippets:
        it = {"title": s.title, "text": s.text, "abbreviation": s.abbreviation, "folder": s.folder}
        if getattr(s, "html", ""):
            it["html"] = s.html          # biçim (ham Office biçimleri dışa aktarılmaz)
        items.append(it)
    return json.dumps({"clipdesk_snippets": SNIPPET_EXPORT_VERSION, "items": items}, ensure_ascii=False, indent=2)


def snippets_from_json(raw: str):
    """Doğrulanmış (title, text, abbreviation, folder) sözlükleri döndürür; geçersiz girdide ValueError."""
    import json
    if len(raw) > 50 * 1024 * 1024:
        raise ValueError("Dosya çok büyük")
    data = json.loads(raw)
    if not isinstance(data, dict) or not isinstance(data.get("items"), list):
        raise ValueError("Bu bir ClipDesk hazır metin dosyası değil")
    out = []
    for it in data["items"][:MAX_IMPORT_ITEMS]:
        if not isinstance(it, dict):
            continue
        vals = {k: it.get(k, "") for k in ("title", "text", "abbreviation", "folder")}
        if not all(isinstance(v, str) for v in vals.values()) or not vals["text"].strip():
            continue
        vals["title"] = vals["title"][:120]
        vals["folder"] = vals["folder"][:60]
        vals["text"] = vals["text"][:MAX_SNIPPET_TEXT]
        if vals["abbreviation"] and not re.match(r"^[^\s.,;:!?)\]}\"']{2,24}$", vals["abbreviation"]):
            vals["abbreviation"] = ""
        html = it.get("html", "")
        if isinstance(html, str) and html.strip() and len(html) <= 10 * 1024 * 1024:
            from .security import sanitize_html
            vals["html"] = sanitize_html(html)
        out.append(vals)
    return out
