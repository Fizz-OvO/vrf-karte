"""VRFカルテ バッチ集計 (配布版)

run.py のバッチモードから呼ばれる。入力は環境変数:
- VRF_BATCH_MANIFEST: run.py が書いた JSON
  {"subject": "<uuid>", "matches": [{"label": ..., "dir": <workdir>, "dashboard": "<stem>.html"}],
   "skipped": [{"file": ..., "reason": ...}]}
- VRF_OUT_DIR: サマリー index.html の出力先 (ダッシュボードは matches/ に生成済み)

本人用 aggregate_all.py / zone_analysis_v2.py / build_summary_site.py の
ロジックを移植し、Drive 一覧・固定 subject・固有名への依存を取り除いたもの。
ラウンド勝敗は compute_macro.py (RoundResults 基準) の出力をそのまま使う。
"""
import bisect
import json
import os
import pathlib
import re
from datetime import datetime

import numpy as np

MANIFEST = pathlib.Path(os.environ["VRF_BATCH_MANIFEST"])
OUT_DIR = pathlib.Path(os.environ["VRF_OUT_DIR"])
GUN_CATS = {"sidearm", "rifle", "smg", "sniper", "shotgun", "heavy"}
CODENAME_MAP = {"Rook": "Corrode", "Plummet": "Summit", "Infinity": "Abyss",
                "Triad": "Haven", "Jam": "Lotus", "Juliett": "Sunset", "Duality": "Bind"}
CROUCH_MIN_MS = 500
SITE_RADIUS = 2500
SPAWN_RADIUS = 2000


def pct(a, b):
    return round(a / b * 100, 1) if b else None


def codename_build(folder):
    for vrf in sorted(folder.glob("*.vrf")):
        data = open(vrf, "rb").read(3000)
        m = re.search(rb"/Game/Maps/([A-Za-z]+)/", data)
        b = re.search(rb"\+Ares-Core\+([A-Za-z0-9.\-]+)", data)
        return (m.group(1).decode() if m else "Unknown",
                b.group(1).decode() if b else "?")
    return "Unknown", "?"


# ---------------------------------------------------------------- crouch
def crouch_recompute(a1, a2, g, ps):
    """compute_metrics2 の burst 分類と crouch 勝率を再現する (aggregate_all.py 移植)。"""
    crouch = {int(k): [[int(t), bool(v)] for t, v in v] for k, v in a1["crouch"].items()}
    times = {gg: [c[0] for c in lst] for gg, lst in crouch.items()}

    def crouch_at(t):
        lst = crouch.get(g, []); ts = times.get(g, [])
        i = bisect.bisect_right(ts, t) - 1
        return lst[i][1] if i >= 0 else False

    def crouch_start(t):
        lst = crouch.get(g, []); ts = times.get(g, [])
        i = bisect.bisect_right(ts, t) - 1
        return lst[i][0] if i >= 0 and lst[i][1] else None

    def crouch_seg_dur(t):
        lst = crouch.get(g, []); ts = times.get(g, [])
        i = bisect.bisect_right(ts, t) - 1
        if i < 0 or not lst[i][1]:
            return 0
        end = lst[i + 1][0] if i + 1 < len(lst) else t + 10 ** 9
        return end - lst[i][0]

    shots = sorted([s for s in a1["shots"] if s["ps"] == ps and s["cat"] in GUN_CATS and s["eq"]],
                   key=lambda s: s["t"])
    bursts, cur = [], []
    for s in shots:
        if cur and s["t"] - cur[-1]["t"] > 300:
            bursts.append(cur); cur = []
        cur.append(s)
    if cur:
        bursts.append(cur)
    donut = {"stand": 0, "mid": 0, "pre": 0}
    blen = [0, 0, 0, 0]
    for b in bursts:
        n = len(b)
        blen[0 if n == 1 else 1 if n <= 3 else 2 if n <= 6 else 3] += 1
        t0, tend = b[0]["t"], b[-1]["t"]
        if crouch_at(t0) and crouch_seg_dur(t0) >= CROUCH_MIN_MS:
            donut["pre"] += 1
        else:
            went = crouch_at(t0) or any(crouch_at(s["t"]) for s in b[1:]) or \
                   (crouch_start(tend) is not None and crouch_start(tend) >= t0)
            donut["mid" if went else "stand"] += 1
    kills = sorted(a2["kills"], key=lambda k: k["t"])
    char_to_ps = {int(k): v for k, v in a1["char_to_ps"].items()}
    kt = sorted(k["t"] for k in kills if char_to_ps.get(k["killer_char"]) == ps)
    dt = sorted(k["t"] for k in kills if char_to_ps.get(k["killed_char"]) == ps)
    cw = {"pre": [0, 0], "stand": [0, 0]}
    for b in bursts:
        t0, tend = b[0]["t"], b[-1]["t"]
        if crouch_at(t0) and crouch_seg_dur(t0) >= CROUCH_MIN_MS:
            cls = "pre"
        elif any(crouch_at(x["t"]) for x in b[1:]):
            continue
        else:
            cls = "stand"
        won = any(t0 - 200 <= x <= tend + 600 for x in kt)
        lost = any(t0 - 200 <= x <= tend + 600 for x in dt)
        if won:
            cw[cls][0] += 1
        elif lost:
            cw[cls][1] += 1
    return donut, blen, cw, len(bursts)


