"""Демка — маленький локальний сайт: список твоїх демок CS2 і 2D-реплей.

Запуск: ./run.sh  →  http://127.0.0.1:7370
"""
import gzip
import hashlib
import json
import os
import sys
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote

import parse

HERE = Path(__file__).resolve().parent
PORT = int(os.environ.get("DEMKA_PORT", 7370))
REPLAYS = parse.GAME / "replays"
UPLOADS = Path.home() / ".local/share/demka/demos"
CACHE = Path.home() / ".cache/demka"
UPLOADS.mkdir(parents=True, exist_ok=True)
CACHE.mkdir(parents=True, exist_ok=True)

_jobs = {}        # id → стан розбору ("…", "done", "error: …")
_lock = threading.Lock()
_headers = {}     # (path, mtime) → заголовок демки


def demo_files():
    out = []
    for d in (REPLAYS, UPLOADS):
        if d.is_dir():
            out += [f for f in d.glob("*.dem") if f.stat().st_size > 1_000_000]
    return sorted(out, key=lambda f: f.stat().st_mtime, reverse=True)


def demo_id(f: Path):
    st = f.stat()
    return hashlib.sha1(f"{f.resolve()}|{st.st_size}|{int(st.st_mtime)}".encode()).hexdigest()[:16]


def by_id(i):
    return next((f for f in demo_files() if demo_id(f) == i), None)


def summary_path(i):
    return CACHE / f"{i}.summary.json"


def build_summary(i, d):
    """Коротко для списку: рахунок і твій K/D (ти — гравець, що є в більшості демок)."""
    me = me_in(d)
    if me is None:
        last = d["rounds"][-1]["score"] if d["rounds"] else [0, 0]
        return {"rounds": len(d["rounds"]), "score": last, "mine": None, "theirs": None,
                "k": 0, "d": 0, "players": len(d["players"]), "me": None}
    k = sum(1 for x in d["kills"] if x["a"] == me and x["v"] != me)
    de = sum(1 for x in d["kills"] if x["v"] == me)
    last = d["rounds"][-1]["score"] if d["rounds"] else [0, 0]
    pl = next((p for p in d["players"] if p["sid"] == me), None)
    # рахунок «мої : їхні» — за командою, у якій я був наприкінці
    team_end = next((t for t in reversed(pl["team"]) if t), 0) if pl else 0
    mine = last[0] if team_end == 2 else last[1] if team_end == 3 else None
    theirs = last[1] if team_end == 2 else last[0] if team_end == 3 else None
    st = d.get("stats", {}).get(me, {})
    if st:
        k, de = st.get("k", k), st.get("d", de)
    return {"rounds": len(d["rounds"]), "score": last, "mine": mine, "theirs": theirs,
            "k": k, "d": de, "players": len(d["players"]), "me": pl["name"] if pl else None,
            "rating": st.get("rating"), "adr": st.get("adr"), "hs": st.get("hs")}


def my_sids():
    """Твої steamid: з ~/.config/demka.json ("steamid") або всі акаунти, що входили в Steam тут."""
    cfg = Path(os.environ.get("DEMKA_CONFIG", Path.home() / ".config/demka.json"))
    if cfg.exists():
        try:
            v = json.loads(cfg.read_text()).get("steamid")
            return [v] if isinstance(v, str) else list(v or [])
        except ValueError:
            pass
    lu = Path.home() / ".local/share/Steam/config/loginusers.vdf"
    if lu.exists():
        import re
        return re.findall(r'"(7656\d{13})"\s*{', lu.read_text(errors="ignore"))
    return []


def api_key():
    cfg = Path(os.environ.get("DEMKA_CONFIG", Path.home() / ".config/demka.json"))
    try:
        return json.loads(cfg.read_text()).get("api_key")
    except (OSError, ValueError):
        return None


def me_in(d):
    sids = my_sids()
    present = {p["sid"] for p in d["players"]}
    return next((s for s in sids if s in present), None)


