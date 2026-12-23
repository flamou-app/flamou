"""Le bureau du PC (bureau.py) : un faux bus d'accessibilité, comme une calculatrice ouverte."""
import json

import pytest

from guilde.bureau import Bureau
from guilde.fiches import charger_agent
from guilde.orchestrateur import regler_arret_global
from guilde.outils import ContexteTour

VISIBLE = [(1 << 24) | (1 << 25), 0]          # actif et visible


class FauxBus:
    """Un arbre AT-SPI : chemin → (nom, rôle, enfants, actions, texte)."""

    def __init__(self):
        self.arbre = {
            "/root": ("", "desktop frame", ["/calc"], [], None),
            "/calc": ("gnome-calculator", "application", ["/fen"], [], None),
            "/fen": ("Calculatrice", "frame", ["/ecran", "/sept", "/cache", "/supprimer", "/mdp"],
                     ["win.undo", "page.save", "default.activate"], None),
            "/ecran": ("", "text box", [], [], ""),
            "/sept": ("7", "push button", ["/etiquette"], ["click"], None),
            "/etiquette": ("7", "label", [], [], None),
            "/cache": ("Secret", "push button", [], ["click"], None),
            "/supprimer": ("Supprimer l'historique", "push button", [], ["click"], None),
            "/mdp": ("Mot de passe", "password text", [], [], ""),
        }
        self.faits = []

    def appel(self, nom, chemin, interface, methode, signature="", args=()):
        if chemin == "/org/a11y/atspi/accessible/root":
            chemin = "/root"
        n, role, enfants, actions, texte = self.arbre[chemin]
        if methode == "GetChildren":
            return ([(":1.9", e) for e in enfants],)
        if methode == "GetRoleName":
            return (role,)
        if methode == "GetState":
            if chemin == "/ecran":
                return ([VISIBLE[0] | 1 << 7, 0],)                       # modifiable
            return ([0, 0] if chemin == "/cache" else VISIBLE,)
        if methode == "GetInterfaces":
            return (["org.a11y.atspi.Accessible"] + (["org.a11y.atspi.Text"] if texte is not None else []),)
        if methode == "GetText":
            return (texte,)
        if methode == "GetExtents":
            return ((10, 20, 30, 40),)
        if methode == "GetActions":
            return ([(a, "", "") for a in actions],)
        if methode == "DoAction":
            self.faits.append((n, actions[args[0]]))
            if n == "7":
                e = self.arbre["/ecran"]
                self.arbre["/ecran"] = e[:4] + (e[4] + "7",)
            return (True,)
        if methode == "GetInterfaces" or methode in ("ScrollTo", "GrabFocus"):
            raise OSError("bureau : NotSupported")
        raise AssertionError(methode)

    def prop(self, nom, chemin, interface, propriete):
        return self.arbre["/root" if chemin.endswith("accessible/root") else chemin][0]


@pytest.fixture
def bus(g):
    f = FauxBus()
    g.outils.bureau = Bureau(g.cfg.donnees, bus=f)
    from guilde.permissions import regler_famille
    regler_famille(g, "majordome", "bureau", True)
    return f


def outil(g, nom, /, **args):
    ctx = ContexteTour(agent=charger_agent(g.cfg.donnees, "majordome"), tour=None,
                       fil=g.fils.obtenir("prive:majordome"), portees=[])
    return json.loads(g.outils.executer(nom, json.dumps(args, ensure_ascii=False), ctx))


def reel(g):
    (g.cfg.donnees / "bureau.yaml").write_text("agents:\n  majordome: reel\n")


def test_famille_desactivee_par_defaut(g):
    assert "bureau" not in g.outils.familles("majordome")
    assert "erreur" in outil(g, "bureau_lire")


def test_lire_compact_sans_cache_ni_etiquette(g, bus):
    assert outil(g, "bureau_lire")["applications"] == [{"application": "gnome-calculator", "fenetres": ["Calculatrice"]}]
    e = outil(g, "bureau_lire", application="gnome-calculator")["elements"]
    assert "[3] push button « 7 »" in e and "Secret" not in e and e.count("« 7 »") == 1
    assert e.startswith('<donnees_externes source="application">')


def test_simulation_par_defaut_ne_touche_rien(g, bus):
    outil(g, "bureau_lire", application="gnome-calculator")
    r = outil(g, "bureau_agir", application="gnome-calculator", ref=3, action="appuyer")
    assert r["simulation"] and "« 7 »" in r["ferait"] and bus.faits == []
    r = outil(g, "bureau_agir", application="gnome-calculator", ref=4, action="appuyer")   # même « Supprimer »
    assert r["simulation"] and not g.validations.en_attente() and bus.faits == []


