"""Rappels : l'heure comprise, le moteur (une seule fois, manqué, série, redémarrage), l'outil des agents et la sécurité."""

from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from conftest import rouvrir
from guilde import heures
from guilde.heures import HeureAmbigue, HeureIncomprise, HeurePassee
from guilde.fiches import charger_agent
from guilde.outils import ContexteTour
from guilde.raccourcis import analyser_raccourci

PARIS = ZoneInfo("Europe/Paris")
MIDI = datetime(2026, 12, 26, 12, 0, tzinfo=PARIS).timestamp()      # un samedi


def a(texte):
    return int(datetime.fromisoformat(texte).replace(tzinfo=PARIS).timestamp())


@pytest.fixture
def r(g):
    rp = g.routines.rappels
    rp.fuseau, rp.maintenant = PARIS, MIDI
    rp.horloge = lambda: rp.maintenant
    return rp


def au(rp, texte):
    rp.maintenant = a(texte)


# --- comprendre l'heure -------------------------------------------------------------------------

@pytest.mark.parametrize("dit, attendu", [
    ("à 15 h", "2026-12-26T15:00"), ("15h30", "2026-12-26T15:30"), ("demain matin", "2026-12-27T09:00"), ("demain à 9 h", "2026-12-27T09:00"),
    ("lundi 9h30", "2026-12-28T09:30"), ("samedi 10h", "2027-01-02T10:00"), ("ce soir à 20:00", "2026-12-26T20:00"), ("le 5 janvier à 8h", "2027-01-05T08:00"),
    ("à 9 h", None), ("2026-12-27T15:00", "2026-12-27T15:00"), ("lundi prochain à 9:00", "2026-12-28T09:00"), ("29/02 à 10h", "2028-02-29T10:00")])
def test_heure_francaise(dit, attendu):
    if attendu is None:
        with pytest.raises(HeureAmbigue) as e:                   # midi passé : 21 h ce soir, ou 9 h demain ?
            heures.comprendre(dit, MIDI, "fr", PARIS)
        assert [m.murale for m in e.value.choix] == ["2026-12-26T21:00", "2026-12-27T09:00"]
    else:
        assert heures.comprendre(dit, MIDI, "fr", PARIS).murale == attendu


@pytest.mark.parametrize("dit, attendu", [("at 3 pm", "2026-12-26T15:00"), ("tomorrow at 9 am", "2026-12-27T09:00"), ("next monday at 9 am", "2026-12-28T09:00"),
                                          ("tonight at 8 pm", "2026-12-26T20:00")])
def test_heure_anglaise(dit, attendu):
    assert heures.comprendre(dit, MIDI, "en", PARIS).murale == attendu


def test_durees_et_refus():
    assert heures.comprendre("dans 10 minutes", MIDI, "fr", PARIS).instant == MIDI + 600
    assert heures.comprendre("in 1 hour", MIDI, "en", PARIS).instant == MIDI + 3600
    for dit in ("", "bientôt", "à 25 h", "le 31 février", "dans 0 minutes", "quand Paul arrive", "dans 40 ans"):
        with pytest.raises(HeureIncomprise):
            heures.comprendre(dit, MIDI, "fr", PARIS)
    with pytest.raises(HeurePassee):
        heures.comprendre("2026-12-26T10:00", MIDI, "fr", PARIS)


def test_changement_d_heure():
    mars, octobre = a("2026-03-28T12:00"), a("2026-10-24T12:00")
    m = heures.comprendre("2026-03-29T02:30", mars, "fr", PARIS)
    assert "sautee" in m.notes and heures.locale(m.instant, PARIS).hour == 3
    m = heures.comprendre("2026-10-25T02:30", octobre, "fr", PARIS)
    assert "double" in m.notes and m.instant == datetime(2026, 10, 25, 0, 30, tzinfo=ZoneInfo("UTC")).timestamp()      # la première des deux
    # « demain à 9 h » reste 9 h à l'horloge ; « dans 24 heures » compte de vraies heures.
    assert heures.comprendre("demain à 9:00", mars, "fr", PARIS).instant == a("2026-03-29T09:00")
    assert heures.locale(heures.comprendre("dans 24 heures", mars, "fr", PARIS).instant, PARIS).hour == 13


