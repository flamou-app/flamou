"""La forge du Forgeron : son décor près du feu, qui ne s'anime que pendant une vraie création d'agent."""

import re
from pathlib import Path

from fastapi.testclient import TestClient

from guilde.web.serveur import creer_app

STATIQUE = Path("guilde/web/statique")
lire = lambda n: (STATIQUE / n).read_text(encoding="utf-8")


def test_la_forge_est_servie(g):
    assert 'import { forge } from "/s/forge.js"' in lire("campement.js") and '"/s/forge.js"' in lire("sw.js")
    with TestClient(creer_app(g, None, {"testserver"})) as c:
        assert c.get("/s/forge.js").status_code == 200


def test_elle_suit_le_vrai_travail_du_forgeron():
    js = lire("forge.js")
    # seuls les outils de création du Forgeron l'allument ; rien ne tourne en boucle dans le JS
    assert 'd.type === "outil" && d.auteur === "agent:forgeron"' in js
    assert all(o in js for o in ("forge_brouillon", "forge_tester", "forge_installer", "forge_espace"))
    assert not re.search(r"requestAnimationFrame|setInterval", js)
    # on n'anime que transform et opacity ; le mode calme fige tout
    for bloc in re.findall(r"^@keyframes .*$", js, re.M):
        assert set(re.findall(r"([a-z-]+)\s*:", bloc)) <= {"transform", "opacity"}, bloc
    assert "body.moins-animations #forge" in js and "prefers-reduced-motion" in js
    assert "CAMP.evenement(d)" in lire("app.js")


def test_le_forgeron_a_son_allure():
    fiche = Path("guilde/modeles-agents/forgeron/fiche.md").read_text(encoding="utf-8")
    assert re.search(r"forme: hexagone", fiche)
    assert "forgeron:" in lire("avatars.js") and "ATOURS[agent?.role]" in lire("avatars.js")     # lunettes et tablier par-dessus l'avatar


def test_le_forgeron_met_ses_lunettes_pour_creer():
    av, js = lire("avatars.js"), lire("forge.js")
    # ses lunettes de forge, relevées sur le front, sont dans leur propre groupe, séparées du tablier
    assert '<g class="lunettes">' in av and av.count("</g>") >= 2
    # elles glissent du front sur ses yeux en 400 ms, seulement par transform
    assert ".lunettes { transform-box: view-box; transform-origin: 50px 28.6px; transition: transform .4s" in js
    # posées : remontées (15,1 au lieu de 23,4) et étirées en hauteur (1,55), pour couvrir les yeux levés quand il réfléchit
    assert ".forge-lunettes .lunettes { transform: translateY(15.1px) scale(1, 1.55); }" in js
    # le pont entre les verres ne se voit que posées : le dessin au repos, lunettes sur le front, ne change pas
    assert '<rect class="pont-lunettes"' in av
    assert ".pont-lunettes { opacity: 0;" in js and ".forge-lunettes .pont-lunettes { opacity: 1; }" in js
    # posées pendant le vrai travail de création (ses outils), et pendant l'attente au milieu d'une création
    assert 'document.body.classList.toggle("forge-lunettes", e === "travail" || (e === "attente" && !!chantier));' in js
    # la bulle de dialogue peut aussi l'annoncer : debut met au travail, fin arrête
    assert 'const EVENEMENT_TRAVAIL = "forgeron:travail";' in js and "document.addEventListener(EVENEMENT_TRAVAIL" in js
    assert 'if (!chantier) return demande ? "travail" : "repos";' in js
    # rien ne glisse onglet caché ; en mode calme, pose fixe, lunettes sur les yeux pendant le travail
    assert "body.cachee .lunettes { transition: none; }" in js and "body.moins-animations .lunettes, body.moins-animations .pont-lunettes { transition: none !important; }" in js
    assert 'const phase = ev.detail?.phase;' in js and 'detail?.etape' not in js      # Design envoie phase, pas etape
    assert "au-travail" not in js                                                  # pas de dépendance à une classe du Forgeron, redessiné


def test_sur_pc_la_forge_passe_au_premier_plan_en_bas_a_gauche():
    js = lire("forge.js")
    # sur PC, la forge et le Forgeron grandissent ensemble (jusqu'à 1,42 fois) : il devient un peu plus grand que les agents du devant
    assert "const K0 = 1.42;" in js and "tk = 1.55 * 46 * e * K;" in js
    # contre le bord gauche (marge 4), le soufflet entier visible
    assert "const marge = 4, sousNom = 24 * e;" in js
    assert "const g = marge - (SOUFFLET - VB[0]) * sk;" in js
    # si la forge tient tout entière à gauche du panneau du bas, elle descend dans l'herbe sous la place du feu, jusqu'en bas de la veillée ;
    # sinon son nom reste au-dessus du bas de la place du feu
    assert 'const basPanneau = document.querySelector(".bas-feu");' in js
    assert "const basCible = droite <= gauchePanneau ? basVue - rp.top - 6 : bas;" in js
    assert "const h = basCible - sousNom - (SOL_FORGERON - VB[1]) * sk;" in js
    # s'il touche un agent du cercle ou une tente, il rétrécit juste ce qu'il faut, sans descendre sous sa taille d'avant
    assert "for (let i = 0; i < 12 && K > 1 && gene(q); i++)" in js
    # téléphone : en bas à gauche, le soufflet entier contre le bord gauche, dans l'espace à gauche de la tente de la bande,
    # le nom du Forgeron au-dessus du panneau mémoire ; elle rétrécit si la place est étroite, grandit un peu (jusqu'à 1,12 fois) s'il y en a
    assert "L = 228 * e; s = L / VB[2]; const pied = dy + 77 * e;" not in js
    assert 'document.querySelectorAll("#bande-tentes .tente")' in js and 'document.querySelector(".carte-attente")' in js
    assert "const gaucheSoufflet = rp.left + marge;" in js
    assert "L = Math.max(90, Math.min(L0 * 1.12, (droiteMax - gaucheSoufflet) / facteur));" in js
    assert "haut = Math.round(basNom - rp.top - 24 - (SOL_FORGERON - VB[1]) * s);" in js
    # le placement ne dépend d'aucune animation
    assert "requestAnimationFrame" not in js


