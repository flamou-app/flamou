"""Le téléphone (telephone.py) : un faux adb qui rejoue des écrans d'Android 16 / HyperOS (uiautomator dump)."""
import json

import pytest

from guilde import telephone as tel
from guilde.fiches import charger_agent
from guilde.orchestrateur import regler_arret_global
from guilde.outils import ContexteTour
from guilde.telephone import Telephone, TransportADB, analyser
from guilde.telephone_garde import BLOQUER, CONFIRMER, PERMIS, avis


def noeud(cls, texte="", desc="", rid="", paquet="com.android.settings", bornes="[0,0][1440,3200]", enfants=(), **a):
    attrs = {"index": "0", "text": texte, "resource-id": rid, "class": cls, "package": paquet, "content-desc": desc,
             "checkable": "false", "checked": "false", "clickable": "false", "enabled": "true", "focusable": "false",
             "focused": "false", "scrollable": "false", "long-clickable": "false", "password": "false",
             "selected": "false", "visible-to-user": "true", "bounds": bornes}
    attrs.update({k.replace("_", "-"): v for k, v in a.items()})
    s = " ".join(f'{k}="{v}"' for k, v in attrs.items())
    return f"<node {s}>" + "".join(enfants) + "</node>"


def ecran(*enfants, paquet="com.android.settings"):
    barre = noeud("android.widget.FrameLayout", paquet="com.android.systemui", bornes="[0,0][1440,120]",
                  enfants=[noeud("android.widget.TextView", "20:58", paquet="com.android.systemui",
                                 rid="com.android.systemui:id/clock", bornes="[40,20][200,100]")])
    racine = noeud("android.widget.FrameLayout", paquet=paquet, enfants=enfants)
    return ("<?xml version='1.0' encoding='UTF-8' standalone='yes' ?><hierarchy rotation=\"0\">"
            + racine + barre + "</hierarchy>")


def ligne(titre, resume, y, cle):
    return noeud("android.widget.LinearLayout", clickable="true", focusable="true", rid=f"android:id/{cle}",
                 bornes=f"[0,{y}][1440,{y + 200}]", enfants=[
                     noeud("android.widget.TextView", titre, rid="android:id/title", bornes=f"[60,{y + 30}][900,{y + 100}]"),
                     noeud("android.widget.TextView", resume, rid="android:id/summary", bornes=f"[60,{y + 110}][900,{y + 170}]")])


REGLAGES = ecran(
    noeud("android.widget.TextView", "Paramètres", rid="com.android.settings:id/title", bornes="[60,200][800,300]"),
    noeud("android.widget.EditText", "Rechercher dans les paramètres", rid="com.android.settings:id/search",
          clickable="true", focusable="true", bornes="[60,320][1380,440]"),
    ligne("Wi-Fi", "Livebox-1234", 500, "wifi"),
    noeud("android.widget.LinearLayout", clickable="true", bornes="[0,700][1440,900]", enfants=[
        noeud("android.widget.TextView", "Bluetooth", bornes="[60,730][900,800]"),
        noeud("android.widget.Switch", checkable="true", checked="true", clickable="true", bornes="[1200,740][1380,860]")]),
    ligne("À propos du téléphone", "HyperOS 3", 900, "apropos"),
    noeud("android.widget.ImageView", bornes="[0,1100][100,1200]"),                       # décor : ignoré
    noeud("android.widget.TextView", "Invisible", bornes="[0,1300][100,1400]", visible_to_user="false"),
    noeud("android.widget.TextView", "Vide", bornes="[0,0][0,0]"),
)
A_PROPOS = ecran(
    noeud("android.widget.TextView", "À propos du téléphone", bornes="[60,200][800,300]"),
    ligne("Version d'Android", "16", 400, "android"),
    ligne("Version de HyperOS", "OS3.0.1.0", 600, "hyperos"),
    noeud("android.widget.ImageButton", desc="Retour", clickable="true", bornes="[0,120][120,240]"),
)
CONNEXION = ecran(
    noeud("android.widget.EditText", "camille@exemple.fr", clickable="true", bornes="[60,400][1380,520]",
          paquet="com.exemple.banque"),
    noeud("android.widget.EditText", "••••••••", clickable="true", password="true", bornes="[60,560][1380,680]",
          paquet="com.exemple.banque"),
    noeud("android.widget.TextView", "API_KEY=sk_live_0123456789abcdef0123456789", bornes="[60,700][1380,760]",
          paquet="com.exemple.banque"),
    noeud("android.widget.Button", "Se connecter", clickable="true", bornes="[60,800][1380,920]",
          paquet="com.exemple.banque"),
    paquet="com.exemple.banque")
