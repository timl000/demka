"""Демка — повна статистика кожного гравця (як на Leetify).

compute(parser, d) повертає {steamid: {...}}; d — результат parse.parse (раунди, кіли, гравці).
"""
import bisect
import math
from collections import defaultdict
from statistics import median

GUNS_SKIP = {"knife", "knife_t", "bayonet", "hegrenade", "flashbang", "smokegrenade", "molotov",
             "incgrenade", "inferno", "decoy", "taser", "world", "c4", "planted_c4", ""}
UTIL_DMG = {"hegrenade", "inferno", "molotov", "incgrenade"}
# максимальна швидкість з цією зброєю (для контрстрейфу: постріл «стоячи» = ≤34%)
MAXSPD = {"awp": 200, "ssg08": 230, "scar20": 215, "g3sg1": 215, "negev": 150, "m249": 195,
          "ak47": 215, "m4a1": 225, "m4a1_silencer": 225, "aug": 220, "sg556": 210, "famas": 220,
          "galilar": 215, "mag7": 225, "nova": 220, "xm1014": 215, "sawedoff": 210, "p90": 230,
          "ump45": 230, "mp7": 220, "mp5sd": 235, "bizon": 240, "mac10": 240, "mp9": 240}
TICK = 64


def _is_knife(w):
    w = (w or "").lower()
    return "knife" in w or "bayonet" in w or w in ("knife_t",)


def _gun(w):
    w = (w or "").lower().removeprefix("weapon_")
    return w and w not in GUNS_SKIP and not _is_knife(w)


