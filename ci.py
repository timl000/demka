"""Демка в хмарі (GitHub Actions): нові матчі → демки → site/data/<id>.json + site/demos.json.

Секрети приходять у DEMKA_CONFIG (тимчасовий файл), стан (останній код, невдалі)
зберігається в site/state.json — у ньому немає нічого секретного.
"""
import json
import os
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SITE = HERE / "site"
STATE = SITE / "state.json"
LIST = SITE / "demos.json"


def main():
    cfg_path = Path(os.environ["DEMKA_CONFIG"])
    cfg = json.loads(cfg_path.read_text())
    state = json.loads(STATE.read_text()) if STATE.exists() else {}
    cfg["last_code"] = state.get("last_code") or cfg.get("last_code")
    cfg["pending"] = state.get("pending", [])
    cfg_path.write_text(json.dumps(cfg))

    out = Path(tempfile.mkdtemp())
    sys.argv = [sys.argv[0], "--out", str(out), *sys.argv[1:]]
    import sync
    sync.OUT = out
    files = sync.main()

    cfg = json.loads(cfg_path.read_text())  # fetch.js оновив last_code/pending
    # матч без демки чекаємо до 12 год (Valve викладає її через кілька хвилин; деякі так і не з'являються)
    import time
    now = int(time.time())
    since = {c: t for c, t in state.get("since", {}).items() if c in cfg.get("pending", [])}
    for c in cfg.get("pending", []):
        since.setdefault(c, now)
    pending = [c for c in cfg.get("pending", []) if now - since[c] < 12 * 3600]
    since = {c: since[c] for c in pending}
    STATE.write_text(json.dumps({"last_code": cfg.get("last_code"), "pending": pending, "since": since}, indent=1))

    if not files:
        print("нових демок нема")
        return
    import parse
    import server
    demos = json.loads(LIST.read_text())["demos"] if LIST.exists() else []
    known = {d["id"] for d in demos}
    for f in files:
        i = f.stem.removeprefix("match_")
        if i in known:
            continue
        d = parse.parse(f)
        d["file"] = f.name
        d["me"] = server.me_in(d)
        parse.steam_profiles(d, cfg.get("api_key"))
        (SITE / "data" / f"{i}.json").write_text(json.dumps(d, separators=(",", ":"), ensure_ascii=False))
        demos.append({"id": i, "file": f.name, "map": d["map"], "server": d["server"],
                      "mtime": int(f.stat().st_mtime), "size": f.stat().st_size, "src": "steam",
                      "ready": True, "job": None, "sum": server.build_summary(i, d)})
        print("✓", d["map"], demos[-1]["sum"])
        f.unlink()
    demos.sort(key=lambda d: d["mtime"], reverse=True)
    LIST.write_text(json.dumps({"demos": demos}, ensure_ascii=False, indent=0))


if __name__ == "__main__":
    main()
