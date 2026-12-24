"""Boutons d'action rapide en bas du campement et de l'établi."""

from pathlib import Path

from aides.francais import en_francais

STATIQUE = Path("guilde/web/statique")


def test_boutons_campement_un_etabli_et_icones():
    js = en_francais((STATIQUE / "app.js").read_text(encoding="utf-8"))
    camp = (STATIQUE / "campement.js").read_text(encoding="utf-8")
    etabli = en_francais((STATIQUE / "etabli.js").read_text(encoding="utf-8"))
    html = (STATIQUE / "index.html").read_text(encoding="utf-8")
    sw = (STATIQUE / "sw.js").read_text(encoding="utf-8")

    assert "+ Un établi" in js
    assert "+ Salon" not in js
    assert 'aria-label="Actions rapides du campement"' in js
    assert 'class="lf-btn lf-accent" href="#/nouveau-salon"' in js
    assert 'class="lf-btn" href="#/nouvelle-tache"' in js
    assert 'class="lf-btn" href="#/agents" id="lien-agents"' in js
    assert 'lien.querySelector(".lf-lbl")' in camp

    assert 'aria-label="Actions rapides de l\'établi"' in etabli
    assert 'class="lf-btn" href="#/fils"' in etabli
    assert 'title="Nouvel établi ou nouvelle tâche"' in html
    assert html.count('src="/s/flamou-avatar.svg"') == 2
    assert 'const CACHE = "guilde-v119";' in sw


def test_boutons_campement_styles_pro_et_mode_calme():
    css = (STATIQUE / "app.css").read_text(encoding="utf-8")
    marqueur = "/* Réglages > Téléphone Android"
    assert ".bas-feu .liens-feu .lf-ic" in css
    assert ".bas-feu .liens-feu a.lf-accent .lf-ic" in css
    assert "body.moins-animations .bas-feu .liens-feu a" in css
    assert css.index(".bas-feu .liens-feu .lf-ic") < css.index(marqueur)
    assert css.index("body.moins-animations .bas-feu .liens-feu a") < css.index(marqueur)
