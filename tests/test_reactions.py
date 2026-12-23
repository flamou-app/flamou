"""Réactions emoji (tapback) sur les messages : stockage, outil agent, fin de tour silencieuse, API et SSE."""

import json
import threading
import time

import pytest
from fastapi.testclient import TestClient

from conftest import appel
from guilde.app import initialiser
from guilde.base import valider_emoji
from guilde.contexte import regles
from guilde.orchestrateur import Orchestrateur
from guilde.outils import DEFINITIONS, FAMILLE_DE, SOCLE
from guilde.web.acces import Acces
from guilde.web.serveur import creer_app

H = {"X-Guilde": "1"}

def script(reponses: list[dict]):
    it = iter(reponses)
    return lambda msgs, outils: next(it)



@pytest.fixture
def client(g):
    for m in ("majordome", "relecteur"):
        initialiser(g, m)
    app = creer_app(g, None, {"testserver"})
    with TestClient(app) as c:
        code = Acces(g.base).creer_code("test")
        assert c.post("/api/appairer", json={"code": code, "nom": "PC"}, headers=H).status_code == 200
        yield c


# --- 1. Validation & stockage SQLite -----------------------------------------


@pytest.mark.parametrize("emoji", ["👍", "❤️", "🎉", "😂", "✅", "👀", "🙏", "🔥", "👍🏽", "🇫🇷", "👨‍👩‍👧‍👦", "1️⃣"])
def test_valider_emoji_valides(emoji):
    assert valider_emoji(emoji) == emoji


@pytest.mark.parametrize("mauvais", ["", "   ", "ok", "abc", "123", "👍 ok", "👍👍", "👍\n", "👍" * 10, 42])
def test_valider_emoji_invalides(mauvais):
    with pytest.raises(ValueError):
        valider_emoji(mauvais)


def test_stockage_reactions_cycle_complet(g):
    fil = "prive:majordome"
    autre_fil = "prive:relecteur"
    mid = g.base.journaliser(fil, "utilisateur", "Merci beaucoup !")
    assert mid is not None

    # Pose par un agent
    r1 = g.base.reagir_message(fil, mid, "agent:majordome", "👍")
    assert len(r1) == 1 and r1[0]["emoji"] == "👍" and r1[0]["par"] == "agent:majordome" and r1[0]["le"]

    # Remplacement par le même agent (toujours max 1 réaction par acteur)
    r2 = g.base.reagir_message(fil, mid, "agent:majordome", "❤️")
    assert len(r2) == 1 and r2[0]["emoji"] == "❤️"

    # Coexistence multi-acteurs (agent + utilisateur)
    r3 = g.base.reagir_message(fil, mid, "utilisateur", "🎉")
    assert {(x["par"], x["emoji"]) for x in r3} == {("agent:majordome", "❤️"), ("utilisateur", "🎉")}

    # Bascule (même emoji par le même acteur -> retire)
    r4 = g.base.reagir_message(fil, mid, "utilisateur", "🎉")
    assert len(r4) == 1 and r4[0]["par"] == "agent:majordome"

    # Retrait explicite -> meta.reactions disparaît complètement
    r5 = g.base.reagir_message(fil, mid, "agent:majordome", retirer=True)
    assert r5 == []
    meta = json.loads(g.base.un("SELECT meta FROM journal WHERE id=?", (mid,))["meta"])
    assert "reactions" not in meta

    # Rejets : message hors fil, inexistant, emoji invalide
    with pytest.raises(KeyError):
        g.base.reagir_message(autre_fil, mid, "utilisateur", "👍")
    with pytest.raises(KeyError):
        g.base.reagir_message(fil, 999999, "utilisateur", "👍")
    with pytest.raises(ValueError):
        g.base.reagir_message(fil, mid, "utilisateur", "pas un emoji")


# --- 2. Outil agent, prompt & fin de tour silencieuse ------------------------


def test_reagir_dans_socle_et_prompt():
    assert "reagir" in SOCLE
    assert "reagir" in FAMILLE_DE
    assert any(d["function"]["name"] == "reagir" for d in DEFINITIONS)
    assert "reagir" in regles({"reagir"})
    assert "reagir" not in regles({"chercher_souvenirs"})


