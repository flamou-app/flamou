"""Les modèles que Guilde conseille, et lesquels proposer à ce PC (liste validée par l'utilisateur : docs/MODELES-CONSEILLES.md).

Chaque fichier est figé : dépôt, version exacte (revision), taille, empreinte. Guilde ne reçoit donc que ce qui a été relu,
même si le dépôt change. Tous : licence Apache 2.0, appels d'outils prévus par l'auteur, long contexte, images comprises.

memoire : ce qu'il faut prévoir, carte et PC réunis (poids, contexte de travail, marge). Pour Qwen4, 11,5 Go de plus restent
sur le disque et sont lus au besoin (voir profils.QWEN4.moteur) : ils se téléchargent mais ne comptent pas ici.

Changer un modèle : relever taille et empreinte sur sa page (« Files »), mettre à jour la proposition, puis les essais.
"""

from dataclasses import dataclass
from pathlib import PurePosixPath

from . import machine as pc

GO = pc.GO
# Ce qu'une carte annoncée « 8 Go », « 12 Go » ou « 16 Go » déclare vraiment est un peu en dessous.
CARTE_8, CARTE_12, CARTE_16, CARTE_24 = 7.5 * GO, 11.5 * GO, 15.5 * GO, 23.0 * GO
MEMOIRE_GRANDE = 40 * GO         # PC 48 Go et plus (environ 45 Gio vus par Linux)
MEMOIRE_MAC_UNIFIEE = 30 * GO    # Mac Apple Silicon 32 Go et plus (mémoire unifiée)
MEMOIRE_MINI_LOCAL = 7 * GO      # en dessous : un modèle local ferait swapper le PC
DISQUE_MINI_LOCAL = 6 * GO       # en dessous : même le plus petit modèle + marge ne tient pas
MMPROJ_QWEN4_LEGER = "mmproj-Qwen4-35B-A3B-Q8_0.gguf"
MMPROJ_MUSE_GLIMMER = "mmproj-Muse-Glimmer-1.5-30B-Q8_0.gguf"


@dataclass(frozen=True)
class Modele:
    id: str
    nom: str
    complet: str                                    # le nom donné par son auteur
    pour: str
    memoire: int
    depot: str
    revision: str
    fichiers: tuple[tuple[str, int, str], ...]      # (chemin, octets, sha256) ; le dernier : de quoi voir les images
    licence: str = "Apache 2.0"

    @property
    def octets(self) -> int:
        return sum(f[1] for f in self.fichiers)

    @property
    def dossier(self) -> str:
        """Son dossier sur le PC, et donc son identifiant parmi les modèles locaux."""
        return PurePosixPath(self.fichiers[0][0]).name.removesuffix(".gguf").removesuffix("-00001-of-00002")

    def plan(self) -> dict:
        return {"depot": self.depot, "revision": self.revision,
                "fichiers": [{"nom": n, "taille": t, "sha256": s} for n, t, s in self.fichiers]}


def _qwen4(id_: str, nom: str, pour: str, memoire: int, variante: str, octets: int, sha: str,
           octets2: int = 11520258240,
           sha2: str = "419b93856e79a6f2338160d98d3b6b75042c57786af92c3010405b7b808dc4b4") -> Modele:
    base = f"{variante}/Qwen4-35B-A3B-{variante}"
    return Modele(id_, nom, "Qwen4 35B A3B", pour, memoire * GO, "unsloth/Qwen4-35B-A3B-GGUF", "3260a77d6f04ad2a5b227b1915b6a1d148140fad", (
        (f"{base}-00001-of-00002.gguf", octets, sha),
        (f"{base}-00002-of-00002.gguf", octets2, sha2),
        ("mmproj-F16.gguf", 899283200, "3805de49141d2695d7d399ec67766b9f9d9b5f7b00050c1f3e78b3793be77ac6")))


