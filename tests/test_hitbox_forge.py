"""La zone cliquable de la forge suit son dessin visible, sans le vide transparent du cadre #forge."""

import re
from pathlib import Path

STATIQUE = Path("guilde/web/statique")
VB = (-40, -50, 350, 245)          # viewBox du dessin de la forge (forge.js)


def _css():
    return (STATIQUE / "app.css").read_text(encoding="utf-8")


def _polygone():
    m = re.search(r"#place-feu #forge:not\(:empty\)::before\s*\{[^}]*clip-path:\s*polygon\(([^)]*)\)", _css())
    assert m, "la forme cliquable de la forge (::before découpé en polygone) manque"
    pts = []
    for paire in m.group(1).split(","):
        x, y = (float(v.strip().rstrip("%")) for v in paire.split())
        pts.append((VB[0] + x / 100 * VB[2], VB[1] + y / 100 * VB[3]))
    return pts


def _dedans(pts, x, y):
    dedans = False
    for i in range(len(pts)):
        (x1, y1), (x2, y2) = pts[i], pts[i - 1]
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            dedans = not dedans
    return dedans


def test_le_cadre_et_les_calques_de_la_forge_ne_prennent_plus_les_clics():
    css = _css()
    assert "#place-feu #forge { pointer-events: auto; }" not in css          # l'ancienne règle rendait tout le cadre cliquable
    assert re.search(r"#place-feu #forge, #place-feu #forge > \* \{ pointer-events: none; \}", css)
    # le Forgeron et son écriteau restent cliquables (bulle de dialogue, clavier)
    assert re.search(r"#place-feu #forge > \.autour, #place-feu #forge \.nom-feu \{ pointer-events: auto; \}", css)
    assert re.search(r"#place-feu #forge:not\(:empty\)::before\s*\{[^}]*pointer-events: auto", css)


def test_la_zone_cliquable_suit_le_dessin():
    pts = _polygone()
    # du vide transparent, autrefois cliquable : au-dessus du râtelier, au-dessus de l'enclume, à gauche de la cheminée, sous le soufflet
    for x, y in ((260, -30), (180, 20), (0, 0), (-30, 180), (300, 0)):
        assert not _dedans(pts, x, y), f"({x}, {y}) est du vide mais reste cliquable"
    # le dessin lui-même reste cliquable : soufflet, cheminée, foyer, enclume, Forgeron, râtelier, sol
    for x, y in ((-55, 131), (69, 10), (69, 100), (190, 150), (246, 140), (260, 100), (150, 186)):
        assert _dedans(pts, x, y), f"({x}, {y}) fait partie du dessin mais n'est plus cliquable"
    aire = abs(sum(pts[i][0] * pts[i - 1][1] - pts[i - 1][0] * pts[i][1] for i in range(len(pts)))) / 2
    assert aire < 0.65 * VB[2] * VB[3]


def test_le_deplacement_de_la_forge_part_toujours_de_la_forge():
    js = (STATIQUE / "campement.js").read_text(encoding="utf-8")
    assert 'target.closest("#forge")' in js
