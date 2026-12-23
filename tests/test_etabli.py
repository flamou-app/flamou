"""L'établi d'un projet : ses vraies tâches et son équipe, jamais celles d'un autre projet."""

import re
from pathlib import Path

from fastapi.testclient import TestClient

from guilde import galerie
from guilde.app import initialiser
from guilde.web.acces import Acces
from guilde.web.serveur import creer_app

H = {"X-Guilde": "1"}
STATIQUE = Path("guilde/web/statique")


def _client(g):
    c = TestClient(creer_app(g, None, {"testserver"}))
    c.post("/api/appairer", json={"code": Acces(g.base).creer_code("t"), "nom": "PC"}, headers=H)
    return c


def _equipe(g):
    initialiser(g, "secretaire")
    return galerie.dupliquer(g, "secretaire", "Testeuse")


def test_les_taches_du_projet_seulement(g):
    testeuse = _equipe(g)
    g.fils.creer_salon("boutique", ["majordome", "secretaire"], projet="boutique")
    g.fils.creer_salon("boutique-tests", ["majordome", testeuse], projet="boutique")
    g.fils.creer_salon("cuisine", ["majordome", "secretaire"])
    creer = lambda titre, fil: g.equipe.creer_tache(titre, titre, "secretaire", "utilisateur", fil)
    a, b, c = creer("Accueil", "salon:boutique"), creer("Essais", "salon:boutique-tests"), creer("Recettes", "salon:cuisine")
    sous = g.equipe.creer_tache("Icônes", "Icônes", "secretaire", "majordome", f"tache:{a}", parent=a)      # née d'une tâche du projet
    annulee = creer("Vieille idée", "salon:boutique")
    g.equipe.annuler(annulee)
    creer("Ranger les mails", "prive:secretaire")                                                           # hors projet
    with _client(g) as cl:
        d = cl.get("/api/fils/salon:boutique/etabli").json()
        assert {t["id"] for t in d["taches"]} == {a, b, sous}
        assert d["membres"] == ["majordome", "secretaire", testeuse]                                        # les deux salons du projet
        assert set(d["salons"]) == {"salon:boutique", "salon:boutique-tests"}
        assert [t["id"] for t in cl.get("/api/fils/salon:cuisine/etabli").json()["taches"]] == [c]          # sans projet : le salon seul
        assert cl.get("/api/fils/prive:majordome/etabli").status_code >= 400
        assert cl.get("/api/fils/salon:inconnu/etabli").status_code == 404


def test_les_taches_finies_sont_comptees(g):
    _equipe(g)
    g.fils.creer_salon("cuisine", ["majordome", "secretaire"])
    for i in range(15):
        g.equipe.creer_tache(f"Plat {i}", "Plat", "secretaire", "utilisateur", "salon:cuisine")
    g.base.x("UPDATE taches SET statut='terminee'")
    d = g.equipe.taches_du_projet("salon:cuisine")
    assert d["finies"] == 15 and len(d["taches"]) == 12


def test_confier_une_tache_depuis_l_etabli(g):
    testeuse = _equipe(g)
    g.fils.creer_salon("cuisine", ["majordome", "secretaire"])
    with _client(g) as c:
        corps = {"titre": "Trier", "demande": "Trier les recettes", "pour": "secretaire"}
        n = c.post("/api/taches", json={**corps, "fil": "salon:cuisine"}, headers=H).json()["tache"]
        assert g.equipe.tache(n)["fil_origine"] == "salon:cuisine"
        assert c.post("/api/taches", json={**corps, "pour": testeuse, "fil": "salon:cuisine"}, headers=H).status_code >= 400      # pas de ce salon
        n = c.post("/api/taches", json=corps, headers=H).json()["tache"]
        assert g.equipe.tache(n)["fil_origine"] == "prive:secretaire"                                                             # comme avant


