import json, os, time
BASE = os.environ.get("VRF_BASE", ".")
a1 = json.load(open(BASE + "/analysis1.json"))
chars = {int(k) for k in a1["char_to_ps"].keys()}
item_owner = {}
with open(BASE + "/export-default/events.ndjson") as f:
    for line in f:
        if '"Owner"' not in line or '"export_group_received"' not in line:
            continue
        e = json.loads(line)
        pl = e.get("payload") or {}
        ow = pl.get("Owner")
        if isinstance(ow, dict) and ow.get("net_guid") in chars:
            item_owner[e["actor_net_guid"]] = ow["net_guid"]
print("items mapped:", len(item_owner))
json.dump(item_owner, open(BASE + "/item_owner.json", "w"))
