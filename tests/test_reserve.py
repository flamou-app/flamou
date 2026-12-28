"""La réserve : l'état du modèle rangé dans des fichiers et repris, sans jamais resservir un contenu qui a changé."""

import json
import shutil
from collections import namedtuple

import pytest

from guilde import reserve
from guilde.llm import ErreurModele
from guilde.reserve import Reserve, empreintes

OUTILS = [{"type": "function", "function": {"name": "lire"}}]


class Moteur:
    """Un faux llama-server qui sait ranger ses places."""
    reserve_possible = True

    def __init__(self, dossier):
        self.dossier, self.journal, self.dort, self.contexte, self.modele = dossier, [], False, 100_000, "m"
        self.refuse = self.casse = False

    def compatible(self): return False
    def endormi(self): return self.dort
    def identite(self): return self.modele
    def contexte_du_serveur(self): return self.contexte
    def _gabarit(self, reglage): return {"r": reglage}
    def jetons_du_socle(self, messages, outils, reglage): return list(range(5000))
    def lire(self, jetons, slot, annulation=None): self.journal.append(("lire", slot, len(jetons)))
    def vider(self, slot): self.journal.append(("vider", slot))

    def garder(self, slot, nom):
        if self.refuse:
            raise ErreurModele("501")
        self.journal.append(("garder", slot))
        (self.dossier / nom).write_bytes(b"x" * 1000)

    def reprendre(self, slot, nom):
        if self.casse:
            raise ErreurModele("400")
        self.journal.append(("reprendre", slot))


@pytest.fixture
def r(tmp_path, monkeypatch):
    d = tmp_path / "reserve"
    d.mkdir()
    Disque = namedtuple("D", "total used free")
    monkeypatch.setattr(shutil, "disk_usage", lambda p: Disque(0, 0, 100 * 10 ** 9))
    return Reserve(d, Moteur(d))


def conv(agent, *textes):
    return [{"role": "system", "content": f"Tu es {agent}"}] + [{"role": "user", "content": t} for t in textes]


def jouer(r, slot, cle, msgs, jetons=9000):
    fait = r.preparer(slot, cle, msgs, OUTILS, "courant")
    r.noter(slot, cle, msgs, OUTILS, "courant", jetons)
    return fait


def test_le_socle_ne_se_lit_qu_une_fois(r):
    assert jouer(r, 0, "a|1", conv("a", "un")) == "socle lu"
    assert jouer(r, 0, "a|1", conv("a", "un", "deux")) == "chaude"
    assert jouer(r, 1, "a|2", conv("a", "autre")) == "socle"
    assert [x[0] for x in r.llm.journal].count("lire") == 1


def test_une_conversation_chassee_revient_sans_relecture_meme_apres_redemarrage(r):
    jouer(r, 0, "a|1", conv("a", "un"))
    jouer(r, 0, "b|1", conv("b", "un"))                     # prend sa place
    assert jouer(r, 0, "a|1", conv("a", "un", "deux")) == "conversation"
    assert r.mettre_a_l_abri() == 1 and r.mettre_a_l_abri() == 0      # rangée une fois, pas deux
    neuve = Reserve(r.dossier, r.llm)
    assert neuve.preparer(2, "a|1", conv("a", "un", "deux", "trois"), OUTILS, "courant") == "conversation"


def test_conversation_resumee_ou_socle_change(r):
    jouer(r, 0, "a|1", conv("a", "un", "deux", "trois"))
    r.mettre_a_l_abri()
    r.oublier_places()
    assert jouer(r, 0, "a|1", conv("a", "résumé")) == "socle"          # l'ancien état est jeté, le socle reste bon
    assert not [x for x in r._lire_index().values() if x["genre"] == "conversation"]
    assert jouer(r, 0, "a|1", conv("a corrigé", "résumé")) == "socle lu"
    assert r.preparer(0, "a|1", conv("a corrigé", "résumé"), OUTILS, "planification") == "socle lu"   # autre gabarit