def compute(p, d):
    rounds = d["rounds"]
    starts = [r["start"] for r in rounds]
    ticks = d["ticks"]

    def rnd(t):
        i = bisect.bisect_right(starts, t) - 1
        return max(0, i)

    def team(sid, t):
        pl = by_sid.get(sid)
        if not pl:
            return 0
        i = min(len(ticks) - 1, max(0, bisect.bisect_right(ticks, t) - 1))
        for k in (i, i + 1, i - 1, i + 2, i - 2):
            if 0 <= k < len(ticks) and pl["team"][k]:
                return pl["team"][k]
        return pl["team"] and next((x for x in pl["team"] if x), 0)

    by_sid = {pl["sid"]: pl for pl in d["players"]}

    def alive_at(sid, t):
        pl = by_sid[sid]
        i = min(len(ticks) - 1, max(0, bisect.bisect_right(ticks, t) - 1))
        return any(pl["x"][k] is not None for k in range(max(0, i - 2), min(len(ticks), i + 3)))
    S = {sid: defaultdict(float) for sid in by_sid}
    weap = {sid: defaultdict(lambda: [0, 0]) for sid in by_sid}   # зброя → [кіли, HS]
    per_round = {sid: [[0, 0, 0, 0] for _ in rounds] for sid in by_sid}  # кіли, урон, смерть, асист
    nR = max(1, len(rounds))

    # ---------------------------------------------------------------- кіли / смерті
    kills = sorted(d["kills"], key=lambda k: k["t"])
    first_in_round = {}
    deaths_by_round = defaultdict(list)
    for k in kills:
        r = rnd(k["t"])
        a, v = k["a"], k["v"]
        deaths_by_round[r].append(k)
        if v in S:
            S[v]["d"] += 1
            per_round[v][r][2] = 1
        if not a or a == v or a not in S:
            continue
        if team(a, k["t"]) == team(v, k["t"]):
            S[a]["tk"] += 1
            continue
        S[a]["k"] += 1
        per_round[a][r][0] += 1
        w = (k["w"] or "?").removeprefix("weapon_")
        weap[a][w][0] += 1
        if k["hs"]:
            S[a]["hsk"] += 1
            weap[a][w][1] += 1
        if k["ws"]:
            S[a]["smoke_k"] += 1
        if k["wb"]:
            S[a]["wall_k"] += 1
        if k["ns"]:
            S[a]["noscope_k"] += 1
        if k.get("ab"):
            S[a]["blind_k"] += 1
        if k.get("air"):
            S[a]["air_k"] += 1
        if k.get("as") in S and k["as"] != a:
            S[k["as"]]["a"] += 1
            per_round[k["as"]][r][3] = 1
            if k["fa"]:
                S[k["as"]]["flash_a"] += 1
        if r not in first_in_round:
            first_in_round[r] = k
            S[a]["open_w"] += 1
            if v in S:
                S[v]["open_l"] += 1

    # трейди: убили тіммейта → хтось із команди вбив вбивцю протягом 5 с
    traded_death = set()
    for r, ks in deaths_by_round.items():
        for i, k in enumerate(ks):
            if not k["a"] or k["a"] == k["v"]:
                continue
            for k2 in ks[i + 1:]:
                if k2["t"] - k["t"] > 5 * TICK:
                    break
                if k2["v"] == k["a"] and k2["a"] and team(k2["a"], k2["t"]) == team(k["v"], k["t"]):
                    traded_death.add((r, k["v"]))
                    if k2["a"] in S:
                        S[k2["a"]]["trade_k"] += 1
                    break

    # ---------------------------------------------------------------- KAST, мультикіли, клатчі
    for sid in S:
        for r in range(len(rounds)):
            k, _, dead, ast = per_round[sid][r]
            played = team(sid, rounds[r]["freeze"]) in (2, 3) and alive_at(sid, rounds[r]["freeze"] + TICK)
            if not played:
                continue
            S[sid]["rounds"] += 1
            if k or ast or not dead or (r, sid) in traded_death:
                S[sid]["kast"] += 1
            if k >= 2:
                S[sid][f"k{min(k, 5)}"] += 1
            if not dead:
                S[sid]["survived"] += 1
    for r, rd in enumerate(rounds):
        alive = {2: set(), 3: set()}
        for sid in S:
            t = team(sid, rd["freeze"])
            if t in alive:
                alive[t].add(sid)
        clutch = {}
        for k in deaths_by_round.get(r, []):
            v = k["v"]
            for t in alive:
                alive[t].discard(v)
            for t in (2, 3):
                o = 5 - t
                if len(alive[t]) == 1 and alive[o]:
                    sid = next(iter(alive[t]))
                    if sid not in clutch:
                        clutch[sid] = (t, len(alive[o]))
        for sid, (t, n) in clutch.items():
            S[sid]["clutch_n"] += 1
            S[sid][f"clutch_1v{n}"] += 1
            if rd["win"] == t:
                S[sid]["clutch_w"] += 1
                S[sid][f"clutch_1v{n}_w"] += 1

    # ---------------------------------------------------------------- урон, влучання
    hurt = p.parse_event("player_hurt")
    dmg_cap = defaultdict(int)   # (раунд, атакуючий, жертва) → вже враховано
    first_dmg = []               # (тік, a, v) — перший урон у сутичці
    last_hit = {}
    hit_ticks = defaultdict(set)
    head_ticks = defaultdict(set)
    for h in hurt.itertuples(index=False):
        a, v = str(h.attacker_steamid), str(h.user_steamid)
        if a not in S or a == v or v not in S:
            continue
        t = int(h.tick)
        if team(a, t) == team(v, t):
            S[a]["team_dmg"] += h.dmg_health
            continue
        r = rnd(t)
        key = (r, a, v)
        dmg = max(0, min(int(h.dmg_health), 100 - dmg_cap[key]))
        dmg_cap[key] += dmg
        S[a]["dmg"] += dmg
        per_round[a][r][1] += dmg
        w = (h.weapon or "").removeprefix("weapon_")
        if w in UTIL_DMG:
            S[a]["util_dmg"] += dmg
            S[a]["he_dmg" if w == "hegrenade" else "fire_dmg"] += dmg
        if _gun(w):
            hit_ticks[a].add(t)
            if h.hitgroup == "head":
                head_ticks[a].add(t)
            if t - last_hit.get((a, v), -10 ** 9) > 3 * TICK:
                first_dmg.append((t, a, v))
            last_hit[(a, v)] = t
    for a in S:
        S[a]["hits"] = len(hit_ticks[a])
        S[a]["head_hits"] = len(head_ticks[a])

    # постріли: точність, спрей, перша куля, контрстрейф
    fb = p.parse_event("fire_bullets")
    bd = p.parse_event("bullet_damage")
    spray_hit = defaultdict(set)
    first_hit = defaultdict(set)
    for b in bd.itertuples(index=False):
        a = str(b.attacker_steamid)
        if b.recoil_index >= 3:
            spray_hit[a].add(int(b.tick))
        elif b.recoil_index < 1:
            first_hit[a].add(int(b.tick))
    wid = {}
    try:
        wf = p.parse_event("weapon_fire")
        for r in wf.itertuples(index=False):
            wid[(int(r.tick), str(r.user_steamid))] = (r.weapon or "").removeprefix("weapon_")
    except Exception:  # noqa: BLE001
        pass
    shot_ticks = []
    for s in fb.itertuples(index=False):
        a = str(s.user_steamid)
        if a not in S:
            continue
        w = wid.get((int(s.tick), a), "")
        if w and not _gun(w):
            continue
        S[a]["shots"] += 1
        if s.recoil_index >= 3:
            S[a]["spray_shots"] += 1
        elif s.recoil_index < 1:
            S[a]["first_shots"] += 1
            shot_ticks.append((int(s.tick), a, w))
    for a in S:
        S[a]["spray_hits"] = len(spray_hit[a])
        S[a]["first_hits"] = len(first_hit[a])

    if shot_ticks:
        # швидкість рахуємо самі: зміщення за 2 тіки (velocity_* у бібліотеки на вибіркових тіках хибна)
        need = sorted({x for t, _, _ in shot_ticks for x in (t, t - 2)})
        vt = p.parse_ticks(["X", "Y", "is_airborne"], ticks=need)
        P = {(int(r.tick), str(r.steamid)): r for r in vt.itertuples(index=False)}
        for t, a, w in shot_ticks:
            r1, r0 = P.get((t, a)), P.get((t - 2, a))
            if r1 is None or r0 is None or r1.is_airborne:
                continue
            spd = math.hypot(r1.X - r0.X, r1.Y - r0.Y) * TICK / 2
            S[a]["cs_shots"] += 1
            if spd <= 0.34 * MAXSPD.get(w, 240):
                S[a]["cs_good"] += 1

    # ---------------------------------------------------------------- реакція і приціл
    # хто кого бачить: approximate_spotted_by у кожному тіку
    sp = p.parse_ticks(["approximate_spotted_by"])
    sp = sp[sp["approximate_spotted_by"].map(len) > 0]
    seen = defaultdict(set)   # (жертва, спостерігач) → тіки
    for r in sp.itertuples(index=False):
        v = str(r.steamid)
        for a in r.approximate_spotted_by:
            seen[(v, str(a))].add(int(r.tick))
    need, eng = set(), []
    for t, a, v in first_dmg:
        ts = seen.get((v, a))
        if not ts:
            continue
        # видимість має бути в момент урону (±4 тіки), інакше це прострел/наосліп
        hit = next((x for x in range(t, t - 5, -1) if x in ts), None)
        if hit is None:
            continue
        s, gap = hit, 0
        while s - 1 - gap > hit - 4 * TICK:
            if (s - 1 - gap) in ts:
                s, gap = s - 1 - gap, 0
            elif gap < 3:
                gap += 1
            else:
                break
        ttd = (t - s) / TICK
        if ttd > 2.5:
            continue
        eng.append((a, v, s, ttd))
        need.add(s)
    if eng:
        pos = p.parse_ticks(["X", "Y", "Z", "yaw", "pitch", "ducking"], ticks=sorted(need))
        P = {(int(r.tick), str(r.steamid)): r for r in pos.itertuples(index=False)}
        ttds, cps = defaultdict(list), defaultdict(list)
        for a, v, s, ttd in eng:
            ttds[a].append(ttd)
            A, V = P.get((s, a)), P.get((s, v))
            if A is None or V is None:
                continue
            ey_a = 46 if A.ducking else 64
            ey_v = 46 if V.ducking else 64
            dx, dy, dz = V.X - A.X, V.Y - A.Y, (V.Z + ey_v - 2) - (A.Z + ey_a)
            n = math.sqrt(dx * dx + dy * dy + dz * dz) or 1
            yw, pt = math.radians(A.yaw), math.radians(A.pitch)
            fx, fy, fz = math.cos(pt) * math.cos(yw), math.cos(pt) * math.sin(yw), -math.sin(pt)
            ang = math.degrees(math.acos(max(-1, min(1, (fx * dx + fy * dy + fz * dz) / n))))
            cps[a].append(ang)
        for a in S:
            if ttds[a]:
                S[a]["ttd"] = round(median(ttds[a]) * 1000)
                S[a]["ttd_n"] = len(ttds[a])
            if cps[a]:
                S[a]["cp"] = round(median(cps[a]), 1)

    # ---------------------------------------------------------------- гранати
    for n in d["nades"]:
        if n["sid"] in S:
            S[n["sid"]][f"thrown_{n['k']}"] += 1
    try:
        bl = p.parse_event("player_blind")
        for b in bl.itertuples(index=False):
            a, v = str(b.attacker_steamid), str(b.user_steamid)
            if a not in S or v not in S or a == v or b.blind_duration < 0.3:
                continue
            t = int(b.tick)
            if team(a, t) == team(v, t):
                S[a]["team_flashed"] += 1
            else:
                S[a]["enemies_flashed"] += 1
                S[a]["blind_time"] += b.blind_duration
    except Exception:  # noqa: BLE001
        pass

    # ---------------------------------------------------------------- профіль (ранг, приціл)
    last = max(ticks)
    try:
        info = p.parse_ticks(["rank", "comp_wins", "comp_rank_type", "crosshair_code", "clan_name", "mvps",
                              "score", "total_cash_spent", "ping"], ticks=[last - 64, last])
        for r in info.itertuples(index=False):
            sid = str(r.steamid)
            if sid in S:
                S[sid]["rank"] = int(r.rank or 0)
                S[sid]["rank_type"] = int(r.comp_rank_type or 0)
                S[sid]["wins"] = int(r.comp_wins or 0)
                S[sid]["xhair"] = r.crosshair_code or ""
                S[sid]["clan"] = r.clan_name or ""
                S[sid]["mvps"] = int(r.mvps or 0)
                S[sid]["score"] = int(r.score or 0)
                S[sid]["spent"] = int(r.total_cash_spent or 0)
                S[sid]["ping"] = int(r.ping or 0)
    except Exception:  # noqa: BLE001
        pass

    # ---------------------------------------------------------------- підсумок
    out = {}
    for sid, s in S.items():
        R = max(1, s["rounds"] or nR)
        k, de = s["k"], s["d"]
        kr, sr = k / R / 0.679, (R - de) / R / 0.317
        rmk = (s["k2"] * 4 + s["k3"] * 9 + s["k4"] * 16 + s["k5"] * 25 + (k - 2 * s["k2"] - 3 * s["k3"] - 4 * s["k4"] - 5 * s["k5"])) / R / 1.277
        o = {key: (round(v, 2) if isinstance(v, float) and not v.is_integer() else int(v) if isinstance(v, float) else v)
             for key, v in s.items()}
        o.update({
            "rating": round((kr + 0.7 * sr + rmk) / 2.7, 2),
            "adr": round(s["dmg"] / R, 1),
            "kast": round(100 * s["kast"] / R),
            "hs": round(100 * s["hsk"] / k) if k else 0,
            "acc": round(100 * s["hits"] / s["shots"], 1) if s["shots"] else None,
            "head_acc": round(100 * s["head_hits"] / s["hits"]) if s["hits"] else None,
            "spray_acc": round(100 * s["spray_hits"] / s["spray_shots"]) if s["spray_shots"] >= 5 else None,
            "first_acc": round(100 * s["first_hits"] / s["first_shots"]) if s["first_shots"] >= 5 else None,
            "cs": round(100 * s["cs_good"] / s["cs_shots"]) if s["cs_shots"] >= 5 else None,
            "blind_time": round(s["blind_time"], 1),
            "weapons": sorted(([w, v[0], v[1]] for w, v in weap[sid].items()), key=lambda x: -x[1]),
            "per_round": per_round[sid],
        })
        out[sid] = o
    return out
