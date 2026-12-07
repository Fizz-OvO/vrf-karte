import json, math, bisect
import numpy as np
import os
BASE = os.environ.get("VRF_BASE", ".")
a1 = json.load(open(BASE + "/analysis1.json"))
a2 = json.load(open(BASE + "/analysis2.json"))
hdr = json.load(open(BASE + "/header.json"))
combat = json.load(open(BASE + "/combat.json"))
AGENTS = {"e370fa57-4757-3604-3648-499e1f642d3f": "Gekko", "dade69b4-4f5a-8528-247b-219e5a1facd6": "Fade", "5f8d3a7f-467b-97f3-062c-13acf203c006": "Breach", "cc8b64c8-4b25-4ff9-6e7f-37b4da43d235": "Deadlock", "b444168c-4e35-8076-db47-ef9bf368f384": "Tejo", "f94c3b30-42be-e959-889c-5aa313dba261": "Raze", "22697a3d-45bf-8dd7-4fec-84a9e28c69d7": "Chamber", "601dbbe7-43ce-be57-2a40-4abd24953621": "KAY/O", "6f2a04ca-43e0-be17-7f36-b3908627744d": "Skye", "117ed9e3-49f3-6512-3ccf-0cada7e3823b": "Cypher", "320b2a48-4d9b-a075-30f1-1f93a9b638fa": "Sova", "7c8a4701-4de6-9355-b254-e09bc2a34b72": "Miks", "1e58de9c-4950-5125-93e9-a0aee9f98746": "Killjoy", "95b78ed7-4637-86d9-7e41-71ba8c293152": "Harbor", "efba5359-4016-a1e5-7626-b1ae76895940": "Vyse", "707eab51-4836-f488-046a-cda6bf494859": "Viper", "ddd5a15c-4fbe-42fa-3789-11a55ca5ee04": "Hush", "eb93336a-449b-9c1b-0a54-a891f7921d69": "Phoenix", "92eeef5d-43b5-1d4a-8d03-b3927a09034b": "Veto", "41fb69c1-4189-7b37-f117-bcaf1e96f1bf": "Astra", "9f0d8ba9-4140-b941-57d3-a7ad57c6b417": "Brimstone", "0e38b510-41a8-5780-5e8f-568b2a4f2d6c": "Iso", "1dbf2edd-4729-0984-3115-daa5eed44993": "Clove", "bb2a4828-46eb-8cd1-e765-15848195d751": "Neon", "7f94d92c-4234-0a36-9646-3a87eb8b5c89": "Yoru", "df1cb487-4902-002e-5c17-d28e83e78588": "Waylay", "569fdd95-4d10-43ab-ca70-79becc718b46": "Sage", "a3bfb853-43b2-7238-a4f1-ad90e9e46bcc": "Reyna", "8e253930-4c05-31dd-1b6c-968525494517": "Omen", "add6443a-41bd-e414-f6ad-e58d267f4e95": "Jett"}
subj_agent = {pl["subject"]: AGENTS.get(pl["characterId"].lower(), "?") for pl in hdr["playerLoadouts"]}
players = {int(k): v for k, v in a1["players"].items()}
char_to_ps = {int(k): v for k, v in a1["char_to_ps"].items()}
ps_to_char = {v: k for k, v in char_to_ps.items()}
crouch = {int(k): [[int(t), bool(v)] for t, v in v] for k, v in a1["crouch"].items()}
crouch_times = {g: [c[0] for c in lst] for g, lst in crouch.items()}
round_starts = a2["round_starts"]
def round_of(t):
    i = bisect.bisect_right(round_starts, t) - 1
    return i + 1 if i >= 0 else 0
subj_team = {}
for outer, rounds in combat.items():
    for rrec in rounds.values():
        for rep in rrec["reports"].values():
            for inter in (rep.get("Interactions") or {}).values():
                if inter.get("Subject") and inter.get("Team"):
                    subj_team[inter["Subject"]] = inter["Team"]