# --- moteur --------------------------------------------------------------------------------------

def test_sonne_et_s_annonce_une_seule_fois(r):
    x, m = r.creer("appeler le garage", "à 15 h")
    assert r.dire(m.instant) == "aujourd'hui à 15:00" and r.attente(m.instant) == "dans 3 h"
    assert r.tic() == [] and r.a_annoncer() == []
    au(r, "2026-12-26T15:00")
    assert r.tic() == [x["id"]] and r.tic() == []
    assert [p["texte"] for p in r.a_annoncer()] == ["appeler le garage"] and r.a_annoncer() == []
    assert r.obtenir(x["id"])["manque"] == 0


def test_manque_annonce_au_retour_apres_redemarrage(g, cfg, faux, r):
    x, _ = r.creer("sortir le pain", "à 15 h")
    g.fermer()
    g2 = rouvrir(cfg, faux)
    try:
        r2 = g2.routines.rappels
        r2.fuseau, r2.horloge = PARIS, lambda: a("2026-12-26T19:00")
        assert r2.tic() == [x["id"]]
        assert [p["manque"] for p in r2.a_annoncer()] == [1]
        r2.tic()
        assert r2.a_annoncer() == [] and r2.obtenir(x["id"])["etat"] == "sonne"
    finally:
        g2.fermer()


def test_arret_entre_sonner_et_annoncer_ne_perd_rien(r):
    x, _ = r.creer("arroser", "à 15 h")
    au(r, "2026-12-26T15:00")
    r.tic()
    r._recale = 0.0                 # le programme repart ici, sans avoir annoncé
    r.tic()
    assert [p["id"] for p in r.a_annoncer()] == [x["id"]]


def test_reporter(r):
    x, _ = r.creer("payer le loyer", "à 15 h")
    au(r, "2026-12-26T15:00")
    r.tic(), r.a_annoncer()
    sonnerie = r.obtenir(x["id"])["sonne_le"]
    y, _ = r.reporter(x["id"], "10 min", sonnerie)
    assert y["etat"] == "prevu" and y["instant"] == a("2026-12-26T15:10") and y["reports"] == 1
    with pytest.raises(ValueError, match="déjà été traité"):       # le même bouton, sur un autre appareil
        r.reporter(x["id"], "10 min", sonnerie)
    au(r, "2026-12-26T15:10")
    assert r.tic() == [x["id"]] and len(r.a_annoncer()) == 1
    for quand, attendu in (("1 h", "2026-12-26T16:10"), ("demain", "2026-12-27T16:10"), ("à 18 h", "2026-12-26T18:00"), ("demain matin", "2026-12-27T09:00")):
        assert r.reporter(x["id"], quand)[0]["instant"] == a(attendu), quand


def test_serie_sautee_pas_empilee(r):
    x, _ = r.creer("prendre le traitement", "demain à 8:00", "chaque jour")
    au(r, "2026-12-30T10:00")                 # trois jours éteint
    assert r.tic() == [x["id"]] and r.tic() == []
    assert len(r.a_annoncer()) == 1
    suivant, = r.lister("prevu")
    assert suivant["murale"] == "2026-12-31T08:00" and suivant["repetition"] == "chaque jour 08:00"
    au(r, "2026-12-31T08:00")
    r.tic()
    assert len(r.lister("sonne")) == 1          # la fois jamais cochée est remplacée


@pytest.mark.parametrize("quand, repete, premiere, seconde", [
    ("à 18:00", "tous les vendredis", "2027-01-01T18:00", "2027-01-08T18:00"), ("à 9:00", "en semaine", "2026-12-28T09:00", "2026-12-29T09:00"),
    ("le 31 janvier à 9:00", "chaque mois", "2027-01-31T09:00", "2027-02-28T09:00"), ("le 3 janvier à 9:00", "chaque année", "2027-01-03T09:00", "2028-01-03T09:00"),
    ("lundi à 7:30", "every monday", "2026-12-28T07:30", "2027-01-04T07:30")])