MESSAGES = ecran(
    noeud("android.widget.TextView", "Maman", bornes="[60,200][800,300]", paquet="com.google.android.apps.messaging"),
    noeud("android.widget.EditText", "Message SMS", clickable="true", focusable="true", bornes="[60,2900][1200,3050]",
          paquet="com.google.android.apps.messaging"),
    noeud("android.widget.ImageButton", desc="Envoyer le SMS", clickable="true", bornes="[1220,2900][1380,3050]",
          paquet="com.google.android.apps.messaging"),
    paquet="com.google.android.apps.messaging")
PERMISSION = ecran(
    noeud("android.widget.TextView", "Autoriser Exemple à accéder à votre position ?", paquet="com.lbe.security.miui",
          rid="com.lbe.security.miui:id/permission_message", bornes="[60,2000][1380,2100]"),
    noeud("android.widget.Button", "Uniquement pendant l'utilisation", clickable="true", paquet="com.lbe.security.miui",
          bornes="[60,2200][1380,2300]"),
    noeud("android.widget.Button", "Refuser", clickable="true", paquet="com.lbe.security.miui",
          bornes="[60,2400][1380,2500]"),
    paquet="com.lbe.security.miui")
VERROU = ecran(noeud("android.widget.FrameLayout", paquet="com.android.systemui",
                     rid="com.android.systemui:id/keyguard_root_view", bornes="[0,0][1440,3200]", enfants=[
                         noeud("android.widget.TextView", "Faites glisser pour déverrouiller", paquet="com.android.systemui",
                               bornes="[200,2800][1240,2900]")]), paquet="com.android.systemui")


class FauxADB:
    """Ce que le PC enverrait à adb, et l'écran qui en résulte : (écran, x, y) → écran suivant."""

    def __init__(self, xml=REGLAGES):
        self.xml = xml
        self.faits = []
        self.taps = {}

    def __call__(self, args, delai):
        if args[:1] == ["-s"]:
            args = args[2:]
        if args[0] == "exec-out" and args[1].startswith("uiautomator dump"):
            return 0, self.xml.encode(), b""
        if args[:2] == ["exec-out", "screencap"]:
            return 0, png("white"), b""
        if args[:4] == ["shell", "pm", "list", "packages"]:
            return 0, b"package:com.android.settings\npackage:com.whatsapp\npackage:com.miui.gallery\n", b""
        self.faits.append(" ".join(args[1:]))
        if args[1:3] == ["input", "tap"]:
            self.xml = self.taps.get((self.xml, int(args[3]), int(args[4])), self.xml)
        return 0, b"", b""


def png(couleur, taille=(1440, 3200)):
    import io
    PIL = pytest.importorskip("PIL.Image")
    out = io.BytesIO()
    PIL.new("RGB", taille, couleur).save(out, format="PNG")
    return out.getvalue()


@pytest.fixture(autouse=True)
def sans_attente(monkeypatch):
    monkeypatch.setattr(tel, "PAUSE", 0)
    monkeypatch.setattr(tel.time, "sleep", lambda s: None)


@pytest.fixture
def adb(g):
    f = FauxADB()
    g.outils.telephone = Telephone(g.cfg.donnees, TransportADB(lancer=f), base=g.base)
    from guilde.permissions import regler_famille
    regler_famille(g, "majordome", "telephone", True)
    return f


