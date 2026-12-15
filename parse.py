"""Демка — розбір .dem у компактний JSON для 2D-перегляду."""
import math
import re
import struct
from pathlib import Path

GAME = Path.home() / ".local/share/Steam/steamapps/common/Counter-Strike Global Offensive/game/csgo"
STEP = 4  # беремо кожен 4-й тік (64 тік → 16 кадрів/с, між ними плавно добудовує браузер)

PROPS = ["X", "Y", "Z", "yaw", "health", "armor_value", "is_alive", "team_num",
         "active_weapon_name", "flash_duration", "balance", "team_rounds_total", "approximate_spotted_by",
         "is_scoped", "ducking", "is_airborne"]

NADE = {"CSmokeGrenadeProjectile": "smoke", "CFlashbangProjectile": "flash",
        "CHEGrenadeProjectile": "he", "CMolotovProjectile": "molly",
        "CIncendiaryGrenadeProjectile": "molly", "CDecoyProjectile": "decoy"}


def _num(v, nd=0):
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return None
    return round(float(v), nd) if nd else int(round(float(v)))


def _dedup(ticks):
    out = []
    for t in sorted(set(int(t) for t in ticks)):
        if not out or t - out[-1] > 8:
            out.append(t)
    return out


# ---------------------------------------------------------------- радар
def _vpks(map_name):
    if not (GAME / "pak01_dir.vpk").exists():
        return
    yield GAME / "pak01_dir.vpk"
    for f in (GAME / "maps").glob(f"{map_name}*.vpk"):
        yield f


def overview(map_name):
    """{pos_x,pos_y,scale,split} з resource/overviews/<map>.txt у файлах гри
    (або з overviews.json поруч — на сервері без гри)."""
    import json
    saved = Path(__file__).with_name("overviews.json")
    if saved.exists():
        ov = json.loads(saved.read_text()).get(map_name)
        if ov:
            return dict(ov)
    import vpk
    for path in _vpks(map_name):
        try:
            pak = vpk.open(str(path))
            txt = pak.get_file(f"resource/overviews/{map_name}.txt").read().decode("utf-8", "ignore")
        except Exception:  # noqa: BLE001
            continue
        txt = re.sub(r"//[^\n]*", "", txt)
        kv = dict(re.findall(r'"(\w+)"\s+"([^"]*)"', txt))
        ov = {"pos_x": float(kv.get("pos_x", 0)), "pos_y": float(kv.get("pos_y", 0)),
              "scale": float(kv.get("scale", 1)), "split": None}
        m = re.search(r'"lower"\s*{[^}]*"AltitudeMax"\s+"(-?[\d.]+)"', txt)
        if m:
            ov["split"] = float(m.group(1))
        return ov
    return None


def radar_png(map_name, lower=False):
    """Картинка радара з файлів гри (vtex_c → PNG bytes) або None."""
    import io
    import lz4.block
    import vpk
    from PIL import Image
    name = f"panorama/images/overheadmaps/{map_name}{'_lower' if lower else ''}_radar_psd.vtex_c"
    for path in _vpks(map_name):
        try:
            d = vpk.open(str(path)).get_file(name).read()
        except Exception:  # noqa: BLE001
            continue
        hdr_size, _, _, boff, bcnt = struct.unpack_from("<IHHII", d, 0)
        data_off = data_size = None
        for i in range(bcnt):
            o = 8 + boff + i * 12
            if d[o:o + 4] == b"DATA":
                off, size = struct.unpack_from("<II", d, o + 4)
                data_off, data_size = o + 4 + off, size
        w, h, _, fmt, _ = struct.unpack_from("<HHHBB", d, data_off + 20)
        _, eoff, ecnt = struct.unpack_from("<III", d, data_off + 28)
        compressed = False
        for i in range(ecnt):
            eo = data_off + 32 + eoff + i * 12
            t, off, _ = struct.unpack_from("<III", d, eo)
            if t == 4:  # COMPRESSED_MIP_SIZE
                compressed = struct.unpack_from("<I", d, eo + 4 + off)[0] == 1
        px = d[data_off + data_size:]
        if fmt != 28:  # BGRA8888 — так зберігаються всі радари; інше не розбираємо
            return None
        raw = lz4.block.decompress(px, uncompressed_size=w * h * 4) if compressed else px[:w * h * 4]
        buf = io.BytesIO()
        Image.frombytes("RGBA", (w, h), raw, "raw", "BGRA").save(buf, "PNG")
        return buf.getvalue()
    return None


# ---------------------------------------------------------------- демка
def header(path):
    from demoparser2 import DemoParser
    return DemoParser(str(path)).parse_header()


