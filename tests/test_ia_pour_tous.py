"""Bloc C : une IA qui marche chez tout le monde — état vrai, téléchargements, Ollama, LM Studio, budget, analyse du PC."""

import json
import sys
from pathlib import Path

import httpx
import pytest
import yaml
from fastapi.testclient import TestClient

from guilde import ia as module_ia
from guilde import catalogue, liaisons, machine, moteur_local, profils, tarifs
from guilde.app import initialiser, ouvrir
from guilde.config import Config
from guilde.etat_ia import EtatIA
from guilde.telechargement import ErreurTelechargement, telecharger
from guilde.web.acces import Acces
from guilde.web.serveur import creer_app

sys.path.insert(0, str(Path(__file__).parent / "aides"))
import faux_ia  # noqa: E402
from test_moteur_local import jusqu_a, port_libre  # noqa: E402

H = {"X-Guilde": "1"}


@pytest.fixture
def vierge(tmp_path, monkeypatch):
    """Une installation neuve, sans faux modèle : tout passe par de vraies requêtes vers de faux serveurs."""
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "programme"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "programme"))
    g = ouvrir(Config(donnees=tmp_path / "donnees", url_llm=f"http://127.0.0.1:{port_libre()}"))
    initialiser(g)
    yield g
    g.ia.fermer()
    g.fermer()


def lire(g, orch=None) -> dict:
    return EtatIA(g, orch).lire()


def poser_modele(g, nom="Qwen3.5-Petit-Q4_K_M", genre=b"") -> str:
    d = g.ia.dossier_modeles() / nom
    d.mkdir(parents=True)
    (d / f"{nom}.gguf").write_bytes(b"GGUF" + genre)
    return nom


def parler(g, texte="Bonjour", delai=15) -> str:
    """Un message de l'utilisateur, jusqu'à la réponse de l'agent."""
    orch = g.orchestrateur()
    orch.attente_pause = (0.1,)
    orch.demarrer()
    try:
        g.equipe.publier("prive:majordome", "utilisateur", texte)
        assert orch.attendre_calme(delai)
    finally:
        orch.arreter()
    return g.base.un("SELECT texte FROM journal WHERE auteur='agent:majordome' ORDER BY id DESC LIMIT 1")["texte"]


# --- l'état vrai (C4) -------------------------------------------------------------------------

def test_une_installation_vierge_dit_qu_il_n_y_a_pas_d_ia(vierge, monkeypatch):
    monkeypatch.setattr(machine, "mesuree", lambda: False)                  # le PC n'est pas encore analysé
    e = lire(vierge)
    assert e["code"] == "aucune" and e["texte"] == "Aucune IA installée" and e["boutons"][0]["action"] == "ouvrir-ia"


def test_les_etats_d_un_telechargement(vierge):
    ia = vierge.ia
    ia.telechargements["x"] = {"id": "x", "nom": "Qwen3.5 9B", "etat": "en cours", "fait": 400, "total": 1000, "erreur": "", "dossier": "d"}
    e = lire(vierge)
    assert e["code"] == "telechargement" and e["texte"] == "Téléchargement 40 %" and e["avance"] == 40
    ia.telechargements["x"]["etat"] = "échec"
    e = lire(vierge)
    assert e["code"] == "panne" and e["boutons"][0] == {"texte": "Reprendre", "action": "ia-reprendre", "id": "x"}


def test_modele_la_mais_pas_lance_puis_lance_puis_en_panne(vierge, tmp_path):
    g, nom = vierge, poser_modele(vierge)
    assert lire(g)["code"] == "arrete" and lire(g)["boutons"][0]["id"] == nom
    g.ia._ecrire({**g.ia.config(), "llama_server": str(faux_ia.ecrire_llama(tmp_path))})
    ok, message = g.ia.action_changer(nom)()
    assert ok and lire(g)["code"] == "pret" and lire(g)["nom"] == "Qwen3.5 Petit"
    assert g.llm.profil is profils.QWEN35 and g.mode.etat(cache=0)["n_ctx"] == 32768 and g.cfg.plafond == 24576
    assert "Bonjour" in parler(g)                              # la voie « modèle local », d'un bout à l'autre
    g.ia.moteur.arreter()
    poser_modele(g, "Trop-Gros", b"MEMOIRE")
    ok, message = g.ia.action_changer("Trop-Gros")()
    e = lire(g)
    assert not ok and e["code"] == "panne" and "pas assez de mémoire" in e["aide"] and e["boutons"][0]["action"] == "relancer-moteur"


def test_le_modele_choisi_repart_avec_guilde(vierge, tmp_path):
    g, nom = vierge, poser_modele(vierge)
    g.ia._ecrire({**g.ia.config(), "llama_server": str(faux_ia.ecrire_llama(tmp_path))})
    g.base.ecrire_etat("moteur:modele", nom)
    assert "Bonjour" in parler(g) and g.ia.moteur.etat == "arrete"          # lancé au démarrage, arrêté avec Guilde
    assert g.ia.voulu()["id"] == nom