# ---------------------------------------------------------------- macro
def macro_recompute(folder, a1, a2, macro, mp, user_ps, team):
    rounds = macro["rounds"]
    n = len(rounds)
    opp = "Blue" if team == "Red" else "Red"

    def wr(lst):
        w = sum(1 for x in lst if x["winner"] == team)
        return w, len(lst) - w

    fb = [x for x in rounds if x["fb"] == team]
    fb_lost = [x for x in rounds if x["fb"] and x["fb"] != team]
    post = [x for x in rounds if x["plant_team"] == team]
    retake = [x for x in rounds if x["plant_team"] and x["plant_team"] != team]
    out = {
        "rounds": n,
        "fb_rounds": len(fb), "fb_w": wr(fb)[0], "fb_l": wr(fb)[1],
        "fblost_w": wr(fb_lost)[0], "fblost_l": wr(fb_lost)[1],
        "post_rounds": len(post), "post_w": wr(post)[0], "post_l": wr(post)[1],
        "retake_rounds": len(retake), "retake_w": wr(retake)[0], "retake_l": wr(retake)[1],
    }
    char_to_ps = {int(k): v for k, v in a1["char_to_ps"].items()}
    ps_team = {int(k): v["team"] for k, v in mp.items()}
    round_starts = a2["round_starts"]
    match_end = json.load(open(folder / "export-default" / "manifest.json"))["duration_ms"]
    kills = sorted(a2["kills"], key=lambda k: k["t"])
    adv = {}
    for label, (a, b) in {"adv54": (5, 4), "adv43": (4, 3), "adv32": (3, 2)}.items():
        reached_w = reached_l = 0
        for x in rounds:
            r = x["r"]
            start = round_starts[r - 1]
            end = round_starts[r] if r < len(round_starts) else match_end
            alive = {"Red": 5, "Blue": 5}
            hit = False
            for k in [k for k in kills if start <= k["t"] < end]:
                alive[ps_team[char_to_ps[k["killed_char"]]]] -= 1
                if alive[team] == a and alive[opp] == b:
                    hit = True; break
            if hit:
                if x["winner"] == team:
                    reached_w += 1
                else:
                    reached_l += 1
        adv[label] = (reached_w, reached_l)
    out["adv"] = adv
    user_char = next(c for c, p in char_to_ps.items() if p == user_ps)
    my_deaths = [k for k in kills if k["killed_char"] == user_char]
    traded = 0
    for d in my_deaths:
        killer = d["killer_char"]
        if any(kk["killed_char"] == killer and 0 < kk["t"] - d["t"] <= 5000
               and ps_team[char_to_ps[kk["killer_char"]]] == team for kk in kills):
            traded += 1
    out["trade_traded"] = traded
    out["trade_deaths"] = len(my_deaths)
    out["buy"] = macro["macros"][str(user_ps)]["buy"]
    return out


def build_match_record(entry, subject):
    folder = pathlib.Path(entry["dir"])
    mp = json.load(open(folder / "metrics_players.json"))
    macro = json.load(open(folder / "macro.json"))
    a1 = json.load(open(folder / "analysis1.json"))
    a2 = json.load(open(folder / "analysis2.json"))
    code, build = codename_build(folder)
    mapname = CODENAME_MAP.get(code, code)
    u = next(v for v in mp.values() if v["subject"] == subject)
    ps = u["ps"]
    score = macro["macros"][str(ps)]["matchScore"]
    char_to_ps = {int(k): v for k, v in a1["char_to_ps"].items()}
    g = next(c for c, p in char_to_ps.items() if p == ps)
    donut, blen, cw, nbursts = crouch_recompute(a1, a2, g, ps)
    return {
        "label": entry["label"], "dir": str(folder), "map": mapname, "codename": code,
        "build": build, "score": score,
        "result": "W" if score[0] > score[1] else "L" if score[0] < score[1] else "D",
        "agent": u["agent"], "team": u["team"], "kills": u["kills"], "deaths": u["deaths"],
        "shots": u.get("shots"), "stopRate": u["stopRate"], "avgShotSpeed": u["avgShotSpeed"],
        "speedHist": u["speedHist"], "hsRate": u["hsRate"], "headHits": u["headHits"],
        "totalHits": u["totalHits"], "dmg": u["dmg"],
        "crouch_rate": pct(donut["pre"], nbursts),
        "crouch_win": pct(cw["pre"][0], cw["pre"][0] + cw["pre"][1]),
        "crouch_cw_raw": cw["pre"], "donut": donut, "bursts": nbursts, "burst_len": blen,
        "impacts": u["impacts"], "distance": u["distance"],
        "macro": macro_recompute(folder, a1, a2, macro, mp, ps, u["team"]),
        "dashboard": entry["dashboard"],
    }


