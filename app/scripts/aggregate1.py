import json, sys, time
import os
BASE = os.environ.get("VRF_BASE", ".")
t0 = time.time()
players = {}          # ps_guid -> {subject, tier}
char_to_ps = {}       # char_guid -> ps_guid
crouch = {}           # char_guid -> [[time_ms, bool], ...] changes only
combat = {}           # outer_guid -> {round_idx: {"RoundNumber":n, "reports": {rep_idx: {...}}}}
shots = []
interaction_keys = set()
gamestate_rpi_sample = None

def merge_fastarray(store, fa):
    if not isinstance(fa, dict):
        return
    for upd in fa.get("Updates") or []:
        idx = upd.get("Index")
        if idx is None:
            continue
        cur = store.setdefault(idx, {})
        for k, v in upd.items():
            if k == "Index":
                continue
            cur[k] = v

with open(BASE + "/export-default/events.ndjson") as f:
    for line in f:
        if '"valorant_shot_received"' in line:
            e = json.loads(line)
            s = e["shot"]
            shots.append({
                "t": e["time_ms"],
                "ps": (s.get("firing_player_state") or {}).get("net_guid"),
                "loc": s.get("location"), "rot": s.get("rotation"),
                "vec": (s.get("attack_vectors") or [None])[0],
                "eq": (s.get("equippable") or {}).get("name"),
                "cat": (s.get("equippable") or {}).get("category"),
                "ammo": s.get("ammo_remaining"), "seed": s.get("random_seed"),
            })
            continue
        if '"export_group_received"' not in line:
            continue
        e = json.loads(line)
        path = e.get("export_group_path") or ""
        payload = e.get("payload") or {}
        if "BombPlayerState" in path:
            guid = e["actor_net_guid"]
            rec = players.setdefault(guid, {})
            if "Subject" in payload: rec["subject"] = payload["Subject"]
            if "CompetitiveTier" in payload: rec["tier"] = payload["CompetitiveTier"]
        elif "Bomb_CombatReportComponent" in path:
            outer = e.get("outer_net_guid")
            rounds = combat.setdefault(outer, {})
            rfa = payload.get("Rounds")
            if isinstance(rfa, dict):
                for upd in rfa.get("Updates") or []:
                    ridx = upd.get("Index")
                    if ridx is None: continue
                    rrec = rounds.setdefault(ridx, {"reports": {}})
                    if "RoundNumber" in upd: rrec["RoundNumber"] = upd["RoundNumber"]
                    reps = upd.get("Reports")
                    if isinstance(reps, dict):
                        for rupd in reps.get("Updates") or []:
                            repidx = rupd.get("Index")
                            if repidx is None: continue
                            rrep = rrec["reports"].setdefault(repidx, {})
                            for k, v in rupd.items():
                                if k == "Index": continue
                                if k == "Interactions" and isinstance(v, dict):
                                    istore = rrep.get("Interactions")
                                    if not isinstance(istore, dict):
                                        istore = {}
                                        rrep["Interactions"] = istore
                                    for iupd in v.get("Updates") or []:
                                        iidx = iupd.get("Index")
                                        if iidx is None: continue
                                        interaction_keys.update(iupd.keys())
                                        istore[iidx] = {kk: vv for kk, vv in iupd.items() if kk != "Index"}
                                else:
                                    rrep[k] = v
        elif e.get("kind") == "actor" and "_PC" in (e.get("class_path") or ""):
            guid = e["actor_net_guid"]
            ps = payload.get("PlayerState")
            if isinstance(ps, dict) and ps.get("net_guid"):
                char_to_ps[guid] = ps["net_guid"]
            if "CrouchHeld" in payload:
                lst = crouch.setdefault(guid, [])
                v = bool(payload["CrouchHeld"])
                if not lst or lst[-1][1] != v:
                    lst.append([e["time_ms"], v])
        elif "BombGameState" in path and gamestate_rpi_sample is None:
            rpi = payload.get("RoundParticipantsInfos")
            if rpi:
                gamestate_rpi_sample = rpi

print("elapsed", round(time.time() - t0, 1), "s")
print("players:", len(players), "chars:", len(char_to_ps), "crouch chars:", len(crouch))
print("combat outers:", {k: len(v) for k, v in combat.items()})
print("shots:", len(shots))
print("interaction keys:", sorted(interaction_keys))
json.dump({"players": players, "char_to_ps": char_to_ps, "crouch": crouch, "shots": shots},
          open(BASE + "/analysis1.json", "w"))
json.dump(combat, open(BASE + "/combat.json", "w"))
if gamestate_rpi_sample is not None:
    json.dump(gamestate_rpi_sample, open(BASE + "/rpi_sample.json", "w"))
    print("RPI sample saved:", json.dumps(gamestate_rpi_sample)[:600])
