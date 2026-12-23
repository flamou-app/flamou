"""Flamou comme serveur MCP (Model Context Protocol) : ses outils du bureau pour Claude Code ou un autre client.

Idée reprise de FreeFall (src/freefall/mcp, licence MIT), qui expose ses outils en MCP. Serveur stdio écrit à la main
(JSON-RPC 2.0, une demande par ligne), comme le client de mcp.py, plutôt que le paquet mcp : quatre méthodes suffisent
(initialize, ping, tools/list, tools/call).

  guilde mcp --agent majordome

Chaque appel passe par Outils.executer, au nom de cet agent, exactement comme s'il venait de lui : ses permissions
(il doit avoir la famille bureau), son mode du bureau (simulation par défaut), le second avis, l'arrêt d'urgence, et la
carte de validation pour ce qui envoie, supprime, paie ou publie. La carte attend dans « À décider » de Flamou ; le
client reçoit seulement « en_attente_validation ». Ce qui vient du client compte comme contenu externe.
"""
import json

from .fiches import charger_agent
from .outils import DEFINITIONS, FAMILLES, ContexteTour

VERSIONS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
OUTILS = tuple(FAMILLES["bureau"])


def outils_mcp() -> list[dict]:
    return [{"name": f["name"], "description": f["description"], "inputSchema": f["parameters"]}
            for f in (d["function"] for d in DEFINITIONS) if f["name"] in OUTILS]


def _erreur(n, code: int, message: str) -> dict:
    return {"jsonrpc": "2.0", "id": n, "error": {"code": code, "message": message}}


def repondre(g, agent: str, demande) -> dict | None:
    """La réponse à une demande JSON-RPC, ou None pour une notification (sans id)."""
    if not isinstance(demande, dict) or demande.get("jsonrpc") != "2.0":
        return _erreur(None, -32600, "demande JSON-RPC 2.0 attendue")
    if "id" not in demande:
        return None
    n, methode, params = demande["id"], demande.get("method"), demande.get("params") or {}
    if methode == "initialize":
        v = params.get("protocolVersion")
        res = {"protocolVersion": v if v in VERSIONS else VERSIONS[0], "capabilities": {"tools": {}},
               "serverInfo": {"name": "flamou-bureau", "version": "1"},
               "instructions": f"Outils du bureau du PC de l'utilisateur, au nom de l'agent {agent} de Flamou. Ce qui "
                               "envoie, supprime, paie ou publie attend sa validation dans Flamou."}
    elif methode == "ping":
        res = {}
    elif methode == "tools/list":
        res = {"tools": outils_mcp()}
    elif methode == "tools/call":
        nom = params.get("name")
        if nom not in OUTILS:
            return _erreur(n, -32602, f"outil inconnu : {nom} ; outils : {', '.join(OUTILS)}")
        ctx = ContexteTour(agent=charger_agent(g.cfg.donnees, agent), tour=None, fil=g.fils.obtenir(f"prive:{agent}"),
                           portees=[], externe=True)
        texte = g.outils.executer(nom, json.dumps(params.get("arguments") or {}, ensure_ascii=False), ctx)
        try:
            rate = "erreur" in json.loads(texte)
        except (ValueError, TypeError):
            rate = False
        res = {"content": [{"type": "text", "text": texte}], "isError": rate}
    else:
        return _erreur(n, -32601, f"méthode inconnue : {methode}")
    return {"jsonrpc": "2.0", "id": n, "result": res}


def servir(g, agent: str, entree, sortie) -> None:
    charger_agent(g.cfg.donnees, agent)                  # agent inconnu : on le dit tout de suite
    for ligne in entree:
        if not ligne.strip():
            continue
        try:
            rep = repondre(g, agent, json.loads(ligne))
        except ValueError:
            rep = _erreur(None, -32700, "JSON illisible")
        if rep is not None:
            sortie.write(json.dumps(rep, ensure_ascii=False) + "\n")
            sortie.flush()
