import json, os, re
BASE = os.environ.get("VRF_BASE", ".")
OUT = os.environ.get("VRF_OUT", "dashboard.html")
BADGE = os.environ.get("VRF_BADGE", "")
# 配布版: VRF_PLAYER_PS (ps番号) で指定されたプレイヤーを「あなた」にする（run.py が必ず指定する）。
_PS_OVERRIDE = os.environ.get("VRF_PLAYER_PS")
if not _PS_OVERRIDE:
    raise SystemExit("VRF_PLAYER_PS が指定されていません（run.py から起動してください）")
mp = json.load(open(BASE + "/metrics_players.json"))
macro = json.load(open(BASE + "/macro.json"))["macros"]
user_ps = int(_PS_OVERRIDE)
user_team = mp[str(user_ps)]["team"]
others = [int(k) for k in mp if int(k) != user_ps]
ORDER = [user_ps] + [p for p in others if mp[str(p)]["team"] == user_team] + [p for p in others if mp[str(p)]["team"] != user_team]
players = []
for ps in ORDER:
    m = mp[str(ps)]
    mc = macro[str(ps)]
    miss_pts = [i for i in m["impacts"] if i["type"] == "miss"]
    hit_pts = [i for i in m["impacts"] if i["type"] != "miss"]
    all_pts = list(m["impacts"])
    def _bias(pts):
        return {"x": round(sum(i["x"] for i in pts) / len(pts), 1),
                "y": round(sum(i["y"] for i in pts) / len(pts) - 156, 1)} if pts else {"x": 0, "y": 0}
    mb = _bias(miss_pts); hb = _bias(hit_pts); ab = _bias(all_pts)
    label = "あなた" if ps == user_ps else ("味方" if m["team"] == user_team else "敵")
    players.append({
        "id": "ps" + str(ps), "agent": m["agent"], "label": label, "team": m["team"],
        "matchScore": {"w": mc["matchScore"][0], "l": mc["matchScore"][1]},
        "macro": {"fbRate": mc["fbRate"], "fbWin": mc["fbWin"], "adv": [mc["adv54"], mc["adv43"], mc["adv32"]],
                  "postPlant": mc["postPlant"], "retake": mc["retake"], "trade": mc["trade"], "buy": mc["buy"]},
        "burstDist": m["burstDist"], "crouchWin": m["crouchWin"],
        "kills": m["kills"], "deaths": m["deaths"], "stopRate": m["stopRate"], "avgShotSpeed": m["avgShotSpeed"],
        "hsRate": m["hsRate"], "headHits": m["headHits"], "totalHits": m["totalHits"], "preaim": m["preaim"],
        "instantCrouch": m["instantCrouch"], "timingDeaths": m["timingDeaths"],
        "speedHist": m["speedHist"], "crouch": m["crouchDonut"], "distance": m["distance"],
        "timingTags": m["timingTags"], "missBias": mb, "hitBias": hb, "allBias": ab,
        "engagements": m["engagements"], "impacts": m["impacts"],
        "timeline": mc["timeline"],
    })
html = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "template.html"), encoding="utf-8").read()
start = html.index("const PLAYERS = [")
end = html.index("\n];", start) + len("\n];")
html = html[:start] + "const PLAYERS = " + json.dumps(players, ensure_ascii=False, indent=1) + ";" + html[end:]
if BADGE:
    html = re.sub(r'<span class="sample-badge">[^<]*</span>', '<span class="sample-badge">' + BADGE + '</span>', html)
open(OUT, "w", encoding="utf-8").write(html)
print("dashboard built:", OUT, "| user:", mp[str(user_ps)]["agent"], mp[str(user_ps)]["kills"], "/", mp[str(user_ps)]["deaths"])
