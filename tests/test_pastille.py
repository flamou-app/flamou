"""Le « 1 » sur l'icône et le son de fin : une fois par conversation finie, jamais pendant que quelqu'un y travaille encore."""

import pytest

from guilde.web.pastille import Dock, Fins, nombre, tache_finie

NOTIF = {"mode": "systeme", "appareils": [1]}


def parler(g, fil, auteur, texte):
    return g.base.un("SELECT * FROM journal WHERE id=?", (g.base.journaliser(fil, auteur, texte, "message"),))


def travail(g, fil, agent="majordome"):
    return g.base.x("INSERT INTO file(priorite, type, agent, fil, charge, etat, cree_le, maj_le) VALUES(1,'tour',?,?,'{}','en_cours','x','x')", (agent, fil)).lastrowid


def finir(g, n):
    g.base.x("UPDATE file SET etat='fini' WHERE id=?", (n,))


def test_un_par_conversation_finie_et_rien_une_fois_lu(g):
    fil, dits = g.fils.obtenir("prive:majordome").id, []
    t = [0.0]
    fins = Fins(g.base, dits.append, lambda: t[0])
    assert nombre(g.base) == 0
    n = travail(g, fil)
    for texte in ("Un instant.", "Voilà."):
        r = parler(g, fil, "agent:majordome", texte)
        fins.noter(r, NOTIF)
        fins.passer()
        assert nombre(g.base) == 0 and dits == []          # il travaille encore
    finir(g, n)
    fins.passer(), fins.passer()
    assert nombre(g.base) == 1 and [(d["type"], d["fil"], d["tache"]) for d in dits] == [("fini", fil, False)]
    assert fins.tout_juste() == {fil}                      # le temps que la page devant toi dise « lu »
    t[0] = 2
    assert not fins.tout_juste()
    assert nombre(g.base, [fil]) == 0                      # notifications coupées pour cette conversation
    g.base.marquer_lu("utilisateur", fil, r["id"])
    assert nombre(g.base) == 0


def test_un_etabli_de_groupe_compte_pour_un_quand_tous_ont_fini(g):
    g.fils.creer_salon("atelier", ["majordome", "forgeron"])
    dits = []
    fins = Fins(g.base, dits.append)
    a, b = travail(g, "salon:atelier"), travail(g, "salon:atelier", "forgeron")
    fins.noter(parler(g, "salon:atelier", "agent:majordome", "Ma part est prête."), NOTIF)
    finir(g, a)
    fins.passer()
    assert dits == [] and nombre(g.base) == 0
    fins.noter(parler(g, "salon:atelier", "guilde", "T-4 « Le site » est terminée par Forgeron."), NOTIF)
    finir(g, b)
    fins.passer()
    assert len(dits) == 1 and dits[0]["tache"] and nombre(g.base) == 1


def test_les_notes_et_le_travail_entre_agents_ne_comptent_pas(g):
    g.fils.obtenir("prive:majordome")
    g.base.journaliser("prive:majordome", "agent:majordome", "Contexte : …", "resume")
    parler(g, "prive:majordome", "utilisateur", "Bonjour")
    parler(g, "prive:majordome", "guilde", "V-3 est acceptée.")
    parler(g, "prive:majordome", "guilde", "Carte de validation V-3")          # déjà décidée : plus rien à voir
    dits = []
    fins = Fins(g.base, dits.append)
    fins.noter(parler(g, "prive:majordome", "agent:majordome", "x"), None)
    fins.noter({"texte": "Carte de validation V-4", "auteur": "guilde", "fil": "prive:majordome"}, NOTIF)
    fins.passer()
    assert dits == [] and nombre(g.base) == 1
    assert tache_finie("T-4 « a » est terminée par Bob") and not tache_finie("ALERTE : T-4 bloquée")


def test_le_dock_recoit_chaque_changement_et_se_repose_apres_une_panne(monkeypatch):
    t, envois = [100.0], []
    d = Dock(lambda: t[0])
    assert not d.actif                                     # jamais le vrai dock pendant les tests
    d.actif = True
    monkeypatch.setattr(d, "_envoyer", envois.append)
    for n in (0, 1, 1, 2, 0, 0):
        d.montrer(n)
    assert envois == [1, 2, 0]
    d.montrer(1)
    t[0] += 31
    d.montrer(1)
    assert envois[3:] == [1, 1]                            # redit : le dock a pu redémarrer
    essais = []
    monkeypatch.setattr(d, "_envoyer", lambda n: essais.append(n) or (_ for _ in ()).throw(OSError()))
    d.montrer(5), d.montrer(5)
    assert essais == [5]


def test_le_message_au_dock_est_bien_forme(monkeypatch):
    jeepney = pytest.importorskip("jeepney")
    envois, d = [], Dock()
    d._c = type("C", (), {"send": lambda s, m: envois.append(m), "close": lambda s: None})()
    d._envoyer(3)
    m = envois[0]
    assert m.serialise(serial=1) and m.body == ("application://flamou.desktop", {"count": ("x", 3), "count-visible": ("b", True)})
    assert m.header.fields[jeepney.HeaderFields.interface] == "com.canonical.Unity.LauncherEntry"