PETIT = Modele("qwen35-petit", "Qwen3.5 petit", "Qwen3.5 4B", "Dépanne, et fait de petites tâches.", 5 * GO,
               "unsloth/Qwen3.5-4B-GGUF", "e87f176479d0855a907a41277aca2f8ee7a09523", (
                   ("Qwen3.5-4B-Q4_K_M.gguf", 2740937888, "00fe7986ff5f6b463e62455821146049db6f9313603938a70800d1fb69ef11a4"),
                   ("mmproj-F16.gguf", 672423616, "cd88edcf8d031894960bb0c9c5b9b7e1fea6ebee02b9f7ce925a00d12891f864")))
MOYEN = Modele("qwen35-moyen", "Qwen3.5 moyen", "Qwen3.5 9B", "À l'aise pour le quotidien.", 8 * GO,
               "unsloth/Qwen3.5-9B-GGUF", "3885219b6810b007914f3a7950a8d1b469d598a5", (
                   ("Qwen3.5-9B-Q4_K_M.gguf", 5680522464, "03b74727a860a56338e042c4420bb3f04b2fec5734175f4cb9fa853daf52b7e8"),
                   ("mmproj-F16.gguf", 918166080, "f70dc3509053962b0d0d3ee8a7eacebf5d60aa560cad78254ae8698516ae029f")))
GEMMA = Modele("gemma4", "Gemma 4", "Gemma 4 12B, de Google", "D'une autre famille que Qwen : une autre façon de répondre.", 10 * GO,
               "google/gemma-4-12B-it-qat-q4_0-gguf", "29d097773436b69ff9feafd636ab4cf873786537", (
                   ("gemma-4-12b-it-qat-q4_0.gguf", 6975879296, "93567e57a8fe10b23569b9d9ec38cd005deedf71e29477c421a4b83f418a538b"),
                   ("mmproj-gemma-4-12b-it-qat-q4_0.gguf", 175115616, "cb018338a7538a9814d994bfe54644c71eb7ed54e31eae2f721e45fd3c260da7")))
LEGER = _qwen4("qwen4-leger", "Qwen4 léger", "L'essentiel de Qwen4, avec moins de mémoire.", 19, "UD-IQ3_XXS", 17214963808,
               "baf836c679dd4613b4a91948a70e9aa7ca7ce4f5195083f9e46b60b6c0cd9f30")
EQUILIBRE = _qwen4("qwen4-equilibre", "Qwen4 équilibré", "Le meilleur compromis pour des agents.", 23, "UD-IQ4_XS", 20516282464,
                   "9ac1d6d207656af457571f7acd06896f0af1a71c40cd14ea1c99d2c1d2bd1832")
COMPLET = _qwen4("qwen4-complet", "Qwen4 complet", "Le plus fidèle, et le plus gourmand.", 27, "UD-Q4_K_XL", 24719106144,
                 "df7f699db92f4950ec820c89925eb40d912ea6a4c3f0388610b37ffe8a9421e6")
EXPERT = _qwen4("qwen4-q6", "Qwen4 haute précision", "Le plus juste en français et en outils, pour PC à grande mémoire.", 30,
                "UD-Q6_K_XL", 30450999392, "106ea147064cf7844dd3c078c294542cdf71280bb71cd9fed33a3cfebbf41f33",
                octets2=21760487616, sha2="537fac733dd303202d4d13e517fd27eb0726b4e6452a45ae6540fa5db067ba0e")
MUSE_GLIMMER = Modele(
    "muse-glimmer-1.5-q4", "Muse Glimmer 1.5", "Muse Glimmer 1.5 30B, de Meta",
    "Très fort en code, outils et vision ; idéal avec 24 Go de carte graphique ou un Mac 32 Go.", 20 * GO,
    "unsloth/Muse-Glimmer-1.5-30B-GGUF", "2f2d818a542e31d00203291df69713c8fbbf11bf", (
        ("Muse-Glimmer-1.5-30B-UD-Q4_K_XL.gguf", 15686273120, "638bff03d01a73b9a6efb869f8044e629f42664e947d1fc41956cdc192d584fa"),
        (MMPROJ_MUSE_GLIMMER, 2055298080, "c4710bf65bd1434e801932207a8912944b0b00153c748949fd76b266f7e5eb48")))