# ---------------------------------------------------------------- zones
def make_pos_at(mv, g):
    t_arr = mv[f"{g}_t"]

    def pos_at(tt):
        i = int(np.searchsorted(t_arr, tt, side="right") - 1)
        i = max(i, 0)
        return (float(mv[f"{g}_x"][i]), float(mv[f"{g}_y"][i]), float(mv[f"{g}_z"][i]))

    return pos_at


def two_means(pts):
    pts = np.array(pts, dtype=float)
    c = np.array([pts[pts.sum(axis=1).argmin()], pts[pts.sum(axis=1).argmax()]], dtype=float)
    for _ in range(100):
        lab = np.linalg.norm(pts[:, None, :] - c[None, :, :], axis=2).argmin(axis=1)
        nc = np.array([pts[lab == i].mean(axis=0) if (lab == i).any() else c[i] for i in range(2)])
        if np.allclose(nc, c):
            break
        c = nc
    return c, lab


def plant_clusters(a2):
    c1, c2 = [], []
    for pl in a2["plants"]:
        loc = pl["payload"]["PlantLocation"]
        (c1 if pl["payload"].get("PlantSite") == 1 else c2).append([loc["x"], loc["y"]])
    if c1 and c2:
        return np.array(c1), np.array(c2), "plantsite-split"
    allp = c1 + c2
    if len(allp) >= 4:
        arr = np.array(allp, dtype=float)
        _, lab = two_means(arr)
        return arr[lab == 0], arr[lab == 1], "plants-2means-fallback"
    return None, None, "no-plants"


def dir_label(c_from, c_to):
    dx, dy = c_from[0] - c_to[0], c_from[1] - c_to[1]
    if abs(dx) >= abs(dy):
        return "西" if dx < 0 else "東"
    return "南" if dy < 0 else "北"


def zone_analyse_match(label, folder, subject):
    d = {name: json.load(open(folder / f"{name}.json"))
         for name in ("analysis1", "analysis2", "macro", "metrics_players")}
    a1, a2 = d["analysis1"], d["analysis2"]
    players = {int(k): v for k, v in a1["players"].items()}
    ps = next((ps for ps, rec in players.items() if rec["subject"] == subject), None)
    if ps is None:
        return None, None, {"label": label, "status": "user_absent"}
    char_to_ps = {int(k): v for k, v in a1["char_to_ps"].items()}
    g = next(c for c, p2 in char_to_ps.items() if p2 == ps)
    user_metrics = next(v for v in d["metrics_players"].values() if v["subject"] == subject)
    team = user_metrics["team"]
    code = codename_build(folder)[0]
    mapname = CODENAME_MAP.get(code, code)

    pc1, pc2, plant_method = plant_clusters(a2)
    if pc1 is None:
        return mapname, None, {"label": label, "status": "zone_skipped", "reason": plant_method}
    C1, C2 = pc1.mean(axis=0), pc2.mean(axis=0)
    lab1 = dir_label(C1, C2) + "サイト周辺"
    lab2 = dir_label(C2, C1) + "サイト周辺"

    mv = np.load(folder / "movement_arrays.npz")
    pos_at = make_pos_at(mv, g)
    round_starts = a2["round_starts"]
    spawns, _ = two_means([
        [float(mv[f"{gg}_x"][max(int(np.searchsorted(mv[f"{gg}_t"], rs + 3000, side="right") - 1), 0)]),
         float(mv[f"{gg}_y"][max(int(np.searchsorted(mv[f"{gg}_t"], rs + 3000, side="right") - 1), 0)])]
        for rs in round_starts for gg in char_to_ps.keys()])

    def zone_of(x, y):
        dsp = [float(np.hypot(x - s[0], y - s[1])) for s in spawns]
        if min(dsp) <= SPAWN_RADIUS:
            return "スポーン寄り"
        d1 = float(np.hypot(x - C1[0], y - C1[1]))
        d2 = float(np.hypot(x - C2[0], y - C2[1]))
        if d1 <= SITE_RADIUS:
            return lab1
        if d2 <= SITE_RADIUS:
            return lab2
        return "中間エリア"

    atk_by_round = {r["r"]: r["atk"] for r in d["macro"]["rounds"]}

    def round_of(t):
        i = bisect.bisect_right(round_starts, t) - 1
        return i + 1 if i >= 0 else 0

    zones = {}
    for k in sorted(a2["kills"], key=lambda k: k["t"]):
        if k["killer_char"] == g and k["killed_char"] == g:
            continue  # self-kills excluded
        if k["killer_char"] == g:
            typ = "K"
        elif k["killed_char"] == g:
            typ = "D"
        else:
            continue
        x, y, z = pos_at(k["t"])
        zone = zone_of(x, y)
        r = round_of(k["t"])
        side = "atk" if atk_by_round.get(r) == team else "def"
        zrec = zones.setdefault(zone, {"K": 0, "D": 0, "atkK": 0, "atkD": 0, "defK": 0, "defD": 0})
        zrec[typ] += 1
        zrec[side + typ] += 1
    info = {"label": label, "status": "ok", "plant_method": plant_method}
    return mapname, zones, info


