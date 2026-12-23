"""Faux serveur MCP stdio pour les tests : un outil « additionner »."""
import json, sys
for ligne in sys.stdin:
    d = json.loads(ligne)
    if "id" not in d:
        continue
    if d["method"] == "initialize":
        r = {"protocolVersion": "2025-06-18", "capabilities": {}, "serverInfo": {"name": "faux"}}
    elif d["method"] == "tools/list":
        r = {"tools": [{"name": "additionner", "description": "a + b", "inputSchema": {"properties": {"a": {}, "b": {}}}}]}
    else:
        a = d["params"]["arguments"]
        r = {"content": [{"type": "text", "text": str(a["a"] + a["b"])}]}
    print(json.dumps({"jsonrpc": "2.0", "id": d["id"], "result": r}), flush=True)