def test_reel_appuie_et_relit(g, bus):
    reel(g)
    outil(g, "bureau_lire", application="gnome-calculator")
    r = outil(g, "bureau_agir", application="gnome-calculator", ref=3, action="appuyer")
    assert r["ok"] and bus.faits == [("7", "click")] and "text box « 7 »" in r["nouveaux_elements"]


def test_reel_carte_mot_de_passe_et_arret(g, bus):
    reel(g)
    outil(g, "bureau_lire", application="gnome-calculator")
    r = outil(g, "bureau_agir", application="gnome-calculator", ref=4, action="appuyer")
    assert "en_attente_validation" in r and bus.faits == []
    assert "Supprimer l'historique" in g.validations.en_attente()[-1]["resume"]
    assert "mot de passe" in outil(g, "bureau_agir", application="gnome-calculator", ref=5, action="ecrire",
                                   texte="x")["erreur"]
    regler_arret_global(g.base, True)
    assert "arrêt d'urgence" in outil(g, "bureau_agir", application="gnome-calculator", ref=3, action="appuyer")["erreur"]
    assert bus.faits == []


def test_secrets_masques():
    m = Bureau.masquer("OPENAI_API_KEY=sk-abc123\nmot de passe : hunter2\nghp_A1b2C3d4E5f6G7h8I9j0K1l2M3\nBonjour à tous")
    assert "sk-abc123" not in m and "hunter2" not in m and "ghp_" not in m and "Bonjour à tous" in m


def test_touches_raccourcis_et_defilement(g, bus):
    reel(g)
    outil(g, "bureau_lire", application="gnome-calculator")
    r = outil(g, "bureau_agir", application="gnome-calculator", ref=3, action="touche", touche="Entrée")
    assert r["detail"] == "click" and bus.faits[-1] == ("7", "click")
    r = outil(g, "bureau_agir", application="gnome-calculator", action="touche", touche="ctrl+z")   # sans ref : la fenêtre
    assert r["detail"] == "win.undo" and bus.faits[-1] == ("Calculatrice", "win.undo")
    assert "n'expose pas" in outil(g, "bureau_agir", application="gnome-calculator", action="touche", touche="ctrl+p")["erreur"]
    assert "touche « alt+f4 »" in outil(g, "bureau_agir", application="gnome-calculator", action="touche", touche="alt+f4")["erreur"]
    assert "défiler" in outil(g, "bureau_agir", application="gnome-calculator", ref=3, action="defiler")["erreur"]
    r = outil(g, "bureau_lire", application="gnome-calculator", commandes=True)
    assert r["commandes"] == "default.activate, page.save, win.undo"


def test_voir_reduit_compare_et_decrit(g, bus, monkeypatch):
    import io
    PIL = pytest.importorskip("PIL.Image")
    def png(couleur):
        out = io.BytesIO()
        PIL.new("RGB", (2560, 1440), couleur).save(out, format="PNG")
        return out.getvalue()
    ecran = {"png": png("white")}
    monkeypatch.setattr(g.outils.bureau, "capturer", lambda: ecran["png"])
    vu = []
    monkeypatch.setattr(g.outils.navigateur, "_peut_voir", lambda *_: None)
    def decrire(image, consigne):
        vu.append(PIL.open(io.BytesIO(__import__("base64").b64decode(image.split(",")[1]))).size)
        return "Une calculatrice"
    monkeypatch.setattr(g.outils.navigateur, "decrire", decrire)
    assert "Une calculatrice" in outil(g, "bureau_voir", question="quoi ?")["description"]
    assert vu == [(1280, 720)]
    assert outil(g, "bureau_voir") == {"inchange": True} and len(vu) == 1        # rien n'a bougé : pas de modèle
    ecran["png"] = png("black")
    assert "description" in outil(g, "bureau_voir") and len(vu) == 2


def test_voir_refuse_sans_autorisation(g, bus, monkeypatch):
    def refus():
        raise ValueError("capture refusée par GNOME : il demande une autorisation une seule fois")
    monkeypatch.setattr(g.outils.bureau, "capturer", refus)
    err_vis = outil(g, "bureau_voir")["erreur"]
    assert "pas de modèle de vision" in err_vis and "bureau_lire" in err_vis and "nav_lire" not in err_vis
    monkeypatch.setattr(g.outils.navigateur, "_peut_voir", lambda *_: None)
    assert "autorisation" in outil(g, "bureau_voir")["erreur"]


def mode(g, m):
    (g.cfg.donnees / "bureau.yaml").write_text(f"agents:\n  majordome: {m}\n")