ps_team = {ps: subj_team.get(rec["subject"]) for ps, rec in players.items()}

mv = np.load(BASE + "/movement_arrays.npz")
series = {}
for g in char_to_ps:
    series[g] = {k: mv[f"{g}_{k}"] for k in ("t", "x", "y", "z", "vx", "vy", "yaw", "pitch")}
def idx_at(g, t):
    s = series[g]; i = int(np.searchsorted(s["t"], t, side="right") - 1)
    return max(i, 0)
def pos_at(g, t):
    s = series[g]; i = idx_at(g, t)
    return (float(s["x"][i]), float(s["y"][i]), float(s["z"][i]))
def speed_at(g, t):
    s = series[g]; i = idx_at(g, t)
    return math.hypot(float(s["vx"][i]), float(s["vy"][i]))
def crouch_at(g, t):
    lst = crouch.get(g, []); ts = crouch_times.get(g, [])
    i = bisect.bisect_right(ts, t) - 1
    return lst[i][1] if i >= 0 else False
def crouch_start(g, t):
    lst = crouch.get(g, []); ts = crouch_times.get(g, [])
    i = bisect.bisect_right(ts, t) - 1
    if i >= 0 and lst[i][1]:
        return lst[i][0]
    return None

CROUCH_MIN_MS = 500  # a crouch segment must last >=0.5s to count as crouch shooting
def crouch_seg_dur(g, t):
    lst = crouch.get(g, []); ts = crouch_times.get(g, [])
    i = bisect.bisect_right(ts, t) - 1
    if i < 0 or not lst[i][1]: return 0
    end = lst[i + 1][0] if i + 1 < len(lst) else t + 10 ** 9
    return end - lst[i][0]

kills = sorted(a2["kills"], key=lambda k: k["t"])
damage = sorted(a2["damage"], key=lambda d: d["t"])
death_times = {}
for k in kills:
    death_times.setdefault(k["killed_char"], []).append(k["t"])
def alive_at(g, t):
    return all(not (dt - 1000 <= t <= dt + 3500) for dt in death_times.get(g, []))

GUN_CATS = {"sidearm", "rifle", "smg", "sniper", "shotgun", "heavy"}
ICON_WEAPON = {"DmgType_AK": "Vandal", "DmgType_ACR": "Phantom", "DmgType_Glock": "Classic",
               "DmgType_Luger": "Ghost", "DmgType_PumpShotgun": "Bucky", "DmgType_AutomaticShotgun": "Judge",
               "DmgType_AssaultRifleBurst": "Bulldog", "DmgType_Revolver": "Sheriff", "DmgType_LeverAction": "Marshal",
               "DmgType_BoltAction": "Operator", "DmgType_DMR": "Guardian", "DmgType_Carbine": "Spectre", "DmgType_Vector": "Stinger"}
def weapon_name(icon):
    if not icon: return "—"
    base = icon.split("/")[-1].replace(".DmgType_", ".").split(".")[0] if "/" in icon else icon
    key = icon.split("/")[-1].split(".")[0]
    return ICON_WEAPON.get(key, key.replace("DmgType_", ""))

