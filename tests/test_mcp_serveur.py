"""Flamou comme serveur MCP (mcp_serveur.py) : le protocole, et les mêmes garde-fous que pour un agent."""
import io
import json

from guilde.bureau import Bureau
from guilde.mcp_serveur import servir
from guilde.permissions import regler_famille
from test_bureau import FauxBus, reel


def echanger(g, *demandes, agent="majordome"):
    sortie = io.StringIO()
    servir(g, agent, io.StringIO("".join(json.dumps(d) + "\n" for d in demandes) + "pas du json\n"), sortie)
    return [json.loads(l) for l in sortie.getvalue().splitlines()]


def appel(n, nom, **args):
    return {"jsonrpc": "2.0", "id": n, "method": "tools/call", "params": {"name": nom, "arguments": args}}


def test_presentation_liste_et_erreurs(g):
    r = echanger(g, {"jsonrpc": "2.0", "id": 1, "method": "initialize",
                     "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "essai"}}},
                 {"jsonrpc": "2.0", "method": "notifications/initialized"},
                 {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
                 {"jsonrpc": "2.0", "id": 3, "method": "resources/list"},
                 appel(4, "terminal", commande="ls"))
    assert [x.get("id") for x in r] == [1, 2, 3, 4, None]                  # la notification n'a pas de réponse
    assert r[0]["result"]["protocolVersion"] == "2025-06-18" and "tools" in r[0]["result"]["capabilities"]
    assert [t["name"] for t in r[1]["result"]["tools"]] == ["bureau_lire", "bureau_voir", "bureau_agir", "bureau_guider"]
    assert r[1]["result"]["tools"][2]["inputSchema"]["required"] == ["application", "action"]
    assert r[2]["error"]["code"] == -32601 and r[3]["error"]["code"] == -32602 and r[4]["error"]["code"] == -32700


def test_memes_garde_fous_qu_un_agent(g):
    bus = FauxBus()
    g.outils.bureau = Bureau(g.cfg.donnees, bus=bus)
    r = echanger(g, appel(1, "bureau_lire", application="gnome-calculator"))
    assert r[0]["result"]["isError"]                                        # sans la famille bureau : rien
    regler_famille(g, "majordome", "bureau", True)
    r = echanger(g, appel(1, "bureau_lire", application="gnome-calculator"),
                 appel(2, "bureau_agir", application="gnome-calculator", ref=3, action="appuyer"))
    assert "« 7 »" in r[0]["result"]["content"][0]["text"]
    assert json.loads(r[1]["result"]["content"][0]["text"])["simulation"] and bus.faits == []
    reel(g)
    r = echanger(g, appel(1, "bureau_lire", application="gnome-calculator"),
                 appel(2, "bureau_agir", application="gnome-calculator", ref=3, action="appuyer"),
                 appel(3, "bureau_agir", application="gnome-calculator", ref=4, action="appuyer"))
    assert json.loads(r[1]["result"]["content"][0]["text"])["ok"] and bus.faits == [("7", "click")]
    assert "en_attente_validation" in json.loads(r[2]["result"]["content"][0]["text"])
    assert "Supprimer l'historique" in g.validations.en_attente()[-1]["resume"] and bus.faits == [("7", "click")]
