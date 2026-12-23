# Essai réel du serveur MCP (docs/BUREAU.md) : client minimal en script. Données jetables dans /tmp/flamou-mcp-essai
# (majordome en mode reel, famille bureau), calculatrice et application d essai ouvertes.
#   python bancs/mcp-essai.py <dossier du dépôt>

import json, os, subprocess, sys, time, re, shutil
from pathlib import Path
import yaml, httpx
W = sys.argv[1]; PY = sys.executable
R = Path("/tmp/flamou-mcp-essai"); D = R / "donnees"
env = {**os.environ, "GUILDE_DONNEES": str(D)}; env.pop("GUILDE_PORT", None)

p = subprocess.Popen([PY, "-m", "guilde", "mcp", "--agent", "majordome"], cwd=W, env=env, text=True,
                     stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=open(R / "mcp.err", "w"))
n = [0]
def req(methode, params=None, notif=False):
    d = {"jsonrpc": "2.0", "method": methode, **({"params": params} if params is not None else {})}
    if not notif:
        n[0] += 1; d["id"] = n[0]
    t = time.time(); p.stdin.write(json.dumps(d) + "\n"); p.stdin.flush()
    if notif: return None
    r = json.loads(p.stdout.readline()); r["_s"] = round(time.time() - t, 2); return r
def outil(nom, **a):
    r = req("tools/call", {"name": nom, "arguments": a})
    return json.loads(r["result"]["content"][0]["text"]), r["result"]["isError"], r["_s"]

t0 = time.time()
r = req("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "essai", "version": "0"}})
print("initialize", r["result"]["protocolVersion"], r["result"]["serverInfo"], f"{time.time()-t0:.1f} s (ouverture de Guilde comprise)")
req("notifications/initialized", notif=True)
r = req("tools/list"); print("tools/list", [t["name"] for t in r["result"]["tools"]], r["_s"], "s")
lu, err, s = outil("bureau_lire", application="gnome-calculator")
refs = {m.group(2): int(m.group(1)) for m in re.finditer(r"\[(\d+)\] button « (.+?) »", lu["elements"])}
print("bureau_lire", err, s, "s", len(lu["elements"].splitlines()), "lignes")
for b in ["C", "1", "2", "×", "7", "="]:
    res, err, s = outil("bureau_agir", application="gnome-calculator", ref=refs[b], action="appuyer")
    print(" appuyer", b, "ok" if res.get("ok") else res, s, "s")
lu, err, s = outil("bureau_lire", application="gnome-calculator")
print("calculatrice montre 84 :", "« 84 »" in lu["elements"])
lu, err, s = outil("bureau_lire", application="python3")
ref = int(re.search(r"\[(\d+)\] button « Supprimer »", lu["elements"]).group(1))
res, err, s = outil("bureau_agir", application="python3", ref=ref, action="appuyer")
print("Supprimer :", res, s, "s")
lu, err, s = outil("bureau_lire", application="python3")
print("liste toujours là :", "Courses" in lu["elements"])
p.stdin.close(); p.wait(10)
print("fin du serveur MCP, code", p.returncode)
try:
    v = httpx.get("http://127.0.0.1:8611/api/validations", timeout=10)
    print("serveur 8611 /api/validations :", v.status_code, v.text[:400])
except Exception as e:
    print("serveur 8611 :", e)