def test_script_de_l_utilisateur_rien_ne_change(vierge):
    """L'installation qui a son propre script : jamais « aucune IA », jamais de moteur lancé par Guilde."""
    g = vierge
    g.ia._ecrire({**g.ia.config(), "script_principal": "/x/mode.sh", "principal": "Qwen4-35B-A3B-UD-IQ4_XS"})
    e = lire(g)
    assert e["code"] == "occupe" and e["nom"] == "Qwen4 35B A3B" and not e["boutons"] and g.ia.voulu() is None
    g.ia._reprendre()
    assert g.ia.moteur.etat == "arrete"


# --- télécharger (C3) ---------------------------------------------------------------------------

def test_reprise_apres_coupure_et_empreinte(tmp_path):
    contenu = bytes(range(256)) * 2000
    import hashlib
    sha = hashlib.sha256(contenu).hexdigest()
    hf = faux_ia.servir("hf", fichiers={"a.gguf": contenu}, coupe=200_000)
    url, avances = f"{hf.url}/x/y/resolve/abc123/a.gguf", []
    with httpx.Client() as http:
        telecharger(http, url, tmp_path / "a.gguf", len(contenu), sha, avances.append, attentes=(0.01, 0.01))
        assert (tmp_path / "a.gguf").read_bytes() == contenu and avances[-1] == len(contenu)
        debuts = [d for _, d in hf.recus]
        assert len(debuts) == 2 and debuts[0] == 0 and debuts[1] > 100_000            # la suite, pas le début
        with pytest.raises(ErreurTelechargement, match="empreinte"):
            telecharger(http, url, tmp_path / "b.gguf", len(contenu), "0" * 64)
        assert not list(tmp_path.glob("b.gguf*"))
    hf.shutdown()
    hf.server_close()
    with httpx.Client() as http, pytest.raises(ErreurTelechargement, match="reprendre"):
        telecharger(http, url, tmp_path / "c.gguf", len(contenu), sha, attentes=(0.01,))


def test_telecharger_mettre_en_service_et_reprendre(vierge, tmp_path, monkeypatch):
    g = vierge
    hf = faux_ia.servir("hf", fichiers={"Qwen3.5-Petit-Q4_K_M.gguf": b"GGUF" + b"0" * 400_000, "mmproj-F16.gguf": b"GGUF1"}, lenteur=0.3)
    monkeypatch.setattr(module_ia, "HF", hf.url)
    g.ia._ecrire({**g.ia.config(), "llama_server": str(faux_ia.ecrire_llama(tmp_path))})
    assert [f["fichier"] for f in g.ia.fichiers_hf("essai/petit")] == ["Qwen3.5-Petit-Q4_K_M.gguf"]
    orch = g.orchestrateur()
    orch.demarrer()
    try:
        ident = g.ia.telecharger("essai/petit", "Qwen3.5-Petit-Q4_K_M.gguf", utiliser=True)
        assert jusqu_a(lambda: g.ia.telechargements[ident]["fait"] > 50_000)
        assert lire(g)["code"] == "telechargement" and not any(m["complet"] for m in g.ia.locaux())      # pas encore un modèle utilisable
        g.ia._arret.set()                                                      # Guilde s'arrête en plein milieu…
        assert jusqu_a(lambda: g.ia.telechargements[ident]["etat"] == "interrompu")
        g.ia.telechargements.clear()
        hf.lenteur = 0
        g.ia.reprendre()                                                       # … et reprend au démarrage suivant
        assert jusqu_a(lambda: g.ia.moteur.etat == "marche")
        assert hf.recus[1][1] > 0 and jusqu_a(lambda: lire(g, orch)["code"] == "pret")      # le moteur a fini de changer de modèle
        m, = g.ia.locaux()
        assert m["vision"] and m["complet"] and not list(Path(m["fichier"]).parent.glob("*.json"))
        with pytest.raises(ValueError, match="déjà sur le PC"):
            g.ia.telecharger("essai/petit", "Qwen3.5-Petit-Q4_K_M.gguf")
        with pytest.raises(ValueError, match="en service"):
            g.ia.retirer_modele(m["id"])
    finally:
        orch.arreter()
    g.base.ecrire_etat("moteur:modele", None)
    g.ia.retirer_modele(m["id"])
    assert not g.ia.locaux() and not Path(m["fichier"]).parent.exists()


