"""Ce que Flamou montre sur le bureau de Windows : notifications à boutons, « 1 » sur l'icône, écran principal. Rejoué sous Linux."""

import sys
import xml.etree.ElementTree as ET

import pytest

from guilde import notification_pc, systeme
from guilde.montre import Ecran
from guilde.web.pastille import Dock

ACTIONS = [("default", "Ouvrir"), ("reporter", "Dans 10 min"), ("terminer", "Fait")]


@pytest.fixture
def windows(monkeypatch):
    """Un Windows où Flamou est installé ; rend les scripts qui seraient lancés."""
    lances = []
    monkeypatch.setattr(systeme, "WINDOWS", True)
    monkeypatch.setenv("GUILDE_NOTIFICATIONS_PC", "oui")
    monkeypatch.setattr(notification_pc, "_installee", lambda: (True, True))
    monkeypatch.setattr(notification_pc, "_powershell", lambda script, v: lances.append((script, v)) or True)
    return lances


def boutons(xml):
    return {b.get("content"): b.get("arguments") for b in ET.fromstring(xml).iter("action")}


def test_les_boutons_de_la_notification_reviennent_a_flamou_une_seule_fois(windows):
    n, faits = notification_pc.NotificationsPC(), []
    assert n.montrer("rappel-3", "Rappel", "Boire <un> verre & \"d'eau\"", ACTIONS, faits.append)
    script, v = windows[0]
    toast = ET.fromstring(v["FLAMOU_XML"])
    assert [t.text for t in toast.iter("text")] == ["Rappel", "Boire <un> verre & \"d'eau\""] and "verre" not in script
    assert toast.get("scenario") == "reminder" and v["FLAMOU_NOM"] == "Flamou" and n.ouvertes() == ["rappel-3"]
    lien = boutons(v["FLAMOU_XML"])["Dans 10 min"]
    geste, jeton = lien.removeprefix("flamou:").split("/")
    assert geste == "reporter" and toast.get("launch") == f"flamou:default/{jeton}"
    assert not n.agir(jeton, "effacer_tout") and not n.agir("devine", "terminer") and not n.agir("", "")
    assert n.agir(jeton, "reporter") and faits == ["reporter"] and n.ouvertes() == []
    assert not n.agir(jeton, "terminer") and faits == ["reporter"]


def test_une_notification_retiree_ne_repond_plus(windows):
    n = notification_pc.NotificationsPC()
    n.montrer("rappel-3", "Rappel", "x", ACTIONS, lambda q: pytest.fail("retirée"))
    jeton = ET.fromstring(windows[0][1]["FLAMOU_XML"]).get("launch").split("/")[1]
    n.fermer("rappel-3")
    assert not n.agir(jeton, "terminer")


def test_sans_installateur_la_notification_reste_sans_bouton(windows, monkeypatch):
    monkeypatch.setattr(notification_pc, "_installee", lambda: (False, False))
    n = notification_pc.NotificationsPC()
    assert n.montrer("rappel-3", "Rappel", "x", ACTIONS, print)
    xml, nom = windows[0][1]["FLAMOU_XML"], windows[0][1]["FLAMOU_NOM"]
    assert not boutons(xml) and "flamou:" not in xml and nom.endswith("powershell.exe") and n.ouvertes() == []


def test_l_application_de_bureau_dessine_le_nombre(monkeypatch):
    monkeypatch.setenv("GUILDE_NOTIFICATIONS_PC", "oui")
    monkeypatch.setattr(sys, "platform", "win32")
    t, dits = [0.0], []
    d = Dock(lambda: t[0], fenetre=dits.append)
    for n in (0, 1, 1, 2, 0):
        t[0] += 100                                        # rien à redire : la fenêtre retient le nombre
        d.montrer(n)
    assert dits == [1, 2, 0]


def test_montre_moi_ne_regarde_que_l_ecran_principal():
    from io import BytesIO
    from PIL import Image
    def png(l):
        b = BytesIO()
        Image.new("RGB", (l, 10)).save(b, "PNG")
        return b.getvalue()
    bureau = type("B", (), {"capturer": lambda s: png(40)})()
    assert Ecran(bureau).image().width == 40 and Ecran(bureau, capturer=lambda: png(20)).image().width == 20


def test_l_installateur_inscrit_les_notifications_et_les_retire():
    from pathlib import Path
    nsi = (Path(__file__).parent.parent / "construction/installateur.nsi").read_text(encoding="utf-8")
    pose, retire = nsi.split('Section "Uninstall"') if 'Section "Uninstall"' in nsi else (nsi, nsi)
    for cle in (r"Software\Classes\AppUserModelId\${PRODUIT}", r"Software\Classes\flamou"):
        assert f'WriteRegStr HKCU "{cle}"' in pose and f'DeleteRegKey HKCU "{cle}"' in retire, cle
    assert '--notification "%1"' in nsi


def test_aucune_fenetre_ne_nait_dans_la_reponse_d_une_page():
    """Sous Windows, WebView2 se bloque si une fenêtre s'ouvre pendant qu'il attend : ces gestes passent par plus_tard()."""
    from pathlib import Path
    rust = Path(__file__).parent.parent / "bureau/src"
    montre, principal, barre = ((rust / n).read_text(encoding="utf-8") for n in ("montre.rs", "main.rs", "barre.rs"))
    assert montre.count("plus_tard(&f.app_handle()") == 3 and "barre::plus_tard(f.app_handle(), ramener)" in principal
    assert "barre::plus_tard(&b, move |app| fenetre(" in principal and "plus_tard(&app, move |app| conversation(" in barre