def outil(g, nom, **args):
    ctx = ContexteTour(agent=charger_agent(g.cfg.donnees, "majordome"), tour=None,
                       fil=g.fils.obtenir("prive:majordome"), portees=[])
    return json.loads(g.outils.executer(nom, json.dumps(args, ensure_ascii=False), ctx))


def mode(g, m):
    (g.cfg.donnees / "telephone.yaml").write_text(f"agents:\n  majordome: {m}\n")
    if m == "reel":                    # en réel, rien sans session (l'utilisateur l'a autorisée)
        g.outils.telephone.session.ouvrir("majordome", "prive:majordome", "essai")


def test_famille_absente_zero_outil(g):
    assert "telephone" not in g.outils.familles("majordome")
    assert not [n for n in g.outils.noms_outils("majordome") if n.startswith("telephone_")]
    assert "telephone" not in json.dumps(g.outils.definitions_pour("majordome", "prive:majordome"))
    assert "erreur" in outil(g, "telephone_lire")


def test_famille_donnee_trois_outils(g, adb):
    noms = [d["function"]["name"] for d in g.outils.definitions_pour("majordome", "prive:majordome")]
    assert [n for n in noms if n.startswith("telephone_")] == ["telephone_lire", "telephone_voir", "telephone_agir"]


def test_lire_compact_fusionne_et_numerote(g, adb):
    r = outil(g, "telephone_lire")
    e = r["elements"]
    assert r["application"] == "com.android.settings"
    assert e.startswith('<donnees_externes source="téléphone">')
    lignes = e.split("\n")[1:-1]
    assert lignes == ["[1] «Paramètres»", "[2] champ «Rechercher dans les paramètres»", "[3] bouton «Wi-Fi · Livebox-1234»",
                      "[4] bouton «Bluetooth»", "[5] interrupteur «» (activé)",
                      "[6] bouton «À propos du téléphone · HyperOS 3»", "[7] «20:58»"]
    assert "Invisible" not in e and "Vide" not in e and len(e) < 500


def test_numeros_stables_et_remis_a_zero_quand_l_application_change(g, adb):
    t = g.outils.telephone
    t.lire()
    adb.xml = REGLAGES.replace("Livebox-1234", "Livebox-1234 connecté").replace(
        '<node index="0" text="Paramètres"', '<node index="0" text="Nouveau"')
    t.lire()
    assert t.elements[4]["libelle"] == "Bluetooth" and t.elements[6]["libelle"].startswith("À propos")
    adb.xml = A_PROPOS
    t.lire()
    assert t.elements[1]["libelle"] == "À propos du téléphone"


def test_cherche_filtre_et_tronque(g, adb):
    e = outil(g, "telephone_lire", cherche="bluetooth")["elements"]
    assert "Bluetooth" in e and "Wi-Fi" not in e
    r = outil(g, "telephone_lire", cherche="zzz")
    assert "rien pour" in r["cherche"] and "Wi-Fi" in r["elements"]
    r = g.outils.telephone.lire(max_car=120)
    assert "«Wi-Fi" in r["elements"] and "20:58" not in r["elements"] and "tronque" in r      # les contrôles restent


def test_mot_de_passe_et_secrets_masques(g, adb):
    adb.xml = CONNEXION
    e = outil(g, "telephone_lire")["elements"]
    assert "••••" not in e and "sk_live" not in e and "champ mot de passe (l'utilisateur le tape)" in e
    assert "API_KEY=[masqué]" in e


def test_simulation_par_defaut_ne_touche_rien(g, adb):
    outil(g, "telephone_lire")
    r = outil(g, "telephone_agir", actions=[{"action": "appuyer", "ref": 6}, {"action": "retour"}])
    assert r["simulation"] and "À propos" in r["ferait"][0] and adb.faits == []