def test_annuler_n_efface_que_ce_qui_est_arrive(vierge, monkeypatch):
    g = vierge
    nom = poser_modele(g)                                        # le modèle est là, sans de quoi voir les images
    hf = faux_ia.servir("hf", fichiers={f"{nom}.gguf": b"GGUF", "mmproj-F16.gguf": b"1" * 2_000_000}, lenteur=0.1)
    monkeypatch.setattr(module_ia, "HF", hf.url)
    ident = g.ia.telecharger("essai/petit", f"{nom}.gguf")
    assert jusqu_a(lambda: g.ia.telechargements[ident]["fait"] > 4)
    g.ia.annuler(ident)
    dossier = g.ia.dossier_modeles() / nom
    assert jusqu_a(lambda: [f.name for f in dossier.iterdir()] == [f"{nom}.gguf"])


# --- Ollama, LM Studio, adresse compatible (C5) ---------------------------------------------------

@pytest.mark.parametrize("genre,modele", [("ollama", "qwen3.5:9b"), ("lmstudio", "qwen/qwen3.5-9b"), ("openai", "modele-maison")])
def test_une_ia_deja_installee_repond(vierge, genre, modele):
    g, s = vierge, faux_ia.servir(genre)
    ok, message = g.ia.action_source(genre, s.url, modele)()
    assert ok and lire(g)["code"] == "pret"
    assert parler(g, "note : le thé vert") == "C'est noté."                     # outils compris
    assert any("thé vert" in x.texte for x in g.souvenirs.lire("moi"))
    assert g.llm.json([{"role": "user", "content": "x"}], {"type": "object"})[0] == {"fusions": [], "contradictions": []}
    corps = next(d for chemin, d in s.recus if d.get("tools"))
    if genre == "ollama":
        assert corps["options"]["num_ctx"] == 32768 and corps["think"] is False           # sinon 4 000 tokens seulement
        suite = [d for _, d in s.recus if d.get("tools")][1]["messages"]
        assert suite[-1]["tool_name"] == "noter_souvenir" and suite[-2]["tool_calls"][0]["function"]["arguments"]["texte"]
    else:
        assert "id_slot" not in corps and "cache_prompt" not in corps and "chat_template_kwargs" not in corps
    assert g.mode.etat()["n_ctx"] == (65536 if genre == "openai" else 32768)
    s.shutdown()
    s.server_close()
    e = lire(g)
    assert e["code"] == "panne" and "ne répond pas" in e["texte"] and e["boutons"]
    g.ia.quitter_source()
    assert lire(g)["code"] == "aucune"


def test_modeles_proposes_et_mises_en_garde():
    s = faux_ia.servir("ollama")
    par_nom = {m["id"]: m for m in liaisons.modeles("ollama", s.url)}
    assert set(par_nom) == {"qwen3.5:9b", "gemma3:4b"}                              # pas les embeddings
    assert "avis" not in par_nom["qwen3.5:9b"] and "outils" in par_nom["gemma3:4b"]["avis"]
    with pytest.raises(liaisons.ErreurLiaison, match="ne répond pas"):
        liaisons.modeles("lmstudio", f"http://127.0.0.1:{port_libre()}")
    petit = faux_ia.servir("lmstudio", charges=[{"id": "x", "config": {"context_length": 4096}}])
    assert "Contexte trop petit" in liaisons.modeles("lmstudio", petit.url)[0]["avis"]
    with pytest.raises(liaisons.ErreurLiaison, match="clé"):
        liaisons.modeles("openai", faux_ia.servir("openai").url, "fausse")


# --- clé d'API seule, coût, budget (C6) ------------------------------------------------------------

@pytest.fixture
def avec_cle(vierge, monkeypatch):
    s = faux_ia.servir("fournisseur")
    monkeypatch.setitem(module_ia.FOURNISSEURS["grok"], "url", s.url + "/v1")
    with TestClient(creer_app(vierge, None, {"testserver"})) as c:
        c.post("/api/appairer", json={"code": Acces(vierge.base).creer_code("t"), "nom": "PC"}, headers=H)
        assert c.post("/api/ia/externes/grok/cle", json={"cle": "xai-cle-de-test-0123"}, headers=H).status_code == 200
        yield vierge, s, c


def test_sans_ia_sur_le_pc_la_cle_repond_partout(avec_cle):
    g, s, c = avec_cle
    d = c.get("/api/ia").json()
    assert d["defaut"] == "api:grok" and d["etat"]["code"] == "cle" and d["etat"]["texte"] == "Grok répond"
    assert next(e for e in d["externes"] if e["id"] == "grok")["modele"] == "grok-4.7"
    assert "Bonjour" in parler(g) and g.claude.modele("prive:majordome") == "api:grok"
    # 600 tokens lus, 400 en cache, 100 écrits, aux prix de grok-4.7.
    assert g.ia.depenses()["jour"] == pytest.approx((600 * 2 + 400 * 0.5 + 100 * 6) / 1e6)
    c.delete("/api/ia/externes/grok/cle", headers=H)
    assert g.ia.defaut() == "" and lire(g)["code"] == "aucune"