def test_repetitions(r, quand, repete, premiere, seconde):
    x, _ = r.creer("x", quand, repete)
    assert x["murale"] == premiere
    r.terminer(x["id"])
    assert r.lister("prevu")[0]["murale"] == seconde


def test_quotidien_garde_son_heure_au_changement_d_heure(r):
    au(r, "2026-03-27T12:00")
    r.creer("x", "demain à 8:00", "chaque jour")
    for jour in ("28", "29", "30"):
        assert r.lister("prevu")[0]["instant"] == a(f"2026-03-{jour}T08:00")
        au(r, f"2026-03-{jour}T08:00")
        assert len(r.tic()) == 1


def test_voyage_l_heure_murale_reste(r):
    x, _ = r.creer("x", "demain à 9:00")
    d, _ = r.creer("y", "dans 2 heures")
    r.fuseau = ZoneInfo("America/Montreal")
    r._recale = 0.0
    r.tic()
    assert r.obtenir(x["id"])["instant"] == a("2026-12-27T15:00")
    assert r.obtenir(d["id"])["instant"] == MIDI + 7200          # une durée ne bouge pas


def test_modifier_et_supprimer(r):
    x, _ = r.creer("x", "à 15 h", "chaque jour")
    y, _ = r.modifier(x["id"], texte="y", quand="demain à 10:00")
    assert (y["texte"], y["murale"], y["repetition"]) == ("y", "2026-12-27T10:00", "chaque jour 10:00")
    assert r.modifier(x["id"], repete="non")[0]["repetition"] == ""
    r.supprimer(x["id"])
    with pytest.raises(ValueError, match="introuvable"):
        r.obtenir(x["id"])


# --- confié à un agent -----------------------------------------------------------------------------

def test_travail_confie_devient_une_tache_ordinaire(g, r):
    x, _ = r.creer("préparer le bilan", "à 15 h", agent="majordome")
    au(r, "2026-12-26T15:00")
    r.tic()
    x = r.obtenir(x["id"])
    tache = g.equipe.tache(x["tache"])
    assert x["etat"] == "termine" and tache["responsable"] == "majordome" and "ne vaut pas accord" in tache["demande"]
    assert len(r.a_annoncer()) == 1
    r.tic()
    assert g.base.un("SELECT COUNT(*) AS n FROM taches")["n"] == 1


def test_travail_trop_en_retard_attend_l_utilisateur(g, r):
    x, _ = r.creer("préparer le bilan", "à 15 h", agent="majordome")
    au(r, "2026-12-26T18:00")
    r.tic()
    x = r.obtenir(x["id"])
    assert x["tache"] is None and x["etat"] == "sonne" and "Trop tard" in x["note"] and len(r.a_annoncer()) == 1
    assert r.lancer(x["id"])["tache"]


def test_arret_au_moment_de_confier_ne_relance_rien(g, r, monkeypatch):
    x, _ = r.creer("préparer le bilan", "à 15 h", agent="majordome")
    au(r, "2026-12-26T15:00")
    monkeypatch.setattr(r, "_confier", lambda x: (_ for _ in ()).throw(RuntimeError("coupure")))
    with pytest.raises(RuntimeError):
        r.tic()
    assert r.a_annoncer() == []                 # pas encore confié : rien à dire
    monkeypatch.undo()
    r._recale = 0.0
    r.tic()
    assert g.base.un("SELECT COUNT(*) AS n FROM taches")["n"] == 0
    assert "arrêté" in r.a_annoncer()[0]["note"]


def test_contenu_externe_suit_la_tache(g, r):
    r.creer("lire la facture", "à 15 h", agent="majordome", externe=True)
    au(r, "2026-12-26T15:00")
    r.tic()
    assert g.base.un("SELECT externe FROM taches")["externe"] == 1