def zone_aggregate(entries, subject):
    per_map = {}
    skipped = []
    for entry in entries:
        label, folder = entry["label"], pathlib.Path(entry["dir"])
        if not (folder / "metrics_players.json").exists():
            skipped.append({"label": label, "status": "no_metrics"})
            continue
        try:
            mapname, zones, info = zone_analyse_match(label, folder, subject)
        except Exception as e:
            skipped.append({"label": label, "status": "error", "reason": f"{type(e).__name__}: {e}"})
            continue
        if zones is None:
            skipped.append(info)
            continue
        agg = per_map.setdefault(mapname, {"matches": [], "zones": {}})
        agg["matches"].append(label)
        for zn, z in zones.items():
            a = agg["zones"].setdefault(zn, {"K": 0, "D": 0, "atkK": 0, "atkD": 0, "defK": 0, "defD": 0})
            for kk in a:
                a[kk] += z[kk]
    for agg in per_map.values():
        for z in agg["zones"].values():
            n = z["K"] + z["D"]
            z["n"] = n
            z["wr"] = round(z["K"] / n * 100, 1) if n else None
    return {"per_map": per_map, "skipped": skipped}


# ---------------------------------------------------------------- summary site
def per_map(ms):
    out = {}
    for m in ms:
        a = out.setdefault(m["map"], {
            "map": m["map"], "codename": m["codename"], "matches": [], "W": 0, "L": 0, "D": 0,
            "K": 0, "Dth": 0, "shots": 0, "stop_w": 0.0, "speed_w": 0.0, "head": 0, "hits": 0,
            "speedHist": [0] * 5, "bursts": 0, "donut_pre": 0, "cw": [0, 0], "burst_len": [0] * 4,
            "impacts": [], "distance": [[0, 0, 0, 0] for _ in range(3)],
            "macro": {"rounds": 0, "fb_rounds": 0, "fb_w": 0, "fb_l": 0, "fblost_w": 0, "fblost_l": 0,
                      "post_rounds": 0, "post_w": 0, "post_l": 0, "retake_rounds": 0, "retake_w": 0,
                      "retake_l": 0, "adv": {"adv54": [0, 0], "adv43": [0, 0], "adv32": [0, 0]},
                      "trade_traded": 0, "trade_deaths": 0, "buy": {}},
        })
        a["matches"].append(m)
        a[m["result"]] += 1
        a["K"] += m["kills"]; a["Dth"] += m["deaths"]
        sh = m["shots"] or 0
        a["shots"] += sh; a["stop_w"] += m["stopRate"] * sh; a["speed_w"] += m["avgShotSpeed"] * sh
        a["head"] += m["headHits"]; a["hits"] += m["totalHits"]
        a["speedHist"] = [x + y for x, y in zip(a["speedHist"], m["speedHist"])]
        a["bursts"] += m["bursts"]; a["donut_pre"] += m["donut"]["pre"]
        a["cw"] = [x + y for x, y in zip(a["cw"], m["crouch_cw_raw"])]
        a["burst_len"] = [x + y for x, y in zip(a["burst_len"], m["burst_len"])]
        a["impacts"].extend(m["impacts"])
        for i in range(3):
            d = m["distance"][i]
            vals = [d["kills"], d["hits"], d["dmg"], d["head"]] if isinstance(d, dict) else list(d)
            a["distance"][i] = [p + q for p, q in zip(a["distance"][i], vals)]
        mc = m["macro"]
        for k in ("rounds", "fb_rounds", "fb_w", "fb_l", "fblost_w", "fblost_l", "post_rounds",
                  "post_w", "post_l", "retake_rounds", "retake_w", "retake_l",
                  "trade_traded", "trade_deaths"):
            a["macro"][k] += mc[k]
        for k in ("adv54", "adv43", "adv32"):
            a["macro"]["adv"][k] = [x + y for x, y in zip(a["macro"]["adv"][k], mc["adv"][k])]
        for row in mc["buy"]:
            b = a["macro"]["buy"].setdefault(row[0], [0, 0])
            b[0] += row[1]; b[1] += row[2]
    for a in out.values():
        a["stopRate"] = round(a["stop_w"] / a["shots"], 1) if a["shots"] else None
        a["avgSpeed"] = round(a["speed_w"] / a["shots"], 1) if a["shots"] else None
        a["hsRate"] = pct(a["head"], a["hits"])
        a["crouch_rate"] = pct(a["donut_pre"], a["bursts"])
        a["crouch_win"] = pct(a["cw"][0], a["cw"][0] + a["cw"][1])
        ic = {"head": 0, "body": 0, "leg": 0, "miss": 0}
        miss = []
        for p in a["impacts"]:
            ic[p["type"]] = ic.get(p["type"], 0) + 1
            if p["type"] == "miss":
                miss.append(p)
        a["impact_counts"] = ic
        a["impact_total"] = sum(ic.values())
        a["miss_bias"] = ({"x": round(sum(p["x"] for p in miss) / len(miss), 1),
                           "y": round(sum(p["y"] for p in miss) / len(miss) - 156, 1)}
                          if miss else None)
        hits = [p for p in a["impacts"] if p["type"] != "miss"]
        allp = list(a["impacts"])
        a["hit_bias"] = ({"x": round(sum(p["x"] for p in hits) / len(hits), 1),
                          "y": round(sum(p["y"] for p in hits) / len(hits) - 156, 1)}
                         if hits else None)
        a["all_bias"] = ({"x": round(sum(p["x"] for p in allp) / len(allp), 1),
                          "y": round(sum(p["y"] for p in allp) / len(allp) - 156, 1)}
                         if allp else None)
    return out


