"""Lire exactement le texte d'une image (OCR), avec PP-OCRv6 : un programme à part, lancé pour quelques images puis refermé.

    python -I ocr.py DOSSIER_DES_MODELES image…      → une ligne JSON par image : {"lignes": […], "douteuses": […]}

Il tourne avec le Python de l'outil (onnxruntime, numpy, pillow), jamais avec celui de Flamou : une image inconnue ou piégée
ne touche que lui. Deux petits modèles : l'un trouve les lignes de texte, l'autre les lit. Tout reste sur le processeur.
"""

import json
import sys
from pathlib import Path

PIXELS_MAX = 60_000_000
COTE_MAX = 1920                 # au-delà, l'image est réduite pour trouver les lignes (elles sont lues à pleine taille)
LIGNES_MAX = 1500
DOUTE, ILLISIBLE = 0.85, 0.5


def alphabet(yml: Path) -> list[str]:
    """Les caractères du modèle, dans l'ordre : la liste « character_dict » de son fichier inference.yml."""
    out, dedans = [""], False
    for ligne in yml.read_text(encoding="utf-8").split("\n"):
        if ligne.strip() == "character_dict:":
            dedans = True
        elif dedans:
            if not ligne.lstrip(" ").startswith("- "):
                break
            v = ligne.lstrip(" ")[2:]
            out.append(v[1:-1].replace("''", "'") if len(v) > 1 and v[0] == v[-1] == "'" else json.loads(v) if len(v) > 1 and v[0] == v[-1] == '"' else v)
    return [*out, " "]


