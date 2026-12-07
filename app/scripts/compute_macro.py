import json, bisect
import os
BASE = os.environ.get("VRF_BASE", ".")
a1 = json.load(open(BASE + "/analysis1.json"))
a2 = json.load(open(BASE + "/analysis2.json"))
mp = json.load(open(BASE + "/metrics_players.json"))
players = {int(k): v for k, v in a1["players"].items()}
char_to_ps = {int(k): v for k, v in a1["char_to_ps"].items()}
ps_team = {int(k): v["team"] for k, v in mp.items()}
round_starts = a2["round_starts"]
MATCH_END = json.load(open(BASE + "/export-default/manifest.json"))["duration_ms"]
# --- Game-declared round winners (RoundResults.WinningTeam in events.ndjson) ---
# This is the authoritative source: the earlier heuristic below (elimination /
# detonation inference) mis-scored 5 of 29 matches (test3, batch2/m06, m09,
# m22, m23). Declared winners cover every round in all 29 parsed matches;
# the heuristic is kept only as a fallback for rounds with no declaration.
declared = {}
try:
    with open(BASE + "/export-default/events.ndjson") as f:
        for line in f:
            if '"RoundResults"' not in line:
                continue
            e = json.loads(line)
            rr = (e.get("payload") or {}).get("RoundResults")
            if rr:
                for u in rr.get("Updates", []):
                    declared[u["RoundNumber"]] = u["WinningTeam"]
except FileNotFoundError:
    pass
print(f"declared round winners: {len(declared)} (fallback heuristic for missing rounds only)")
kills = sorted(a2["kills"], key=lambda k: k["t"])
plants = a2["plants"]
shots_by_ps = {}
for sh in a1["shots"]:
    shots_by_ps.setdefault(sh["ps"], []).append(sh["t"])
dmg_by_ps = {}
for d in a2["damage"]:
    if d.get("damager_ps"):
        dmg_by_ps.setdefault(d["damager_ps"], []).append(d["t"])
def finally_dead(victim_char, t, end):
    """A 'death' is temporary (e.g. Clove ult down) if the victim acts again later in the round."""
    ps = char_to_ps[victim_char]
    for tt in shots_by_ps.get(ps, []):
        if t + 2000 < tt < end: return False
    for tt in dmg_by_ps.get(ps, []):
        if t + 2000 < tt < end: return False
    for kk in kills:
        if kk["killer_char"] == victim_char and t + 2000 < kk["t"] < end: return False
    return True
def round_of(t):
    i = bisect.bisect_right(round_starts, t) - 1
    return i + 1 if i >= 0 else 0
# attackers first half from planter team
planter_team = {}
for p in plants:
    guid = p["payload"]["BombPlanter"]["net_guid"]
    if guid not in char_to_ps:
        continue  # e.g. Wingman plant: planter is not a player char; skip team attribution for that round
    planter_team[round_of(p["t"])] = ps_team[char_to_ps[guid]]
first_half_atk = next((planter_team[r] for r in sorted(planter_team) if r <= 12), "Red")
def attackers(r):
    if r <= 12: return first_half_atk
    return "Blue" if first_half_atk == "Red" else "Red"
end_by_round = {e["new_round"]: e["t"] for e in a2["end_rounds"]}
rounds = []
winner_mismatches = []
NROUNDS = len(round_starts)
for r in range(1, NROUNDS + 1):
    start = round_starts[r - 1]
    end = round_starts[r] if r < NROUNDS else MATCH_END
    rk = [k for k in kills if start <= k["t"] < end]
    deaths = {"Red": 0, "Blue": 0}
    for k in rk:
        deaths[ps_team[char_to_ps[k["killed_char"]]]] += 1
    plant = next((p for p in plants if start <= p["t"] < end), None)
    atk = attackers(r)
    dfn = "Blue" if atk == "Red" else "Red"
    fifth = {}
    cnt = {"Red": 0, "Blue": 0}
    for k in rk:
        if not finally_dead(k["killed_char"], k["t"], end):
            continue
        tm = ps_team[char_to_ps[k["killed_char"]]]
        cnt[tm] += 1
        if cnt[tm] == 5: fifth[tm] = k["t"]
    detonation = False
    if plant:
        end_evt = next((e["t"] for e in a2["end_rounds"] if e["new_round"] == r), None)
        detonation = any(abs(k["t"] - (plant["t"] + 45000)) <= 2500 for k in rk) or (end_evt is not None and end_evt - plant["t"] >= 51500)
    elim_winner = None
    if len(fifth) == 2:
        elim_winner = "Blue" if fifth["Red"] < fifth["Blue"] else "Red"
    elif "Red" in fifth: elim_winner = "Blue"
    elif "Blue" in fifth: elim_winner = "Red"
    if elim_winner and not (detonation and fifth.get("Blue" if atk == "Red" else "Red", 0) >= (plant["t"] + 44500 if plant else 0)):
        winner = elim_winner
    elif detonation:
        winner = atk
    elif plant:
        winner = dfn
    else:
        winner = dfn
    heur_winner = winner
    # authoritative: game-declared winner (RoundNumber is 0-based); fall back to heuristic
    winner = declared.get(r - 1, heur_winner)
    if winner != heur_winner:
        winner_mismatches.append(r)
    fb = ps_team[char_to_ps[rk[0]["killer_char"]]] if rk else None
    rounds.append({"r": r, "winner": winner, "fb": fb, "plant_team": planter_team.get(r),
                   "kills": len(rk), "deaths": deaths, "atk": atk})