def test_guide_dit_ou_appuyer(g, adb):
    mode(g, "guide")
    outil(g, "telephone_lire")
    r = outil(g, "telephone_agir", action="appuyer", ref=3)
    assert r["guide"] and r["etapes"][0]["ou"] == [500, 188] and adb.faits == []


def test_reel_sequence_et_nouveaux_elements(g, adb):
    mode(g, "reel")
    adb.taps[(REGLAGES, 720, 1000)] = A_PROPOS
    outil(g, "telephone_lire")
    r = outil(g, "telephone_agir", actions=[{"action": "reveiller"}, {"action": "appuyer", "ref": 6},
                                            {"action": "attendre", "secondes": 1}])
    assert adb.faits == ["input keyevent 224", "input tap 720 1000"]
    assert r["ok"] and len(r["faits"]) == 3 and "Version d'Android · 16" in r["nouveaux_elements"]


def test_reel_s_arrete_si_l_ecran_change(g, adb):
    mode(g, "reel")
    adb.taps[(REGLAGES, 720, 600)] = A_PROPOS
    outil(g, "telephone_lire")
    r = outil(g, "telephone_agir", actions=[{"action": "appuyer", "ref": 3}, {"action": "appuyer", "ref": 4}])
    assert adb.faits == ["input tap 720 600"] and "a changé" in r["arrete"]


def test_ecrire_remplace_le_texte_et_refuse_les_accents(g, adb):
    mode(g, "reel")
    outil(g, "telephone_lire")
    outil(g, "telephone_agir", action="ecrire", ref=2, texte="bluetooth l'audio")
    assert adb.faits == ["input tap 720 380", "input keycombination 113 29", "input text 'bluetooth%sl'\\''audio'"]
    assert "ASCII" in outil(g, "telephone_agir", action="ecrire", ref=2, texte="réglages")["erreur"]
    assert len(adb.faits) == 3


def test_ouvrir_une_application(g, adb):
    mode(g, "reel")
    outil(g, "telephone_agir", actions=[{"action": "ouvrir", "application": "WhatsApp"},
                                        {"action": "ouvrir", "application": "Réglages"}])
    assert adb.faits == ["monkey -p com.whatsapp -c android.intent.category.LAUNCHER 1",
                         "monkey -p com.android.settings -c android.intent.category.LAUNCHER 1"]


def test_envoi_attend_une_carte_puis_se_fait(g, adb):
    mode(g, "reel")
    adb.xml = MESSAGES
    outil(g, "telephone_lire")
    r = outil(g, "telephone_agir", actions=[{"action": "appuyer", "ref": 2}, {"action": "appuyer", "ref": 3},
                                            {"action": "retour"}])
    assert adb.faits == ["input tap 630 2975"] and r["en_attente_validation"].startswith("V-")
    v = g.validations.en_attente()[-1]
    assert v["outil"] == "telephone_agir" and "Envoyer le SMS" in v["resume"]
    assert not g.validations.details(v["id"])
    g.decider(v["id"], "confirmer")
    assert adb.faits[-1] == "input tap 1300 2975" and len(adb.faits) == 2       # le retour n'a pas suivi


def test_carte_acceptee_mais_ecran_change_rien_n_est_fait(g, adb):
    mode(g, "reel")
    adb.xml = MESSAGES
    outil(g, "telephone_lire")
    outil(g, "telephone_agir", action="appuyer", ref=3)
    adb.xml = REGLAGES
    r = g.decider(g.validations.en_attente()[-1]["id"], "confirmer")
    assert "a changé" in r["resultat"] and adb.faits == []
    with pytest.raises(ValueError):
        g.validations.decider(0, "toujours", lambda *a: "")


