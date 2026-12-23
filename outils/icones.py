"""Génère les icônes PNG à partir du logo (statique/icone.svg et symbole.svg). À relancer seulement si le logo change :
python outils/icones.py [chemin de Chromium ou Chrome]. Le navigateur dessine, ce script découpe ; le dessin de Flamou
dans icone.svg est celui de flamou-avatar.svg, en entier.

- icone-32, 192, 512 et extension/icones : le logo, coins arrondis et transparents ;
- icone-pleine-192, 512 : fond jusqu'au bord et flamme plus petite, pour le téléphone qui découpe en rond, en goutte ou en
  carré (tout le dessin tient dans le cercle sûr, 80 % de la largeur) ;
- docs/maquettes/logo/final : les mêmes, en 32, 192 et 512 ;
- bureau/icons et construction/cote.bmp : la fenêtre, le fichier Windows et l'installateur (demande Pillow) ;
- pastille-96 : la silhouette seule, pour la barre de notifications d'Android (qui ne garde que la transparence).
"""

import re
import shutil
import struct
import subprocess
import sys
import tempfile
import zlib
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
WEB = RACINE / "guilde" / "web" / "statique"
EXT = RACINE / "extension" / "icones"


def pleine(svg: str) -> str:
    """Le fond jusqu'au bord, et la flamme réduite autour du centre."""
    svg = svg.replace('rx="22" ', "")
    return re.sub(r'<g transform="translate\([^"]*"', '<g transform="translate(15 9.6) scale(.7)"', svg, count=1)


def petite(svg: str) -> str:
    """Jusqu'à 32 px : Flamou remplit le carré, sans la lueur au sol, pour rester lisible."""
    svg = re.sub(r'<g class="lueur-foyer">.*?</g>', "", svg, count=1, flags=re.S)
    return re.sub(r'<g transform="translate\([^"]*"', '<g transform="translate(3 -4.3) scale(.94)"', svg, count=1)


def selon(svg: str, taille: int) -> str:
    return petite(svg) if taille <= 32 else svg


def silhouette(symbole: str) -> str:
    """Flamme et bûches en blanc, yeux évidés."""
    flamme = re.search(r'<path d="(M52 11[^"]+)"', symbole).group(1)
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="4 4 92 92"><defs><mask id="m"><rect width="100" height="100" fill="#fff"/>'
            '<ellipse cx="42" cy="61" rx="5" ry="8"/><ellipse cx="58" cy="61" rx="5" ry="8"/></mask></defs>'
            f'<path d="{flamme}" fill="#fff" mask="url(#m)"/><path d="M27 90L73 90" stroke="#fff" stroke-width="7" stroke-linecap="round"/></svg>')


def photographier(navigateur: str, svg: str, taille: int, sortie: Path) -> None:
    # Un dossier visible du navigateur même s'il est installé par Snap (qui ne voit ni /tmp ni les dossiers cachés).
    with tempfile.TemporaryDirectory(prefix="icones-", dir=Path.home()) as d:
        page, image = Path(d) / "i.html", Path(d) / "i.png"
        page.write_text(f'<meta charset="utf-8"><style>*{{margin:0}}svg{{display:block;width:{taille}px;height:{taille}px}}</style>{svg}', encoding="utf-8")
        subprocess.run([navigateur, "--headless=new", "--hide-scrollbars", "--default-background-color=00000000", f"--user-data-dir={d}/profil",
                        "--force-device-scale-factor=1", "--window-size=600,600", f"--screenshot={image}", page.as_uri()],
                       check=True, capture_output=True, timeout=60)
        sortie.parent.mkdir(parents=True, exist_ok=True)
        sortie.write_bytes(couper(image.read_bytes(), taille))