def test_interface_de_l_etabli(g):
    lire = lambda n: (STATIQUE / n).read_text(encoding="utf-8")
    js, app, css = lire("etabli.js"), lire("app.js"), lire("app.css")
    assert 'from "/s/etabli.js"' in app and '"/s/etabli.js"' in lire("sw.js")
    assert "#/projet/" in lire("campement.js") and "projet: (a) => ATELIER.ouvrir(a)" in app                 # une tente mène à l'établi
    for c in ("tableau", "papier", "lanterne", "parole", "derriere", "feuille", "etincelle", "vol"):
        assert c in js and "." + c in css, c
    assert "body.moins-animations .etabli" in css and "if (calme()" in js                                    # mode calme : rien ne bouge
    # l'établi est dans la tente du projet (tente.js), ouverte sur le vrai campement, qui y ramène
    assert 'from "/s/tente.js"' in js and '"/s/tente.js"' in lire("sw.js")
    assert 'class="camp-loin" href="#/fils"' in js and "o.campement()" in js and "camp.allumer()" in js       # dehors, le campement lui-même
    assert '.sans-equipe .autour[data-agent=' in js                                                           # sans ceux qui sont ici
    with TestClient(creer_app(g, None, {"testserver"})) as c:
        assert all(c.get(f"/s/{n}").status_code == 200 for n in ("etabli.js", "tente.js"))


def test_on_traverse_la_tente_pour_rentrer_au_campement():
    """De l'établi au campement, on passe par l'entrée de la tente : sauf en mode calme, et sans rien laisser derrière.
    Le campement vu par l'entrée est le vrai : il devient la page tel quel, sans être redessiné."""
    lire = lambda n: (STATIQUE / n).read_text(encoding="utf-8")
    tente, app, css = lire("tente.js"), lire("app.js"), lire("app.css")
    assert 'import { couper as couperSortie, quitter as sortirDeLaTente } from "/s/tente.js"' in app
    router = app[app.index("async function router()"):app.index("function titre(")]
    assert "vue === vueFils && $(\"#atelier\") && !calme() && !document.hidden" in router and "ATELIER.quitter()" in router
    assert "sortie?.arriver(" in router and "sortie?.annuler()" in router                                     # la page a pu ne pas venir
    assert "function quitter()" in lire("etabli.js")                                                       # l'établi s'arrête de vivre
    assert ".sortie-tente" in css and ".sortie-marche" in css and ".portail.loin .bienvenue" in css
    vue_fils = app[app.index("async function vueFils()"):app.index("async function htmlCampement()")]
    assert "if (!deLaTente) $(\"#vue\").innerHTML = await htmlCampement();" in vue_fils                   # pas redessiné
    assert "deLaTente = sortie;" in router and "campement: htmlCampement" in app
    camp = lire("campement.js")
    assert "pose.v === $(\"#veillee\")" in camp and "export function dessinerAlentours(" in camp             # il continue ; on ne voit pas ses bords
    assert "cadre.replaceWith(camp)" in tente                                                               # il devient la page
    # seulement transform et opacity : le compositeur s'en charge, même sur téléphone ; et tout est retiré à la fin
    proprietes = set(re.findall(r"\{ (transform|opacity): ", tente))
    assert proprietes == {"transform", "opacity"}
    assert "voile.remove()" in tente and "a.cancel()" in tente and "marche?.remove()" in tente
    # la toile vert clair de chaque côté de la porte s'écarte avec son rabat, à la sortie seulement, au même rythme
    assert '<g class="toile-porte gauche">' in tente and '<g class="toile-porte droit">' in tente
    assert '[...dedans.querySelectorAll("#scene-tente .rabat-porte"), ...pans]' in tente
    assert "toile.animate(" in tente and "dataset.ouverture" in tente



