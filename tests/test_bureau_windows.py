"""Le bureau sous Windows (bureau_windows.py) : un faux UI Automation, avec la Calculatrice et le Bloc-notes de Windows 11.
Tourne sous Linux : BusUIA traduit UIA en questions à la façon d'AT-SPI, et tout le reste (bureau.py, garde-fous,
cartes, tâches enregistrées) est le même que sous Linux."""
import json
import re

import pytest

from guilde.bureau import Bureau
from guilde.bureau_windows import BusUIA, PiloteWindows
from guilde.fiches import charger_agent
from guilde.orchestrateur import regler_arret_global
from guilde.outils import ContexteTour

BOUTON, TEXTE, FENETRE, DOCUMENT, EDITION, CASE = 50000, 50020, 50032, 50030, 50004, 50002
INVOKE, VALEUR, DEFILEMENT, BASCULE = 10000, 10002, 10004, 10015


class Rect:
    def __init__(self, l, t, r, b):
        self.left, self.top, self.right, self.bottom = l, t, r, b


class El:
    """Un élément UIA : les propriétés Current* et les motifs qu'il expose."""
    n = 0

    def __init__(self, nom, type_, pid, enfants=(), motifs=None, cache=False, mdp=False, dialogue=False):
        El.n += 1
        self.rid = (42, El.n)
        self.CurrentName, self.CurrentControlType, self.CurrentProcessId = nom, type_, pid
        self.CurrentIsEnabled, self.CurrentIsOffscreen, self.CurrentHasKeyboardFocus = True, cache, False
        self.CurrentIsPassword, self.dialogue = mdp, dialogue
        self.CurrentBoundingRectangle = Rect(10, 20, 110, 60)
        self.motifs = motifs or {}
        self.parent, self.enfants, self.focus = None, list(enfants), 0
        for e in self.enfants:
            e.parent = self

    def GetRuntimeId(self):
        return self.rid

    def SetFocus(self):
        self.focus += 1


class Invoke:
    def __init__(self, f):
        self.f = f

    def Invoke(self):
        self.f()


class Valeur:
    def __init__(self, v="", lecture=False):
        self.CurrentValue, self.CurrentIsReadOnly = v, lecture

    def SetValue(self, v):
        self.CurrentValue = v


class Defilement:
    CurrentVerticallyScrollable = True

    def __init__(self):
        self.CurrentVerticalScrollPercent = 0.0

    def SetScrollPercent(self, h, v):
        assert h == -1
        self.CurrentVerticalScrollPercent = v


class Bascule:
    CurrentToggleState = 0

    def Toggle(self):
        self.CurrentToggleState = 1 - self.CurrentToggleState


class Marcheur:
    def GetFirstChildElement(self, e):
        return e.enfants[0] if e.enfants else None

    def GetNextSiblingElement(self, e):
        f = e.parent.enfants
        i = f.index(e)
        return f[i + 1] if i + 1 < len(f) else None

    def GetParentElement(self, e):
        return e.parent


class FauxUIA:
    """La Calculatrice (application du Store, dans ApplicationFrameHost) et le Bloc-notes de Windows 11."""

    def __init__(self):
        self.faits, self.calcul = [], ""
        self.affichage = El("L'affichage est 0", TEXTE, 200)

        def touche(nom, c):
            def f():
                self.faits.append(nom)
                if c == "=":
                    self.calcul = str(eval(self.calcul))       # noqa: S307 — chiffres et * seulement
                else:
                    self.calcul += c
                self.affichage.CurrentName = f"L'affichage est {self.calcul or 0}"
            return El(nom, BOUTON, 200, motifs={INVOKE: Invoke(f)})
        boutons = [touche(n, c) for n, c in (("Un", "1"), ("Deux", "2"), ("Sept", "7"), ("Multiplier par", "*"),
                                             ("Égal à", "="))]
        self.supprimer = El("Supprimer l'historique", BOUTON, 200, motifs={INVOKE: Invoke(lambda: self.faits.append("supprimé"))})
        contenu = El("Calculatrice", FENETRE, 200, [self.affichage, *boutons, self.supprimer,
                                                    El("Caché", BOUTON, 200, motifs={INVOKE: Invoke(lambda: 0)}, cache=True)])
        calc = El("Calculatrice", FENETRE, 100, [El("Calculatrice", TEXTE, 100), contenu])      # titre, puis le contenu
        self.texte, self.defil, self.retour = Valeur(""), Defilement(), Bascule()
        self.mdp = Valeur("")
        self.document = El("Éditeur de texte", DOCUMENT, 300, motifs={VALEUR: self.texte, DEFILEMENT: self.defil})
        bloc = El("Sans titre - Bloc-notes", FENETRE, 300, [
            self.document, El("Mot de passe", EDITION, 300, motifs={VALEUR: self.mdp}, mdp=True),
            El("Retour automatique à la ligne", CASE, 300, motifs={BASCULE: self.retour})])
        self.bureau = El("Bureau", 50033, 0, [calc, bloc, El("", FENETRE, 4)])
        self.marcheur = Marcheur()

    def racine(self):
        return self.bureau

    def motif(self, e, n):
        return e.motifs.get(n)

    def sous_arbre(self, e):
        self.sous_arbres = getattr(self, "sous_arbres", 0) + 1
        return e

    def enfants(self, e, cache=False):
        def props(c):
            m = c.motifs
            return {"rid": c.rid, "pid": c.CurrentProcessId, "type": c.CurrentControlType, "nom": c.CurrentName,
                    "focus": c.CurrentHasKeyboardFocus, "actif": c.CurrentIsEnabled, "mdp": c.CurrentIsPassword,
                    "cache": c.CurrentIsOffscreen, "valeur": VALEUR in m, "lecture_seule": VALEUR in m and m[VALEUR].CurrentIsReadOnly,
                    "bascule_ok": BASCULE in m, "bascule": BASCULE in m and m[BASCULE].CurrentToggleState,
                    "selection_ok": False, "selection": False, "dialogue": c.dialogue}
        return [(c, props(c)) for c in e.enfants]

    @staticmethod
    def processus(pid):
        return {100: "ApplicationFrameHost", 200: "CalculatorApp", 300: "Notepad", 4: "explorer"}[pid]