def couper(png: bytes, taille: int) -> bytes:
    """Garde le carré en haut à gauche d'une capture RVBA (la fenêtre d'un navigateur a une taille minimale)."""
    largeur, _, prof, genre = struct.unpack(">IIBB", png[16:26])
    assert (prof, genre) == (8, 6), "capture RVBA attendue"
    donnees, i = b"", 8
    while i < len(png):
        n, t = struct.unpack(">I4s", png[i:i + 8])
        donnees += png[i + 8:i + 8 + n] if t == b"IDAT" else b""
        i += n + 12
    brut, pas, avant, lignes = zlib.decompress(donnees), largeur * 4, bytearray(largeur * 4), []
    for y in range(taille):
        filtre, ligne = brut[y * (pas + 1)], bytearray(brut[y * (pas + 1) + 1:(y + 1) * (pas + 1)])
        for x in range(pas):
            a, b, c = ligne[x - 4] if x >= 4 else 0, avant[x], avant[x - 4] if x >= 4 else 0
            p = a + b - c
            paeth = min((abs(p - a), 0, a), (abs(p - b), 1, b), (abs(p - c), 2, c))[2]
            ligne[x] = (ligne[x] + (0, a, b, (a + b) // 2, paeth)[filtre]) & 255
        lignes.append(bytes(ligne[:taille * 4]))
        avant = ligne

    def bloc(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))
    return (b"\x89PNG\r\n\x1a\n" + bloc(b"IHDR", struct.pack(">IIBBBBB", taille, taille, 8, 6, 0, 0, 0))
            + bloc(b"IDAT", zlib.compress(b"".join(b"\0" + x for x in lignes), 9)) + bloc(b"IEND", b""))


def bureau(nav: str, icone: str) -> None:
    """L'icône de la fenêtre et du fichier Windows (chaque taille dessinée à part, donc nette), et l'image de côté de l'installateur."""
    from io import BytesIO

    from PIL import Image

    def dessin(svg: str, taille: int) -> Image.Image:
        with tempfile.TemporaryDirectory() as d:
            photographier(nav, svg, taille, Path(d) / "i.png")
            return Image.open(BytesIO((Path(d) / "i.png").read_bytes())).convert("RGBA")

    dossier = RACINE / "bureau" / "icons"
    dessin(icone, 512).save(dossier / "icone.png", optimize=True)
    tailles = (256, 128, 64, 48, 32, 24, 16)
    grande, *autres = (dessin(selon(icone, t), t) for t in tailles)
    grande.save(dossier / "icone.ico", sizes=[(t, t) for t in tailles], append_images=autres)
    # l'image de côté de l'installateur Windows : la nuit du campement (cote-fond.png, dessinée par decor.js), la lueur du feu, Flamou et son nom
    fond = (RACINE / "construction" / "cote-fond.png").read_bytes()
    seul = re.sub(r"<rect [^>]*/>", "", icone, count=1)
    with tempfile.TemporaryDirectory(prefix="icones-", dir=Path.home()) as d:
        page, image = Path(d) / "i.html", Path(d) / "i.png"
        (Path(d) / "fond.png").write_bytes(fond)
        page.write_text(f"""<meta charset="utf-8"><style>*{{margin:0}}body{{width:328px;height:628px;position:relative;overflow:hidden;background:url(fond.png) 0 0/328px 628px}}
i{{position:absolute;inset:0;background:radial-gradient(ellipse 190px 150px at 50% 416px,#ff8a3d6b,#ff8a3d24 50%,transparent),linear-gradient(transparent 70%,#0a0e18e0)}}
svg{{position:absolute;left:44px;top:246px;width:240px;height:240px}}
b{{position:absolute;left:0;right:0;top:512px;text-align:center;font:700 46px Inter,"Ubuntu Sans",Ubuntu,sans-serif;letter-spacing:-.02em;color:#FFF3E2}}</style><i></i>{seul}<b>Flamou</b>""", encoding="utf-8")
        subprocess.run([nav, "--headless=new", "--hide-scrollbars", f"--user-data-dir={d}/profil", "--force-device-scale-factor=1",
                        "--window-size=600,700", f"--screenshot={image}", page.as_uri()], check=True, capture_output=True, timeout=60)
        Image.open(image).convert("RGB").crop((0, 0, 328, 628)).save(RACINE / "construction" / "cote.bmp")


if __name__ == "__main__":
    nav = sys.argv[1] if len(sys.argv) > 1 else next(filter(None, map(shutil.which, ("chromium", "google-chrome", "chrome"))), None)
    if not nav:
        sys.exit("Chromium ou Chrome introuvable : donne son chemin.")
    icone, symbole = ((WEB / n).read_text(encoding="utf-8") for n in ("icone.svg", "symbole.svg"))
    for t in (32, 192, 512):
        photographier(nav, selon(icone, t), t, WEB / f"icone-{t}.png")
        shutil.copyfile(WEB / f"icone-{t}.png", RACINE / "docs/maquettes/logo/final" / f"icone-{t}.png")
    for t in (192, 512):
        photographier(nav, pleine(icone), t, WEB / f"icone-pleine-{t}.png")
    photographier(nav, silhouette(symbole), 96, WEB / "pastille-96.png")
    for t in (16, 32, 48, 128):
        photographier(nav, selon(icone, t), t, EXT / f"icone-{t}.png")
    bureau(nav, icone)