def test_consigne_d_un_seul_envoi_laissee_au_serveur(r):
    jouer(r, 0, "a|1", conv("a", "un", "réponds court"))
    assert jouer(r, 0, "a|1", conv("a", "un", "suite")) == "chaude"


def test_autre_modele_autre_etat(r):
    jouer(r, 0, "a|1", conv("a", "un"))
    r.oublier_places()
    r.llm.modele = "autre"
    assert jouer(r, 0, "a|1", conv("a", "un")) == "socle lu"


def test_etat_abime_ou_serveur_qui_ne_sait_pas(r):
    jouer(r, 0, "a|1", conv("a", "un"))
    r.oublier_places()
    r.llm.casse = True
    assert jouer(r, 0, "a|1", conv("a", "un")) == "socle lu"           # relu, jamais bloqué
    r.llm.refuse = True
    assert jouer(r, 1, "b|1", conv("b", "un")) == "socle lu"
    assert not r.active() and r.preparer(1, "c|1", conv("c", "un"), OUTILS, "courant") == "inactive"
    r.oublier_places()
    assert r.active()                                                  # le moteur a redémarré : on redemande


def test_contexte_plein_la_moins_recente_est_rangee(r):
    r.llm.contexte = 24000
    jouer(r, 0, "a|1", conv("a", "un"))
    jouer(r, 1, "b|1", conv("b", "un"))
    jouer(r, 2, "c|1", conv("c", "un"))
    assert ("vider", 0) in r.llm.journal and 0 not in r.places
    assert jouer(r, 0, "a|1", conv("a", "un", "deux")) == "conversation"


def test_place_sur_le_disque(r, monkeypatch):
    monkeypatch.setattr(reserve, "PLAFOND", 400_002_500)
    for i in range(4):
        jouer(r, 0, f"a{i}|1", conv(f"a{i}", "un"))
    assert sum(x["octets"] for x in r._lire_index().values()) <= 3500
    assert {f.name for f in r.dossier.glob("*.etat")} == set(r._lire_index())
    Disque = namedtuple("D", "total used free")
    monkeypatch.setattr(shutil, "disk_usage", lambda p: Disque(0, 0, 10 ** 9))      # presque plein : on n'écrit plus
    avant = r.llm.journal.count(("garder", 0))
    jouer(r, 0, "z|1", conv("z", "un"))
    assert r.llm.journal.count(("garder", 0)) == avant


def test_effacer_et_endormi(r):
    jouer(r, 0, "a|1", conv("a", "un"))
    r.llm.dort = True
    assert r.mettre_a_l_abri() == 0                                    # ranger réveillerait le modèle
    r.llm.dort = False
    r.mettre_a_l_abri()
    r.oublier(fil="1")
    genres = [x["genre"] for x in json.loads((r.dossier / "index.json").read_text()).values()]
    assert genres == ["socle"] and not r.places


def test_empreintes_couvrent_ce_qui_precede():
    a = empreintes(conv("a", "un", "deux"), OUTILS, None)
    b = empreintes(conv("a", "autre", "deux"), OUTILS, None)
    assert a[0] == b[0] and a[1] != b[1] and a[2] != b[2]
    assert empreintes(conv("a", "un"), [], None)[0] != a[0]


def test_socle_a_preparer_une_seule_fois(r):
    tete = conv("a")
    assert r.a_preparer(tete, OUTILS, "courant") and not r.a_preparer(tete, OUTILS, "courant")
    jouer(r, 0, "b|1", conv("b", "un"))
    assert not r.a_preparer(conv("b"), OUTILS, "courant")