def parse(path, progress=lambda s: None):
    from demoparser2 import DemoParser
    p = DemoParser(str(path))
    hdr = p.parse_header()
    mp = hdr.get("map_name", "?")

    progress("гравці")
    df = p.parse_ticks(PROPS)
    df = df[df["tick"] % STEP == 0]
    df = df[df["team_num"].isin([2, 3])]
    ticks = sorted(df["tick"].unique().tolist())
    ti = {t: i for i, t in enumerate(ticks)}
    n = len(ticks)

    players, weapons, widx = [], [], {}
    order = {str(sid): i for i, (sid, _) in enumerate(df.groupby("steamid", sort=False))}
    for sid, g in df.groupby("steamid", sort=False):
        name = g["name"].iloc[-1]
        cols = {k: [None] * n for k in ("x", "y", "z", "yaw", "hp", "ar", "team", "w", "fl", "m")}
        cols["sb"] = [0] * n
        cols["st"] = [0] * n   # стан: 1 — в скопі, 2 — присів, 4 — у повітрі   # бітова маска: хто з гравців (за індексом) бачить цього гравця
        for r in g.itertuples(index=False):
            i = ti[r.tick]
            alive = bool(r.is_alive) and (r.health or 0) > 0
            cols["team"][i] = int(r.team_num)
            cols["hp"][i] = int(r.health or 0) if alive else 0
            cols["m"][i] = _num(r.balance)
            if not alive:
                continue
            cols["x"][i] = _num(r.X)
            cols["y"][i] = _num(r.Y)
            cols["z"][i] = _num(r.Z)
            cols["yaw"][i] = _num(r.yaw)
            cols["ar"][i] = _num(r.armor_value)
            wn = r.active_weapon_name or ""
            if wn not in widx:
                widx[wn] = len(weapons)
                weapons.append(wn)
            cols["w"][i] = widx[wn]
            cols["fl"][i] = 1 if (r.flash_duration or 0) > 0.5 else 0
            m = 0
            for o in (r.approximate_spotted_by if r.approximate_spotted_by is not None else ()):
                j = order.get(str(o))
                if j is not None:
                    m |= 1 << j
            cols["sb"][i] = m
            cols["st"][i] = (1 if r.is_scoped else 0) | (2 if r.ducking else 0) | (4 if r.is_airborne else 0)
        team = max(set(t for t in cols["team"] if t), key=cols["team"].count, default=0)
        players.append({"sid": str(sid), "name": str(name), "team": team, **cols})

    progress("раунди")
    starts = _dedup(p.parse_event("round_prestart")["tick"])
    fz = _dedup(p.parse_event("round_freeze_end")["tick"])
    ends = _dedup(p.parse_event("round_officially_ended")["tick"])
    last = int(df["tick"].max())
    # рахунок команд у кожен момент — з team_rounds_total
    sc = df.groupby(["tick", "team_num"])["team_rounds_total"].max().unstack().ffill().fillna(0)
    def score_at(t):
        row = sc[sc.index <= t].tail(1)
        if row.empty:
            return [0, 0]
        return [int(row[2].iloc[0]) if 2 in row else 0, int(row[3].iloc[0]) if 3 in row else 0]
    rounds = []
    for f in fz:
        s = max([x for x in starts if x <= f], default=max(0, f - 20 * 64))
        e = min([x for x in ends if x > f], default=None)
        nxt = min([x for x in starts if x > f], default=last)
        e = e or nxt
        before, after = score_at(f), score_at(min(nxt + STEP * 4, last))
        win = 2 if after[0] > before[0] else 3 if after[1] > before[1] else 0
        rounds.append({"start": s, "freeze": f, "end": e, "win": win, "score": after})

    progress("постріли")
    shots = []
    try:
        fb = p.parse_event("fire_bullets")
        hits = p.parse_event("bullet_damage", player=["X", "Y"])
        hmap = {}
        for r in hits.itertuples(index=False):
            hmap.setdefault((int(r.tick), str(r.attacker_steamid)), (r.victim_X, r.victim_Y))
        for r in fb.itertuples(index=False):
            key = (int(r.tick), str(r.user_steamid))
            hit = hmap.get(key)
            yaw = math.radians(r.angles_y)
            if hit:
                ex, ey = hit
            else:
                ex, ey = r.origin_x + math.cos(yaw) * 2500, r.origin_y + math.sin(yaw) * 2500
            shots.append([int(r.tick), str(r.user_steamid), _num(r.origin_x), _num(r.origin_y),
                          _num(ex), _num(ey), 1 if hit else 0])
    except Exception as e:  # noqa: BLE001
        print("shots:", e)

    progress("кіли")
    kills = []
    de = p.parse_event("player_death", player=["X", "Y"])
    for r in de.itertuples(index=False):
        kills.append({"t": int(r.tick), "a": None if not isinstance(r.attacker_steamid, str) else r.attacker_steamid,
                      "v": str(r.user_steamid), "as": r.assister_steamid if isinstance(r.assister_steamid, str) else None,
                      "w": r.weapon, "hs": bool(r.headshot), "ws": bool(r.thrusmoke),
                      "ns": bool(r.noscope), "wb": int(r.penetrated or 0) > 0,
                      "fa": bool(r.assistedflash), "vx": _num(r.user_X), "vy": _num(r.user_Y),
                      "ab": bool(r.attackerblind), "air": bool(r.attackerinair),
                      "dist": round(float(r.distance or 0), 1)})

    progress("гранати")
    nades = []
    g = p.parse_grenades().dropna(subset=["x"])
    g = g.sort_values(["grenade_entity_id", "tick"])
    for eid, eg in g.groupby("grenade_entity_id"):
        cur, prev = [], None
        for r in eg.itertuples(index=False):
            if prev is not None and r.tick - prev > 8:
                nades.append(cur); cur = []
            cur.append(r)
            prev = r.tick
        if cur:
            nades.append(cur)
    traj = []
    for seg in nades:
        kind = NADE.get(seg[0].grenade_type, "decoy")
        # дим/декой лежать на землі ще довго — хвіст без руху відрізаємо
        end = len(seg)
        while end > 2 and abs(seg[end - 1].x - seg[end - 2].x) < 0.5 and abs(seg[end - 1].y - seg[end - 2].y) < 0.5 \
                and abs(seg[end - 1].z - seg[end - 2].z) < 0.5:
            end -= 1
        seg = seg[:end]
        pts = [[int(r.tick), _num(r.x), _num(r.y)] for i, r in enumerate(seg) if i % 2 == 0 or i == len(seg) - 1]
        traj.append({"k": kind, "sid": str(seg[0].steamid), "eid": int(seg[0].grenade_entity_id),
                     "t0": pts[0][0], "t1": pts[-1][0], "p": pts})

    fx = []  # що лишається після вибуху: дим, вогонь, спалах, HE
    def ev(name):
        try:
            return p.parse_event(name, player=["X", "Y"])
        except Exception:  # noqa: BLE001
            return None
    sm_end = ev("smokegrenade_expired")
    sm_end = {} if sm_end is None else {int(r.entityid): int(r.tick) for r in sm_end.itertuples(index=False)}
    sd = ev("smokegrenade_detonate")
    for r in ([] if sd is None else sd.itertuples(index=False)):
        end = sm_end.get(int(r.entityid))
        end = end if end and end > r.tick else int(r.tick) + 22 * 64
        fx.append({"k": "smoke", "t0": int(r.tick), "t1": end, "x": _num(r.x), "y": _num(r.y), "sid": str(r.user_steamid)})
    inf_end = ev("inferno_expire")
    inf_end = {} if inf_end is None else {int(r.entityid): int(r.tick) for r in inf_end.itertuples(index=False)}
    ib = ev("inferno_startburn")
    for r in ([] if ib is None else ib.itertuples(index=False)):
        end = inf_end.get(int(r.entityid))
        end = end if end and end > r.tick else int(r.tick) + 7 * 64
        fx.append({"k": "molly", "t0": int(r.tick), "t1": end, "x": _num(r.x), "y": _num(r.y), "sid": str(r.user_steamid)})
    for name, k, dur in (("flashbang_detonate", "flash", 40), ("hegrenade_detonate", "he", 40)):
        e = ev(name)
        for r in ([] if e is None else e.itertuples(index=False)):
            fx.append({"k": k, "t0": int(r.tick), "t1": int(r.tick) + dur, "x": _num(r.x), "y": _num(r.y), "sid": str(r.user_steamid)})

    bomb = []
    e = ev("bomb_beginplant")
    for r in ([] if e is None else e.itertuples(index=False)):
        bomb.append({"t": int(r.tick), "x": _num(r.user_X), "y": _num(r.user_Y)})

    ov = overview(mp)
    if ov is None:  # карти немає у файлах гри — рамка з позицій гравців
        xs = [v for pl in players for v in pl["x"] if v is not None]
        ys = [v for pl in players for v in pl["y"] if v is not None]
        span = max(max(xs) - min(xs), max(ys) - min(ys)) * 1.1 or 1
        cx, cy = (max(xs) + min(xs)) / 2, (max(ys) + min(ys)) / 2
        ov = {"pos_x": cx - span / 2, "pos_y": cy + span / 2, "scale": span / 1024, "split": None, "noimg": True}

    d = {"map": mp, "server": hdr.get("server_name", ""), "tickrate": 64, "step": STEP,
         "ticks": ticks, "players": players, "weapons": weapons, "rounds": rounds,
         "shots": shots, "kills": kills, "nades": traj, "fx": fx, "bomb": bomb, "ov": ov}
    progress("статистика")
    try:
        import stats
        d["stats"] = stats.compute(p, d)
    except Exception:  # noqa: BLE001
        import traceback
        traceback.print_exc()
        d["stats"] = {}
    return d


def steam_profiles(d, api_key):
    """Аватарки й посилання на профілі Steam (публічні дані через Web API)."""
    import json
    import urllib.request
    if not api_key:
        return
    ids = ",".join(pl["sid"] for pl in d["players"])
    try:
        url = f"https://api.steampowered.com/ISteamUser/GetPlayerSummaries/v2/?key={api_key}&steamids={ids}"
        res = json.load(urllib.request.urlopen(url, timeout=15))["response"]["players"]
    except Exception as e:  # noqa: BLE001
        print("steam profiles:", e)
        return
    info = {x["steamid"]: x for x in res}
    for pl in d["players"]:
        x = info.get(pl["sid"])
        if x:
            pl["avatar"] = x.get("avatarfull") or x.get("avatarmedium")
            pl["profile"] = x.get("profileurl")
            pl["country"] = x.get("loccountrycode")