sm_states = {int(k): v for k, v in a2["sm_states"].items()}
print("sm actor keys sample:", sorted(sm_states.keys())[:14], "| char guids:", sorted(char_to_ps.keys()))
EQUIP_SET = {"EquipState", "EquipDelayState", "State_EquipDelay", "FirstEquipDelayState", "EquipFastDelayState", "EquipNormalDelayState", "TimedState_EquipDelay", "EquipState_Recovery", "Suppression_WaitForEquip", "TargetingToggle_WaitForEquipState"}
GUN_OK = {"ReadyingState", "InactiveState", "IdleState", "Gun_State_Idle", "Gun_State_Equipped", "FiringState", "SecondaryModeFiringState", "ZoomedFiringState", "ZoomStateLevel1", "ZoomStateLevel2", "ZoomStateUnzoomed", "ZoomStateInactive", "ZoomStateDisabled", "BufferedZoomLevel1", "BufferedZoomLevel2", "BufferedZoomLevelUnzoomed", "guid:0", "Sprint_State_Idle", "Sprint_State_Sprinting", "Slide_State_Idle", "Slide_State_Sliding", "Sync_Sprint_State_Sliding", "FirstAttackIdle", "WaitForPrimaryTrigger", "HandsAnimationState", "MultiTransitionState", "SyncStateMachineStartState", "SyncStateMachineEndState", "State_AutoEquip", "Gun_State_ReEquipGun", "Gun_State_Stowed", "Prime_Idle", "Prime_Primed", "Prime_Priming", "State_WaitForPrimed"}
item_owner = {int(k): v for k, v in json.load(open(BASE + "/item_owner.json")).items()}
char_items = {}
for item, ch in item_owner.items():
    char_items.setdefault(ch, []).append(item)
def item_state_at(item, t):
    lst = sm_states.get(item)
    if not lst: return None, None
    ts = [x[0] for x in lst]
    i = bisect.bisect_right(ts, t) - 1
    if i < 0: return None, None
    return lst[i][1], lst[i][0]
GUN_ITEMS = {}
for item, ch in item_owner.items():
    sts = {st for _, st in sm_states.get(item, [])}
    if "FiringState" in sts or "ReloadState" in sts or "SecondaryModeFiringState" in sts or "ZoomedFiringState" in sts:
        GUN_ITEMS.setdefault(ch, []).append(item)
def classify_death(g, t):
    rs = round_starts[bisect.bisect_right(round_starts, t) - 1] if round_starts else 0
    states = []
    for item in GUN_ITEMS.get(g, []):
        for tt in (t, t - 400):
            st, since = item_state_at(item, tt)
            if st and since is not None and since >= rs - 1500:
                states.append((st, since))
    if not states: return None, ""
    names = [st for st, _ in states]
    if "ReloadState" in names: return "RELOAD_CAUGHT", "Reload window"
    for st, since in states:
        if st in EQUIP_SET: return "EQUIP_SWAP", "Equipping (" + str(t - since) + "ms)"
    ready = [st for st in names if st in GUN_OK]
    if not ready:
        recent_unequip = any(st in ("UnequipState", "UnequipDelayState", "UnequipDelay", "Gun_State_Stowed", "InactiveState") and t - since <= 1200 for st, since in states)
        if recent_unequip: return "ABILITY_IN_HAND", "武器をしまった直後（推定）"
    return None, ""


WEAPON_TABLE = {"DmgType_AK": (40, 4.0), "DmgType_ACR": (39, 4.0), "DmgType_Glock": (26, 3.0),
                "DmgType_Luger": (30, 3.5), "DmgType_Revolver": (55, 2.89), "DmgType_LeverAction": (101, 2.0),
                "DmgType_BoltAction": (150, 1.7), "DmgType_DMR": (65, 3.0), "DmgType_Carbine": (26, 3.0),
                "DmgType_Vector": (27, 2.48), "DmgType_AssaultRifleBurst": (35, 4.0)}
def region_of(d, rel):
    key = (d.get("icon") or "").split("/")[-1].split(".")[0]
    if key in WEAPON_TABLE and d.get("dmg"):
        base, hm = WEAPON_TABLE[key]
        ratio = d["dmg"] / base
        if ratio >= hm * 0.75: return "head"
        if ratio <= 0.80: return "leg"
        return "body" if rel >= 25 else "leg"
    return "head" if rel >= 60 else "body" if rel >= 15 else "leg"