def macro_rates(a):
    mc = a["macro"]
    return {
        "fbRate": pct(mc["fb_rounds"], mc["rounds"]), "fbWin": pct(mc["fb_w"], mc["fb_rounds"]),
        "postPlant": pct(mc["post_w"], mc["post_rounds"]), "retake": pct(mc["retake_w"], mc["retake_rounds"]),
        # 取り切り率は 到達したラウンド全体 (勝+敗) を分母にする
        "adv54": pct(mc["adv"]["adv54"][0], mc["adv"]["adv54"][0] + mc["adv"]["adv54"][1]),
        "adv43": pct(mc["adv"]["adv43"][0], mc["adv"]["adv43"][0] + mc["adv"]["adv43"][1]),
        "adv32": pct(mc["adv"]["adv32"][0], mc["adv"]["adv32"][0] + mc["adv"]["adv32"][1]),
        "trade": pct(mc["trade_traded"], mc["trade_deaths"]),
    }


def f(v, suf="%"):
    return f"{v}{suf}" if v is not None else "—"


CSS = """
:root{--bg:#0e0c1a;--panel:#17142a;--panel2:#1f1b36;--ink:#eceaf7;--muted:#9a94b8;--line:#2e2950;
--accent:#8b7ff0;--accent2:#b7aef7;--green:#3ecf6e;--pink:#f472b6;--red:#fb5e5e;--yellow:#facc15;--cyan:#67e8f9}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);
font-family:"Zen Kaku Gothic New","Hiragino Kaku Gothic ProN",sans-serif}
.wrap{max-width:1080px;margin:0 auto;padding:24px 16px 64px}
h1{font-size:26px;margin:8px 0 4px}h2{font-size:20px;margin:36px 0 10px;border-left:4px solid var(--accent);padding-left:10px}
h3{font-size:16px;margin:22px 0 8px;color:var(--accent2)}
.sub{color:var(--muted);font-size:13px}
.cards{display:flex;flex-wrap:wrap;gap:10px;margin:16px 0}
.card{background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:12px 16px;min-width:130px}
.card .v{font-size:22px;font-weight:700}.card .k{color:var(--muted);font-size:12px}
table{border-collapse:collapse;width:100%;margin:8px 0 16px;font-size:13px}
th,td{border:1px solid var(--line);padding:6px 8px;text-align:right}
th{background:var(--panel2);color:var(--muted);font-weight:600}
td:first-child,th:first-child{text-align:left}
tr td{background:var(--panel)}
a{color:var(--cyan)} .win{color:var(--green)} .lose{color:var(--red)}
.bar{display:flex;height:14px;border-radius:4px;overflow:hidden;margin:4px 0 2px}
.bar div{height:100%}
.legend{color:var(--muted);font-size:12px}
.panel{background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:14px 16px;margin:10px 0}
.flex{display:flex;flex-wrap:wrap;gap:16px}.flex>*{flex:1;min-width:300px}
@media(max-width:640px){
table{display:block;overflow-x:auto;-webkit-overflow-scrolling:touch}
th,td{white-space:nowrap}
.flex>*{min-width:0;flex-basis:100%}
}
"""


