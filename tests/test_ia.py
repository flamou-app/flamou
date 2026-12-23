"""Choix de l'IA d'une conversation : modèles locaux (liste, changement, import) et IA externes par clé d'API."""

import json
import os
import subprocess

import httpx
import pytest
from fastapi.testclient import TestClient

from guilde.ia import nom_lisible
from guilde.web.acces import Acces
from guilde.web.serveur import creer_app

H = {"X-Guilde": "1"}
CLE = "xai-cle-de-test-0123456789abcd"


def fournisseur(reponses: list, vus: list):
    """Faux fournisseur compatible OpenAI : /models, puis les réponses données dans l'ordre."""
    def traiter(req: httpx.Request) -> httpx.Response:
        vus.append(req)
        if req.headers.get("authorization") != f"Bearer {CLE}":
            return httpx.Response(401, json={"error": "clé refusée"})
        if req.url.path.endswith("/models"):
            return httpx.Response(200, json={"data": [{"id": "grok-4"}, {"id": "grok-imagine-image"}, {"id": "grok-3-mini"}]})
        return httpx.Response(200, json={"choices": [{"message": reponses.pop(0)}], "usage": {"prompt_tokens": 50, "completion_tokens": 7}})
    return httpx.Client(transport=httpx.MockTransport(traiter))


class FauxProcessus:
    """Un moteur lancé pour de faux : vivant tant qu'on ne l'arrête pas."""
    pid = 2 ** 22 + 1                  # au-delà des numéros que Linux donne

    def __init__(self):
        self.code = None

    def poll(self):
        return self.code


def test_noms_lisibles():
    assert nom_lisible("Qwen4-35B-A3B-UD-IQ4_XS") == "Qwen4 35B A3B"
    assert nom_lisible("gemma-3-4b-it") == "Gemma 3 4b"
    assert nom_lisible("Mistral-7B-Instruct-v0.3-Q4_K_M.gguf") == "Mistral 7B"


def test_modeles_locaux_et_changement(g, tmp_path, monkeypatch):
    dossier = tmp_path / "modeles"
    (dossier / "Qwen4-35B-A3B-UD-IQ4_XS").mkdir(parents=True)
    for n in ("Qwen4-35B-A3B-UD-IQ4_XS-00001-of-00002.gguf", "Qwen4-35B-A3B-UD-IQ4_XS-00002-of-00002.gguf",
              "mmproj-Qwen4-35B-A3B-Q8_0.gguf"):
        (dossier / "Qwen4-35B-A3B-UD-IQ4_XS" / n).write_bytes(b"GGUF" + b"0" * 100)
    (dossier / "gemma-3-4b-it").mkdir()
    (dossier / "gemma-3-4b-it" / "gemma-3-4b-it-Q4_K_M.gguf").write_bytes(b"GGUF")
    (dossier / "Qwen3-Embedding-0.6B").mkdir()
    (dossier / "Qwen3-Embedding-0.6B" / "Qwen3-Embedding-0.6B-Q8_0.gguf").write_bytes(b"GGUF")
    serveur = tmp_path / "llama-server"
    serveur.write_text("")
    script = tmp_path / "qwen4-mode.sh"
    script.write_text("")
    g.ia._ecrire({**g.ia.config(), "dossier_modeles": str(dossier), "llama_server": str(serveur), "script_principal": str(script),
                      "principal": "Qwen4-35B-A3B-UD-IQ4_XS"})
    actif = str(dossier / "Qwen4-35B-A3B-UD-IQ4_XS" / "Qwen4-35B-A3B-UD-IQ4_XS-00001-of-00002.gguf")
    locaux = g.ia.locaux(actif)
    assert [m["nom"] for m in locaux] == ["Qwen4 35B A3B", "Gemma 3 4b"]          # ni projecteur, ni embeddings
    qwen = locaux[0]
    assert qwen["actif"] and qwen["principal"] and qwen["vision"] and qwen["complet"] and not locaux[1]["vision"]

    # Un autre modèle : les services du principal s'arrêtent, notre moteur le lance.
    g.ia._ecrire({**g.ia.config(), "services_principal": ["qwen4.service", "qwen4-grand.service"]})
    lances, partis = [], []
    def lancer(cmd, **_):
        lances.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, "", "")
    g.ia._lancer = lancer
    moteur = g.ia.moteur
    processus = FauxProcessus()
    moteur._demarrer = lambda cmd, dossier, journal: partis.append(cmd) or processus
    monkeypatch.setattr("guilde.systeme.demander_arret", lambda pid, force=False: setattr(processus, "code", 0))
    moteur.port_pris = lambda: False
    moteur.repond = lambda: True
    ok, message = g.ia.action_changer("gemma-3-4b-it")()
    assert ok and "Gemma 3 4b" in message and moteur.etat == "marche"
    assert os.name == "nt" or lances[0][:3] == ["systemctl", "--user", "stop"] and "qwen4.service" in lances[0]
    demarrage, = partis
    assert demarrage[0] == str(serveur) and demarrage[demarrage.index("-m") + 1].endswith("gemma-3-4b-it-Q4_K_M.gguf")
    assert demarrage[demarrage.index("--host") + 1] == "127.0.0.1" and g.cfg.url_llm.endswith(":" + demarrage[demarrage.index("--port") + 1])
    assert g.ia.voulu()["id"] == "gemma-3-4b-it"                                  # il repartira au prochain démarrage
    lances.clear()
    ok, _ = g.ia.action_changer("Qwen4-35B-A3B-UD-IQ4_XS")()                     # retour au principal : le script de l'utilisateur
    assert ok and lances[-1] == [str(script), "normal"] and moteur.etat == "arrete" and g.ia.voulu() is None
    with pytest.raises(ValueError, match="introuvable"):
        g.ia.action_changer("rien")


