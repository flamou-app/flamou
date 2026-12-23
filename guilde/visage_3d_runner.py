"""Calcul du visage 3D, lancé par guilde/visage_3d.py dans l'environnement Python de l'outil (avec GNM de Google).

Usage : python visage_3d_runner.py <photo ou vidéo> <dossier de travail> <dossier des modèles GNM>
Écrit visage.glb, visage.obj et visage.json dans le dossier de travail, puis une ligne « RESULTAT:{...} ».
Codes de sortie : 3 = aucun visage, 4 = fichier illisible. Rien ne passe par Internet : tout vient des fichiers locaux."""

import json
import sys
import time
from pathlib import Path

VIDEOS = {".mp4", ".mov", ".webm", ".avi", ".mkv", ".ogv"}
IMAGES_VIDEO = 8        # une vidéo est lue sur 8 images réparties, pas image par image : un calcul reste court
COTE_MAX = 1600         # une grande photo est réduite : le visage reste net, le calcul va plus vite
V4 = "v4_0"


def chemin_sans_accents(chemin: Path) -> Path:
    """Sous Windows, OpenCV et TensorFlow Lite ouvrent mal un chemin avec des accents (dossier d'un utilisateur « Léa ») :
    le nom court de Windows (8.3), lui, n'en a pas. Ailleurs, et si Windows n'en a pas, le chemin ne change pas."""
    texte = str(chemin)
    if sys.platform != "win32" or texte.isascii():
        return chemin
    import ctypes
    taille = ctypes.windll.kernel32.GetShortPathNameW(texte, None, 0)
    if taille:
        court = ctypes.create_unicode_buffer(taille)
        if ctypes.windll.kernel32.GetShortPathNameW(texte, court, taille):
            return Path(court.value)
    return chemin


def lire_images(chemin: Path) -> list[tuple[float, object]]:
    """(seconde, image RGB) : la photo, ou quelques images réparties dans la vidéo."""
    import cv2
    import numpy as np
    if chemin.suffix.lower() in VIDEOS:
        film = cv2.VideoCapture(str(chemin_sans_accents(chemin)))
        total = int(film.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        cadence = film.get(cv2.CAP_PROP_FPS) or 25.0
        if total <= 0:
            raise SystemExit(_sortie(4, "IMAGE_ILLISIBLE"))
        brutes = []
        for i in range(IMAGES_VIDEO):
            n = int((i + 0.5) * total / IMAGES_VIDEO)
            film.set(cv2.CAP_PROP_POS_FRAMES, n)
            ok, image = film.read()
            if ok:
                brutes.append((n / cadence, image))
        film.release()
    else:
        # lue depuis les octets : cv2.imread ne sait pas ouvrir un chemin avec des accents sous Windows
        image = cv2.imdecode(np.fromfile(str(chemin), dtype=np.uint8), cv2.IMREAD_COLOR)
        brutes = [(0.0, image)] if image is not None else []
    if not brutes:
        raise SystemExit(_sortie(4, "IMAGE_ILLISIBLE"))
    out = []
    for temps, image in brutes:
        h, w = image.shape[:2]
        if max(h, w) > COTE_MAX:
            echelle = COTE_MAX / max(h, w)
            image = cv2.resize(image, (int(w * echelle), int(h * echelle)), interpolation=cv2.INTER_AREA)
        out.append((temps, cv2.cvtColor(image, cv2.COLOR_BGR2RGB)))
    return out


def _sortie(code: int, message: str) -> int:
    print(message, file=sys.stderr)
    return code


def memoire_pic_mo() -> int | None:
    try:
        import resource
        return int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024)      # Linux : en ko
    except (ImportError, ValueError):
        return None


def main(entree: str, travail: str, modeles: str) -> int:
    debut = time.monotonic()
    entree, travail, modeles = Path(entree), Path(travail), chemin_sans_accents(Path(modeles))
    images = lire_images(entree)

    import numpy as np
    import trimesh
    from gnm.prediction.predictors import gmr, landmarks
    from gnm.prediction.predictors.detectors import iterative_detector
    from gnm.shape import gnm_numpy
    from gnm.shape.conversion.openxr import openxr_conversion

    tete = gnm_numpy.GNM.from_custom_file(modeles / "gnm-v4" / V4 / "gnm_head.npz")
    tete_xr = gnm_numpy.GNM.from_custom_file(modeles / "gnm-v4" / V4 / "gnm_openxr_head.npz")
    repere = landmarks.LandmarkModel.from_custom_dir(str(modeles / "glr-v4" / V4 / "tflite" / "glr_head_small"))
    calcul = gmr.GMRModel.from_custom_dir(str(modeles / "gmr-v4" / V4 / "tflite" / "gmr_head"))
    detecteur = iterative_detector.IterativeDetector(model=repere)
    expressions = openxr_conversion.OpenXRConversion.from_remote(
        gnm_numpy.GNMMajorVersion.V4, pca_gnm=tete, openxr_gnm=tete_xr,
        model_path=str(modeles / "gnm-expression-mapper-v4" / V4 / "tflite" / "gnm_head_pca_to_openxr" / "model.tflite"))

    trouves = []       # (seconde, identité, expression, rotations)
    for temps, image in images:
        boites = detecteur.predict_from_image(image)
        if not boites:
            continue
        roi = calcul.roi_from_box(boites[0])
        p = calcul.predict_from_rois([image], [roi])
        trouves.append((temps, np.asarray(p.identity[0]), np.asarray(p.expression[0]), np.asarray(p.rotations[0])))
    if not trouves:
        return _sortie(3, "AUCUN_VISAGE")

    identite = np.mean([t[1] for t in trouves], axis=0)       # une vidéo : la même personne sur toutes les images
    sommets = np.asarray(tete(identity=identite, expression=trouves[0][2]))
    maillage = trimesh.Trimesh(vertices=sommets, faces=np.asarray(tete.triangles), process=False)
    maillage.export(travail / "visage.glb")
    maillage.export(travail / "visage.obj")

    def blendshapes(expression) -> dict:
        valeurs = np.asarray(expressions.pca_to_openxr(expression)).reshape(-1)
        return {nom: round(float(v), 4) for nom, v in zip(tete_xr.expression_names, valeurs, strict=True)}

    sortie = {"source": "Google GNM Head v4 (Apache 2.0)",
              "norme": "OpenXR XR_ANDROID_face_tracking : 68 valeurs entre 0 et 1",
              "blendshapes": blendshapes(trouves[0][2])}
    if len(images) > 1:
        sortie["images"] = [{"seconde": round(t, 2), "blendshapes": blendshapes(e)} for t, _, e, _ in trouves]
    (travail / "visage.json").write_text(json.dumps(sortie, ensure_ascii=False, indent=1), encoding="utf-8")
    print("RESULTAT:" + json.dumps({"images_lues": len(images), "visages_trouves": len(trouves), "sommets": int(sommets.shape[0]),
                                    "calcul_s": round(time.monotonic() - debut, 1), "memoire_pic_mo": memoire_pic_mo()}))
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:4]))

