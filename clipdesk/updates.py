"""Sürüm denetimi ve tek tıkla güncelleme.

- Denetim yalnızca GitHub'daki son sürümün numarasını ve dosya listesini okur; hiçbir veri gönderilmez.
- Güncelleme yalnız kullanıcı tıklayıp onaylayınca indirilir. Dosya adresi bu deponun sürüm sayfasıyla sınırlıdır,
  boyut sınırı vardır ve indirilen dosya aynı sürümdeki SHA256SUMS.txt ile doğrulanmadan açılmaz.
"""
from __future__ import annotations

import hashlib
import json
import re
import ssl
import sys
import urllib.request
from pathlib import Path
from typing import Dict, Tuple

MAX_RESPONSE = 512 * 1024
MAX_DOWNLOAD = 400 * 1024 * 1024


def _version_tuple(v: str):
    nums = re.findall(r"\d+", v.split("-")[0])
    return tuple(int(n) for n in nums[:3]) + (0,) * (3 - len(nums[:3]))


def is_newer(candidate: str, current: str) -> bool:
    return _version_tuple(candidate) > _version_tuple(current)


def _get(url: str, limit: int, accept: str = "application/octet-stream") -> bytes:
    req = urllib.request.Request(url, headers={"Accept": accept, "User-Agent": "ClipDesk"})
    with urllib.request.urlopen(req, timeout=30, context=ssl.create_default_context()) as resp:
        raw = resp.read(limit + 1)
    if len(raw) > limit:
        raise ValueError("Yanıt çok büyük")
    return raw


def release_info(repo: str) -> Dict:
    """{"version", "url", "assets": {ad: indirme_adresi}} — son sürüm. Ağ hatasında istisna."""
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", repo):
        raise ValueError("Geçersiz depo adı")
    raw = _get(f"https://api.github.com/repos/{repo}/releases/latest", MAX_RESPONSE, "application/vnd.github+json")
    data = json.loads(raw.decode("utf-8"))
    tag = str(data.get("tag_name", "")).lstrip("v")
    url = str(data.get("html_url", ""))
    if not url.startswith(f"https://github.com/{repo}/"):
        url = f"https://github.com/{repo}/releases/latest"
    prefix = f"https://github.com/{repo}/releases/download/"
    assets = {}
    for a in data.get("assets") or []:
        name, link = str(a.get("name", "")), str(a.get("browser_download_url", ""))
        if re.fullmatch(r"[\w.\-]+", name) and link.startswith(prefix):   # yalnız bu deponun sürüm dosyaları
            assets[name] = link
    return {"version": tag, "url": url, "assets": assets}


def installer_name(assets: Dict[str, str], platform: str = sys.platform) -> str:
    suffix = "-Windows-Kurulum.exe" if platform == "win32" else "-macOS.dmg" if platform == "darwin" else ""
    return next((n for n in assets if suffix and n.endswith(suffix)), "")


def parse_sums(text: str) -> Dict[str, str]:
    out = {}
    for line in text.splitlines():
        m = re.fullmatch(r"([0-9a-fA-F]{64})\s+\*?(\S+)", line.strip())
        if m:
            out[m.group(2)] = m.group(1).lower()
    return out


def download_installer(info: Dict, dest_dir: Path) -> Path:
    """Bu sistemin kurulum dosyasını indirir ve SHA256SUMS ile doğrular; doğrulanmazsa siler ve hata verir."""
    assets = info["assets"]
    name = installer_name(assets)
    if not name or "SHA256SUMS.txt" not in assets:
        raise ValueError("Bu sistem için kurulum dosyası bulunamadı")
    sums = parse_sums(_get(assets["SHA256SUMS.txt"], MAX_RESPONSE).decode("utf-8", "replace"))
    expected = sums.get(name)
    if not expected:
        raise ValueError("Doğrulama özeti bulunamadı")
    data = _get(assets[name], MAX_DOWNLOAD)
    if hashlib.sha256(data).hexdigest() != expected:
        raise ValueError("İndirilen dosya doğrulanamadı (özet tutmuyor); açılmadı")
    dest_dir.mkdir(parents=True, exist_ok=True)
    path = dest_dir / name
    with open(path, "wb") as fh:
        fh.write(data)
    return path


def latest_release(repo: str) -> Tuple[str, str]:
    """(sürüm, sayfa_adresi). Ağ hatasında istisna."""
    info = release_info(repo)
    return info["version"], info["url"]