def test_budget_alerte_puis_arret(avec_cle):
    g, s, c = avec_cle
    assert c.get("/api/ia").json()["depenses"]["budget_jour"] == 2                   # une installation neuve en a un
    assert c.post("/api/ia/budget", json={"jour": "0,0035", "mois": 0}, headers=H).json()["budget_jour"] == 0.0035
    discuter = lambda: g.ia.discuter("grok", [{"role": "user", "content": "x"}])     # noqa: E731 — 0,002 $ chacune
    alertes = lambda: [r["texte"] for r in g.base.tous("SELECT texte FROM journal WHERE auteur='guilde' AND texte LIKE '%budget%'")]   # noqa: E731
    discuter()
    assert not alertes() and g.ia.disponible("grok")
    g.ia.regler_budget(0.0025, 0)
    discuter()
    assert len(alertes()) == 1 and "est atteint" in alertes()[0] and not g.ia.disponible("grok")
    with pytest.raises(module_ia.ErreurIA, match="budget du jour atteint"):
        discuter()
    e = lire(g)
    assert e["code"] == "panne" and "Budget du jour atteint" in e["aide"]
    g.ia.regler_budget(0.005, 0)                                                       # dépassé de nouveau : un seul avis de plus
    discuter()
    assert len(alertes()) == 2
    g.ia.regler_budget(0, 0)
    assert g.ia.disponible("grok") and g.ia.depenses()["mois"] == pytest.approx(0.006)


def test_prix_connus_et_a_soi(avec_cle):
    g, _, c = avec_cle
    assert tarifs.prix("claude", "claude-sonnet-5-5-20261001") == (2, 0.20, 10) and tarifs.prix("chatgpt", "gpt-6.2-sol")[0] == 2
    assert tarifs.prix("chatgpt", "gpt-99") is None and tarifs.prix("mistral", "mistral-medium-latest") is None
    assert tarifs.conseille("claude", ["claude-haiku-5-5", "claude-opus-5-5", "claude-sonnet-5-5"]) == "claude-sonnet-5-5"
    r = c.post("/api/ia/externes/grok", json={"modele": "modele-maison"}, headers=H).json()
    assert r["prix"] is None
    r = c.post("/api/ia/externes/grok", json={"modele": "modele-maison", "prix": ["1,5", 3]}, headers=H).json()
    assert r["prix"] == [1.5, 3.0]


def test_gemini_recoit_la_signature_de_ses_appels_d_outils(vierge, monkeypatch):
    """Gemini signe le premier appel d'outil de sa réponse et refuse la requête suivante (400) sans cette signature."""
    s = faux_ia.servir("fournisseur")
    monkeypatch.setitem(module_ia.FOURNISSEURS["gemini"], "url", s.url + "/v1beta/openai")
    recus = []

    def comme_gemini(self, d):
        recus.append(d)
        r = faux_ia.reponse(d["messages"], d.get("tools"))
        for m in d["messages"]:
            for i, a in enumerate(m.get("tool_calls") or []):
                signe = ((a.get("extra_content") or {}).get("google") or {}).get("thought_signature")
                if i == 0 and signe not in ("sig-du-premier", module_ia.SIGNATURE_ABSENTE):
                    return self.json([{"error": {"code": 400, "message": "Function call is missing a thought_signature"}}], 400)
        if "appel" in r:
            nom, args = r["appel"]
            appel = {"id": "a1", "type": "function", "function": {"name": nom, "arguments": json.dumps(args, ensure_ascii=False)},
                     "extra_content": {"google": {"thought_signature": "sig-du-premier"}}}
            message, fin = {"role": "assistant", "content": None, "tool_calls": [appel]}, "tool_calls"
        else:
            message, fin = {"role": "assistant", "content": r["texte"]}, "stop"
        self.json({"choices": [{"message": message, "finish_reason": fin}], "usage": {"prompt_tokens": 10, "completion_tokens": 5}})
    monkeypatch.setattr(faux_ia.OpenAI, "openai", comme_gemini)
    with TestClient(creer_app(vierge, None, {"testserver"})) as c:
        c.post("/api/appairer", json={"code": Acces(vierge.base).creer_code("t"), "nom": "PC"}, headers=H)
        assert c.post("/api/ia/externes/gemini/cle", json={"cle": "AIza-cle-de-test-0123"}, headers=H).status_code == 200
        c.post("/api/ia/externes/gemini", json={"modele": "grok-4.7"}, headers=H)
        assert parler(vierge, "note : le rendez-vous est jeudi") == "C'est noté."
    renvoye = [a for d in recus for m in d["messages"] for a in m.get("tool_calls") or []]
    assert renvoye and all(a["extra_content"]["google"]["thought_signature"] == "sig-du-premier" for a in renvoye)
    # Un appel que Gemini n'a pas écrit (autre modèle) part avec la valeur prévue ; les autres fournisseurs ne voient rien.
    etranger = {"role": "assistant", "content": "", "tool_calls": [{"id": "x", "type": "function", "function": {"name": "f", "arguments": "{}"}},
                                                                   {"id": "y", "type": "function", "function": {"name": "f", "arguments": "{}"}}]}
    pour_gemini = module_ia.IA._nettoyer(etranger, "gemini")["tool_calls"]
    assert pour_gemini[0]["extra_content"]["google"]["thought_signature"] == module_ia.SIGNATURE_ABSENTE and "extra_content" not in pour_gemini[1]
    signe = {**etranger, "tool_calls": [renvoye[0]]}
    assert "extra_content" not in module_ia.IA._nettoyer(signe, "grok")["tool_calls"][0]