def scatter_svg(a):
    cols = {"head": "#f472b6", "body": "#8b7ff0", "leg": "#facc15", "miss": "#fb5e5e"}
    pts = []
    for p in a["impacts"]:
        x = max(-130, min(130, p["x"])); y = max(-10, min(190, p["y"]))
        pts.append(f'<circle cx="{200 + x * 1.4:.0f}" cy="{300 - y * 1.55:.0f}" r="3" fill="{cols[p["type"]]}" fill-opacity="0.75"/>')
    sil = ('<g stroke="#9a94b8" fill="none" stroke-width="2">'
           '<circle cx="200" cy="42" r="24"/>'
           '<path d="M168 78 Q200 62 232 78 L240 170 L214 170 L210 282 L188 282 L184 170 L160 170 Z"/></g>')
    mb = a["miss_bias"]

    def _dot(b, col):
        return (f'<circle cx="{200 + b["x"] * 1.4:.0f}" cy="{300 - (b["y"] + 156) * 1.55:.0f}" r="7" fill="none" stroke="{col}" stroke-width="2"/>'
                if b else "")

    mb_dot = _dot(mb, "#fff") + _dot(a.get("hit_bias"), "#3ecf6e") + _dot(a.get("all_bias"), "#67e8f9")
    return (f'<svg viewBox="0 0 400 320" style="width:100%;max-width:380px;background:var(--panel2);border-radius:8px">'
            f'{sil}{"".join(pts)}{mb_dot}</svg>')


