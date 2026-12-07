import json, time, bisect
import numpy as np
import os
BASE = os.environ.get("VRF_BASE", ".")
t0 = time.time()
a1 = json.load(open(BASE + "/analysis1.json"))
players = a1["players"]            # ps_guid(str) -> {subject, tier}
char_to_ps = {int(k): v for k, v in a1["char_to_ps"].items()}
crouch = {int(k): v for k, v in a1["crouch"].items()}

round_starts = []       # time_ms of ClientRoundStart (clustered later)
end_rounds = []         # {t, new_round, type}
plants = []             # {t, payload}
damage = []             # per-hit
kills = []              # killed-enemy rpc
sm_states = {}          # actor_guid -> [[t, state_str], ...]
ps_info = {}            # ps_guid -> playerinfo guid
rpi = {}                # merged RoundParticipantsInfos by index
sm_state_values = {}

def merge_fa(store, fa):
    if not isinstance(fa, dict): return
    for upd in fa.get("Updates") or []:
        idx = upd.get("Index")
        if idx is None: continue
        cur = store.setdefault(idx, {})
        for k, v in upd.items():
            if k != "Index": cur[k] = v

with open(BASE + "/export-default/events.ndjson") as f:
    for line in f:
        if '"rpc_received"' in line:
            e = json.loads(line)
            fn = e.get("function_name")
            pl = e.get("payload") or {}
            if fn == "ClientRoundStart":
                round_starts.append(e["time_ms"])
            elif fn == "MulticastEndRound":
                end_rounds.append({"t": e["time_ms"], "new_round": pl.get("NewRoundNumber"), "type": pl.get("Type")})
            elif fn == "BombPlantedRPC":
                plants.append({"t": e["time_ms"], "payload": pl})
            elif fn in ("MulticastNotifyDamage_Point", "MulticastNotifyDamage_Base"):
                dmg_icon = (pl.get("DamageIcon") or {}).get("path")
                damage.append({
                    "t": e["time_ms"],
                    "damager_ps": (pl.get("DamagerPlayerState") or {}).get("net_guid"),
                    "victim_char": (pl.get("Character") or {}).get("net_guid"),
                    "dmg": pl.get("DamageDealt"), "taken": pl.get("DamageTaken"),
                    "killed": pl.get("DamageKilledTarget"),
                    "impact": pl.get("DamageImpactLocation"), "origin": pl.get("DamageOrigin"),
                    "wallpen": pl.get("IsWallPenetration"), "icon": dmg_icon,
                    "kill_credit_ps": (pl.get("KillCreditPlayerState") or {}).get("net_guid"),
                })
            elif fn == "MulticastNotifyKilledEnemy":
                kills.append({"t": e["time_ms"],
                              "killer_char": (pl.get("KillerCharacter") or {}).get("net_guid"),
                              "killed_char": (pl.get("KilledCharacter") or {}).get("net_guid"),
                              "multi": pl.get("MultikillLevel")})
            continue
        if '"export_group_received"' not in line:
            continue
        e = json.loads(line)
        path = e.get("export_group_path") or ""
        pl = e.get("payload") or {}
        if "EquippableStateMachineComponent" in path:
            cs = pl.get("CurrentState")
            if cs is not None:
                key = cs.get("path") if isinstance(cs, dict) else str(cs)
                if key is None and isinstance(cs, dict): key = "guid:" + str(cs.get("net_guid"))
                sm_state_values[key] = sm_state_values.get(key, 0) + 1
                lst = sm_states.setdefault(e["actor_net_guid"], [])
                if not lst or lst[-1][1] != key:
                    lst.append([e["time_ms"], key])
        elif "BombPlayerState" in path:
            pi = pl.get("PlayerInfo")
            if isinstance(pi, dict) and pi.get("net_guid"):
                ps_info[e["actor_net_guid"]] = pi["net_guid"]
        elif "BombGameState" in path:
            merge_fa(rpi, pl.get("RoundParticipantsInfos"))

# cluster round starts (within 800ms = same round)
round_starts.sort()
clustered = []
for t in round_starts:
    if not clustered or t - clustered[-1] > 800:
        clustered.append(t)
print("rounds clustered:", len(clustered), clustered[:5])
print("end_rounds:", len(end_rounds), "plants:", len(plants))
print("damage events:", len(damage), "kill rpcs:", len(kills))
print("SM state values:", sm_state_values)
print("ps_info:", ps_info)
print("RPI entries:", len(rpi))
if rpi:
    k0 = sorted(rpi.keys())[0]
    print("RPI[0]:", json.dumps(rpi[k0])[:800])
    kl = sorted(rpi.keys())[-1]
    print("RPI[last]:", json.dumps(rpi[kl])[:800])

# dedupe kills: same killer/killed within 200ms
kills.sort(key=lambda k: k["t"])
kd = []
for k in kills:
    if kd and k["killer_char"] == kd[-1]["killer_char"] and k["killed_char"] == kd[-1]["killed_char"] and k["t"] - kd[-1]["t"] < 200:
        continue
    kd.append(k)
print("kills deduped:", len(kd))

json.dump({"round_starts": clustered, "end_rounds": end_rounds, "plants": plants,
           "damage": damage, "kills": kd, "sm_states": {str(k): v for k, v in sm_states.items()},
           "ps_info": ps_info, "rpi": {str(k): v for k, v in rpi.items()}},
          open(BASE + "/analysis2.json", "w"))
print("events pass elapsed", round(time.time() - t0, 1))

# movement pass
t1 = time.time()
per_char = {}
with open(BASE + "/export-default/movement.ndjson") as f:
    for line in f:
        e = json.loads(line)
        g = e.get("shooter_character_net_guid")
        if g is None: continue
        rec = per_char.setdefault(g, {"t": [], "x": [], "y": [], "z": [], "vx": [], "vy": [], "yaw": [], "pitch": []})
        pos, vel = e["position"], e["velocity"]
        rec["t"].append(e["time_ms"]); rec["x"].append(pos["x"]); rec["y"].append(pos["y"]); rec["z"].append(pos["z"])
        rec["vx"].append(vel["x"]); rec["vy"].append(vel["y"]); rec["yaw"].append(e["yaw"]); rec["pitch"].append(e["pitch"])
out = {}
for g, rec in per_char.items():
    out[str(g)] = {k: np.array(v, dtype=np.float64 if k == "t" else np.float32) for k, v in rec.items()}
np.savez_compressed(BASE + "/movement_arrays.npz", **{f"{g}_{k}": arr for g, d in out.items() for k, arr in d.items()})
print("movement chars:", {g: len(d["t"]) for g, d in out.items()}, "elapsed", round(time.time() - t1, 1))