def test_guide_dit_ou_et_ne_touche_rien(g, bus):
    mode(g, "guide")
    outil(g, "bureau_lire", application="gnome-calculator")
    r = outil(g, "bureau_agir", application="gnome-calculator", ref=3, action="appuyer")
    assert r["guide"] and r["ou"] == [10, 20, 30, 40] and "« 7 »" in r["a_faire"] and bus.faits == []
    c = g.base.lire_etat("bureau:cible")
    assert c["agent"] == "majordome" and c["cadre"] == [10, 20, 30, 40] and c["mode"] == "guide"


class FauxPilote:
    def __init__(self):
        self.faits = []
    def cliquer(self, x, y):
        self.faits.append(("clic", x, y)); return "clic"
    def taper(self, t):
        self.faits.append(("taper", t)); return "tapé"
    def touche(self, t):
        self.faits.append(("touche", t)); return "touche"
    def defiler(self, x, y, d):
        self.faits.append(("defiler", x, y, d)); return "molette"
    def arreter(self):
        self.faits.append(("arret",))


def test_ecran_seulement_en_pilote_avec_carte(g, bus):
    p = g.outils.bureau.pilote = FauxPilote()
    reel(g)
    assert "mode pilote" in outil(g, "bureau_agir", application="ecran", action="cliquer", x=500, y=500)["erreur"]
    mode(g, "pilote")
    r = outil(g, "bureau_agir", application="ecran", action="cliquer", x=500, y=300, cible="champ de recherche")
    assert r["ok"] and p.faits == [("clic", 500.0, 300.0)]
    r = outil(g, "bureau_agir", application="ecran", action="defiler", x=400, y=600, direction="bas", cible="la liste")
    assert r["ok"] and p.faits[-1] == ("defiler", 400.0, 600.0, "bas")
    assert "en_attente_validation" in outil(g, "bureau_agir", application="ecran", action="cliquer", x=1, y=1)  # sans cible
    assert "en_attente_validation" in outil(g, "bureau_agir", application="ecran", action="cliquer", x=1, y=1,
                                            cible="bouton Envoyer")
    assert "refusé" in outil(g, "bureau_agir", application="ecran", action="ecrire", texte="sudo rm -rf /")["erreur"]
    assert g.base.lire_etat("bureau:cible")["position"] == [400, 600]
    regler_arret_global(g.base, True)
    assert "arrêt d'urgence" in outil(g, "bureau_agir", application="ecran", action="touche", touche="tab")["erreur"]
    assert p.faits[-1] == ("arret",)


def test_le_pilote_rend_la_main_a_l_utilisateur(monkeypatch):
    from guilde import bureau_pilote
    p = bureau_pilote.Pilote()
    monkeypatch.setattr(p, "inactif_depuis", lambda: 0.5)                  # il bouge la souris maintenant
    with pytest.raises(ValueError, match="laisse la main"):
        p.verifier_la_main()
    p._dernier = bureau_pilote.time.monotonic() - 10                       # notre dernier clic : il y a 10 s
    monkeypatch.setattr(p, "inactif_depuis", lambda: 4.0)                  # mais lui a bougé il y a 4 s
    with pytest.raises(ValueError):
        p.verifier_la_main()
    monkeypatch.setattr(p, "inactif_depuis", lambda: 10.2)                 # personne depuis notre clic
    p.verifier_la_main()
    p._dernier = bureau_pilote.time.monotonic() - 0.4                      # notre clic à l'instant…
    monkeypatch.setattr(p, "inactif_depuis", lambda: 0.4)                  # …est la dernière action : on continue
    p.verifier_la_main()
    assert bureau_pilote.keysym("é") == 0xE9 and bureau_pilote.keysym("€") == 0x010020AC


class FauxModele:
    def __init__(self, rep):
        self.rep, self.questions = rep, []
    def decrire_texte(self, q):
        self.questions.append(q)
        if isinstance(self.rep, Exception):
            raise self.rep
        return self.rep


def test_icone_sans_nom_avis_du_modele():
    from guilde.bureau_garde import avis
    assert avis("appuyer", "push button", "", actions=["click"])[1].startswith("icône sans nom :")
    b = Bureau(__import__("pathlib").Path("/tmp/x"), bus=type("BusVide", (), {"appel": staticmethod(lambda *a, **k: ((),))})())
    b._refs["appli"] = {1: ("", "/f", "window", "Notes", frozenset()), 2: ("", "/i", "push button", "", frozenset())}
    b._noms["appli"] = "appli"
    a = {"application": "appli", "ref": 2, "action": "appuyer"}
    assert b.avis_modele(a)                                   # pas de modèle : carte
    b.modele = FauxModele("Non.")
    assert not b.avis_modele(a) and "Notes" in b.modele.questions[0]
    b.modele = FauxModele("Oui")
    assert b.avis_modele(a)
    b.modele = FauxModele("peut-être")
    assert b.avis_modele(a)                                   # réponse floue : carte
    b.modele = FauxModele(OSError("modèle absent"))
    assert b.avis_modele(a)


