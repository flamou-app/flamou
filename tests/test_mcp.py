"""Outils externes par MCP : droits par agent, outils sensibles derrière une carte de validation."""

import json
import sys
from pathlib import Path

import httpx

from guilde.app import initialiser
from guilde.outils import ContexteTour

AIDE = Path(__file__).parent / "aides" / "faux_mcp_stdio.py"


def configurer(g, monkeypatch):
    for m in ("specialiste-3d", "chef-de-projet"):
        initialiser(g, m)
    (g.cfg.donnees / "outils-mcp.yaml").write_text(
        "calc:\n  commande: [" + json.dumps(sys.executable) + ", " + json.dumps(str(AIDE)) + "]\n  agents: [specialiste]\n  externe: false\n"
        "forge:\n  url: http://forge.test/mcp/\n  agents: [specialiste]\n  sensibles: [preparer_envoi_imprimante]\n  externe: false\n")
    appels = []

    def faux_post(url, headers, timeout, json):
        appels.append(json)
        if json["method"] == "tools/list":
            r = {"tools": [{"name": "preparer_envoi_imprimante", "description": "copie sur l'imprimante"}]}
        else:
            r = {"content": [{"type": "text", "text": "G-code copié"}]}
        return httpx.Response(200, text="event: message\ndata: " + __import__("json").dumps({"jsonrpc": "2.0", "id": json["id"], "result": r}))
    monkeypatch.setattr("guilde.mcp.poster", faux_post)
    return appels


def ctx(g, agent="specialiste"):
    f = g.fils.obtenir(f"prive:{agent}")
    return ContexteTour(agent=g.moteur.agent(agent), tour=None, fil=f, portees=g.fils.portees(f, agent))


def test_stdio_lister_et_appeler(g, monkeypatch):
    configurer(g, monkeypatch)
    c = ctx(g)
    serveurs = json.loads(g.outils.executer("outils_externes", "{}", c))["serveurs"]
    assert [s["serveur"] for s in serveurs] == ["calc", "forge"]
    outils = json.loads(g.outils.executer("outils_externes", json.dumps({"serveur": "calc"}), c))["outils"]
    assert outils[0]["outil"] == "additionner" and outils[0]["arguments"] == ["a", "b"]
    r = json.loads(g.outils.executer("utiliser_outil", json.dumps({"serveur": "calc", "outil": "additionner",
                                                                    "arguments": {"a": 2, "b": 3}}), c))
    assert r["resultat"] == "5" and r["erreur"] is False


def test_droits_par_agent(g, monkeypatch):
    configurer(g, monkeypatch)
    r = json.loads(g.outils.executer("utiliser_outil", json.dumps({"serveur": "calc", "outil": "additionner",
                                                                    "arguments": {"a": 1, "b": 1}}), ctx(g, "chef")))
    assert "pas accès" in r["erreur"]


def test_outil_sensible_attend_utilisateur(g, monkeypatch):
    appels = configurer(g, monkeypatch)
    args = json.dumps({"serveur": "forge", "outil": "preparer_envoi_imprimante", "arguments": {"version": 3}})
    r = json.loads(g.outils.executer("utiliser_outil", args, ctx(g)))
    assert r["en_attente_validation"] == "V-1" and not appels                 # rien n'est parti
    v = g.validations.en_attente()[0]
    assert "preparer_envoi_imprimante" in v["resume"]
    res = g.decider(1, "confirmer")
    assert "G-code copié" in res["resultat"] and appels[-1]["method"] == "tools/call"
