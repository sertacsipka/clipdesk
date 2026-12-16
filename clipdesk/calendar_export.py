"""Notları takvime aktarma: iCalendar (.ics; Outlook, Apple Takvim, Google içe aktarma) ve Google Takvim bağlantısı.

- Hatırlatıcısı olan not saatli etkinlik olur (30 dk) ve etkinliğe aynı anda çalan bir uyarı eklenir.
- Yalnız takvim tarihi olan not tüm gün etkinliği olur.
- Tekrarlayan hatırlatıcı (günlük/haftalık/aylık) takvimde de tekrar eder.
"""
from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone
from typing import Iterable, Optional, Tuple
from urllib.parse import urlencode

from .models import Note

EVENT_MINUTES = 30
_RRULE = {"daily": "FREQ=DAILY", "weekly": "FREQ=WEEKLY", "monthly": "FREQ=MONTHLY"}


def has_date(n: Note) -> bool:
    return bool(n.due_at or (n.remind_at and not n.reminded))


def _when(n: Note) -> Optional[Tuple[str, datetime, datetime]]:
    """("timed"|"allday", başlangıç, bitiş)."""
    if n.remind_at and not n.reminded:
        start = datetime.fromtimestamp(n.remind_at, tz=timezone.utc)
        return "timed", start, start + timedelta(minutes=EVENT_MINUTES)
    if n.due_at:
        d = datetime.fromtimestamp(n.due_at).date()
        start = datetime(d.year, d.month, d.day)
        return "allday", start, start + timedelta(days=1)
    return None


def _esc(text: str) -> str:
    return (text.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,")
            .replace("\r\n", "\n").replace("\n", "\\n"))


def _fold(line: str) -> str:
    """RFC 5545: satırlar 75 baytı geçmez; devam satırı boşlukla başlar (UTF-8 karakter bölünmez)."""
    out, cur = [], b""
    for ch in line:
        b = ch.encode("utf-8")
        if len(cur) + len(b) > (75 if not out else 74):
            out.append(cur.decode("utf-8"))
            cur = b""
        cur += b
    out.append(cur.decode("utf-8"))
    return "\r\n ".join(out)


def _title(n: Note) -> str:
    return (n.title or n.body.strip().split("\n", 1)[0][:80] or "ClipDesk notu").strip()


def _event(n: Note, stamp: str) -> list:
    w = _when(n)
    if w is None:
        return []
    kind, start, end = w
    lines = ["BEGIN:VEVENT", f"UID:clipdesk-note-{n.id}-{int(n.created_at)}@clipdesk", f"DTSTAMP:{stamp}",
             f"SUMMARY:{_esc(_title(n))}"]
    body = n.body.strip()
    extra = " ".join(x for x in (n.category, " ".join(n.tag_list())) if x)
    desc = "\n\n".join(x for x in (body, extra) if x)
    if desc:
        lines.append(f"DESCRIPTION:{_esc(desc[:4000])}")
    if kind == "timed":
        lines += [f"DTSTART:{start.strftime('%Y%m%dT%H%M%SZ')}", f"DTEND:{end.strftime('%Y%m%dT%H%M%SZ')}"]
        if n.repeat in _RRULE:
            lines.append(f"RRULE:{_RRULE[n.repeat]}")
        lines += ["BEGIN:VALARM", "ACTION:DISPLAY", f"DESCRIPTION:{_esc(_title(n))}", "TRIGGER:PT0M", "END:VALARM"]
    else:
        lines += [f"DTSTART;VALUE=DATE:{start.strftime('%Y%m%d')}", f"DTEND;VALUE=DATE:{end.strftime('%Y%m%d')}",
                  "TRANSP:TRANSPARENT"]
    lines.append("END:VEVENT")
    return lines


def to_ics(notes: Iterable[Note]) -> str:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//ClipDesk//Not tahtası//TR", "CALSCALE:GREGORIAN",
             "METHOD:PUBLISH", "X-WR-CALNAME:ClipDesk notları"]
    for n in notes:
        lines += _event(n, stamp)
    lines.append("END:VCALENDAR")
    return "\r\n".join(_fold(x) for x in lines) + "\r\n"


def google_url(n: Note) -> str:
    """Google Takvim'de doldurulmuş "yeni etkinlik" sayfası (kullanıcı kaydedene kadar hiçbir şey eklenmez)."""
    w = _when(n)
    if w is None:
        raise ValueError("Notun tarihi ya da hatırlatıcısı yok")
    kind, start, end = w
    if kind == "timed":
        dates = f"{start.strftime('%Y%m%dT%H%M%SZ')}/{end.strftime('%Y%m%dT%H%M%SZ')}"
    else:
        dates = f"{start.strftime('%Y%m%d')}/{end.strftime('%Y%m%d')}"
    params = {"action": "TEMPLATE", "text": _title(n)[:200], "dates": dates, "details": n.body.strip()[:1500]}
    if n.repeat in _RRULE:
        params["recur"] = f"RRULE:{_RRULE[n.repeat]}"
    return "https://calendar.google.com/calendar/render?" + urlencode(params)


def day_key(n: Note) -> Optional[str]:
    """Takvim görünümü için notun günü (YYYY-MM-DD): önce hatırlatıcı, yoksa takvim tarihi."""
    ts = n.remind_at if (n.remind_at and not n.reminded) else n.due_at
    return time.strftime("%Y-%m-%d", time.localtime(ts)) if ts else None