def test_orchestrateur_au_calme_range_puis_prepare_un_socle(g, monkeypatch):
    """Rien à faire : les conversations sont rangées, puis le socle d'un agent jamais lu est demandé, si l'utilisateur est là."""
    from guilde import orchestrateur
    from guilde.app import initialiser
    from guilde.orchestrateur import Orchestrateur
    initialiser(g, "majordome")
    monkeypatch.setattr(orchestrateur, "CALME", -1.0)
    d = g.cfg.donnees / "reserve"
    d.mkdir()
    g.moteur.reserve = Reserve(d, Moteur(d))
    o = Orchestrateur(g.moteur)
    demandes = lambda: [x["agent"] for x in g.base.tous("SELECT agent FROM file WHERE type='rechauffage'")]
    o._ranger_au_calme()
    o._ranger_au_calme()
    assert demandes() == []                                   # l'utilisateur n'a rien écrit : le modèle reste au repos
    g.equipe.publier("prive:majordome", "utilisateur", "Bonjour", cibles=[])
    o._calme_depuis = None
    o._ranger_au_calme()
    o._ranger_au_calme()
    assert demandes() == ["majordome"]
    o._ranger_au_calme()
    assert demandes() == ["majordome"]                        # une fois par période de calme


def test_options_du_moteur_avec_reserve(g, tmp_path):
    a = g.ia.arguments({"id": "x", "nom": "x", "fichier": "/m/Qwen3.5-9B-Q4_K_M.gguf", "octets": 1, "vision": False})
    d = a[a.index("--slot-save-path") + 1]
    assert d == str(g.cfg.donnees / "reserve") and a[a.index("--cache-ram") + 1] == "0"
    import os
    import stat
    if os.name != "nt":
        assert stat.S_IMODE(os.stat(d).st_mode) == 0o700


def test_un_seul_socle_par_agent(r):
    """Sa fiche ou ses outils ont changé : l'ancien socle ne resservira plus, il quitte le disque."""
    jouer(r, 0, "a|1", conv("a", "un"))
    jouer(r, 1, "b|1", conv("b", "un"))
    r.oublier_places()
    assert jouer(r, 0, "a|1", conv("a, fiche corrigée", "un")) == "socle lu"
    socles = [x for x in r._lire_index().values() if x["genre"] == "socle"]
    assert sorted(x["agent"] for x in socles) == ["a", "b"]
    assert {f.name for f in r.dossier.glob("*.etat")} == set(r._lire_index())


def test_nombre_d_etats_plafonne(r, monkeypatch):
    monkeypatch.setattr(reserve, "MAX_ETATS", 5)
    monkeypatch.setattr(reserve, "MAX_CONVERSATIONS", 2)
    for i in range(4):                                   # 4 conversations chassées tour à tour de la même place
        jouer(r, 0, f"a|{i}", conv("a", f"conversation {i}"))
    jouer(r, 0, "b|0", conv("b", "un"))
    index = r._lire_index()
    conversations = sorted(x["cle"] for x in index.values() if x["genre"] == "conversation")
    assert conversations == ["a|2", "a|3"]               # les plus récentes
    for i in range(5):
        jouer(r, 1, f"c{i}|1", conv(f"c{i}", "un"))
    assert len(r._lire_index()) <= 5 and {f.name for f in r.dossier.glob("*.etat")} == set(r._lire_index())


def test_deja_lu_par_la_place(r):
    jouer(r, 0, "a|1", conv("a", "un"), jetons=9000)
    assert r.deja_lu(0, "a|1") == 9000 and r.deja_lu(0, "b|1") == 0 and r.deja_lu(3, "a|1") == 0


def test_rechauffage_repart_de_ce_qui_est_repris(g, faux, monkeypatch):
    """Une conversation reprise de la réserve n'est pas relue depuis le début à la lecture d'avance."""
    vus = {}

    class Stub:
        places = {}
        def preparer(self, *a, **k): return "conversation"
        def deja_lu(self, slot, cle): return 777 if cle == "majordome|prive:majordome" else 0
        def noter(self, *a, **k): pass

    def rechauffer(messages, outils, reglage, tranche, annulation=None, slot=None, deja=0):
        vus["deja"] = deja
        return {"jetons": 1000, "lus": 223, "repris": 777, "ms": 1.0, "complet": True}
    monkeypatch.setattr(g.moteur, "reserve", Stub())
    monkeypatch.setattr(faux, "rechauffer", rechauffer)
    monkeypatch.setattr(g.base, "mesurer", lambda *a, **k: None)
    g.moteur.rechauffer("majordome", "prive:majordome")
    assert vus["deja"] == 777