def build_site(matches, zone, skipped_matches):
    PM = per_map(matches)
    TOTAL = per_map([{**m, "map": "ALL"} for m in matches])["ALL"]
    NOW = datetime.now().strftime("%Y-%m-%d %H:%M")
    H = []
    H.append(f"""<!DOCTYPE html><html lang="ja"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>VRFカルテ リプレイ分析 (.vrf) — 全体サマリー</title><style>{CSS}</style></head><body><div class="wrap">""")
    H.append("<h1>VRFカルテ リプレイ分析（.vrf）</h1>")
    H.append(f'<p class="sub">最終更新: {NOW} ／ 対象試合数: {len(matches)}試合'
             f' ／ 対象: 最初に選択したプレイヤー（全試合共通）</p>')
    recent = matches[-10:][::-1]
    H.append("<h2>直近10試合（個別ダッシュボード）</h2><table><tr><th>マップ</th><th>エージェント</th><th>スコア</th><th>結果</th><th>K/D</th><th>停止率</th><th>HS率</th><th></th></tr>")
    for m in recent:
        cls = "win" if m["result"] == "W" else "lose" if m["result"] == "L" else ""
        H.append(f"<tr><td>{m['map']}</td><td>{m['agent']}</td><td>{m['score'][0]}-{m['score'][1]}</td>"
                 f"<td class=\"{cls}\">{m['result']}</td><td>{m['kills']}/{m['deaths']}</td>"
                 f"<td>{f(m['stopRate'])}</td><td>{f(m['hsRate'])}</td>"
                 f"<td><a href=\"matches/{m['dashboard']}\">開く</a></td></tr>")
    H.append("</table>")
    mr = macro_rates(TOTAL)
    H.append('<div class="cards">')
    for k, v in [("試合", f"{len(matches)}"), ("勝敗", f"{TOTAL['W']}W-{TOTAL['L']}L-{TOTAL['D']}D"),
                 ("通算K/D", f"{TOTAL['K']}/{TOTAL['Dth']} ({round(TOTAL['K']/max(1,TOTAL['Dth']),2)})"),
                 ("完全停止発砲率", f(TOTAL["stopRate"])), ("HS率", f(TOTAL["hsRate"])),
                 ("しゃがみ撃ち率", f(TOTAL["crouch_rate"])), ("しゃがみ撃ち勝率", f(TOTAL["crouch_win"])),
                 ("FB率", f(mr["fbRate"])), ("トレード率", f(mr["trade"]))]:
        H.append(f'<div class="card"><div class="v">{v}</div><div class="k">{k}</div></div>')
    H.append("</div>")
    H.append('<p class="sub">しゃがみ撃ちの定義: バースト開始時点で0.5秒以上キープしたしゃがみ状態で撃ち始めたもの。</p>')
    if skipped_matches:
        H.append('<p class="sub">集計から外れた試合:</p><ul class="sub">')
        for s in skipped_matches:
            H.append(f"<li>{s.get('file', s.get('label', ''))}: {s.get('reason', s.get('status', ''))}</li>")
        H.append("</ul>")

    H.append("<h2>マップ別サマリー</h2><table><tr><th>マップ</th><th>試合</th><th>勝敗</th><th>K/D</th><th>停止率</th><th>HS率</th><th>しゃがみ率/勝率</th></tr>")
    for name, a in sorted(PM.items(), key=lambda kv: -len(kv[1]["matches"])):
        H.append(f"<tr><td>{name}</td><td>{len(a['matches'])}</td><td>{a['W']}W-{a['L']}L-{a['D']}D</td>"
                 f"<td>{a['K']}/{a['Dth']}</td><td>{f(a['stopRate'])}</td><td>{f(a['hsRate'])}</td>"
                 f"<td>{f(a['crouch_rate'])}/{f(a['crouch_win'])}</td></tr>")
    H.append("</table>")

    for name, a in sorted(PM.items(), key=lambda kv: -len(kv[1]["matches"])):
        r = macro_rates(a)
        H.append(f'<h2>{name}（{len(a["matches"])}試合 / {a["W"]}W-{a["L"]}L-{a["D"]}D）</h2>')
        H.append('<div class="panel"><h3>勝因・敗因（マクロ指標）</h3>')
        H.append("<table><tr><th>FB率</th><th>FB後勝率</th><th>5v4取切</th><th>4v3取切</th><th>3v2取切</th><th>設置後</th><th>リテイク</th><th>トレード率</th></tr>")
        H.append(f"<tr><td>{f(r['fbRate'])}</td><td>{f(r['fbWin'])}</td><td>{f(r['adv54'])}</td><td>{f(r['adv43'])}</td>"
                 f"<td>{f(r['adv32'])}</td><td>{f(r['postPlant'])}</td><td>{f(r['retake'])}</td><td>{f(r['trade'])}</td></tr></table>")
        buy_rows = "".join(f"<tr><td>{k}</td><td>{v[0]}勝</td><td>{v[1]}敗</td></tr>" for k, v in a["macro"]["buy"].items())
        H.append(f"<table><tr><th>カテゴリ別勝敗（macro buy）</th><th>勝</th><th>敗</th></tr>{buy_rows}</table></div>")
        hist = a["speedHist"]; tot = sum(hist) or 1
        seg_cols = ["#3ecf6e", "#67e8f9", "#facc15", "#f472b6", "#fb5e5e"]
        seg_labels = ["<30 (停止)", "30-60", "60-120", "120-250", "250+"]
        bar = "".join(f'<div style="width:{hist[i]/tot*100:.1f}%;background:{seg_cols[i]}"></div>' for i in range(5))
        bl = a["burst_len"]; bt = sum(bl) or 1
        bl_txt = " / ".join(f"{['1発','2-3発','4-6発','7発+'][i]} {round(bl[i]/bt*100)}%" for i in range(4))
        H.append('<div class="panel"><h3>ストッピング等</h3>')
        H.append(f"<p>完全停止発砲率: <b>{f(a['stopRate'])}</b> ／ 平均発砲時速度: {a['avgSpeed']}<br>"
                 f"発砲時速度ヒストグラム（全{sum(hist)}発）:</p><div class=\"bar\">{bar}</div>"
                 f"<p class=\"legend\">{' ・ '.join(f'{seg_labels[i]} {round(hist[i]/tot*100)}%' for i in range(5))}</p>"
                 f"<p>バースト長分布: {bl_txt}（全{a['bursts']}バースト）</p></div>")
        ic = a["impact_counts"]; it = a["impact_total"] or 1
        H.append('<div class="panel"><h3>着弾分布</h3><div class="flex"><div>')
        H.append(scatter_svg(a))
        H.append('</div><div><table><tr><th>部位</th><th>件数</th><th>割合</th></tr>')
        for t, lab in [("head", "ヘッド"), ("body", "ボディ"), ("leg", "レッグ"), ("miss", "ミス")]:
            H.append(f"<tr><td>{lab}</td><td>{ic[t]}</td><td>{round(ic[t]/it*100,1)}%</td></tr>")
        mb = a["miss_bias"]; hb2 = a.get("hit_bias"); ab2 = a.get("all_bias")
        if mb:
            txt = f"ミス重心: x={mb['x']} / y={mb['y']}（白丸）"
            if hb2: txt += f" ・ ヒット重心: x={hb2['x']} / y={hb2['y']}（緑丸）"
            if ab2: txt += f" ・ 総合重心: x={ab2['x']} / y={ab2['y']}（水色丸）"
            H.append(f"</table><p>{txt}</p>")
        else:
            H.append("</table>")
        H.append("<table><tr><th>距離帯</th><th>キル</th><th>命中</th><th>与ダメ</th><th>ヘッド</th></tr>")
        for i, lab in enumerate(["近距離 (<15m)", "中距離 (15-30m)", "遠距離 (30m+)"]):
            d = a["distance"][i]
            H.append(f"<tr><td>{lab}</td><td>{d[0]}</td><td>{d[1]}</td><td>{d[2]}</td><td>{d[3]}</td></tr>")
        H.append("</table></div></div></div>")
        za = zone["per_map"].get(name)
        if za:
            H.append('<div class="panel"><h3>得意／苦手ゾーン</h3><table><tr><th>ゾーン</th><th>K</th><th>D</th><th>件数</th><th>撃ち合い勝率</th><th>判定</th></tr>')
            for zn, z in sorted(za["zones"].items(), key=lambda kv: -kv[1]["n"]):
                judge = "得意傾向" if z["n"] >= 6 and z["wr"] >= 60 else "苦手傾向" if z["n"] >= 6 and z["wr"] < 45 else "互角圏" if z["n"] >= 6 else "サンプル不足"
                cls = ' class="win"' if judge == "得意傾向" else ' class="lose"' if judge == "苦手傾向" else ""
                H.append(f"<tr><td>{zn}</td><td>{z['K']}</td><td>{z['D']}</td><td>{z['n']}</td><td>{z['wr']}%</td><td{cls}>{judge}</td></tr>")
            H.append("</table><p class=\"legend\">サイト名は地理方向表記（A/B対応は未確定）。自己デスは除外。</p></div>")
        H.append("<h3>試合一覧</h3><table><tr><th>ファイル</th><th>スコア</th><th>結果</th><th>エージェント</th><th>K/D</th><th>停止率</th><th>HS率</th><th>ダッシュボード</th></tr>")
        for m in a["matches"]:
            cls = ' class="win"' if m["result"] == "W" else ' class="lose"' if m["result"] == "L" else ""
            H.append(f"<tr><td>{m['label']}</td><td>{m['score'][0]}-{m['score'][1]}</td><td{cls}>{m['result']}</td>"
                     f"<td>{m['agent']}</td><td>{m['kills']}/{m['deaths']}</td><td>{f(m['stopRate'])}</td><td>{f(m['hsRate'])}</td>"
                     f"<td><a href=\"matches/{m['dashboard']}\">開く</a></td></tr>")
        H.append("</table>")

    H.append('<p class="sub">データ: .vrf パース実データの合算のみ。推測値は含まない。個別試合の詳細は各ダッシュボード参照。</p>')
    H.append("</div></body></html>")
    return "\n".join(H)