def test_outil_reagir_terminer_true_un_seul_appel_llm(g, faux):
    fil = "prive:majordome"
    mid = g.equipe.publier(fil, "utilisateur", "Super, merci !")

    faux.repondre = script([{"role": "assistant", "content": "", "tool_calls": [appel("reagir", emoji="👍", terminer=True)]}])
    res = g.moteur.tour("majordome", fil)

    assert res is not None
    assert res.texte == ""
    assert res.appels == 1
    assert len(faux.requetes) == 1, "Un seul appel LLM : aucun second appel après reagir(terminer=True)"

    # Aucune bulle texte publiée par l'agent
    msgs_agent = g.base.tous("SELECT * FROM journal WHERE fil=? AND auteur='agent:majordome' AND type='message'", (fil,))
    assert msgs_agent == []

    # Le tour est bien clos et l'état temporaire est nettoyé
    tour = g.base.un("SELECT etat FROM tours WHERE id=?", (res.tour,))
    assert tour["etat"] == "fini"
    assert g.base.lire_etat(f"reaction_finale:{res.tour}") is None

    # La réaction est bien persistée sur le message utilisateur
    meta = json.loads(g.base.un("SELECT meta FROM journal WHERE id=?", (mid,))["meta"])
    assert meta["reactions"][0]["emoji"] == "👍"
    assert meta["reactions"][0]["par"] == "agent:majordome"

    # Le signal SSE a bien été écrit en base
    sig = g.base.un("SELECT type, donnees FROM signaux WHERE type='reaction' ORDER BY id DESC LIMIT 1")
    assert sig is not None
    donnees = json.loads(sig["donnees"])
    assert donnees["fil"] == fil and donnees["message"] == mid
    assert donnees["reactions"][0]["emoji"] == "👍" and donnees["reactions"][0]["nom"] == g.equipe.nom("agent:majordome")


def test_outil_reagir_terminer_false_continue_et_repond(g, faux):
    fil = "prive:majordome"
    mid = g.equipe.publier(fil, "utilisateur", "Bonne nouvelle, le prototype tourne ! Quelle est la suite ?")

    faux.repondre = script([
        {"role": "assistant", "content": "", "tool_calls": [appel("reagir", emoji="🎉", terminer=False)]},
        {"role": "assistant", "content": "Top ! Prochaine étape : on valide les tests."},
    ])
    res = g.moteur.tour("majordome", fil)

    assert res is not None
    assert "Prochaine étape" in res.texte
    assert len(faux.requetes) == 2

    meta = json.loads(g.base.un("SELECT meta FROM journal WHERE id=?", (mid,))["meta"])
    assert meta["reactions"][0]["emoji"] == "🎉"
    msgs_agent = g.base.tous("SELECT texte FROM journal WHERE fil=? AND auteur='agent:majordome' AND type='message'", (fil,))
    assert len(msgs_agent) == 1 and "Prochaine étape" in msgs_agent[0]["texte"]


def test_outil_reagir_cible_explicite_et_refus_propre_message(g, faux):
    fil = "prive:majordome"
    m1 = g.base.journaliser(fil, "utilisateur", "Premier message")
    m_agent = g.base.journaliser(fil, "agent:majordome", "Ma réponse")
    m2 = g.equipe.publier(fil, "utilisateur", "Deuxième message")

    # 1. Tentative sur son propre message -> refusée, l'agent réagit ensuite sur m1 explicitement
    faux.repondre = script([
        {"role": "assistant", "content": "", "tool_calls": [appel("reagir", emoji="👍", message=m_agent, terminer=True)]},
        {"role": "assistant", "content": "", "tool_calls": [appel("reagir", emoji="✅", message=m1, terminer=True)]},
    ])
    res = g.moteur.tour("majordome", fil)

    assert res is not None and res.texte == ""
    assert len(faux.requetes) == 2
    assert "reactions" not in json.loads(g.base.un("SELECT meta FROM journal WHERE id=?", (m_agent,))["meta"])
    assert "reactions" not in json.loads(g.base.un("SELECT meta FROM journal WHERE id=?", (m2,))["meta"])
    meta_m1 = json.loads(g.base.un("SELECT meta FROM journal WHERE id=?", (m1,))["meta"])
    assert meta_m1["reactions"][0]["emoji"] == "✅"


def test_orchestrateur_diffuse_rien_apres_reaction_finale(g, faux):
    fil = "prive:majordome"
    g.equipe.publier(fil, "utilisateur", "Parfait, merci !")

    faux.repondre = script([{"role": "assistant", "content": "", "tool_calls": [appel("reagir", emoji="🙏", terminer=True)]}])
    evts = []
    orch = Orchestrateur(g.moteur)
    orch.diffuseurs.append(lambda f, t, a, txt: evts.append((f, t, a, txt)))

    row = g.base.un("SELECT * FROM file WHERE etat='attente' AND type='tour' ORDER BY id LIMIT 1")
    assert row is not None
    orch._executer(dict(row))

    types = [t for f, t, _, _ in evts if f == fil]
    assert "debut" in types and "rien" in types
    assert g.base.un("SELECT etat FROM file WHERE id=?", (row["id"],))["etat"] == "fini"