def test_gemini_surcharge_sans_ia_sur_le_pc(vierge, monkeypatch):
    """Sans IA sur ce PC, Gemini débordé (503) : Flamou réessaie, ne prétend pas qu'un modèle local répond, puis dit simplement
    que le service est surchargé."""
    monkeypatch.setattr(module_ia, "NOUVEL_ESSAI", 0)
    s = faux_ia.servir("fournisseur")
    monkeypatch.setitem(module_ia.FOURNISSEURS["gemini"], "url", s.url + "/v1beta/openai")
    appels = []

    def deborde(self, d):
        appels.append(1)
        return self.json([{"error": {"code": 503, "message": "The model is overloaded. Please try again later.", "status": "UNAVAILABLE"}}], 503)
    monkeypatch.setattr(faux_ia.OpenAI, "openai", deborde)
    with TestClient(creer_app(vierge, None, {"testserver"})) as c:
        c.post("/api/appairer", json={"code": Acces(vierge.base).creer_code("t"), "nom": "PC"}, headers=H)
        assert c.post("/api/ia/externes/gemini/cle", json={"cle": "AIza-cle-de-test-0123"}, headers=H).status_code == 200
        c.post("/api/ia/externes/gemini", json={"modele": "gemini-3.8-flash"}, headers=H)
        orch = vierge.orchestrateur()
        orch.demarrer()
        try:
            vierge.equipe.publier("prive:majordome", "utilisateur", "Bonjour")
            assert orch.attendre_calme(30)
        finally:
            orch.arreter()
        textes = [m["texte"] for m in vierge.base.tous("SELECT texte FROM journal WHERE auteur='guilde' ORDER BY id")]
    assert not any("modèle local" in t for t in textes), textes
    assert sum("nouvel essai dans un instant" in t for t in textes) == 1, textes
    assert any("n'a pas pu répondre. Le service d'IA en ligne est surchargé" in t for t in textes), textes
    assert len(appels) == 3 * (module_ia.NOUVEAUX_ESSAIS + 1)       # trois tours, chacun avec ses nouveaux essais, jamais plus


# --- le PC (C3) ------------------------------------------------------------------------------------

def pc(tmp_path, monkeypatch, memoire, *cartes, disque=500) -> dict:
    f = tmp_path / "machine.json"
    f.write_text(json.dumps({"memoire": memoire * machine.GO, "disque_libre": disque * machine.GO, "cartes": [
        machine._carte(nom, marque, int(go * machine.GO)) for nom, marque, go in cartes]}))
    monkeypatch.setenv("GUILDE_MACHINE", str(f))
    return machine.analyser(tmp_path)


def test_une_puce_integree_n_est_pas_une_carte(tmp_path, monkeypatch):
    for nom in ("Intel(R) UHD Graphics 770", "Intel(R) Iris(R) Xe Graphics", "AMD Radeon(TM) Graphics", "AMD Radeon 780M Graphics"):
        assert pc(tmp_path, monkeypatch, 16, (nom, "x", 8))["carte"] is None, nom
    for nom in ("AMD Radeon RX 6750 XT", "NVIDIA GeForce RTX 5060", "Intel(R) Arc(TM) B580 Graphics", "AMD Radeon RX 6800M"):
        assert pc(tmp_path, monkeypatch, 16, (nom, "x", 8))["carte"], nom


def test_avis_avant_de_telecharger(tmp_path, monkeypatch):
    go = machine.GO
    assert machine.avis(pc(tmp_path, monkeypatch, 32, ("RTX 4070", "NVIDIA", 12)), 23 * go)["niveau"] == "ok"
    assert machine.avis(pc(tmp_path, monkeypatch, 16, ("RTX 4060", "NVIDIA", 8)), 27 * go)["niveau"] == "non"
    assert machine.avis(pc(tmp_path, monkeypatch, 16, ("RTX 4060", "NVIDIA", 8)), 19 * go)["niveau"] == "juste"
    assert machine.avis(pc(tmp_path, monkeypatch, 16), 8 * go)["niveau"] == "lent"
    plein = pc(tmp_path, monkeypatch, 32, ("RTX 4070", "NVIDIA", 12), disque=10)
    assert "disque" in machine.avis(plein, 8 * go, 20 * go)["texte"]


