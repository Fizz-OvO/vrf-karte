import json, os, re
BASE = os.environ.get("VRF_BASE", ".")
data = open(BASE + "/match.vrf", "rb").read(300000)
idx = data.find(b'"playerLoadouts"')
start = data.rfind(b'{', 0, idx)
depth = 0; end = None; instr = False; esc = False
for i in range(start, len(data)):
    c = data[i:i+1]
    if esc: esc = False; continue
    if c == b'\\': esc = True; continue
    if c == b'"': instr = not instr; continue
    if instr: continue
    if c == b'{': depth += 1
    elif c == b'}':
        depth -= 1
        if depth == 0: end = i + 1; break
j = json.loads(data[start:end])
json.dump(j, open(BASE + "/header.json", "w"))
m = re.search(rb'\+Ares-Core\+([A-Za-z0-9.\-]+)', data[:2000])
mp = re.search(rb'/Game/Maps/([A-Za-z]+)/', data[:2000])
print("build:", m.group(1).decode() if m else "?", "| map codename:", mp.group(1).decode() if mp else "?")
print("players:", len(j.get("playerLoadouts", [])))
