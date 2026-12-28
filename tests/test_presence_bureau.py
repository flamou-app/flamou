"""Les agents au travail sur l'écran du PC : réglage, événements, place de l'élément touché, confidentialité de la bulle."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from guilde.bureau import Bureau
from guilde.web.serveur import creer_app, instantane

STATIQUE = Path("guilde/web/statique")


def test_reglage_par_defaut_puis_change(g):
    assert g.reglages.presence_bureau() == "travail"
    assert instantane(g, None)["presence_bureau"] == "travail"
    g.reglages.regler_langue("en")
    g.reglages.regler_presence_bureau("jamais")
    assert instantane(g, None)["presence_bureau"] == "jamais" and g.reglages.langue() == "en"
    with pytest.raises(ValueError):
        g.reglages.regler_presence_bureau("parfois")
    g.reglages.ecrire({**g.reglages.lire(), "presence_bureau": "n'importe quoi"})
    assert g.reglages.presence_bureau() == "travail"


def test_le_jeton_de_la_fenetre_ne_change_pas_le_reglage(g):
    with TestClient(creer_app(g, None, {"testserver"})) as c:
        jeton = (g.cfg.donnees / "overlay.jeton").read_text(encoding="utf-8").strip()
        r = c.post("/api/presence-bureau", json={"quand": "toujours"}, headers={"X-Guilde": "1", "X-Guilde-Overlay": jeton})
        assert r.status_code == 401 and g.reglages.presence_bureau() == "travail"
        for f in ("presence-bureau.js", "presence-bureau.css"):
            assert c.get(f"/s/{f}").status_code == 200


def test_situer_dit_si_la_position_vaut_pour_l_ecran():
    class Bus:
        def __init__(self, ecran, fenetre):
            self.rep = {0: ecran, 1: fenetre}
        def appel(self, b, p, i, m, s="", a=()):
            return [self.rep[a[0]]]
    b = Bureau.__new__(Bureau)
    b.cible = lambda app, ref: ("bus", "/x", "push button", "OK")
    b.bus = Bus((100, 200, 30, 40), None)
    assert b.situer({"application": "x", "ref": 1}) == ([100, 200, 30, 40], "ecran")
    b.bus = Bus((0, 0, 30, 40), (12, 8, 30, 40))          # GTK 4 sous Wayland : la place de la fenêtre est inconnue
    ou = b.situer({"application": "x", "ref": 1})
    assert ou == ([12, 8, 30, 40], "fenetre") or ou[1] == "ecran"      # Windows n'a pas ce repère
    assert b.situer({"application": "ecran"}) is None


def test_un_petit_rythme_pour_la_fenetre_plein_ecran():
    js, css, ov = ((STATIQUE / n).read_text(encoding="utf-8") for n in ("presence-bureau.js", "presence-bureau.css", "overlay-pc.js"))
    assert "animation-play-state: paused !important" in css and "BATTEMENT_MS" in js and "cadencer3D(14)" in ov
    assert "body.moins-animations .sb-monde" in css and "prefers-reduced-motion: reduce" in css
    assert "pointer-events: none" in css


@pytest.mark.skipif(not shutil.which("node"), reason="Node absent")
def test_la_bulle_ne_montre_rien_de_prive(tmp_path):
    js = (STATIQUE / "presence-bureau.js").read_text(encoding="utf-8")
    js = js.replace('import { t } from "./i18n.js";', "const t = (cle, defaut) => defaut;").replace('import { avatar } from "/s/avatars.js";', "")
    (tmp_path / "p.mjs").write_text(js, encoding="utf-8")
    (tmp_path / "essai.mjs").write_text("""
import { decrireOutil as d, genreOutil as g, versFenetre as v } from "./p.mjs";
const f = { devicePixelRatio: 2, screenX: 67, screenY: 32, screen: { width: 1920, height: 1080 } };
console.log(JSON.stringify({
  mail: d({ nom: "mail_lire", requete: "from:medecin" }), memoire: d({ nom: "chercher_souvenirs", requete: "salaire" }),
  fichier: d({ nom: "pc_lire", chemin: "/srv/prive/devis.pdf" }), fenetre: d({ nom: "pc_lire", chemin: "C:\\\\Users\\\\moi\\\\a.txt" }),
  long: d({ nom: "web_chercher", requete: "x".repeat(60) }).detail.length, inconnu: g("nouvel_outil"),
  cadre: v({ cadre: [400, 200, 100, 40] }, f), pilote: v({ position: [500, 500] }, f), rien: v({ cadre: null, position: null }, f) }));
""", encoding="utf-8")
    r = json.loads(subprocess.run(["node", str(tmp_path / "essai.mjs")], capture_output=True, text=True, check=True, timeout=30).stdout)
    assert r["mail"]["detail"] == "" and r["memoire"]["detail"] == ""
    assert r["fichier"]["detail"] == "devis.pdf" and r["fenetre"]["detail"] == "a.txt"
    assert r["long"] <= 34 and r["inconnu"] == "outil" and r["rien"] is None
    assert r["cadre"] == {"x": 133, "y": 68, "l": 50, "h": 20}
    assert r["pilote"] == {"x": 960 - 67 - 14, "y": 540 - 32 - 14, "l": 28, "h": 28}