@pytest.fixture
def uia(g):
    f = FauxUIA()
    g.outils.bureau = Bureau(g.cfg.donnees, bus=BusUIA(f))
    from guilde.permissions import regler_famille
    regler_famille(g, "majordome", "bureau", True)
    return f


def outil(g, nom, /, **args):
    ctx = ContexteTour(agent=charger_agent(g.cfg.donnees, "majordome"), tour=None,
                       fil=g.fils.obtenir("prive:majordome"), portees=[])
    return json.loads(g.outils.executer(nom, json.dumps(args, ensure_ascii=False), ctx))


def reel(g):
    (g.cfg.donnees / "bureau.yaml").write_text("agents:\n  majordome: reel\n")


def ref(elements, nom):
    return int(re.search(r"\[(\d+)\] [^«\n]*« " + re.escape(nom) + " »", elements).group(1))


def test_applications_par_programme_et_arbre_aux_roles_de_linux(g, uia):
    assert outil(g, "bureau_lire")["applications"] == [
        {"application": "CalculatorApp", "fenetres": ["Calculatrice"]},
        {"application": "Notepad", "fenetres": ["Sans titre - Bloc-notes"]}]
    e = outil(g, "bureau_lire", application="Calculatrice")["elements"]
    assert "frame « Calculatrice »" in e and "push button « Sept »" in e and "label « L'affichage est 0 »" in e
    assert "Caché" not in e and e.count("frame") == 1          # le contenu de l'hôte n'est pas une seconde fenêtre
    assert uia.sous_arbres == 1                                # toute la fenêtre en un seul aller-retour
    e = outil(g, "bureau_lire", application="bloc-notes")["elements"]
    assert "document text « Éditeur de texte » (modifiable)" in e and "password text « Mot de passe » (modifiable)" in e
    assert "check box « Retour automatique à la ligne »" in e


def test_douze_fois_sept_en_reel_et_rien_en_simulation(g, uia):
    e = outil(g, "bureau_lire", application="Calculatrice")["elements"]
    assert outil(g, "bureau_agir", application="Calculatrice", ref=ref(e, "Sept"), action="appuyer")["simulation"]
    assert uia.faits == []
    reel(g)
    for nom in ("Un", "Deux", "Multiplier par", "Sept"):
        assert outil(g, "bureau_agir", application="Calculatrice", ref=ref(e, nom), action="appuyer")["ok"]
    r = outil(g, "bureau_agir", application="Calculatrice", ref=ref(e, "Égal à"), action="touche", touche="Entrée")
    assert r["detail"] == "click" and "L'affichage est 84" in r["nouveaux_elements"]
    assert uia.affichage.CurrentName == "L'affichage est 84"


def test_supprimer_attend_la_carte_et_l_arret_d_urgence_bloque(g, uia):
    reel(g)
    e = outil(g, "bureau_lire", application="Calculatrice")["elements"]
    r = outil(g, "bureau_agir", application="Calculatrice", ref=ref(e, "Supprimer l'historique"), action="appuyer")
    assert "en_attente_validation" in r and "supprimé" not in uia.faits
    assert "Supprimer l'historique" in g.validations.en_attente()[-1]["resume"]
    regler_arret_global(g.base, True)
    assert "arrêt d'urgence" in outil(g, "bureau_agir", application="Calculatrice", ref=ref(e, "Sept"),
                                      action="appuyer")["erreur"]
    assert uia.faits == []