NV, AMD, INTEL = ("NVIDIA GeForce RTX 5060", "NVIDIA"), ("AMD Radeon RX 9060 XT", "AMD"), ("Intel(R) Arc(TM) B580 Graphics", "Intel")


@pytest.mark.parametrize("memoire,carte,attendu,conseille", [
    # Ce que les PC déclarent vraiment : un peu moins que la mémoire annoncée. La liste est celle validée par l'utilisateur.
    (7.6, None, "cle qwen35-petit", "cle"),
    (15.4, None, "cle qwen35-petit qwen35-moyen", "cle"),
    (30.4, None, "qwen35-petit qwen4-leger cle", "qwen4-leger"),
    (15.4, (*NV, 5.99), "qwen35-petit qwen35-moyen cle", "qwen35-petit"),
    (15.4, (*AMD, 7.98), "qwen35-petit qwen35-moyen cle", "qwen35-moyen"),
    (30.4, (*NV, 7.99), "qwen35-moyen qwen4-equilibre qwen4-complet", "qwen4-equilibre"),
    (15.4, (*INTEL, 11.94), "qwen35-moyen gemma4 qwen4-leger", "qwen4-leger"),
    (30.4, (*AMD, 11.98), "qwen35-moyen gemma4 qwen4-equilibre qwen4-complet", "qwen4-equilibre"),
    (15.4, (*AMD, 15.98), "gemma4 qwen4-equilibre", "qwen4-equilibre"),
    (30.4, (*NV, 15.99), "qwen4-leger qwen4-equilibre qwen4-complet", "qwen4-equilibre"),
    (30.4, (*AMD, 23.98), "qwen4-leger qwen4-equilibre muse-glimmer-1.5-q4", "muse-glimmer-1.5-q4"),
    (15.4, (*NV, 23.99), "qwen4-leger qwen4-equilibre muse-glimmer-1.5-q4", "muse-glimmer-1.5-q4"),
    (3.7, None, "cle", "cle"),
    (15.4, ("AMD Radeon(TM) Graphics", "AMD", 8), "cle qwen35-petit qwen35-moyen", "cle"),          # puce intégrée
])
def test_conseil_par_pc(tmp_path, monkeypatch, memoire, carte, attendu, conseille):
    c = catalogue.conseiller(pc(tmp_path, monkeypatch, memoire, *([carte] if carte else [])))
    assert [x["id"] for x in c["choix"]] == attendu.split() and c["conseille"] == conseille
    assert [x["id"] for x in c["choix"] if x["conseille"]] == [conseille]
    choisi = next(x for x in c["choix"] if x["conseille"])
    assert choisi["avis"] is None or choisi["avis"]["niveau"] in ("ok", "lent")
    montres = {x["id"] for x in c["choix"] + c["autres"]} - {"cle"}
    assert montres == set(catalogue.PAR_ID)


def test_conseil_disque_plein_ou_sans_moteur(tmp_path, monkeypatch):
    c = catalogue.conseiller(pc(tmp_path, monkeypatch, 30.4, (*NV, 12), disque=20))
    assert c["conseille"] == "gemma4" and "tient sur ton disque" in c["phrase"]
    assert next(x for x in c["choix"] if x["id"] == "qwen4-equilibre")["avis"]["niveau"] == "non"
    c = catalogue.conseiller(pc(tmp_path, monkeypatch, 30.4, (*NV, 12), disque=3))
    assert c["conseille"] == "cle" and "disque" in c["phrase"]
    c = catalogue.conseiller(pc(tmp_path, monkeypatch, 30.4, (*NV, 12)), moteur=False)
    assert [x["id"] for x in c["choix"]] == ["cle"] and not c["autres"]


def test_catalogue_complet():
    for m in catalogue.MODELES:
        assert len(m.revision) == 40 and all(len(s) == 64 and t > 100_000_000 for _, t, s in m.fichiers)
        assert profils.reconnaitre(m.fichiers[0][0]) is not profils.GENERIQUE and "mmproj" in m.fichiers[-1][0]
        assert module_ia._dossier(m.fichiers[0][0]) == m.dossier and module_ia.nom_de(m.dossier) == m.nom