score = {"Red": sum(1 for x in rounds if x["winner"] == "Red"), "Blue": sum(1 for x in rounds if x["winner"] == "Blue")}
print("score:", score, "| first-half attackers:", first_half_atk,
      "| declared:", len(declared), "of", NROUNDS, "| heuristic mismatches (rounds):", winner_mismatches)
for x in rounds: print(x)

def team_macro(team, user_ps):
    my_rounds = rounds
    fb_rounds = [x for x in my_rounds if x["fb"] == team]
    fb_lost = [x for x in my_rounds if x["fb"] and x["fb"] != team]
    def wr(lst): 
        w = sum(1 for x in lst if x["winner"] == team)
        return (round(w / len(lst) * 100) if lst else 0, w, len(lst) - w)
    fb_rate = round(len(fb_rounds) / NROUNDS * 100)
    _, fbw, fbl = wr(fb_rounds)
    post = [x for x in my_rounds if x["plant_team"] == team]
    retake = [x for x in my_rounds if x["plant_team"] and x["plant_team"] != team]
    _, pw, pl_ = wr(post); _, rw, rl = wr(retake)
    # advantage conversion
    adv = {}
    for label, (a, b) in {"5v4": (5, 4), "4v3": (4, 3), "3v2": (3, 2)}.items():
        reached = []
        for x in my_rounds:
            start = round_starts[x["r"] - 1]
            end = round_starts[x["r"]] if x["r"] < NROUNDS else MATCH_END
            alive = {"Red": 5, "Blue": 5}
            hit = False
            for k in [k for k in kills if start <= k["t"] < end]:
                alive[ps_team[char_to_ps[k["killed_char"]]]] -= 1
                if alive[team] == a and alive["Blue" if team == "Red" else "Red"] == b:
                    hit = True; break
            if hit: reached.append(x)
        adv[label] = wr(reached)[0]
    # trade: user's deaths traded within 5s
    user_char = next(c for c, p in char_to_ps.items() if p == user_ps)
    my_deaths = [k for k in kills if k["killed_char"] == user_char]
    traded = 0
    for d in my_deaths:
        killer = d["killer_char"]
        if any(kk["killed_char"] == killer and 0 < kk["t"] - d["t"] <= 5000 and ps_team[char_to_ps[kk["killer_char"]]] == team for kk in kills):
            traded += 1
    trade = round(traded / len(my_deaths) * 100) if my_deaths else 0
    timeline = [{"r": x["r"], "win": x["winner"] == team, "fb": x["fb"] == team if x["fb"] else None, "plant": x["plant_team"] == team if x["plant_team"] else False} for x in my_rounds]
    return {"fbRate": fb_rate, "fbWin": wr(fb_rounds)[0], "adv54": adv["5v4"], "adv43": adv["4v3"], "adv32": adv["3v2"],
            "postPlant": wr(post)[0], "retake": wr(retake)[0], "trade": trade,
            "buy": [["FB取得ラウンド", fbw, fbl], ["FB喪失ラウンド", wr(fb_lost)[1], wr(fb_lost)[2]],
                    ["自チーム設置", pw, pl_], ["敵チーム設置（リテイク）", rw, rl]],
            "timeline": timeline, "matchScore": [score[team], score["Blue" if team == "Red" else "Red"]]}

macros = {}
for ps_str, v in mp.items():
    ps = int(ps_str)
    macros[ps_str] = team_macro(v["team"], ps)
json.dump({"rounds": rounds, "score": score, "macros": macros,
             "winner_source": "declared-RoundResults (heuristic fallback for undeclared rounds)",
             "declared_rounds": len(declared), "winner_mismatches": winner_mismatches},
            open(BASE + "/macro.json", "w"))
print("macro saved")