MODELES = (PETIT, MOYEN, GEMMA, LEGER, EQUILIBRE, COMPLET, EXPERT, MUSE_GLIMMER)
PAR_ID = {m.id: m for m in MODELES}
PAR_DOSSIER = {m.dossier: m for m in MODELES}
CLE = "cle"                  # « une clé d'API » : pas un modèle, mais un choix comme un autre


def choisir(machine: dict) -> tuple[list[tuple[str, str]], str]:
    """([(place, id)], id conseillé) : deux ou trois choix pour ce PC, du plus rapide au meilleur, et celui proposé en un clic."""
    carte = (machine["carte"] or {}).get("memoire", 0)
    mac_unifie = (not carte and (machine.get("plateforme") == "macos" or (machine.get("api_gpu") or {}).get("metal"))
                  and machine["memoire"] >= MEMOIRE_MAC_UNIFIEE)

    def tient(m: Modele) -> bool:
        return m.memoire <= machine["utile"]
    if carte >= CARTE_24 and tient(MUSE_GLIMMER):
        return [("Rapide", LEGER.id), ("Équilibré", EQUILIBRE.id), ("Meilleur", MUSE_GLIMMER.id)], MUSE_GLIMMER.id
    if mac_unifie and tient(MUSE_GLIMMER):
        return [("Rapide", GEMMA.id), ("Équilibré", EQUILIBRE.id), ("Meilleur", MUSE_GLIMMER.id)], MUSE_GLIMMER.id
    if carte >= CARTE_12 and machine["memoire"] >= MEMOIRE_GRANDE and tient(EXPERT):
        return [("Rapide", GEMMA.id), ("Équilibré", EQUILIBRE.id), ("Meilleur", EXPERT.id)], EXPERT.id
    if not carte:
        if tient(LEGER):
            return [("Rapide", PETIT.id), ("Équilibré", LEGER.id), ("Meilleur", CLE)], LEGER.id
        if pc.avis(machine, PETIT.memoire)["niveau"] == "non":
            return [("Conseillé", CLE)], CLE
        return [("Rapide", CLE), ("Équilibré", PETIT.id), *([("Meilleur", MOYEN.id)] if tient(MOYEN) else [])], CLE
    if not tient(LEGER):
        meilleur = GEMMA.id if carte >= CARTE_12 and tient(GEMMA) else CLE
        if carte >= CARTE_8 and tient(MOYEN):
            return [("Rapide", PETIT.id), ("Équilibré", MOYEN.id), ("Meilleur", meilleur)], MOYEN.id
        if not tient(PETIT):
            return [("Rapide", CLE), ("Équilibré", PETIT.id)], CLE
        return [("Rapide", PETIT.id), *([("Équilibré", MOYEN.id)] if tient(MOYEN) else []), ("Meilleur", CLE)], PETIT.id
    conseille = EQUILIBRE if tient(EQUILIBRE) else LEGER
    if carte >= CARTE_16:
        rapides = [LEGER.id] if tient(COMPLET) else [GEMMA.id]
    else:
        rapides = [MOYEN.id, GEMMA.id] if carte >= CARTE_12 else [MOYEN.id] if carte >= CARTE_8 else [PETIT.id]
    return [*(("Rapide", i) for i in rapides), ("Équilibré", conseille.id), *([("Meilleur", COMPLET.id)] if tient(COMPLET) else [])], conseille.id