def burst_classify(g, shots):
    bursts = []
    cur = []
    for s in shots:
        if cur and s["t"] - cur[-1]["t"] > 300:
            bursts.append(cur); cur = []
        cur.append(s)
    if cur: bursts.append(cur)
    donut = {"stand": 0, "mid": 0, "pre": 0}
    instant = 0
    for b in bursts:
        t0 = b[0]["t"]; tend = b[-1]["t"]
        if crouch_at(g, t0) and crouch_seg_dur(g, t0) >= CROUCH_MIN_MS:
            donut["pre"] += 1
            cs = crouch_start(g, t0)
            if cs is not None and t0 - cs <= 180: instant += 1
        else:
            went = crouch_at(g, t0) or any(crouch_at(g, s["t"]) for s in b[1:]) or (crouch_start(g, tend) is not None and crouch_start(g, tend) >= t0)
            donut["mid" if went else "stand"] += 1
    return bursts, donut, instant

results = {}
for ps, rec in players.items():
    g = ps_to_char[ps]
    agent = subj_agent[rec["subject"]]
    my_kills = [k for k in kills if k["killer_char"] == g]
    my_deaths = [k for k in kills if k["killed_char"] == g]
    my_shots = sorted([s for s in a1["shots"] if s["ps"] == ps and s["cat"] in GUN_CATS and s["eq"]], key=lambda s: s["t"])
    speeds = [speed_at(g, s["t"]) for s in my_shots]
    hist = [0] * 5
    for v in speeds:
        hist[0 if v < 30 else 1 if v < 60 else 2 if v < 120 else 3 if v < 250 else 4] += 1
    stop_rate = (sum(1 for v in speeds if v < 30) / len(speeds) * 100) if speeds else 0
    avg_speed = float(np.mean(speeds)) if speeds else 0
    bursts, donut, instant = burst_classify(g, my_shots)
    nb = max(1, len(bursts))
    bl = [0, 0, 0, 0]
    for b in bursts:
        n = len(b); bl[0 if n == 1 else 1 if n <= 3 else 2 if n <= 6 else 3] += 1
    burst_dist = [round(x / nb * 100) for x in bl]
    # damage dealt
    my_dmg = [d for d in damage if d["damager_ps"] == ps and d["victim_char"] in char_to_ps]
    hits = len(my_dmg); dmg_sum = sum(d["dmg"] or 0 for d in my_dmg)
    head = body = leg = 0
    dist_b = {"near": [0, 0, 0, 0], "mid": [0, 0, 0, 0], "far": [0, 0, 0, 0]}  # kills, hits, dmg, head
    impacts = []
    preaims = []
    shot_times = [s["t"] for s in my_shots]
    for d in my_dmg:
        vc = d["victim_char"]; vp = pos_at(vc, d["t"])
        if not d["impact"]:
            if d["killed"]:
                dist_b["mid"][0] += 0  # kill without impact point: counted in K/D only
            continue
        rel = d["impact"]["z"] - vp[2]; aheight = rel + 84
        band = region_of(d, rel)
        if band == "head": head += 1
        elif band == "body": body += 1
        else: leg += 1
        dist_m = math.dist(d["origin"].values(), vp) / 100 if d["origin"] else 0
        bk = "near" if dist_m < 15 else "mid" if dist_m < 30 else "far"
        dist_b[bk][1] += 1; dist_b[bk][2] += d["dmg"] or 0
        if band == "head": dist_b[bk][3] += 1
        if d["killed"]: dist_b[bk][0] += 1
        # lateral offset in shooter frame
        si = bisect.bisect_right(shot_times, d["t"]) - 1
        if si >= 0 and d["t"] - shot_times[si] <= 120:
            s = my_shots[si]
            vx, vy = s["vec"]["x"], s["vec"]["y"]
            n = math.hypot(vx, vy) or 1; ux, uy = vx / n, vy / n
            ox, oy = d["impact"]["x"] - vp[0], d["impact"]["y"] - vp[1]
            lat = ox * uy - oy * ux
            impacts.append({"x": round(lat, 1), "y": round(aheight, 1), "type": band})
            # preaim: view dir vs direction to victim chest
            yaw = math.radians(s["rot"]["yaw"]); pitch = math.radians(s["rot"]["pitch"])
            view = (math.cos(pitch) * math.cos(yaw), math.cos(pitch) * math.sin(yaw), math.sin(pitch))
            tv = (vp[0] - s["loc"]["x"], vp[1] - s["loc"]["y"], (vp[2] + 50) - s["loc"]["z"])
            tn = math.sqrt(sum(c * c for c in tv)) or 1
            tv = tuple(c / tn for c in tv)
            dot = max(-1, min(1, sum(a * b for a, b in zip(view, tv))))
            preaims.append(math.degrees(math.acos(dot)))
    # misses with identified target
    enemies = [c for c, p2 in char_to_ps.items() if ps_team[p2] != ps_team[ps]]
    dmg_times = sorted(d["t"] for d in my_dmg)
    misses = []
    for s in my_shots:
        di = bisect.bisect_left(dmg_times, s["t"])
        if di < len(dmg_times) and dmg_times[di] - s["t"] <= 130: continue
        o = s["loc"]; v = s["vec"]
        best = None
        for ec in enemies:
            if not alive_at(ec, s["t"]): continue
            ep = pos_at(ec, s["t"])
            tx, ty, tz = ep[0] - o["x"], ep[1] - o["y"], (ep[2] + 55) - o["z"]
            fwd = tx * v["x"] + ty * v["y"] + tz * v["z"]
            if fwd < 300 or fwd > 9000: continue
            px, py, pz = o["x"] + v["x"] * fwd, o["y"] + v["y"] * fwd, o["z"] + v["z"] * fwd
            perp = math.dist((px, py), (ep[0], ep[1]))
            if perp < 280 and (best is None or perp < best[0]):
                ux, uy = v["x"], v["y"]; nn = math.hypot(ux, uy) or 1; ux, uy = ux / nn, uy / nn
                lat = (ep[0] - o["x"]) * uy - (ep[1] - o["y"]) * ux
                best = (perp, -lat, pz - ep[2] + 84)
        if best:
            misses.append({"x": round(best[1], 1), "y": round(best[2], 1), "type": "miss"})
    impacts.extend(misses[:140])
    hs_rate = head / hits * 100 if hits else 0
    preaim = float(np.mean(preaims)) if preaims else 0
    # crouch win rate: bursts with a kill (won) vs bursts where player died shortly after (lost), by crouch class
    kill_times = sorted(k["t"] for k in my_kills)
    death_times_p = sorted(k["t"] for k in my_deaths)
    cw = {"pre": [0, 0], "mid": [0, 0], "stand": [0, 0]}
    for b in bursts:
        t0, tend = b[0]["t"], b[-1]["t"]
        if crouch_at(g, t0) and crouch_seg_dur(g, t0) >= CROUCH_MIN_MS: cls = "pre"
        elif any(crouch_at(g, x["t"]) for x in b[1:]): cls = "mid"
        else: cls = "stand"
        won = any(t0 - 200 <= kt <= tend + 600 for kt in kill_times)
        lost = any(t0 - 200 <= dt <= tend + 600 for dt in death_times_p)
        if won: cw[cls][0] += 1
        elif lost: cw[cls][1] += 1
    def wr(pair): return round(pair[0] / max(1, pair[0] + pair[1]) * 100)
    crouch_win = {"crouch": wr(cw["pre"]), "stand": wr(cw["stand"])}
    # timing deaths + engagement log
    timing = {"ability": 0, "equip": 0, "reload": 0}
    engage = []
    dmg_by_t = {}
    for d in my_dmg: dmg_by_t.setdefault(d["t"], d)
    for k in my_kills:
        cand = [d for d in my_dmg if d["killed"] and abs(d["t"] - k["t"]) <= 150]
        d = cand[0] if cand else None
        vc = k["killed_char"]; vp = pos_at(vc, k["t"]) if vc in series else (0, 0, 0)
        rel = (d["impact"]["z"] - vp[2]) if d and d["impact"] else 50
        band = region_of(d, rel) if d and d["impact"] else "body"
        engage.append({"r": round_of(k["t"]), "time": f"{k['t']//60000}:{(k['t']//1000)%60:02d}", "result": "KILL",
                       "weapon": weapon_name(d["icon"]) if d else "—", "part": band, "dmg": round(d["dmg"]) if d else 0,
                       "dist": round(math.dist(d["origin"].values(), vp) / 100, 1) if d and d["origin"] else 0,
                       "speed": round(speed_at(g, k["t"]), 1), "preaim": None, "posture": "crouch" if crouch_at(g, k["t"]) else "standing",
                       "tag": "WALLBANG" if d and d["wallpen"] else None, "detail": "—"})
    for k in my_deaths:
        tag, detail = classify_death(g, k["t"])
        if tag == "ABILITY_IN_HAND": timing["ability"] += 1
        elif tag == "EQUIP_SWAP": timing["equip"] += 1
        elif tag == "RELOAD_CAUGHT": timing["reload"] += 1
        killer = k["killer_char"]
        cand = [d for d in damage if d["killed"] and d["victim_char"] == g and abs(d["t"] - k["t"]) <= 150]
        d = cand[0] if cand else None
        engage.append({"r": round_of(k["t"]), "time": f"{k['t']//60000}:{(k['t']//1000)%60:02d}", "result": "DEATH",
                       "weapon": weapon_name(d["icon"]) if d else "—", "part": "—", "dmg": round(d["dmg"]) if d else 0,
                       "dist": round(math.dist(d["origin"].values(), pos_at(g, k["t"])) / 100, 1) if d and d["origin"] else 0,
                       "speed": round(speed_at(g, k["t"]), 1), "preaim": None, "posture": "crouch" if crouch_at(g, k["t"]) else "standing",
                       "tag": tag, "detail": detail if detail else "—"})
    engage.sort(key=lambda e: (e["r"], e["time"]))
    # crouch win rate: bursts won (burst contains a kill) by classification
    results[ps] = {
        "ps": ps, "subject": rec["subject"], "agent": agent, "team": ps_team[ps], "tier": rec.get("tier"),
        "kills": len(my_kills), "deaths": len(my_deaths),
        "shots": len(my_shots), "stopRate": round(stop_rate, 1), "avgShotSpeed": round(avg_speed, 1),
        "speedHist": hist, "hsRate": round(hs_rate, 1), "headHits": head, "totalHits": hits,
        "preaim": round(preaim, 1), "timingDeaths": timing["ability"] + timing["equip"] + timing["reload"],
        "timingTags": timing, "crouchDonut": {"standing": round(donut["stand"] / nb * 100), "mid": round(donut["mid"] / nb * 100), "pre": round(donut["pre"] / nb * 100)},
        "instantCrouch": round(donut["pre"] / nb * 100, 1),
        "burstDist": burst_dist, "crouchWin": crouch_win, "dmg": round(dmg_sum),
        "distance": [
            {"label": "近距離 (<15m)", "kills": dist_b["near"][0], "hits": dist_b["near"][1], "dmg": round(dist_b["near"][2]), "head": dist_b["near"][3]},
            {"label": "中距離 (15-30m)", "kills": dist_b["mid"][0], "hits": dist_b["mid"][1], "dmg": round(dist_b["mid"][2]), "head": dist_b["mid"][3]},
            {"label": "遠距離 (30m+)", "kills": dist_b["far"][0], "hits": dist_b["far"][1], "dmg": round(dist_b["far"][2]), "head": dist_b["far"][3]}],
        "engagements": engage[:14], "impacts": impacts,
    }
    print(agent, ps_team[ps], "K/D", len(my_kills), len(my_deaths), "shots", len(my_shots), "stop", round(stop_rate, 1), "HS", round(hs_rate, 1), "preaim", round(preaim, 1), "timing", timing)

json.dump(results, open(BASE + "/metrics_players.json", "w"))
print("saved metrics_players.json")