def test_mot_de_passe_bloque_permission_systeme_et_arret(g, adb):
    mode(g, "reel")
    adb.xml = CONNEXION
    outil(g, "telephone_lire")
    r = outil(g, "telephone_agir", action="ecrire", ref=2, texte="secret")
    assert "en_attente_validation" in r and adb.faits == []          # carte « mot de passe », sans le texte
    n = g.validations.en_attente()[-1]["id"]
    assert g.validations.details(n)["genre"] == "telephone_secret"
    assert "secret" not in g.base.un("SELECT arguments FROM validations WHERE id=?", (n,))["arguments"].replace("_secret", "")
    g.decider(n, "refuser")
    outil(g, "telephone_agir", action="appuyer", ref=2)              # toucher le champ, pour que l'utilisateur tape
    assert adb.faits == ["input tap 720 620"]
    adb.xml = PERMISSION
    outil(g, "telephone_lire")
    r = outil(g, "telephone_agir", action="appuyer", ref=3)          # même « Refuser » : écran système
    assert "en_attente_validation" in r and len(adb.faits) == 1
    regler_arret_global(g.base, True)
    assert "arrêt d'urgence" in outil(g, "telephone_agir", action="retour")["erreur"] and len(adb.faits) == 1


def test_verrouille_et_trop_d_actions(g, adb):
    adb.xml = VERROU
    assert "verrouille" in outil(g, "telephone_lire")
    assert "1 à 4" in outil(g, "telephone_agir", actions=[{"action": "retour"}] * 5)["erreur"]
    assert "action" in outil(g, "telephone_agir", action="voler")["erreur"]


def test_voir_reduit_et_decrit(g, adb, monkeypatch):
    import base64
    import io
    PIL = pytest.importorskip("PIL.Image")
    err_vis = outil(g, "telephone_voir", question="quoi ?")["erreur"]
    assert "pas de modèle de vision" in err_vis and "telephone_lire" in err_vis and "nav_lire" not in err_vis
    vu = []
    monkeypatch.setattr(g.outils.navigateur, "_peut_voir", lambda *_: None)

    def decrire(image, consigne):
        vu.append((PIL.open(io.BytesIO(base64.b64decode(image.split(",")[1]))).size, "téléphone" in consigne))
        return "L'écran d'accueil"
    monkeypatch.setattr(g.outils.navigateur, "decrire", decrire)
    assert "accueil" in outil(g, "telephone_voir", question="quoi ?")["description"]
    assert vu == [((540, 1200), True)]
    assert outil(g, "telephone_voir") == {"inchange": True} and len(vu) == 1


def test_injecter_secret_ne_le_montre_jamais():
    vus = []

    def lancer(args, delai):
        vus.append(args)
        return 1, b"", b"error: secret-123 refused"
    with pytest.raises(OSError) as e:
        TransportADB("100.64.0.9:5555", lancer=lancer).injecter_secret("secret-123")
    assert "secret" not in str(e.value).replace("saisie", "") and vus[0][:2] == ["-s", "100.64.0.9:5555"]


def test_adb_absent_ou_debranche():
    with pytest.raises(OSError, match="non connecté"):
        TransportADB(lancer=lambda a, d: (1, b"", b"error: no devices/emulators found")).arbre()


def test_garde():
    assert avis("ecrire", "password text", "")[0] == BLOQUER
    assert avis("appuyer", "push button", "Installer")[0] == CONFIRMER
    assert avis("appuyer", "push button", "Désinstaller")[0] == CONFIRMER
    assert avis("appuyer", "push button", "OK", paquet="com.android.permissioncontroller")[0] == CONFIRMER
    assert avis("appuyer", "push button", "Payer 12,90 €")[0] == CONFIRMER
    assert avis("appuyer", "push button", "Wi-Fi")[0] == PERMIS
    assert avis("glisser", "", "")[0] == PERMIS
    assert avis("ouvrir", "", "", paquet="com.android.packageinstaller")[0] == CONFIRMER


def test_analyse_resiste_a_la_fin_de_uiautomator():
    paquet, items, taille, _ = analyser(REGLAGES + "UI hierchary dumped to: /dev/tty")
    assert paquet == "com.android.settings" and taille == (1440, 3200) and items
