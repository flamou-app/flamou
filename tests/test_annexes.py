"""Phase 8 : recherche par le sens et voix, avec de faux modèles annexes."""

import pytest

SENS = {"imprimante": [1, 0, 0], "volta": [1, 0, 0], "machine": [0.9, 0.1, 0], "chat": [0, 1, 0], "félin": [0, 1, 0],
        "café": [0, 0, 1]}


def vecteur(t):
    v = [0.0, 0.0, 0.0]
    for mot, x in SENS.items():
        if mot in t.lower():
            v = [a + b for a, b in zip(v, x)]
    return v if any(v) else [0.01, 0.01, 0.01]


@pytest.fixture
def sens(g, monkeypatch):
    (g.cfg.donnees / "modeles.yaml").write_text('embeddings: {url: "http://x", modele: "essai"}\n')
    a = g.outils.annexes
    appels = []
    monkeypatch.setattr(a, "en_ligne", lambda nom, cache=30: True)
    monkeypatch.setattr(a, "embeddings", lambda textes: appels.append(len(textes)) or [vecteur(t) for t in textes])
    return appels


def test_recherche_par_le_sens(g, sens):
    s1 = g.souvenirs.ajouter("moi", "fait", "L'utilisateur a une Volta Prisme Nova.", "utilisateur")
    g.souvenirs.ajouter("moi", "fait", "L'utilisateur a un chat roux.", "utilisateur")
    g.souvenirs.ajouter("moi", "preference", "L'utilisateur boit du café noir.", "utilisateur")
    r = g.souvenirs.chercher("quelle machine pour imprimer ?", ["moi"])
    assert r and r[0].id == s1.id                                   # aucun mot commun : trouvé par le sens
    assert g.souvenirs.chercher("son félin", ["moi"])[0].texte == "L'utilisateur a un chat roux."
    avant = sum(sens)
    g.souvenirs.chercher("félin", ["moi"])
    assert sum(sens) == avant + 1                                    # vecteurs gardés : seule la question est calculée
    g.souvenirs.corriger(s1.id, "L'utilisateur a une Volta Prisme Nova 2.", "utilisateur")
    g.souvenirs.chercher("machine", ["moi"])
    assert g.base.un("SELECT COUNT(*) AS n FROM vecteurs")["n"] == 4  # le nouveau texte a son vecteur


def test_sans_modele_mots_cles_seulement(g):
    g.souvenirs.ajouter("moi", "fait", "L'utilisateur a une Volta Prisme Nova.", "utilisateur")
    assert g.souvenirs.chercher("Volta", ["moi"])[0].texte.startswith("L'utilisateur a une Volta")
    assert g.souvenirs.chercher("machine pour imprimer", ["moi"]) == []
    assert g.outils.annexes.disponibles() == {"embeddings": False, "transcription": False, "synthese": False}
    with pytest.raises(ValueError, match="pas branché"):
        g.outils.annexes.transcrire(b"x")


def test_api_voix(g):
    from fastapi.testclient import TestClient
    from guilde.web.acces import Acces
    from guilde.web.serveur import creer_app
    H = {"X-Guilde": "1"}
    with TestClient(creer_app(g, None, {"testserver"})) as c:
        c.post("/api/appairer", json={"code": Acces(g.base).creer_code("t"), "nom": "PC"}, headers=H)
        assert c.get("/api/voix").json()["synthese"] is False
        r = c.post("/api/voix/transcrire", content=b"audio", headers={**H, "Content-Type": "audio/webm"})
        assert r.status_code == 400 and "pas branché" in r.json()["erreur"]
        g.outils.annexes.synthese = lambda texte: (texte.encode(), "audio/mpeg")
        jid = g.base.journaliser("prive:majordome", "agent:majordome", "**Bonjour** l'utilisateur", "message", None, None)
        r = c.get(f"/api/voix/lire/{jid}")
        assert r.headers["content-type"] == "audio/mpeg" and r.content == b"Bonjour l'utilisateur"


def test_instruction_devant_la_question_seule_et_vocabulaire_de_dictee(g, monkeypatch):
    import httpx
    (g.cfg.donnees / "modeles.yaml").write_text(
        'embeddings: {url: "http://x", modele: "e", instruction: "Retrouve les notes utiles"}\n'
        'transcription: {url: "http://y", modele: "whisper", vocabulaire: "la buse, le PETG."}\n')
    a = g.outils.annexes
    vus = []
    monkeypatch.setattr(a, "en_ligne", lambda nom, cache=30: True)
    monkeypatch.setattr(a, "embeddings", lambda textes: vus.extend(textes) or [vecteur(t) for t in textes])
    g.souvenirs.ajouter("moi", "fait", "L'utilisateur a une Volta Prisme Nova.", "utilisateur")
    g.souvenirs.chercher("quelle machine ?", ["moi"])
    assert vus == ["L'utilisateur a une Volta Prisme Nova.", "Instruct: Retrouve les notes utiles\nQuery: quelle machine ?"]

    class Rep:
        status_code = 200

        def json(self):
            return {"text": "la buse est propre"}
    envoye = {}
    monkeypatch.setattr(a, "assurer", lambda nom: a.config(nom))
    monkeypatch.setattr(httpx, "post", lambda url, **k: envoye.update(k["data"]) or Rep())
    assert a.transcrire(b"x") == "la buse est propre" and envoye["prompt"] == "la buse, le PETG."