def test_enregistrer_puis_rejouer_par_nom_et_role(g, bus):
    reel(g)
    outil(g, "bureau_lire", application="gnome-calculator")
    outil(g, "bureau_agir", application="gnome-calculator", ref=3, action="appuyer")
    outil(g, "bureau_agir", application="Calculatrice", ref=3, action="appuyer")
    r = outil(g, "bureau_agir", application="gnome-calculator", action="enregistrer", nom="Deux  sept")
    assert r["enregistree"] == "Deux sept" and len(r["etapes"]) == 2
    assert "Deux sept (gnome-calculator, 2 étapes)" in outil(g, "bureau_lire")["taches"]
    assert outil(g, "bureau_lire", application="Calculatrice")["taches"] == ["Deux sept (gnome-calculator, 2 étapes)"]
    assert "rien à enregistrer" in outil(g, "bureau_agir", application="gnome-calculator", action="enregistrer",
                                         nom="vide")["erreur"]
    bus.faits.clear()
    r = outil(g, "bureau_agir", application="gnome-calculator", action="rejouer", nom="deux sept")
    assert r["ok"] and len(r["faites"]) == 2 and bus.faits == [("7", "click"), ("7", "click")]
    assert "text box « 7777 »" in r["nouveaux_elements"]


def test_rejouer_s_arrete_si_l_ecran_a_change(g, bus):
    reel(g)
    outil(g, "bureau_lire", application="gnome-calculator")
    outil(g, "bureau_agir", application="gnome-calculator", ref=3, action="appuyer")
    outil(g, "bureau_agir", application="gnome-calculator", action="enregistrer", nom="sept")
    bus.faits.clear()
    n, role, enfants, actions, texte = bus.arbre["/fen"]
    bus.arbre["/fen"] = (n, role, [e for e in enfants if e != "/sept"], actions, texte)
    r = outil(g, "bureau_agir", application="gnome-calculator", action="rejouer", nom="sept")
    assert "l'écran ne correspond plus" in r["interrompue"] and r["faites"] == [] and bus.faits == []


def test_rejouer_ne_fait_pas_une_etape_a_valider_ni_en_simulation(g, bus):
    import yaml
    (g.cfg.donnees / "bureau-taches.yaml").write_text(yaml.safe_dump({"effacer": {
        "nom": "effacer", "application": "gnome-calculator", "agent": "majordome", "etapes": [
            {"action": "appuyer", "role": "push button", "nom": "7"},
            {"action": "appuyer", "role": "push button", "nom": "Supprimer l'historique"}]}}, allow_unicode=True))
    r = outil(g, "bureau_agir", application="gnome-calculator", action="rejouer", nom="effacer")
    assert r["ok"] and "simulation" in r["info"] and bus.faits == []          # simulation par défaut
    reel(g)
    r = outil(g, "bureau_agir", application="gnome-calculator", action="rejouer", nom="effacer")
    assert "étape 2 sur 2" in r["interrompue"] and "validation" in r["interrompue"]
    assert bus.faits == [("7", "click")] and not g.validations.en_attente()
    regler_arret_global(g.base, True)
    assert "arrêt d'urgence" in outil(g, "bureau_agir", application="gnome-calculator", action="rejouer",
                                      nom="effacer")["erreur"]
    assert bus.faits == [("7", "click")]


def test_appuyer_sur_la_fenetre_ne_la_ferme_pas(g, bus):
    reel(g)
    n, role, enfants, actions, texte = bus.arbre["/fen"]
    bus.arbre["/fen"] = (n, role, enfants, ["win.close"] + actions, texte)      # GTK 4 : win.close en premier
    outil(g, "bureau_lire", application="gnome-calculator")
    assert "c'est la fenêtre" in outil(g, "bureau_agir", application="gnome-calculator", ref=1, action="appuyer")["erreur"]
    assert bus.faits == []


def test_le_pilote_defile_a_la_molette(monkeypatch):
    from guilde import bureau_pilote
    p = bureau_pilote.Pilote()
    envoyes = []
    p._session, p._flux = "/session", (7, 1920, 1080)
    monkeypatch.setattr(p, "verifier_la_main", lambda: None)
    monkeypatch.setattr(p, "_appel", lambda methode, signature, args: envoyes.append((methode, args)))
    assert p.defiler(500, 250, "bas") == "molette bas à (960, 270) px"
    assert envoyes == [("NotifyPointerMotionAbsolute", (7, 960.0, 270.0)), ("NotifyPointerAxisDiscrete", (0, 5))]
    p.defiler(500, 250, "debut")
    assert envoyes[-1] == ("NotifyPointerAxisDiscrete", (0, -50))
    with pytest.raises(ValueError, match="direction"):
        p.defiler(1, 1, "gauche")
