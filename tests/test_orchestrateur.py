"""L'orchestrateur : priorité à l'utilisateur, pause quand la carte est prise, un seul lanceur."""

import json
import threading
import time

import pytest

from guilde.orchestrateur import DejaLance


def attendre_que(condition, delai=5.0):
    fin = time.monotonic() + delai
    while time.monotonic() < fin:
        if condition():
            return True
        time.sleep(0.02)
    return False


def test_message_traite_et_compactage_programme(g, faux):
    for i in range(1, 4):
        g.moteur.traiter_message("majordome", f"Message {i}", 100 + i)
    g.cfg.plafond_tokens = 100
    faux.tokens_par_requete = 90
    orch = g.orchestrateur()
    orch.demarrer()
    try:
        sortie = []
        t = orch.soumettre("message", "majordome", {"texte": "Bonjour"}, sur_texte=sortie.append)
        r = orch.attendre(t, delai=5)
        assert r["etat"] == "fini" and "".join(sortie).startswith("Bien reçu")
        assert attendre_que(lambda: g.base.epoque("majordome", "prive:majordome") == 2)       # compactage fait…
        assert attendre_que(lambda: len(faux.rechauffages) == 1)          # …puis réchauffage
    finally:
        orch.arreter()


def test_pause_quand_qwen_ne_repond_plus_puis_reprise(g, faux):
    evts = []
    orch = g.orchestrateur(sur_evenement=lambda t, i: evts.append(t))
    orch.attente_pause = (0.05,)
    faux.en_ligne = False
    orch.demarrer()
    try:
        t = orch.soumettre("message", "majordome", {"texte": "Bonjour"})
        assert attendre_que(lambda: orch.etat == "pause")
        assert orch.attendre(t, delai=0.3)["etat"] == "attente"           # rien n'est perdu
        faux.en_ligne = True
        r = orch.attendre(t, delai=5)
        assert r["etat"] == "fini"
        assert evts[:2] == ["pause", "reprise"]
        assert attendre_que(lambda: len(faux.rechauffages) >= 1)          # réchauffage après la pause
    finally:
        orch.arreter()


def test_utilisateur_passe_devant_le_travail_de_fond(g, faux):
    for i in range(1, 5):   # numéros de tâche hors de ceux que donnera la file
        g.moteur.traiter_message("majordome", f"Message {i}", 100 + i)
    faux.bloquer.set()                       # le compactage va « durer »
    evts = []
    orch = g.orchestrateur(sur_evenement=lambda t, i: evts.append(t))
    orch.demarrer()
    try:
        orch.soumettre("compactage", "majordome", fil="prive:majordome")
        assert attendre_que(lambda: orch._en_cours is not None and orch._en_cours["type"] == "compactage")
        faux.bloquer.clear()
        faux.bloquer.set()
        t = orch.soumettre("message", "majordome", {"texte": "Urgent"})
        threading.Timer(0.3, faux.bloquer.clear).start()
        r = orch.attendre(t, delai=5)
        assert r["etat"] == "fini" and "coupe" in evts
        assert attendre_que(lambda: g.base.epoque("majordome", "prive:majordome") == 2)     # le compactage est repris ensuite
        derniers = [q[-1]["content"] for q in faux.requetes[-3:]]
        assert "[Guilde] Compactage" in derniers[0]                       # coupé…
        assert derniers[1].endswith("Urgent")                             # …l'utilisateur passe…
        assert "[Guilde] Compactage" in derniers[2]                       # …puis il reprend
    finally:
        orch.arreter()


def test_un_seul_orchestrateur_par_dossier(g):
    a = g.orchestrateur()
    a.demarrer()
    try:
        with pytest.raises(DejaLance):
            g.orchestrateur().demarrer()
    finally:
        a.arreter()


def test_travaux_de_fond_sans_doublon(g):
    orch = g.orchestrateur()
    assert orch.soumettre("rechauffage", "majordome", fil="prive:majordome") == orch.soumettre("rechauffage", "majordome", fil="prive:majordome")


def test_reveil_apres_sommeil_annonce_et_cache_oublie(g, faux):
    evts, direct = [], []
    orch = g.orchestrateur(sur_evenement=lambda t, i: evts.append(t))
    orch.diffuseurs.append(lambda fil, t, a, x: direct.append(t))
    g.moteur.slot("majordome", "prive:majordome")
    faux.dort = True                     # Qwen4 dort : /health répond toujours, ce n'est PAS une pause
    orch.demarrer()
    try:
        t = orch.soumettre("message", "majordome", {"texte": "Bonjour"})
        assert orch.attendre(t, delai=5)["etat"] == "fini"
    finally:
        orch.arreter()
    assert "reveil" in evts and "pause" not in evts
    assert direct[0] == "reveil"         # l'interface affiche « se réveille » avant tout
    assert orch.etat == "arrete"


