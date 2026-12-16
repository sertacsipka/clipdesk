from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Dict, List, Optional

KIND_TEXT = "text"
KIND_HTML = "html"
KIND_IMAGE = "image"
KIND_FILES = "files"


@dataclass
class ClipContent:
    """Panodan bağımsız içerik: metin, zengin metin, görsel ya da dosya listesi."""
    kind: str = KIND_TEXT
    text: str = ""
    html: str = ""
    image_path: str = ""          # images/ klasöründeki PNG dosyasının adı
    files: List[str] = field(default_factory=list)
    # Uygulamaya özgü ham pano biçimleri (RTF, Excel Biff12/XML Spreadsheet, Word…): ad -> bayt.
    # Yapıştırırken birebir geri basılır; "düz yapıştır"da kullanılmaz.
    formats: Dict[str, bytes] = field(default_factory=dict)

    def is_empty(self) -> bool:
        return not (self.text or self.html or self.image_path or self.files)

    def preview(self, limit: int = 160) -> str:
        if self.kind == KIND_IMAGE:
            return "Görsel"
        if self.kind == KIND_FILES:
            names = [f.replace("\\", "/").rsplit("/", 1)[-1] for f in self.files]
            return ", ".join(names)[:limit]
        t = " ".join(self.text.split())
        return t[:limit] + ("…" if len(t) > limit else "")


@dataclass
class Slot:
    number: int
    content: ClipContent = field(default_factory=ClipContent)
    label: str = ""
    updated_at: float = 0.0
    pinned: bool = False          # sabit pano: kısayolla/panodan üzerine yazılmaz
    can_undo: bool = False        # önceki içerik geri alınabilir
    hotkey: int = 0               # 1-9: bu panonun kısayol rakamı (0 = kısayol yok)


def normalize_tags(text: str) -> List[str]:
    """"İş, #acil bağış" → ["#iş", "#acil", "#bağış"]; tekrarsız, sırayı korur."""
    out = []
    for t in (text or "").replace(",", " ").split():
        t = "#" + t.strip("#").strip()
        if len(t) > 1 and t.casefold() not in (x.casefold() for x in out):
            out.append(t[:32])
    return out[:20]


@dataclass
class Snippet:
    id: Optional[int]
    title: str = ""
    text: str = ""
    abbreviation: str = ""        # örn. ";imza" — canlı yazımda boşluk ile açılır
    tags: str = ""                # "#imza #bağış" — sol listede süzmek için (eski "klasör" alanının yerine)
    sort_order: int = 0
    html: str = ""                # biçimli metin (boşsa düz metin)
    formats: Dict[str, bytes] = field(default_factory=dict)   # panodan alınmış ham biçimler

    def tag_list(self) -> List[str]:
        return normalize_tags(self.tags)
    updated_at: float = field(default_factory=time.time)


NOTE_COLORS = {
    "sun": ("#FFF4C2", "#5C4A00"),
    "peach": ("#FFE0CC", "#6B2E00"),
    "rose": ("#FFD9E3", "#6B0F2E"),
    "lilac": ("#E6DEFF", "#2E1F6B"),
    "sky": ("#D6ECFF", "#0B3A66"),
    "mint": ("#D4F5E4", "#0B5130"),
    "slate": ("#E4E7EC", "#252B36"),
    "lime": ("#E9F5C9", "#3A5200"),
}
NOTE_COLOR_NAMES = {"sun": "Sarı", "peach": "Şeftali", "rose": "Pembe", "lilac": "Lila", "sky": "Mavi",
                    "mint": "Nane", "slate": "Gri", "lime": "Fıstık"}
PRIORITIES = {0: "Düşük", 1: "Normal", 2: "Yüksek", 3: "Kritik"}
PRIORITY_COLORS = {0: "#8A94A6", 1: "#4C6FFF", 2: "#F08C00", 3: "#E03131"}
DEFAULT_COLUMNS = [("Yapılacaklar", "#4C6FFF", False), ("Devam Edenler", "#F08C00", False),
                   ("Acil", "#E03131", False), ("Tamamlandı", "#2F9E44", True)]


@dataclass
class NoteColumn:
    id: Optional[int]
    title: str = ""
    color: str = "#4C6FFF"
    wip_limit: int = 0            # 0 = sınırsız
    sort_order: int = 0
    is_done: bool = False         # bu sütundaki kartlar tamamlanmış sayılır (üstü çizili, soluk)


@dataclass
class Note:
    id: Optional[int]
    title: str = ""
    body: str = ""                # düz metin
    color: str = "sun"
    x: int = -1
    y: int = -1
    w: int = 300
    h: int = 300
    on_top: bool = False
    is_open: bool = False
    remind_at: float = 0.0        # 0 = hatırlatma yok
    reminded: bool = False
    repeat: str = ""              # "" | daily | weekly | monthly
    archived: bool = False
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)
    column_id: int = 0            # Kanban sütunu (0 = ilk sütun)
    sort_order: int = 0           # sütun içindeki sıra
    priority: int = 1             # 0 Düşük · 1 Normal · 2 Yüksek · 3 Kritik
    category: str = ""
    tags: str = ""                # "#iş #acil" biçiminde, boşlukla ayrılmış
    shaded: bool = False          # masaüstü notu tek satıra katlanmış
    due_at: float = 0.0           # takvimden seçilen tarih (0 = yok); alarmdan bağımsız

    def tag_list(self) -> List[str]:
        return [t if t.startswith("#") else "#" + t for t in self.tags.replace(",", " ").split() if t.strip("#")]
