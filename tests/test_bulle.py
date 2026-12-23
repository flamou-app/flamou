"""La bulle de dialogue de Flamou et du Forgeron, au campement : on leur parle en bas, ils répondent dans une bulle."""

from pathlib import Path

from fastapi.testclient import TestClient

from guilde.web.serveur import creer_app

from aides.francais import en_francais

STATIQUE = Path("guilde/web/statique")


def test_bulle_de_dialogue_de_flamou_et_du_forgeron(g):
    lire = lambda n: (STATIQUE / n).read_text(encoding="utf-8")
    js, app, css = en_francais(lire("bulle.js")), lire("app.js"), lire("app.css")
    assert 'from "/s/bulle.js"' in app and "BULLE.evenement(d)" in app
    # le clic sur le feu (Flamou) et sur le Forgeron ouvre la bulle au lieu de leur conversation
    assert '#place-feu > a.feu-majordome, #forge a.autour[data-agent="forgeron"]' in js and "e.preventDefault()" in js
    assert "feu-majordome" in lire("campement.js") and "forge-perso" in lire("forge.js")
    # la barre de saisie en bas, au-dessus du clavier, et la mise au point qui l'ouvre sur téléphone
    assert "bulle-saisie" in js and ".bulle-saisie" in css and "window.visualViewport" in js and "safe-area-inset-bottom" in css
    assert "champ.focus({ preventScroll: true })" in js
    # l'envoi passe par la conversation de l'agent, et la bulle y ramène
    assert "/messages" in js and "Voir toute la conversation" in js
    assert "corps: { texte, bref: true }" in js                                   # réponse brève demandée (Flamou Cerveau)
    assert "boite(k.x, k.y, lb, hb))) || null" in js                              # placement : candidats au-dessus, à côté, en dessous
    # fermeture : Échap, clic ailleurs, croix accessible
    assert '"Escape"' in js and 'aria-label="Fermer la bulle"' in js and 'aria-label="Fermer"' in js
    # mode calme : pas d'animation
    assert "calme()" in js and "body.moins-animations .bulle-bd-points i" in css and "prefers-reduced-motion" in css
    # le Forgeron qui crée : le signal de la forge de main, et le complément pour Flamou Avatars
    assert '"f-e1", "f-e2", "f-e3"' in js and '"f-fini"' in js and ".f-fini" in lire("forge.js")
    assert '"au-travail"' in js and '"forgeron:travail"' in js
    assert "Je viens de forger " in js and "Une de mes plus belles œuvres !" in js
    with TestClient(creer_app(g, None, {"testserver"})) as c:
        assert c.get("/s/bulle.js").status_code == 200


def test_fermer_la_barre_du_bas_garde_la_bulle_et_la_reponse():
    js = (STATIQUE / "bulle.js").read_text(encoding="utf-8")
    # la croix de la barre, Échap et un clic ailleurs ne masquent que la barre du bas
    assert 'bulle-saisie-fermer").addEventListener("click", fermerBarre)' in js
    assert 'if (e.key === "Escape" && barre) { e.stopPropagation(); fermerBarre(); }' in js
    barre = js[js.index("function fermerBarre()"):js.index("function fermerBulle()")]
    assert "barre.remove()" in barre and "bulle" not in barre.replace("bulle-ouverte", "") and "qui = null" not in barre
    assert "clearInterval" not in barre                                   # la frappe en cours n'est pas coupée
    # seule la croix de la bulle ferme la bulle ; quitter le campement ferme tout
    assert 'if (e.target.closest?.(".bulle-bd-fermer")) { fermerBulle(); return; }' in js
    assert "addEventListener(\"hashchange\", fermer)" in js
    # la barre fermée, les événements de la réponse continuent d'arriver à la bulle
    ev = js[js.index("function evenement(d)"):js.index("function suit(d)")]
    assert "if (!qui || ecartee) return;" in ev and "barre" not in ev
    # recliquer sur Flamou ou le Forgeron rouvre seulement la barre, sans effacer la bulle
    assert "if (barre) { barre.querySelector(\"textarea\")?.focus(); return; }" in js


def test_pas_de_doublon_entre_l_encart_du_haut_et_la_bulle():
    js, app = (STATIQUE / "bulle.js").read_text(encoding="utf-8"), (STATIQUE / "app.js").read_text(encoding="utf-8")
    assert "return { evenement, ouvrir, fermer, suit };" in js
    suit = js[js.index("function suit(d)"):js.index("// --- les gestes")]
    assert 'd.fil === fil(qui) && d.auteur === "agent:" + qui' in suit and "!ecartee" in suit
    notif = app[app.index("async function notifier(d)"):]
    notif = notif[:notif.index("\n}\n")]
    assert "if (BULLE.suit(d)) return;" in notif and notif.index("BULLE.suit(d)") < notif.index("toast(")


def test_pas_de_seconde_frappe_quand_la_reponse_finale_arrive():
    js = (STATIQUE / "bulle.js").read_text(encoding="utf-8")
    # le texte déjà écrit en direct, ou déjà affiché, n'est jamais effacé pour être retapé
    assert "const dejaVu = bulle?.dataset.flux === \"1\" || !!montre.trim();" in js
    assert "progressif: !dejaVu" in js
    ecrire = js[js.index("function ecrire(z, t, progressif)"):js.index("function dire(c)")]
    assert "!deja) {" in ecrire                                            # la frappe ne part que d'un texte vide
    dire = js[js.index("function dire(c)"):js.index("// --- ouvrir, fermer")]
    assert "if (minuteur && t === affiche)" in dire                         # même réponse en cours de frappe : on la laisse finir
    assert "ecrire(z0, t, !!c.progressif && !z0.textContent)" in dire       # mise à jour sur place
    assert "const lienEl = b.querySelector" in dire                         # le lien vers la conversation n'est pas masqué