def test_la_sortie_passe_par_la_petite_tente_du_salon():
    """Sortie vers le campement : la table et la lanterne sortent franchement par le bas dès le début du recul, sans baver en
    transparence sur le campement. L'équipe du salon reste dans la tente pendant qu'elle recule (plus de clones .sortie-marche
    qui traversent ceux du campement), puis, le campement en place, sort de la petite tente de ce salon, décalée, et rejoint le feu.
    Onglet caché : rien n'avance. Mode calme : pas de sortie animée, le routeur ne l'appelle pas."""
    tente = (STATIQUE / "tente.js").read_text(encoding="utf-8")
    sortie = tente[tente.index("export function quitter(vue)"):tente.index("export function entrer(")]
    # plus de clones qui marchent en ligne droite
    assert "sortie-marche" not in sortie and "marche.append(" not in sortie
    # la table, la lanterne et son halo descendent et s'effacent vite, au début du recul
    assert 'dedans.querySelectorAll(".pose-table, #lanterne, .halo-table")' in sortie
    assert 'translateY(26vh)", opacity: 0' in sortie and "duration: DUREE * 0.12" in sortie
    # l'équipe de la tente part avec son décor
    assert "#gens > *" in sortie
    # puis elle sort de la petite tente du salon quitté, une fois le campement devenu la page
    assert "sortirDeLaPetiteTente();" in sortie
    assert "'.tente[data-fil=" in sortie
    suite = sortie[sortie.index("const sortirDeLaPetiteTente = () => {"):sortie.index("sortie = { campement: camp")]
    assert "delay: 60 + k * PAS" in suite and "const PAS = 80;" in suite          # décalage court, entre 60 et 90 ms
    assert "Math.abs(Math.sin(" in suite                                            # à petits bonds
    assert "Promise.all(suite.map((a) => a.finished)).then(finir, () => {});" in sortie
    # onglet caché : les animations de la sortie et de la suite attendent le retour
    assert 'document.addEventListener("visibilitychange", veille)' in sortie
    assert "document.hidden ? a.pause() : a.play()" in sortie
    assert 'document.removeEventListener("visibilitychange", veille)' in sortie
    # seulement transform et opacity
    assert set(re.findall(r"\{ (transform|opacity): ", sortie)) == {"transform", "opacity"}


def test_on_entre_dans_la_tente_derriere_son_equipe():
    """Du campement à l'établi : l'équipe part devant, la caméra la suit, puis l'inverse exact de la sortie (mêmes pas, à rebours).
    Mode calme : un simple fondu. Si l'on va ailleurs entre-temps, tout se range d'un coup ; rien ne reste à la fin."""
    lire = lambda n: (STATIQUE / n).read_text(encoding="utf-8")
    tente, app, css = lire("tente.js"), lire("app.js"), lire("app.css")
    assert 'import { entrer as entrerDansLaTente } from "/s/tente.js"' in app
    router = app[app.index("async function router()"):app.index("function titre(")]
    assert 'nom === "projet" && !!$("#veillee") && !$("#atelier") && !document.hidden' in router
    assert "auCamp && !calme() ? entrerDansLaTente(" in router and "entree?.arriver(" in router and "entree?.annuler()" in router
    assert "duration: 200" in router                                                                        # mode calme : un fondu
    assert "export function entrer(" in tente and "entree?.annuler()" in tente                              # couper() range aussi l'entrée
    assert "[...toile].reverse()" in tente and "[...loin].reverse()" in tente                               # la sortie, à rebours
    assert "voile.remove()" in tente and "a.cancel()" in tente
    assert ".entree-tente" in css and ".entree-rabat" in css and ".entree-chaude" in css
    assert "await pret(vue)" in tente and "apres" not in tente                                               # mesuré sur l'établi définitif, rien après la fin
    assert "getAnimations().length) po.style.transform" in lire("etabli.js")                                  # pendant l'entrée, la place finale ne bouge pas
    assert 'vue.classList.add("entree-en-cours")' in tente and tente.count('classList.remove("entree-en-cours")') == 2   # l'établi reste invisible dès sa création
    assert "#vue.entree-en-cours > .campement.etabli" in css and "visibility: hidden; }      /* tente.js" in css

def test_la_traversee_reste_fluide_sur_telephone():
    """Sur téléphone, la tente grandit très vite pendant la traversée : son dessin ne porte aucun filtre de flou (repeint à chaque
    échelle), mais des bandes et des dégradés qui en ont l'air ; et les petites animations dessinées dans les SVG s'arrêtent le
    temps du trajet (body.traversee), les yeux ouverts, puis reprennent."""
    lire = lambda n: (STATIQUE / n).read_text(encoding="utf-8")
    tente, css = lire("tente.js"), lire("app.css")
    dessin = tente[tente.index("function toile("):tente.index("// --- sortir de la tente")]
    assert "feGaussianBlur" not in dessin and "<filter" not in dessin and 'filter="url(' not in dessin
    assert dessin.count("bande(") == 2 and 'radialGradient id="t-ombre' in dessin and 'fill="url(#t-ombre' in dessin
    assert tente.count("traversee(true)") == 2 and tente.count("traversee(false)") == 3                     # entrée, sortie ; et rangé à la fin
    assert ("body.traversee .avatar *, body.traversee .flamme, body.traversee .vapeur path { animation-play-state: paused !important; }" in css
            and "body.traversee .avatar .paupiere { animation: none !important; }" in css)