def test_ia_externe_par_cle(g, faux):
    faux.repondre = lambda msgs, o: pytest.fail("le modèle local ne doit pas répondre ici")
    vus = []
    g.ia._http = fournisseur([{"role": "assistant", "content": "Bonjour, ici Grok."}], vus)
    with pytest.raises(ValueError, match="pas configurée"):
        g.claude.choisir("prive:majordome", "api:grok")
    etat = g.ia.enregistrer_cle("grok", CLE)
    assert etat["modeles"] == ["grok-3-mini", "grok-4"] and etat["modele"] == "grok-4" and etat["indice"] == "abcd"
    assert g.ia.trousseau.lire("ia:grok") == CLE
    assert CLE not in g.ia.fichier.read_text()                                     # jamais dans donnees/
    g.claude.choisir("prive:majordome", "api:grok")
    r = g.moteur.traiter_message("majordome", "Salut", 1)
    assert r.texte == "Bonjour, ici Grok." and g.ia.du_jour("grok") == 1
    corps = json.loads(vus[-1].content)
    assert corps["model"] == "grok-4" and corps["tools"] and all(set(m) <= {"role", "content", "tool_calls", "tool_call_id"} for m in corps["messages"])

    g.ia.regler_externe("grok", max_par_jour=1)                                    # plafond atteint : le local reprend
    faux.repondre = lambda msgs, o: {"role": "assistant", "content": "Ici le modèle local."}
    r = g.moteur.traiter_message("majordome", "Encore", 2)
    assert r.texte == "Ici le modèle local."
    textes = [r["texte"] for r in g.base.tous("SELECT texte FROM journal WHERE fil='prive:majordome' AND auteur='guilde'")]
    assert any("Grok indisponible" in t and "plafond" in t for t in textes)

    g.ia.retirer_cle("grok")                                                       # clé retirée : le choix retombe sur le local
    assert g.claude.modele("prive:majordome") == "local" and g.ia.trousseau.lire("ia:grok") is None


def test_routes_ia(g):
    vus = []
    g.ia._http = fournisseur([], vus)
    with TestClient(creer_app(g, None, {"testserver"})) as c:
        c.post("/api/appairer", json={"code": Acces(g.base).creer_code("t"), "nom": "PC"}, headers=H)
        d = c.get("/api/ia").json()
        assert {e["id"] for e in d["externes"]} == {"claude", "grok", "chatgpt", "gemini", "mistral"}
        assert c.post("/api/ia/externes/grok/cle", json={"cle": "mauvaise-cle-123456"}, headers=H).status_code == 400
        r = c.post("/api/ia/externes/grok/cle", json={"cle": CLE}, headers=H)
        assert r.status_code == 200 and CLE not in r.text
        assert CLE not in c.get("/api/ia").text
        assert c.post("/api/fils/prive:majordome/modele", json={"modele": "api:grok"}, headers=H).json()["modele"] == "api:grok"
        assert c.post("/api/ia/externes/grok", json={"max_par_jour": 0}, headers=H).status_code == 400
        assert c.post("/api/ia/externes/inconnu/cle", json={"cle": CLE}, headers=H).status_code == 400
        assert c.post("/api/ia/importer", params={"nom": "../x.gguf"}, content=b"GGUF", headers=H).status_code == 400
        assert CLE not in json.dumps([dict(x) for x in g.base.tous("SELECT * FROM audit")])
