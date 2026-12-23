"""Téléphone, finitions : chaque vue neuve commence en haut, cibles de 44 px, tableaux qui défilent, nouveau salon aux vrais avatars, page de retour au bon logo."""

from pathlib import Path

from guilde.web.connexions import page_retour

STATIQUE = Path("guilde/web/statique")


def lire(nom: str) -> str:
    return (STATIQUE / nom).read_text(encoding="utf-8")


def test_une_vue_neuve_commence_en_haut_et_le_retour_retrouve_sa_place():
    app = lire("app.js")
    assert "const POSITIONS = new Map();" in app and 'let vueOuverte = "";' in app
    assert "POSITIONS.set(vueOuverte, $(\"#vue\").scrollTop)" in app
    assert "$(\"#vue\").scrollTop = POSITIONS.get(cleVue) || 0;" in app
    # Capacités a sa flèche de retour vers Profil
    assert 'RACINES = { capacites: "plus",' in app


def test_nouveau_salon_et_menu_nouveau_sur_telephone():
    app, css = lire("app.js"), lire("app.css")
    assert '<label class="membre"><input type="checkbox" name="membres"' in app and 'av("agent:" + a.id, 36)' in app
    assert '<div class="cases membres">' in app and '<div class="cases une">' in app
    assert 'class="actions menu-nouveau"' in app
    assert ".cases.membres" in css and ".membre:has(input:checked)" in css and "#modale:has(.menu-nouveau)" in css
    assert "Touche ici pour choisir un fichier" in app


def test_tableaux_dans_les_messages_defilent_sur_le_cote():
    app, css = lire("app.js"), lire("app.css")
    assert "separateurMd" in app and 'class="tableau-md" tabindex="0" role="region"' in app
    assert "<td>${inline(r[k] ?? \"\")}</td>" in app    # tout reste échappé : esc() passe avant inline()
    assert ".tableau-md { max-width: 100%; overflow-x: auto;" in css


def test_cibles_tactiles_et_textes_du_telephone():
    css = lire("app.css")
    bloc = css[css.index("/* --- Téléphone, finitions"):]
    for attendu in ("body.au-feu .bas-feu .liens-feu a", "min-height: 44px", ".msg .lire-voix, .msg .copier-msg", "width: 44px; height: 36px",
                    ".pilule-conv { min-height: 44px; }", ".puce-acces span", ".segment button { min-height: 44px; }", "small.place { font-size: 13px; }",
                    "#place-feu .nom-feu small, #place-feu .nom-feu small .pancarte-texte", "white-space: normal; text-wrap: balance;",
                    ".bib-grille:has(> .bib-tuile:only-child)", "@media (max-width: 340px) { #menu a { font-size: 12px;"):
        assert attendu in bloc, attendu
    # l'état de l'agent dans la tente se lit sur le tapis
    assert "#atelier .nom-feu small" in bloc


def test_la_visionneuse_ne_lit_pas_le_bouton_copier():
    med = lire("medias.js")
    assert 'heure?.querySelectorAll("button").forEach((b) => b.remove());' in med


def test_page_de_retour_des_connexions_porte_le_logo_de_l_application():
    html = page_retour("Connecté", "C'est fait.").body.decode()
    assert '/s/flamou-avatar.svg' in html and "symbole.svg" not in html



def test_interrupteurs_et_petits_boutons_ont_une_zone_de_44_px():
    css = lire("app.css")
    assert ".interrupteur::before, .av-crayon::before, .fleche.d::before { content: \"\"; position: absolute; inset: -9px -2px; }" in css