def test_conseil_en_un_clic(vierge, tmp_path, monkeypatch):
    """Installation neuve : un clic, le modèle conseillé arrive et répond."""
    import dataclasses
    import hashlib
    g = vierge
    pc(tmp_path, monkeypatch, 15.4, (*NV, 8))
    g.ia._ecrire({**g.ia.config(), "llama_server": str(faux_ia.ecrire_llama(tmp_path))})
    contenus = {"Qwen3.5-9B-Q4_K_M.gguf": b"GGUF" + b"0" * 5000, "mmproj-F16.gguf": b"GGUF1"}
    hf = faux_ia.servir("hf", fichiers=contenus, revision=catalogue.MOYEN.revision)
    monkeypatch.setattr(module_ia, "HF", hf.url)
    faux = dataclasses.replace(catalogue.MOYEN, fichiers=tuple((n, len(c), hashlib.sha256(c).hexdigest()) for n, c in contenus.items()))
    monkeypatch.setitem(catalogue.PAR_ID, faux.id, faux)
    machine.analyser(tmp_path)
    e = lire(g)
    assert e["code"] == "aucune" and e["boutons"][0] == {"texte": "Installer Qwen3.5 moyen", "action": "ia-conseil", "id": "qwen35-moyen", "nom": "Qwen3.5 moyen"}
    with pytest.raises(ValueError, match="Trop gros"):
        g.ia.installer_conseil("qwen4-complet")
    orch = g.orchestrateur()
    orch.demarrer()
    try:
        g.ia.installer_conseil("qwen35-moyen")
        assert jusqu_a(lambda: lire(g, orch)["code"] == "pret")
        assert lire(g, orch)["nom"] == "Qwen3.5 moyen" and g.llm.voit
        assert next(x for x in g.ia.conseil()["choix"] if x["conseille"])["etat"] == "la"
        g.equipe.publier("prive:majordome", "utilisateur", "Bonjour")
        assert orch.attendre_calme(15)
    finally:
        orch.arreter()
    assert "Bonjour" in g.base.un("SELECT texte FROM journal WHERE auteur='agent:majordome' ORDER BY id DESC LIMIT 1")["texte"]


def test_sans_moteur_pour_ce_pc(vierge, monkeypatch):
    monkeypatch.setattr(moteur_local, "archive_du_pc", lambda: None)
    monkeypatch.setattr(moteur_local.systeme, "programme", lambda *a: None)
    assert vierge.ia.conseil()["conseille"] == "cle"


def test_options_du_moteur_selon_le_pc(vierge, tmp_path, monkeypatch):
    g = vierge
    m = {"id": "x", "nom": "x", "fichier": "/m/Qwen3.5-9B-Q4_K_M.gguf", "octets": 5_700_000_000, "vision": False}
    pc(tmp_path, monkeypatch, 16)
    a = g.ia.arguments(m)
    assert a[a.index("-c") + 1] == "32768" and a[a.index("--device") + 1] == "none"
    pc(tmp_path, monkeypatch, 32, ("RTX 4090", "NVIDIA", 24))
    a = g.ia.arguments(m)
    assert a[a.index("-c") + 1] == "65536" and "--device" not in a
    q = {"id": catalogue.EQUILIBRE.dossier, "nom": "x", "fichier": f"/m/{catalogue.EQUILIBRE.dossier}-00001-of-00002.gguf", "octets": 32 * machine.GO, "vision": False}
    a = g.ia.arguments(q)                                        # la table de Qwen4 reste sur le disque
    assert a[a.index("-c") + 1] == "65536" and a[a.index("-lzm") + 1] == "on" and a[a.index("-lm") + 1] == "mmap" and "-ot" not in a
    a = g.ia.arguments({**m, "fichier": "/m/inconnu.gguf"})
    assert "-c" not in a and a[a.index("--fit-ctx") + 1] == "16384"


def test_lecture_des_cartes_linux(tmp_path, monkeypatch):
    racine = tmp_path / "drm"
    for i, (vendeur, fichier, valeur) in enumerate([("0x1002", "mem_info_vram_total", "17163091968"), ("0x8086", "resource",
                                                     "0x0 0x0 0x0\n0x00000000a0000000 0x00000000a0ffffff 0x1\n0x4000000000 0x42ffffffff 0x2")]):
        d = racine / f"card{i}" / "device"
        d.mkdir(parents=True)
        (d / "vendor").write_text(vendeur + "\n")
        (d / fichier).write_text(valeur)
    monkeypatch.setattr(machine, "_commande", lambda *a: "")
    cartes = machine._cartes_linux(racine)
    assert [(c["marque"], round(c["memoire"] / machine.GO)) for c in cartes] == [("AMD", 16), ("Intel", 12)]
    monkeypatch.setattr(machine, "_commande", lambda *a: "NVIDIA GeForce RTX 4070, 12282\n" if a[0] == "nvidia-smi" else "")
    assert machine._cartes_linux(racine)[0] == {"nom": "NVIDIA GeForce RTX 4070", "marque": "NVIDIA", "memoire": 12282 << 20, "integree": False}


# --- mise à niveau (C7 et renommage) ------------------------------------------------------------------