# --- 3. API HTTP & SSE -------------------------------------------------------


def test_api_reactions_utilisateur_et_format_messages(client, g):
    fil = "prive:majordome"
    mid = g.base.journaliser(fil, "agent:majordome", "C'est prêt !")
    assert mid is not None

    # Sans réaction : la clé "reactions" est omise
    r = client.get(f"/api/fils/{fil}/messages")
    assert r.status_code == 200
    m0 = next(x for x in r.json()["messages"] if x["id"] == mid)
    assert "reactions" not in m0

    # L'utilisateur pose une réaction
    r = client.post(f"/api/fils/{fil}/messages/{mid}/reactions", json={"emoji": "👍"}, headers=H)
    assert r.status_code == 200
    body = r.json()
    assert body["ok"] is True and body["fil"] == fil and body["message"] == mid
    assert len(body["reactions"]) == 1
    assert body["reactions"][0]["emoji"] == "👍"
    assert body["reactions"][0]["par"] == "utilisateur"
    assert body["reactions"][0]["nom"] == g.equipe.nom("utilisateur")
    assert body["reactions"][0]["le"]

    # Ne réveille AUCUN agent (file vide)
    assert g.base.un("SELECT COUNT(*) AS n FROM file")["n"] == 0

    # Relu via GET /api/fils/{fil}/messages
    r = client.get(f"/api/fils/{fil}/messages")
    m1 = next(x for x in r.json()["messages"] if x["id"] == mid)
    assert m1["reactions"] == body["reactions"]

    # Remplacement
    r = client.post(f"/api/fils/{fil}/messages/{mid}/reactions", json={"emoji": "❤️"}, headers=H)
    assert r.status_code == 200 and [x["emoji"] for x in r.json()["reactions"]] == ["❤️"]

    # Bascule (même emoji -> retire)
    r = client.post(f"/api/fils/{fil}/messages/{mid}/reactions", json={"emoji": "❤️"}, headers=H)
    assert r.status_code == 200 and r.json()["reactions"] == []

    # Pose puis retrait explicite (retirer=True, emoji=None, emoji="")
    for charge in ({"retirer": True}, {"emoji": None}, {"emoji": ""}):
        assert client.post(f"/api/fils/{fil}/messages/{mid}/reactions", json={"emoji": "🔥"}, headers=H).status_code == 200
        r = client.post(f"/api/fils/{fil}/messages/{mid}/reactions", json=charge, headers=H)
        assert r.status_code == 200 and r.json()["reactions"] == []

    # Après retrait : clé "reactions" omise dans GET messages
    m2 = next(x for x in client.get(f"/api/fils/{fil}/messages").json()["messages"] if x["id"] == mid)
    assert "reactions" not in m2

    # Erreurs 404 / 400
    assert client.post("/api/fils/prive:inconnu/messages/1/reactions", json={"emoji": "👍"}, headers=H).status_code == 404
    assert client.post(f"/api/fils/{fil}/messages/999999/reactions", json={"emoji": "👍"}, headers=H).status_code == 404
    assert client.post(f"/api/fils/{fil}/messages/{mid}/reactions", json={"emoji": "salut"}, headers=H).status_code == 400


def test_sse_recoit_reaction_pose_et_retrait(client, g):
    fil = "prive:majordome"
    mid = g.base.journaliser(fil, "agent:majordome", "Prêt pour le test SSE")

    recus = []

    def envoyer():
        time.sleep(0.15)
        g.equipe.reagir(fil, mid, "utilisateur", "🎉")
        time.sleep(0.65)
        g.equipe.reagir(fil, mid, "utilisateur", retirer=True)

    t = threading.Thread(target=envoyer, daemon=True)
    t.start()
    with client.stream("GET", "/api/evenements") as flux:
        assert flux.status_code == 200
        for ligne in flux.iter_lines():
            if not ligne.startswith("data:"):
                continue
            evt = json.loads(ligne[5:])
            if evt.get("type") == "reaction":
                recus.append(evt)
                if len(recus) >= 2:
                    break
    t.join(timeout=5)

    assert len(recus) == 2
    assert recus[0]["fil"] == fil and recus[0]["message"] == mid
    assert len(recus[0]["reactions"]) == 1 and recus[0]["reactions"][0]["emoji"] == "🎉"
    assert recus[1]["fil"] == fil and recus[1]["message"] == mid and recus[1]["reactions"] == []