def main():
    manifest = json.load(open(MANIFEST, encoding="utf-8"))
    subject = manifest["subject"]
    matches = []
    skipped = list(manifest.get("skipped", []))
    for entry in manifest["matches"]:
        try:
            matches.append(build_match_record(entry, subject))
        except Exception as e:
            skipped.append({"file": entry["label"], "reason": f"集計に失敗しました ({type(e).__name__}: {e})"})
            print(f"[集計スキップ] {entry['label']}: {e}")
    if not matches:
        print("[エラー] 集計できる試合がありませんでした。")
        raise SystemExit(1)
    zone = zone_aggregate([{"label": m["label"], "dir": m["dir"]} for m in matches], subject)
    for s in zone["skipped"]:
        skipped.append({"file": s["label"], "reason": f"ゾーン分析をスキップしました ({s.get('status', '')})"})
    html = build_site(matches, zone, skipped)
    out_path = OUT_DIR / "index.html"
    out_path.write_text(html, encoding="utf-8")
    W = sum(1 for m in matches if m["result"] == "W")
    L = sum(1 for m in matches if m["result"] == "L")
    D = sum(1 for m in matches if m["result"] == "D")
    K = sum(m["kills"] for m in matches)
    Dth = sum(m["deaths"] for m in matches)
    print(f"サマリーを生成しました: {out_path}")
    print(f"集計: {len(matches)}試合 / {W}勝{L}敗{D}分 / 通算 {K}K {Dth}D")
    for m in matches:
        print(f"  - {m['label']}: {m['map']} {m['score'][0]}-{m['score'][1]} {m['result']} "
              f"{m['agent']} K{m['kills']}/D{m['deaths']}")


if __name__ == "__main__":
    main()