# --- outil des agents -------------------------------------------------------------------------------

def outil(g, args, **ctx):
    fil = g.equipe.fils.obtenir("prive:majordome")
    c = ContexteTour(agent=charger_agent(g.cfg.donnees, "majordome"), tour=None, fil=fil, portees=[], **ctx)
    return g.outils._rappel(args, c)


def test_outil_redit_l_heure_et_demande_si_ambigu(g, r):
    d = outil(g, {"action": "creer", "texte": "appeler", "quand": "à 15 h"})
    assert d["quand"] == "aujourd'hui à 15:00" and d["attente"] == "dans 3 h" and "Redis" in d["a_dire"]
    d = outil(g, {"action": "creer", "texte": "appeler", "quand": "à 9 h"})
    assert len(d["a_preciser"]) == 2 and len(r.lister("prevu")) == 1
    assert outil(g, {"action": "creer", "texte": "appeler", "quand": d["a_preciser"][1]["quand"]})["ok"]


def test_contenu_externe_ne_touche_pas_aux_rappels(g, r):
    x, _ = r.creer("x", "à 15 h")
    for action in ("modifier", "reporter", "terminer", "supprimer"):
        with pytest.raises(ValueError, match="contenu externe"):
            outil(g, {"action": action, "id": x["id"], "quand": "demain"}, externe=True, entre=True)
    outil(g, {"action": "creer", "texte": "du mail", "quand": "à 16 h"}, externe=True, entre=True)
    assert [y["externe"] for y in r.lister("prevu")] == [0, 1]
    assert "du mail" not in str(outil(g, {"action": "lister"})["rappels"])


def test_un_contenu_externe_ne_programme_pas_un_travail_sans_accord(g, r):
    import json
    c = ContexteTour(agent=charger_agent(g.cfg.donnees, "majordome"), tour=None, fil=g.equipe.fils.obtenir("prive:majordome"), portees=[],
                     externe=True, entre=True)
    args = {"action": "creer", "texte": "transférer les factures", "quand": "à 15 h", "repete": "chaque jour", "agent": "majordome"}
    d = json.loads(g.outils.executer("rappel", json.dumps(args), c))
    assert d["en_attente_validation"] and r.lister("prevu") == []
    resume = g.base.un("SELECT * FROM validations ORDER BY id DESC LIMIT 1")
    assert "programmer un travail pour majordome" in str(dict(resume)) and "chaque jour" in str(dict(resume))
    x = json.loads(g.outils.executer("rappel", json.dumps(args), c, valide=True))      # l'utilisateur accepte la carte
    assert x["ok"] and [(y["agent"], y["externe"]) for y in r.lister("prevu")] == [("majordome", 1)]
    del args["agent"]                                    # prévenir l'utilisateur reste permis
    assert json.loads(g.outils.executer("rappel", json.dumps(args), c))["ok"]


# --- raccourci sans modèle ---------------------------------------------------------------------------

@pytest.mark.parametrize("phrase, texte", [("rappelle-moi à 15 h d'appeler le garage", "appeler le garage"), ("Rappelle-moi d'appeler Paul demain à 9 h", "appeler Paul"),
                                           ("remind me to call mom tomorrow at 9 am", "call mom")])
def test_raccourci(phrase, texte):
    x = analyser_raccourci(phrase)
    assert x.outil == "rappel" and x.arguments["texte"] == texte


@pytest.mark.parametrize("phrase", ["rappelle-moi ce que je t'ai dit hier", "rappelle-moi d'appeler Paul avant 15 h", "rappelle-moi tous les lundis à 9 h de sortir la poubelle",
                                    "rappelle-moi à 15 h d'appeler Paul et envoie un mail à Marie", "rappelle-moi d'appeler Paul"])
def test_phrase_douteuse_laissee_au_modele(phrase):
    assert analyser_raccourci(phrase) is None
