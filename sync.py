"""Демка: забрати нові матчі зі Steam (fetch.js) і завантажити їхні демки.

python sync.py [CSGO-код ...]   — нові матчі за кодом автентифікації + явно вказані
"""
import bz2
import json
import subprocess
import sys
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = Path(sys.argv[sys.argv.index("--out") + 1]) if "--out" in sys.argv else Path.home() / ".local/share/demka/demos"
OUT.mkdir(parents=True, exist_ok=True)


def fetch(codes):
    r = subprocess.run(["node", str(HERE / "steam/fetch.js"), *codes], capture_output=True, text=True, timeout=180)
    if r.stderr.strip():
        print(r.stderr.strip(), file=sys.stderr)
    try:
        return json.loads(r.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        return []


def download(m):
    dst = OUT / f"match_{m['matchid']}.dem"
    if dst.exists():
        return dst
    tmp = dst.with_suffix(".part")
    req = urllib.request.Request(m["url"], headers={"User-Agent": "demka"})
    dec = bz2.BZ2Decompressor()
    with urllib.request.urlopen(req, timeout=60) as r, open(tmp, "wb") as f:
        while chunk := r.read(1 << 20):
            f.write(dec.decompress(chunk))
    tmp.rename(dst)
    import os
    os.utime(dst, (m["time"], m["time"]))  # дата файлу = дата матчу
    return dst


def main():
    codes = [a for a in sys.argv[1:] if a.startswith("CSGO-")]
    got = []
    for m in fetch(codes):
        if not m.get("url"):
            print("без демки (ще не готова або протухла):", m["code"], file=sys.stderr)
            continue
        try:
            f = download(m)
            print("✓", f.name, f"{f.stat().st_size / 1e6:.0f} МБ")
            got.append(f)
        except Exception as e:  # noqa: BLE001
            print("✗", m["code"], e, file=sys.stderr)
    return got


if __name__ == "__main__":
    main()