def test_mise_a_niveau_garde_tout(tmp_path, faux):
    """Une installation d'avant : Claude par abonnement reste proposé, le modèle de ses conversations aussi, sans budget imposé."""
    import zipfile
    d = tmp_path / "donnees"
    with zipfile.ZipFile(sorted((Path(__file__).parent / "anciennes-versions").glob("*.zip"))[-1]) as z:
        z.extractall(d)
    (d / "claude.yaml").write_text("actif: false\ncommande: /snap/bin/claude-code\nmodele: sonnet\npar_defaut: qwen4\n")
    (d / "ia.yaml").write_text("principal: Qwen4\nscript_principal: ~/ia/mode.sh\nexternes: {}\n")
    import sqlite3
    cx = sqlite3.connect(d / "guilde.sqlite")
    cx.execute("INSERT OR REPLACE INTO etat VALUES('fil:prive:majordome:modele', '\"qwen4\"')")
    cx.commit()
    cx.close()
    g = ouvrir(Config(donnees=d, url_llm="http://127.0.0.1:9"), llm=faux)
    try:
        c = yaml.safe_load((d / "claude.yaml").read_text())
        assert c == {"actif": False, "commande": "/snap/bin/claude-code", "modele": "sonnet", "par_defaut": "local", "propose": True}
        assert g.claude.propose() and not g.claude.actif() and g.claude.choix("prive:majordome") == "local"
        i = g.ia.config()
        assert i["services_principal"] == ["qwen4.service", "qwen4-grand.service"] and i["budget"] == {"jour": 0, "mois": 0}
        assert i["script_principal"] == "~/ia/mode.sh" and not g.ia.budget_atteint()
    finally:
        g.fermer()


def test_profils():
    assert profils.reconnaitre("/m/Qwen4-35B-A3B-UD-IQ4_XS/Qwen4-35B-A3B-UD-IQ4_XS-00001-of-00002.gguf") is profils.QWEN4
    assert profils.reconnaitre(r"C:\modeles\gemma-4-12b-it-qat-q4_0.gguf") is profils.GEMMA4
    assert profils.reconnaitre("qwen3.5:9b") is profils.QWEN35 and profils.reconnaitre("qwen/qwen3.5-9b") is profils.QWEN35
    assert profils.reconnaitre("gemma-3-4b-it") is profils.GENERIQUE is profils.reconnaitre(None)


def test_memoire_insuffisante_le_meme_modele_plus_leger(vierge, monkeypatch):
    """Un jeu ouvert prend la carte : Guilde réessaie de plus en plus léger, au lieu de tomber en panne."""
    from guilde import ia as module
    from guilde.moteur_local import ErreurMoteur
    m = vierge.ia.moteur
    essais = []

    def lancer(modele, options):
        essais.append(options)
        if len(essais) < 4:
            m.etat = "panne"
            raise ErreurMoteur("Il n'y a pas assez de mémoire")
    monkeypatch.setattr(m, "lancer", lancer)
    monkeypatch.setattr(m, "manque_de_memoire", lambda: True)
    monkeypatch.setattr(vierge.ia, "arguments", lambda _m: ["-c", "65536", "-ub", "2048", "-ncmoe", "24", "--mmproj", "p",
                                                                      *(x for p in module.BROUILLON.items() for x in p)])
    ok, _ = vierge.ia._demarrer({"id": "x", "nom": "X", "fichier": "/m/x.gguf", "octets": 1})
    assert ok and essais[1] == ["-c", "65536", "-ncmoe", "24", "--mmproj", "p"]
    assert essais[2][-1] == "--no-mmproj-offload" and essais[3][essais[3].index("-ncmoe") + 1] == "40"
    o, n = essais[0], 0
    while (o := module.plus_leger(o)) is not None:      # finit toujours, sans descendre sous le contexte utile à un agent
        n, dernier = n + 1, o
    assert n < 10 and dernier[dernier.index("-c") + 1] == "16384"
    # Une autre panne (fichier abîmé…) ne se règle pas ainsi.
    essais.clear()
    monkeypatch.setattr(m, "manque_de_memoire", lambda: False)
    assert vierge.ia._demarrer({"id": "x", "nom": "X", "fichier": "/m/x.gguf", "octets": 1})[0] is False and len(essais) == 1


def test_brouillon_integre_lu_dans_le_fichier(tmp_path):
    from guilde.ia import brouillon_integre
    f = tmp_path / "m.gguf"
    f.write_bytes(b"GGUF" + b"x" * 90 + b"qwen4exp.nextn_predict_layers" + (4).to_bytes(4, "little") + (1).to_bytes(4, "little"))
    assert brouillon_integre(str(f))
    f.write_bytes(b"GGUF" + b"x" * 500)
    assert not brouillon_integre(str(f)) and not brouillon_integre(str(tmp_path / "absent.gguf"))