def taches(np, masque):
    """Les taches d'un masque, chacune par ses bouts de ligne (y, x début, x fin)."""
    m = np.pad(masque.astype(np.int8), ((0, 0), (1, 1)))
    d = np.diff(m, axis=1)
    (y, a), (_, b) = np.nonzero(d == 1), np.nonzero(d == -1)
    parent = list(range(len(y)))

    def tete(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    debut = np.searchsorted(y, np.arange(masque.shape[0] + 1)).tolist()
    al, bl = a.tolist(), b.tolist()
    for r in range(1, masque.shape[0]):
        i, fi, j, fj = debut[r - 1], debut[r], debut[r], debut[r + 1]
        while i < fi and j < fj:
            if al[i] <= bl[j] and al[j] <= bl[i]:
                ri, rj = tete(i), tete(j)
                parent[max(ri, rj)] = min(ri, rj)
            if bl[i] < bl[j]:
                i += 1
            else:
                j += 1
    groupes = {}
    for i in range(len(y)):
        groupes.setdefault(tete(i), []).append(i)
    return [(y[g], a[g], b[g]) for g in groupes.values()]


def rectangle(np, points):
    """Le plus petit rectangle, même penché, autour des points : centre, largeur, hauteur, angle (la largeur est le grand côté)."""
    p = np.unique(points, axis=0).astype(float)

    def moitie(q):
        h = []
        for x in q:
            while len(h) > 1 and (h[-1][0] - h[-2][0]) * (x[1] - h[-2][1]) - (h[-1][1] - h[-2][1]) * (x[0] - h[-2][0]) <= 0:
                h.pop()
            h.append(x)
        return h[:-1]
    e = np.array(moitie(p.tolist()) + moitie(p[::-1].tolist()))
    c = np.roll(e, -1, axis=0) - e
    t = np.unique(np.arctan2(c[:, 1], c[:, 0]) % (np.pi / 2))
    u, v = np.stack([np.cos(t), np.sin(t)]), np.stack([-np.sin(t), np.cos(t)])
    pu, pv = e @ u, e @ v
    lu, lv = np.ptp(pu, axis=0), np.ptp(pv, axis=0)
    k = int((lu * lv).argmin())
    mu, mv = (pu[:, k].max() + pu[:, k].min()) / 2, (pv[:, k].max() + pv[:, k].min()) / 2
    centre, a, l, h = mu * u[:, k] + mv * v[:, k], float(t[k]), float(lu[k]), float(lv[k])
    if h > l:
        l, h, a = h, l, a - np.pi / 2
    return centre, l, h, a


class Lecteur:
    def __init__(self, dossier: Path):
        import numpy
        import onnxruntime
        self.np = numpy
        o = onnxruntime.SessionOptions()
        o.intra_op_num_threads = 4
        o.enable_cpu_mem_arena = False           # moins vite de très peu, mais la mémoire est rendue d'une ligne à l'autre
        self.trouver, self.lire = (onnxruntime.InferenceSession(str(dossier / n / "inference.onnx"), o, providers=["CPUExecutionProvider"]) for n in ("lignes", "texte"))
        self.signes = alphabet(dossier / "texte" / "inference.yml")

    def cadres(self, image) -> list:
        np = self.np
        k = min(1.0, COTE_MAX / max(image.size))
        l, h = (max(32, round(x * k / 32) * 32) for x in image.size)
        x = np.asarray(image.resize((l, h)), dtype=np.float32)[:, :, ::-1] / 255
        x = ((x - np.float32([.485, .456, .406])) / np.float32([.229, .224, .225])).transpose(2, 0, 1)[None]
        carte = self.trouver.run(None, {self.trouver.get_inputs()[0].name: x})[0][0, 0]
        cumul = np.pad(np.cumsum(carte, axis=1), ((0, 0), (1, 0)))
        ex, ey = image.width / l, image.height / h
        out = []
        for y, a, b in taches(np, carte > 0.2):
            if len(y) < 3 or (cumul[y, b] - cumul[y, a]).sum() / (b - a).sum() < 0.45:
                continue
            pts = np.concatenate([np.stack([u, v], 1) for u in (a, b) for v in (y, y + 1)])
            c, lg, ht, angle = rectangle(np, pts)
            marge = lg * ht * 1.4 / (2 * (lg + ht))              # le modèle rend le cœur de la ligne : on l'élargit
            out.append((c * [ex, ey], (lg + 2 * marge) * ex, (ht + 2 * marge) * ey, angle))
        return sorted(out, key=lambda c: -c[1])[:LIGNES_MAX]

    def ligne(self, image, cadre, a_l_envers: bool = False) -> tuple[str, float]:
        from PIL import Image
        np = self.np
        c, l, h, t = cadre
        if a_l_envers:
            t += np.pi
        u, v = np.array([np.cos(t), np.sin(t)]) * l / 2, np.array([-np.sin(t), np.cos(t)]) * h / 2
        large = min(4800, max(16, round(48 * l / h)))
        coins = [float(x) for p in (c - u - v, c - u + v, c + u + v, c + u - v) for x in p]
        x = image.transform((large, 48), Image.Transform.QUAD, coins, Image.Resampling.BICUBIC) if h <= 96 else \
            image.transform((max(16, round(l)), max(16, round(h))), Image.Transform.QUAD, coins, Image.Resampling.BICUBIC).resize((large, 48))
        x = (np.asarray(x, dtype=np.float32)[:, :, ::-1] / 127.5 - 1).transpose(2, 0, 1)
        x = np.pad(x, ((0, 0), (0, 0), (0, max(0, 320 - large))))[None]
        z = self.lire.run(None, {self.lire.get_inputs()[0].name: x})[0][0]
        i, s = z.argmax(1), z.max(1)
        garde = (i != 0) & (i != np.concatenate([[0], i[:-1]]))
        return "".join(self.signes[k] for k in i[garde]), float(s[garde].mean()) if garde.any() else 0.0

    def image(self, chemin: str) -> dict:
        from PIL import Image, ImageOps
        np = self.np
        Image.MAX_IMAGE_PIXELS = PIXELS_MAX
        with Image.open(chemin, formats=("PNG", "JPEG", "WEBP", "GIF")) as im:
            if im.width * im.height > PIXELS_MAX:
                raise ValueError("image trop grande")
            im = ImageOps.exif_transpose(im)
            if im.mode != "RGB":
                fond = Image.new("RGB", im.size, "white")              # un texte noir sur fond transparent reste lisible
                rgba = im.convert("RGBA")
                fond.paste(rgba, mask=rgba.getchannel("A"))
                im = fond
        cadres = self.cadres(im)
        if not cadres:
            return {"lignes": [], "douteuses": []}
        # Page couchée ou à l'envers : les six plus longues lignes, lues dans les deux sens, disent lequel est le bon.
        longues = cadres[:6]
        if sum(l for _, l, h, t in longues if abs(np.sin(t)) > 0.7) > sum(l for _, l, h, t in longues) / 2:
            im = im.rotate(90, expand=True)
            cadres = self.cadres(im)
            longues = cadres[:6]
        if sum(self.ligne(im, c, True)[1] * c[1] for c in longues) > sum(self.ligne(im, c)[1] * c[1] for c in longues):
            im = im.rotate(180)
            cadres = self.cadres(im)
        pente = float(np.median([t for _, _, _, t in cadres[:12] if abs(t) < 0.6] or [0]))
        lus = []
        for c in cadres:
            texte, sur = self.ligne(im, c)
            if texte.strip() and sur >= ILLISIBLE:
                x, y = c[0]
                lus.append((float(y * np.cos(pente) - x * np.sin(pente)), float(x * np.cos(pente) + y * np.sin(pente)) - c[1] / 2, c[2], texte.strip(), sur))
        lus.sort()
        rangs = []
        for r in lus:                          # ce qui est à la même hauteur est sur la même ligne (colonnes d'un tableau)
            if rangs and abs(r[0] - sum(q[0] for q in rangs[-1]) / len(rangs[-1])) < 0.5 * min(r[2], rangs[-1][0][2]):
                rangs[-1].append(r)
            else:
                rangs.append([r])
        lignes = [("   ".join(q[3] for q in sorted(r, key=lambda q: q[1])), min(q[4] for q in r)) for r in rangs]
        return {"lignes": [t for t, _ in lignes], "douteuses": [t for t, s in lignes if s < DOUTE][:20]}


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        lecteur = Lecteur(Path(sys.argv[1]))
        for f in sys.argv[2:]:
            print(json.dumps(lecteur.image(f), ensure_ascii=False), flush=True)
    except Exception as e:      # noqa: BLE001 — une phrase, pas une trace
        sys.exit(f"{type(e).__name__} : {e}"[:300])
