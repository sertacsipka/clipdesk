"""İsteğe bağlı sürüm denetimi: yalnızca GitHub'daki son sürüm numarasını okur, hiçbir şey indirmez."""
from __future__ import annotations

import json
import re
import ssl
import urllib.request
from typing import Tuple

MAX_RESPONSE = 512 * 1024


def _version_tuple(v: str):
    nums = re.findall(r"\d+", v.split("-")[0])
    return tuple(int(n) for n in nums[:3]) + (0,) * (3 - len(nums[:3]))


def is_newer(candidate: str, current: str) -> bool:
    return _version_tuple(candidate) > _version_tuple(current)


def latest_release(repo: str) -> Tuple[str, str]:
    """(sürüm, sayfa_adresi). Ağ hatasında istisna."""
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", repo):
        raise ValueError("Geçersiz depo adı")
    req = urllib.request.Request(f"https://api.github.com/repos/{repo}/releases/latest",
                                 headers={"Accept": "application/vnd.github+json", "User-Agent": "ClipDesk"})
    with urllib.request.urlopen(req, timeout=10, context=ssl.create_default_context()) as resp:
        raw = resp.read(MAX_RESPONSE + 1)
    if len(raw) > MAX_RESPONSE:
        raise ValueError("Yanıt çok büyük")
    data = json.loads(raw.decode("utf-8"))
    tag = str(data.get("tag_name", "")).lstrip("v")
    url = str(data.get("html_url", ""))
    if not url.startswith(f"https://github.com/{repo}/"):
        url = f"https://github.com/{repo}/releases/latest"
    return tag, url