def plan_pour_machine(machine: dict, conseille: str, moteur: bool = True, plein: bool = False) -> dict:
    """Calcule la stratégie et le plan de lancement optimal selon la taille du PC (du très petit au gros PC)."""
    carte = (machine.get("carte") or {}).get("memoire", 0)
    memoire = machine.get("memoire", 0)
    disque = machine.get("disque_libre", 0)

    # 1. Très petite config, disque saturé ou pas de moteur -> IA externe ou autre PC du réseau
    if not moteur or memoire < MEMOIRE_MINI_LOCAL or disque < DISQUE_MINI_LOCAL or (conseille == CLE and plein):
        return {
            "strategie": "externe_ou_reseau",
            "plan_lancement": {
                "modele_id": CLE, "contexte": None, "kv": None, "ctk": None, "ctv": None,
                "ncmoe": None, "vision": "externe", "mmproj": None, "veille_s": None,
                "slots_auto": False, "vitesse_estimee_toks": None, "vram_marge_estimee_mio": None,
            },
            "modeles_specialises": [
                {"role": "texte_outils", "modele": "IA externe (clé API) ou autre PC du réseau", "mode": "actif", "memoire_go": 0.0},
            ],
            "verdict_simple": "Ce PC est un peu juste pour héberger une IA tout seul : branche une clé d'API ou un autre PC du réseau pour garder tout fluide.",
        }

    # 2. Grosse carte (>= 24 Go VRAM) ou Mac Apple Silicon (>= 32 Go unifié) -> Muse Glimmer 1.5 (30B dense)
    if conseille == MUSE_GLIMMER.id:
        return {
            "strategie": "mono_expert",
            "plan_lancement": {
                "modele_id": MUSE_GLIMMER.id, "contexte": 131072, "kv": "unifie", "ctk": "q8_0", "ctv": "q4_0",
                "ncmoe": None, "vision": "gpu", "mmproj": MMPROJ_MUSE_GLIMMER, "veille_s": 900,
                "slots_auto": True,
                "vitesse_estimee_toks": 45.0 if carte >= CARTE_24 else 22.0,
                "vram_marge_estimee_mio": 3200 if carte >= CARTE_24 else None,
            },
            "modeles_specialises": [
                {"role": "texte_outils", "modele": MUSE_GLIMMER.nom, "mode": "actif", "memoire_go": 15.7},
                {"role": "vision", "modele": "Vision GPU (mmproj Q8_0)", "mode": "actif", "memoire_go": 2.1},
                {"role": "voix", "modele": "Whisper small", "mode": "a_la_demande", "memoire_go": 0.5},
            ],
            "verdict_simple": "Ton PC a assez de mémoire dédiée ou unifiée : je te propose Muse Glimmer 1.5 (30B), très fort en code, outils et vision.",
        }

    # 2 bis. Grosse config (ex. 48 Go RAM + GPU >= 12 Go VRAM) -> Qwen4 haute précision 131k unifié + vision GPU
    if conseille == EXPERT.id:
        return {
            "strategie": "mono_expert",
            "plan_lancement": {
                "modele_id": EXPERT.id, "contexte": 131072, "kv": "unifie", "ctk": "q8_0", "ctv": "q4_0",
                "ncmoe": None, "vision": "gpu", "mmproj": MMPROJ_QWEN4_LEGER, "veille_s": 900,
                "slots_auto": True,
                "vitesse_estimee_toks": 15.2 if carte < CARTE_16 else 18.5,
                "vram_marge_estimee_mio": 850 if carte < CARTE_16 else 2400,
            },
            "modeles_specialises": [
                {"role": "texte_outils", "modele": EXPERT.nom, "mode": "actif", "memoire_go": 30.0},
                {"role": "vision", "modele": "Vision GPU (mmproj Q8_0)", "mode": "actif", "memoire_go": 0.6},
                {"role": "voix", "modele": "Whisper small", "mode": "a_la_demande", "memoire_go": 0.5},
            ],
            "verdict_simple": "Ton PC est très à l'aise : je te propose Qwen4 haute précision avec un très grand contexte et la vision rapide.",
        }

    # 3. Config solide (Qwen4 équilibré / complet / léger)
    if conseille in (EQUILIBRE.id, COMPLET.id, LEGER.id):
        contexte = 131072 if carte >= CARTE_16 else 65536
        vision = "gpu" if carte >= CARTE_12 else "cpu_demande"
        m = PAR_ID[conseille]
        return {
            "strategie": "mono_equilibre",
            "plan_lancement": {
                "modele_id": conseille, "contexte": contexte, "kv": "unifie", "ctk": "q8_0", "ctv": "q4_0",
                "ncmoe": None, "vision": vision, "mmproj": MMPROJ_QWEN4_LEGER, "veille_s": 900,
                "slots_auto": True,
                "vitesse_estimee_toks": 18.0 if carte >= CARTE_12 else 9.0,
                "vram_marge_estimee_mio": 900 if carte >= CARTE_12 else 600,
            },
            "modeles_specialises": [
                {"role": "texte_outils", "modele": m.nom, "mode": "actif", "memoire_go": round(m.memoire / GO, 1)},
                {"role": "vision", "modele": "Vision GPU (mmproj Q8_0)" if vision == "gpu" else "Vision CPU à la demande",
                 "mode": "actif" if vision == "gpu" else "a_la_demande", "memoire_go": 0.6},
                {"role": "voix", "modele": "Whisper small", "mode": "a_la_demande", "memoire_go": 0.5},
            ],
            "verdict_simple": f"Ton PC est solide : {m.nom} tourne bien dessus pour discuter, utiliser des outils et voir ton écran.",
        }

    # 4. Config moyenne (Gemma 4 12B ou Qwen3.5 9B)
    if conseille in (GEMMA.id, MOYEN.id):
        m = PAR_ID[conseille]
        contexte = 65536 if (carte >= CARTE_12 or memoire >= 24 * GO) else 32768
        vision = "gpu" if carte >= CARTE_8 else "cpu_demande"
        return {
            "strategie": "mono_moyen",
            "plan_lancement": {
                "modele_id": conseille, "contexte": contexte, "kv": "unifie", "ctk": "q8_0", "ctv": "q4_0",
                "ncmoe": None, "vision": vision, "mmproj": m.fichiers[-1][0], "veille_s": 600,
                "slots_auto": True,
                "vitesse_estimee_toks": 22.0 if carte >= CARTE_8 else 8.0,
                "vram_marge_estimee_mio": 1200 if carte >= CARTE_8 else None,
            },
            "modeles_specialises": [
                {"role": "texte_outils", "modele": m.nom, "mode": "actif", "memoire_go": round(m.memoire / GO, 1)},
                {"role": "vision", "modele": "Vision GPU" if vision == "gpu" else "Vision CPU à la demande",
                 "mode": "actif" if vision == "gpu" else "a_la_demande", "memoire_go": 0.9},
                {"role": "voix", "modele": "Whisper small", "mode": "a_la_demande", "memoire_go": 0.5},
            ],
            "verdict_simple": f"Ton PC est bien équilibré : {m.nom} te donne des réponses rapides et propres au quotidien.",
        }

    # 5. Petite config (8-16 Go sans grosse carte, ou Qwen3.5 petit) -> stratégie multi-modèles légers à la demande
    contexte = 16384 if memoire < 12 * GO else 32768
    return {
        "strategie": "multi_modeles_legers",
        "plan_lancement": {
            "modele_id": PETIT.id, "contexte": contexte, "kv": "unifie", "ctk": "q8_0", "ctv": "q4_0",
            "ncmoe": None, "vision": "cpu_demande", "mmproj": PETIT.fichiers[-1][0], "veille_s": 300,
            "slots_auto": True,
            "vitesse_estimee_toks": 10.0 if carte else 5.5,
            "vram_marge_estimee_mio": 600 if carte else None,
        },
        "modeles_specialises": [
            {"role": "texte_outils", "modele": "Qwen3.5 petit (4B)", "mode": "actif", "memoire_go": 3.5},
            {"role": "vision", "modele": "Vision CPU à la demande", "mode": "a_la_demande", "memoire_go": 0.7},
            {"role": "voix", "modele": "Whisper tiny", "mode": "a_la_demande", "memoire_go": 0.2},
        ],
        "verdict_simple": "Pour garder ton PC fluide, on sépare les rôles : un petit modèle rapide pour discuter, et la vision ou la voix chargées seulement au besoin.",
    }