def test_bloc_notes_ecrire_defiler_cocher_et_mot_de_passe(g, uia):
    reel(g)
    e = outil(g, "bureau_lire", application="Bloc-notes")["elements"]
    assert outil(g, "bureau_agir", application="Bloc-notes", action="ecrire", texte="Bonjour\nFlamou")["ok"]
    assert uia.texte.CurrentValue == "Bonjour\nFlamou"
    r = outil(g, "bureau_agir", application="Bloc-notes", ref=ref(e, "Éditeur de texte"), action="defiler", direction="bas")
    assert r["ok"] and uia.defil.CurrentVerticalScrollPercent == 20
    outil(g, "bureau_agir", application="Bloc-notes", ref=ref(e, "Retour automatique à la ligne"), action="appuyer")
    assert uia.retour.CurrentToggleState == 1
    assert "(coché" in outil(g, "bureau_lire", application="Bloc-notes")["elements"]
    r = outil(g, "bureau_agir", application="Bloc-notes", ref=ref(e, "Mot de passe"), action="ecrire", texte="x")
    assert "mot de passe" in r["erreur"] and uia.mdp.CurrentValue == ""
    assert "n'expose pas" in outil(g, "bureau_agir", application="Bloc-notes", action="touche", touche="ctrl+s")["erreur"]
    assert outil(g, "bureau_agir", application="Bloc-notes", ref=ref(e, "Éditeur de texte"), action="touche",
                 touche="tab")["detail"].startswith("focus sur")


def test_enregistrer_et_rejouer_par_role_et_nom(g, uia):
    reel(g)
    e = outil(g, "bureau_lire", application="Calculatrice")["elements"]
    for nom in ("Un", "Deux", "Multiplier par", "Sept", "Égal à"):
        outil(g, "bureau_agir", application="Calculatrice", ref=ref(e, nom), action="appuyer")
    r = outil(g, "bureau_agir", application="Calculatrice", action="enregistrer", nom="douze fois sept")
    assert len(r["etapes"]) == 5
    uia.calcul, uia.faits = "", []
    r = outil(g, "bureau_agir", application="Calculatrice", action="rejouer", nom="douze fois sept")
    assert r["ok"] and uia.faits == ["Un", "Deux", "Multiplier par", "Sept", "Égal à"] and uia.calcul == "84"
    contenu = uia.bureau.enfants[0].enfants[1]
    contenu.enfants = [x for x in contenu.enfants if x.CurrentName != "Sept"]           # l'écran a changé
    uia.faits = []
    r = outil(g, "bureau_agir", application="Calculatrice", action="rejouer", nom="douze fois sept")
    assert "étape 4 sur 5 : l'écran ne correspond plus" in r["interrompue"]
    assert uia.faits == ["Un", "Deux", "Multiplier par"]                                 # arrêt au pas qui manque


def test_element_disparu_ou_application_plantee(uia):
    b = BusUIA(uia)
    uia.bureau.enfants[0].CurrentProcessId = property(lambda s: 1 / 0)
    with pytest.raises(OSError):
        b.appel("uia", "9.9", "org.a11y.atspi.Accessible", "GetRoleName")


class Enregistreur(PiloteWindows):
    def __init__(self):
        super().__init__()
        self.ev = []

    def _envoyer(self, evenements):
        self.ev += evenements

    def inactif_depuis(self):
        return 10.0

    @staticmethod
    def ecran():
        return 0, 0, 1921, 1081


def test_le_pilote_windows_clique_tape_et_defile_par_sendinput():
    p = Enregistreur()
    assert p.cliquer(500, 250) == "clic à (960, 270) px"
    assert p.ev == [("souris", 32768, 16384, 0, 0xC001), ("souris", 0, 0, 0, 2), ("souris", 0, 0, 0, 4)]
    p.ev = []
    p.taper("é\n")
    assert p.ev == [("clavier", 0, 0xE9, 4), ("clavier", 0, 0xE9, 6), ("clavier", 13, 0, 0), ("clavier", 13, 0, 2)]
    p.ev = []
    p.touche("ctrl+s")
    assert p.ev == [("clavier", 0x11, 0, 0), ("clavier", 0x53, 0, 0), ("clavier", 0x53, 0, 2), ("clavier", 0x11, 0, 2)]
    p.ev = []
    p.defiler(500, 500, "bas")
    assert p.ev[1] == ("souris", 0, 0, -600, 0x0800)


def test_le_pilote_windows_rend_la_main():
    p = Enregistreur()
    p.inactif_depuis = lambda: 0.5                          # l'utilisateur vient de toucher la souris
    with pytest.raises(ValueError, match="laisse la main"):
        p.cliquer(10, 10)
    assert p.ev == []