def test_les_flammes_de_la_forge_et_le_soufflet():
    js = lire("forge.js")
    # des langues de flammes superposées découpées dans la voûte du foyer, posées sur un lit de braises (plus de masse orange plate)
    assert 'clipPath id="fg-foyer-clip"' in js and 'clip-path="url(#fg-foyer-clip)"' in js
    assert js.count('class="f-langue ') >= 12
    assert 'class="f-lit-braises"' in js
    # le soufflet s'actionne en synchro avec la poussée de taille et de luminosité des flammes, au repos comme au travail
    for cls in ("f-soufflet-cuir", "f-soufflet-haut", "f-soufflet-bas", "f-souffle-flammes", "f-eclat-souffle"):
        assert f'class="{cls}"' in js or f'class="{cls} ' in js, cls
        assert f".f-repos .{cls}" in js and f".f-travail .{cls}" in js, cls
    # aucune propriété coûteuse : pas de flou ni de filtre animé
    assert "feGaussianBlur" not in js and "filter:" not in js
    # pause complète onglet caché ou pendant la traversée de tente, et flammes fixes en mode calme / reduced-motion
    assert "body.cachee #forge, body.cachee #forge *, body.traversee #forge, body.traversee #forge * { animation-play-state: paused !important; }" in js
    assert "body.moins-animations #forge, body.moins-animations #forge * { animation: none !important; transition: none !important; }" in js
    assert "@media (prefers-reduced-motion: reduce) { #forge, #forge * { animation: none !important; transition: none !important; }" in js


def test_le_marteau_est_au_sol_et_ramasse_au_travail():
    js = lire("forge.js")
    # hors frappe, le marteau repose par terre (plus suspendu sur l'enclume ni pendant en l'air quand il dort)
    assert ".f-marteau { transform-origin:" in js and "transform: translate(5.71%, 35.10%) rotate(193deg);" in js
    assert ".f-dort .f-marteau" not in js
    # une ombre au sol l'ancre sur le terrain et s'efface dès qu'il est levé
    assert 'svg("f-ombre-marteau", OMBRE_MARTEAU)' in js
    assert ".f-travail .f-ombre-marteau { animation: f-ombre-leve" in js
    # au passage au travail : le Forgeron se penche et ramasse le marteau avant d'enchaîner la frappe
    assert "animation: f-ramasse " in js and ", f-frappe 1.25s ease-in 2s infinite;" in js
    assert "animation: f-penche " in js and ", f-elan 1.25s ease-in-out 2s infinite;" in js
    # au retour au repos : le marteau redescend souplement au sol sans téléportation, et le vrai travail l'interrompt
    assert 'else if (preced === "travail" && !document.hidden)' in js
    assert ".f-repose .f-marteau" in js and "f-repose-marteau" in js and "f-repose-perso" in js and "f-ombre-pose" in js
    # mode calme / reduced-motion : marteau fixe au sol au repos, fixe levé au travail, ombre masquée au travail
    assert "body.moins-animations .f-travail .f-marteau { transform: rotate(250deg); }" in js
    assert "body.moins-animations .f-travail .f-ombre-marteau { opacity: 0; }" in js
    assert "@media (prefers-reduced-motion: reduce)" in js and ".f-travail .f-ombre-marteau { opacity: 0; }" in js


def test_nouvel_avatar_descend_de_l_enclume_et_marche_vers_le_feu():
    fg, camp = lire("forge.js"), lire("campement.js")
    # la pièce descend de l'enclume au sol à côté du Forgeron (plus d'envol vers le haut)
    assert "@keyframes f-descente" in fg and "f-envol" not in fg
    assert 'data-agent=' in fg and 'ev.animationName !== "f-descente"' in fg
    # relais propre sans doublon : le vrai avatar reste caché (.forge-attente) pendant la descente puis marche en transform seul
    assert "surCreation: preparerArrivee, surDescente: demarrerMarche" in camp
    assert "forge-attente" in fg and "forge-attente" in camp and "forge-marche" in camp
    assert "body.moins-animations .autour.forge-attente { opacity: 1; pointer-events: auto; }" in fg
    assert "@media (prefers-reduced-motion: reduce) { .autour.forge-attente { opacity: 1; pointer-events: auto; } }" in fg
    # pause onglet caché / traversée de tente, et le vrai travail interrompt la marche
    assert 'document.body.classList.contains("traversee")' in camp and "synchroniserMarches" in camp
    assert "interrompreArrivee" in camp
    # la pièce grandit progressivement sur l'enclume (fer brûlant -> vraie couleur) et contourne le Forgeron sans lui marcher dessus
    assert ".f-e1 .f-piece > svg { transform: scale(.74); }" in fg and ".f-e3 .f-piece > svg { transform: scale(1.06); }" in fg
    assert "cheminContourne" in camp and "coupeZone" in camp