def run_parse(i, f):
    def prog(s):
        with _lock:
            _jobs[i] = s
    try:
        t = time.time()
        d = parse.parse(f, prog)
        d["file"] = f.name
        d["me"] = me_in(d)
        parse.steam_profiles(d, api_key())
        raw = json.dumps(d, separators=(",", ":"), ensure_ascii=False).encode()
        (CACHE / f"{i}.json.gz").write_bytes(gzip.compress(raw, 6))
        summary_path(i).write_text(json.dumps(build_summary(i, d), ensure_ascii=False))
        print(f"розібрано {f.name} за {time.time() - t:.1f} с", file=sys.stderr)
        prog("done")
    except Exception as e:  # noqa: BLE001
        traceback.print_exc()
        prog(f"error: {e}")


def start_parse(i, f):
    with _lock:
        if _jobs.get(i) not in (None, "done") and not str(_jobs.get(i)).startswith("error"):
            return
        _jobs[i] = "старт"
    threading.Thread(target=run_parse, args=(i, f), daemon=True).start()


def list_demos():
    out = []
    for f in demo_files():
        i = demo_id(f)
        key = (str(f), f.stat().st_mtime)
        if key not in _headers:
            try:
                _headers[key] = parse.header(f)
            except Exception:  # noqa: BLE001
                _headers[key] = {}
        h = _headers[key]
        s = None
        if summary_path(i).exists():
            try:
                s = json.loads(summary_path(i).read_text())
            except ValueError:
                pass
        with _lock:
            job = _jobs.get(i)
        out.append({"id": i, "file": f.name, "map": h.get("map_name", "?"),
                    "server": h.get("server_name", ""), "mtime": int(f.stat().st_mtime),
                    "size": f.stat().st_size, "src": "upload" if f.parent == UPLOADS else "cs2",
                    "ready": (CACHE / f"{i}.json.gz").exists(), "job": job, "sum": s})
    return out


_radar = {}


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, body, ctype="application/json; charset=utf-8", extra=None):
        if isinstance(body, (dict, list)):
            body = json.dumps(body, ensure_ascii=False).encode()
        elif isinstance(body, str):
            body = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = unquote(self.path.split("?")[0])
        try:
            if path in ("/", "/index.html"):
                return self._send(200, (HERE / "index.html").read_bytes(), "text/html; charset=utf-8")
            if path == "/api/demos":
                return self._send(200, {"demos": list_demos()})
            if path.startswith("/api/demo/"):
                i = path.rsplit("/", 1)[1]
                gz = CACHE / f"{i}.json.gz"
                if gz.exists():
                    return self._send(200, gz.read_bytes(), extra={"Content-Encoding": "gzip"})
                f = by_id(i)
                if not f:
                    return self._send(404, {"error": "нема такої демки"})
                start_parse(i, f)
                with _lock:
                    return self._send(202, {"job": _jobs.get(i)})
            if path.startswith("/radar/"):
                name = path[len("/radar/"):].removesuffix(".png")
                lower = name.endswith("_lower")
                mp = name.removesuffix("_lower")
                if name not in _radar:
                    f = CACHE / f"radar_{name}.png"
                    if f.exists():
                        _radar[name] = f.read_bytes()
                    else:
                        png = parse.radar_png(mp, lower)
                        if png:
                            f.write_bytes(png)
                        _radar[name] = png
                png = _radar[name]
                if not png:
                    return self._send(404, b"", "image/png")
                return self._send(200, png, "image/png")
            return self._send(404, {"error": "?"})
        except (BrokenPipeError, ConnectionResetError):
            pass

    def do_POST(self):
        path = unquote(self.path.split("?")[0])
        if path == "/api/upload":
            n = int(self.headers.get("Content-Length", 0))
            name = Path(unquote(self.headers.get("X-Name", "demo.dem"))).name
            if not name.endswith(".dem"):
                name += ".dem"
            dst = UPLOADS / name
            with open(dst, "wb") as out:
                left = n
                while left > 0:
                    chunk = self.rfile.read(min(1 << 20, left))
                    if not chunk:
                        break
                    out.write(chunk)
                    left -= len(chunk)
            i = demo_id(dst)
            start_parse(i, dst)
            return self._send(200, {"id": i})
        return self._send(404, {"error": "?"})


def main():
    srv = ThreadingHTTPServer(("127.0.0.1", PORT), H)
    print(f"Демка: http://127.0.0.1:{PORT}", file=sys.stderr)
    srv.serve_forever()


if __name__ == "__main__":
    main()