def test_sommeil_constate_vide_les_slots(g, faux):
    orch = g.orchestrateur()
    g.moteur.slot("majordome", "prive:majordome")
    orch.chauds.add("majordome|prive:majordome")
    orch._noter_sommeil(True)
    assert not g.moteur.en_slot("majordome", "prive:majordome") and not orch.chauds


def test_conversations_frequentes_rechauffees_au_reveil(g, faux):
    """Au réveil de Qwen4 (ou au redémarrage), les conversations les plus utilisées sont relues d'avance,
    une par place d'agent, seulement si l'utilisateur est là."""
    from guilde.fiches import installer_modele
    for a in ("relecteur", "chef-de-projet", "specialiste-3d"):
        installer_modele(g.cfg.donnees, a)
    for agent, fil, n in (("majordome", "prive:majordome", 5), ("specialiste", "prive:specialiste", 8),
                          ("chef", "prive:chef", 2), ("relecteur", "prive:relecteur", 1), ("fantome", "prive:fantome", 9)):
        for _ in range(n):
            g.base.mesurer(agent, fil, "tour", {"prompt_n": 10}, 1.0)
    orch = g.orchestrateur()
    assert orch.conversations_frequentes(3) == [("specialiste", "prive:specialiste"), ("majordome", "prive:majordome"),
                                                ("chef", "prive:chef")]          # agent inconnu ignoré
    orch.sommeil = True
    orch._noter_sommeil(False)                       # réveil, mais l'utilisateur n'a rien écrit : rien n'est relu
    assert not g.base.tous("SELECT 1 FROM file WHERE type='rechauffage'")
    g.equipe.publier("prive:majordome", "utilisateur", "Bonjour", cibles=[])
    orch.chauds.add("majordome|prive:majordome")     # déjà chaude : pas relue
    orch.sommeil = True
    orch._noter_sommeil(False)
    prevus = [(r["agent"], r["fil"], r["priorite"]) for r in g.base.tous("SELECT * FROM file WHERE type='rechauffage'")]
    assert prevus == [("specialiste", "prive:specialiste", 6), ("chef", "prive:chef", 6)]
    # Une conversation qui a servi entre-temps (encore dans sa place) n'est pas relue : ce serait une relecture complète.
    g.moteur.slot("specialiste", "prive:specialiste")
    orch.demarrer()
    try:
        assert orch.attendre_calme(delai=5, types=("rechauffage",))
    finally:
        orch.arreter()
    assert len(faux.rechauffages) == 1                      # seulement le chef
    etats = {r["fil"]: json.loads(r["resultat"]) for r in g.base.tous("SELECT * FROM file WHERE type='rechauffage'")}
    assert etats["prive:specialiste"] == {"deja_chaude": True}


def test_l_ecran_passe_devant_les_lectures_d_avance(g):
    from guilde.orchestrateur import Orchestrateur
    o = Orchestrateur(g.moteur)
    g.equipe.enfiler("rechauffage", "majordome", "prive:majordome")
    o._en_cours_loc = {"type": "rechauffage"}
    assert [r["type"] for r in o._executables()] == ["rechauffage"]
    with o.passer_devant():
        assert o._annul_loc.levee and o._executables() == []      # coupée, et aucune autre ne démarre entre-temps
    assert len(o._executables()) == 1
    o._annul_loc.baisser()
    o._en_cours_loc = {"type": "message"}
    with o.passer_devant():
        assert not o._annul_loc.levee                             # un vrai travail continue


def test_un_echec_efface_la_bulle_en_cours(g, faux, monkeypatch):
    def casse(messages, outils):
        raise RuntimeError("boum")
    faux.repondre, direct = casse, []
    orch = g.orchestrateur()
    orch.diffuseurs.append(lambda fil, t, a, x: direct.append((fil, t, a)))
    monkeypatch.setattr(orch._stop, "wait", lambda d=None: orch._stop.is_set() or time.sleep(min(d or 0, .05)))
    orch.demarrer()
    try:
        g.equipe.publier("prive:majordome", "utilisateur", "Bonjour")
        for _ in range(300):
            if ("prive:majordome", "rien", "agent:majordome") in direct:
                break
            time.sleep(.05)
    finally:
        orch.arreter()
    assert direct[-1] == ("prive:majordome", "rien", "agent:majordome")
    assert "n'a pas pu répondre" in g.base.un("SELECT texte FROM journal WHERE auteur='guilde' ORDER BY id DESC LIMIT 1")["texte"]