def conseiller(machine: dict, presents: dict[str, str] = {}, moteur: bool = True) -> dict:  # noqa: B006 — jamais modifié
    """Ce que l'interface montre : {phrase, conseille, choix, autres, strategie, plan_lancement, modeles_specialises, verdict_simple}.
    presents : {id : la | arrive}, les modèles déjà sur le PC.
    moteur : False quand aucun moteur n'existe pour ce type de PC (reste la clé d'API)."""
    places, conseille = choisir(machine) if moteur else ([("Conseillé", CLE)], CLE)

    def fiche(id_: str, place: str = "") -> dict:
        if id_ == CLE:
            return {"id": CLE, "nom": "Une clé d'API", "place": place, "pour": "Rien à télécharger, rapide sur tous les PC. Payant à l'usage, "
                    "et tes messages partent chez le fournisseur.", "etat": "absent", "avis": None}
        m, etat = PAR_ID[id_], presents.get(id_, "absent")
        return {"id": m.id, "nom": m.nom, "place": place, "pour": m.pour, "complet": m.complet, "taille": pc.taille(m.octets),
                "octets": m.octets, "memoire": pc.go(m.memoire), "licence": m.licence, "page": f"https://huggingface.co/{m.depot}",
                "editeur": m.depot.split("/")[0], "dossier": m.dossier, "etat": etat,
                "avis": pc.avis(machine, m.memoire, m.octets if etat == "absent" else 0)}
    choix = [fiche(i, place) for place, i in places]

    def possible(f: dict) -> bool:
        return f["avis"] is None or f["avis"]["niveau"] != "non"
    plein = not possible(next(f for f in choix if f["id"] == conseille))
    if plein:                                               # le disque est trop plein pour lui : le plus gros qui y tient
        conseille = next((f["id"] for f in reversed(choix) if f["id"] != CLE and possible(f)), CLE)
        if conseille == CLE and not any(f["id"] == CLE for f in choix):
            choix.append(fiche(CLE, "Sans place"))
    for f in choix:
        f["conseille"] = f["id"] == conseille
    montres = {f["id"] for f in choix}
    carte = machine["carte"]
    if not moteur:
        phrase = "Il n'y a pas encore de moteur d'IA pour ce type de PC : une clé d'API est le bon choix."
    elif conseille == CLE and plein:
        phrase = "Il manque de la place sur le disque pour un bon modèle : libère-en, ou prends une clé d'API."
    elif conseille == CLE:
        phrase = "Ce PC a trop peu de mémoire pour un bon modèle : une clé d'API est plus confortable." if carte else \
            "Sans carte graphique qui aide une IA, un modèle mettrait plusieurs minutes à répondre : une clé d'API est plus confortable."
    else:
        if carte:
            avec = f"Avec ta carte graphique de {pc.go(carte['memoire'])}"
        elif machine.get("plateforme") == "macos" or (machine.get("api_gpu") or {}).get("metal"):
            avec = f"Avec ta mémoire unifiée de {pc.go(machine['memoire'])}"
        else:
            avec = "Sans carte graphique, mais avec beaucoup de mémoire"
        phrase = f"{avec}, {PAR_ID[conseille].nom} est le meilleur choix{' qui tient sur ton disque' if plein else ''}."
    plan = plan_pour_machine(machine, conseille, moteur=moteur, plein=plein)
    return {"phrase": phrase, "conseille": conseille, "choix": choix,
            "autres": [fiche(m.id) for m in MODELES if m.id not in montres] if moteur else [],
            **plan}