def test_numeros_affiches_stables_et_application_relancee(g, uia):
    reel(g)
    e1 = outil(g, "bureau_lire", application="Calculatrice")["elements"]
    contenu = uia.bureau.enfants[0].enfants[1]
    nouveau = El("Historique : 12 × 7", TEXTE, 200)
    nouveau.parent = contenu
    contenu.enfants.insert(0, nouveau)                       # une ligne apparaît avant les boutons
    e2 = outil(g, "bureau_lire", application="Calculatrice")["elements"]
    assert ref(e2, "Sept") == ref(e1, "Sept") and ref(e2, "Historique : 12 × 7") > ref(e1, "Supprimer l'historique")
    outil(g, "bureau_agir", application="Calculatrice", ref=ref(e2, "Sept"), action="appuyer")
    assert uia.faits == ["Sept"]                             # le numéro affiché est celui qui est appuyé
    outil(g, "bureau_agir", application="Calculatrice", ref=ref(e2, "Sept"), action="appuyer")
    outil(g, "bureau_agir", application="Calculatrice", action="enregistrer", nom="deux sept")
    for el in [uia.bureau.enfants[0], *uia.bureau.enfants[0].enfants, *contenu.enfants]:
        El.n += 1
        el.rid = (42, El.n)                                  # la calculatrice relancée : d'autres objets
    e3 = outil(g, "bureau_lire", application="Calculatrice")["elements"]
    assert e3.startswith(e2.split("\n")[0]) and ref(e3, "Sept") == ref(e1, "Sept") and "[1] frame" in e3
    uia.faits = []
    assert outil(g, "bureau_agir", application="Calculatrice", action="rejouer", nom="deux sept")["ok"]
    assert uia.faits == ["Sept", "Sept"]


def test_cycle_de_vie_com_libere_sur_le_fil_com_avant_couninitialize():
    import gc
    import threading
    from guilde.bureau_windows import _FilCOM

    evenements = []
    fil_principal = threading.get_ident()

    class FauxPointeurCOM:
        def __del__(self):
            evenements.append(("del_el", threading.get_ident()))

    class FauxUIAStock:
        def __init__(self):
            self.fil_creation = threading.get_ident()
            evenements.append(("init_uia", self.fil_creation))

        def racine(self):
            return None

        def enfants(self, e, cache=False):
            return [(FauxPointeurCOM(), {"rid": (1, 1), "pid": 1, "type": FENETRE, "nom": "App"})]

        @staticmethod
        def processus(pid):
            return "App"

        def fermer(self):
            evenements.append(("fermer_uia", threading.get_ident()))

    def co_init():
        evenements.append(("co_init", threading.get_ident()))
        return True

    def co_uninit():
        evenements.append(("co_uninit", threading.get_ident()))

    bus = BusUIA(_fil_fabrique=lambda: _FilCOM(fabrique=FauxUIAStock, co_init=co_init, co_uninit=co_uninit))
    assert bus.appel("org.a11y.atspi.Registry", "/root", "org.a11y.atspi.Accessible", "GetChildren") == (
        [("uia", "app:App")],)
    fil = bus._fil
    assert fil is not None and fil._fil.is_alive()
    # Fermeture automatique à la disparition de BusUIA (sans fermer() explicite) :
    del bus
    gc.collect()
    assert not fil._fil.is_alive()
    assert fil.els == {} and fil.uia is None

    noms = [e[0] for e in evenements]
    fils = {e[1] for e in evenements}
    assert len(fils) == 1 and fil_principal not in fils, evenements
    assert noms[0] == "co_init" and noms[1] == "init_uia"
    assert noms[-1] == "co_uninit"
    assert noms.index("del_el") < noms.index("co_uninit")
    assert noms.index("fermer_uia") < noms.index("co_uninit")


def test_cycle_de_vie_com_fermer_explicite_et_rpc_changed_mode():
    import threading
    from guilde.bureau_windows import _FilCOM

    uninit = []

    class UIAMini:
        def __init__(self):
            self.ferme = False

        def racine(self):
            return None

        def enfants(self, e, cache=False):
            return []

        def fermer(self):
            self.ferme = True

    uia_ref = []

    def fab():
        u = UIAMini()
        uia_ref.append(u)
        return u

    with BusUIA(_fil_fabrique=lambda: _FilCOM(fabrique=fab, co_init=lambda: False,
                                              co_uninit=lambda: uninit.append(threading.get_ident()))) as bus:
        assert bus.appel("org.a11y.atspi.Registry", "/root", "org.a11y.atspi.Accessible", "GetChildren") == ([],)
        fil = bus._fil
    assert not fil._fil.is_alive()
    assert uia_ref[0].ferme is True
    assert uninit == []                                      # RPC_E_CHANGED_MODE : pas de CoUninitialize
