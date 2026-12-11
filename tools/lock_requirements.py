"""requirements.txt'deki sabit sürümler için PyPI'dan tüm dağıtım dosyalarının SHA-256 özetlerini alır
ve requirements.lock üretir. Bağımlılıkların da listede olduğunu denetler."""
import json
import re
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LINE = re.compile(r"^([A-Za-z0-9_.-]+)==([^;\s]+)\s*(?:;\s*(.+))?$")


def norm(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def fetch(name, version):
    with urllib.request.urlopen(f"https://pypi.org/pypi/{name}/{version}/json", timeout=30) as r:
        return json.load(r)


def main():
    pins, out = [], ["# Bu dosya tools/lock_requirements.py ile üretildi; elle değiştirmeyin.", ""]
    for raw in (ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines():
        raw = raw.strip()
        if not raw or raw.startswith("#"):
            continue
        m = LINE.match(raw)
        if not m:
            sys.exit(f"Anlaşılmayan satır: {raw}")
        pins.append(m.groups())
    names = {norm(n) for n, _, _ in pins}
    missing = set()
    for name, version, marker in pins:
        data = fetch(name, version)
        hashes = sorted({u["digests"]["sha256"] for u in data["urls"]})
        if not hashes:
            sys.exit(f"{name}=={version} için dosya yok")
        for dep in data["info"].get("requires_dist") or []:
            if "extra ==" in dep:
                continue
            dn = norm(re.split(r"[\s;<>=!~\[(]", dep, 1)[0])
            if dn not in names:
                missing.add(f"{dn}  (<- {name}): {dep}")
        head = f"{name}=={version}" + (f" ; {marker}" if marker else "")
        out.append(head + " \\")
        out.extend(f"    --hash=sha256:{h}" + (" \\" if i < len(hashes) - 1 else "") for i, h in enumerate(hashes))
    if missing:
        print("UYARI: listede olmayan bağımlılıklar (koşullarına göre gerekmeyebilir):")
        print("\n".join(sorted(missing)))
    (ROOT / "requirements.lock").write_text("\n".join(out) + "\n", encoding="utf-8")
    print(f"requirements.lock: {len(pins)} paket")


if __name__ == "__main__":
    main()
