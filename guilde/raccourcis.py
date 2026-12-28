"""Routeur de raccourcis instantanés (sans appel au modèle local).

N'intercepte QUE les demandes courtes, directes et sans aucune ambiguïté :
- ouvrir un dossier connu ou un chemin explicite (ouvrir_sur_pc)
- ouvrir une URL http(s):// ou un site connu (ouvrir_sur_pc)
- lister un dossier connu ou un chemin explicite (pc_lister)
- lire le presse-papiers (pc_presse_papiers)
- lancer une routine / tâche enregistrée par son nom exact
- créer un rappel (« rappelle-moi à 15 h d'appeler le garage ») : l'heure est lue par heures.py

Dès qu'il y a le moindre doute (phrase complexe, plusieurs étapes, question, verbe d'analyse),
analyser_raccourci renvoie None et laisse le modèle local répondre normalement.
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass
from pathlib import Path

from . import heures, i18n, systeme

MAX_LONGUEUR = 160
MAX_LONGUEUR_CIBLE = 1024

_SITES_CONNUS: dict[str, str] = {
    "youtube": "https://www.youtube.com",
    "gmail": "https://mail.google.com",
    "github": "https://github.com",
    "google": "https://www.google.com",
    "wikipedia": "https://fr.wikipedia.org",
    "wikipédia": "https://fr.wikipedia.org",
    "notion": "https://www.notion.so",
    "canva": "https://www.canva.com",
    "drive": "https://drive.google.com",
    "google drive": "https://drive.google.com",
}

_DOSSIERS_CONNUS: dict[str, tuple[str, ...]] = {
    "téléchargements": ("Téléchargements", "Downloads"),
    "telechargements": ("Téléchargements", "Downloads"),
    "downloads": ("Downloads", "Téléchargements"),
    "bureau": ("Bureau", "Desktop"),
    "desktop": ("Desktop", "Bureau"),
    "documents": ("Documents",),
    "images": ("Images", "Pictures"),
    "pictures": ("Pictures", "Images"),
    "musique": ("Musique", "Music"),
    "music": ("Music", "Musique"),
    "vidéos": ("Vidéos", "Videos"),
    "videos": ("Videos", "Vidéos"),
    "vidéo": ("Vidéos", "Videos"),
    "accueil": ("",),
    "home": ("",),
}

_CONNECTEURS_BLOQUANTS = (
    " et ", " puis ", " ensuite ", " avant ", " après ", " apres ",
    " pour ", " afin ", " mais ", " ou ", " sauf ", " avec ",
)

_VERBES_COMPLEXES = re.compile(
    r"\b(résume|resume|résumer|resumer|explique|expliquer|analyse|analyser|trie|trier|"
    r"range|ranger|déplace|deplace|déplacer|deplacer|renomme|renommer|supprime|supprimer|"
    r"corrige|corriger|traduis|traduire|compare|comparer|cherche|chercher|trouve|trouver|"
    r"écris|ecris|écrire|ecrire|crée|cree|créer|creer|envoie|envoyer|calcule|calculer)\b",
    re.IGNORECASE,
)

_RE_POLITESSE = re.compile(
    r"(?:^(?:s['’]il te pla[iî]t|stp|svp|peux-tu|est-ce que tu peux)\s+|"
    r"\s+(?:s['’]il te pla[iî]t|stp|svp|merci)$)",
    re.IGNORECASE,
)

_RE_OUVRIR_URL = re.compile(r"^(?:ouvre|ouvrir|lance|affiche|va sur)\s+(https?://\S+)$", re.IGNORECASE)
_RE_OUVRIR_SITE = re.compile(
    r"^(?:ouvre|ouvrir|lance|va sur)\s+(" + "|".join(re.escape(k) for k in sorted(_SITES_CONNUS, key=len, reverse=True)) + r")$",
    re.IGNORECASE,
)
_MOTIF_DOSSIERS = "|".join(re.escape(k) for k in sorted(_DOSSIERS_CONNUS, key=len, reverse=True))
_RE_OUVRIR_DOSSIER_CONNU = re.compile(
    rf"^(?:ouvre|ouvrir|affiche|montre(?:-moi)?)\s+(?:le\s+dossier\s+|mon\s+dossier\s+|le\s+|mon\s+|mes\s+)?({_MOTIF_DOSSIERS})$",
    re.IGNORECASE,
)
_RE_OUVRIR_CHEMIN = re.compile(
    r"^(?:ouvre|ouvrir)\s+(?:le\s+dossier\s+|le\s+fichier\s+)?((?:/|~|[a-zA-Z]:[\\/])\S+)$",
    re.IGNORECASE,
)
_RE_LISTER_DOSSIER_CONNU = re.compile(
    rf"^(?:liste|lister|montre(?:-moi)?|affiche)\s+(?:le\s+contenu\s+(?:du\s+dossier\s+|du\s+|de\s+|des\s+)|le\s+dossier\s+|les\s+fichiers\s+(?:du\s+dossier\s+|du\s+|de\s+|dans\s+(?:le\s+dossier\s+)?)?|mes\s+|le\s+)?({_MOTIF_DOSSIERS})$",
    re.IGNORECASE,
)
_RE_LISTER_CHEMIN = re.compile(
    r"^(?:liste|lister|montre(?:-moi)?|affiche)\s+(?:le\s+contenu\s+(?:du\s+dossier\s+|du\s+|de\s+)|le\s+dossier\s+|les\s+fichiers\s+(?:du\s+dossier\s+|du\s+|de\s+|dans\s+(?:le\s+dossier\s+)?)?)?((?:/|~|[a-zA-Z]:[\\/])\S+)$",
    re.IGNORECASE,
)
_RE_PRESSE_PAPIERS = re.compile(
    r"^(?:lis|lire|montre(?:-moi)?|affiche)\s+(?:le\s+|mon\s+)?presse[- ]?papiers?$",
    re.IGNORECASE,
)
_RE_LANCER_TACHE = re.compile(
    r"^(?:lance|lancer|exécute|execute|démarre|demarre)\s+(?:la\s+)?(?:tâche|tache|routine)\s+([a-z0-9][a-z0-9_-]{0,40})$",
    re.IGNORECASE,
)
_RE_RAPPEL = re.compile(r"^(?:(?:rappelle|rappelles|rappeler)[- ]moi|remind me)\s+(.+)$", re.IGNORECASE)
# Plusieurs demandes, une répétition ou un travail à confier : au modèle de lire la phrase.
_RAPPEL_COMPLEXE = re.compile(r"\b(?:et|puis|ensuite|tou(?:s|tes) les|chaque|and|then|every|sauf|si|if|unless|ou|or)\b", re.IGNORECASE)


@dataclass(frozen=True)
class Raccourci:
    genre: str          # "outil" ou "routine"
    outil: str          # nom de l'outil (ou nom de la routine si genre == "routine")
    arguments: dict
    libelle: str


def _normaliser(texte: str) -> str:
    s = " ".join(str(texte or "").strip().split())
    s = s.rstrip(".! ")
    for _ in range(2):
        n = _RE_POLITESSE.sub("", s).strip().rstrip(".! ")
        if n == s:
            break
        s = n
    return s


def _dossier_utilisateur(alias: str) -> str:
    home = Path.home()
    noms = _DOSSIERS_CONNUS[alias.lower()]
    if noms == ("",):
        return str(home)
    candidats = list(noms)
    if systeme.WINDOWS:
        # Sous Windows, les dossiers réels sous %USERPROFILE% ont les noms anglais (Downloads, Desktop, Documents…)
        candidats = sorted(noms, key=lambda n: 0 if n.isascii() else 1)
    for nom in candidats:
        p = home / nom
        if p.exists():
            return str(p)
    return str(home / candidats[0])


def _rappel(phrase: str) -> Raccourci | None:
    m = _RE_RAPPEL.match(phrase)
    if not m or _RAPPEL_COMPLEXE.search(m[1]):
        return None
    lu = heures.separer(m[1], time.time(), "en" if phrase.lower().startswith("remind") else "fr")
    return Raccourci("outil", "rappel", {"action": "creer", "texte": lu[1], "quand": lu[0]}, f"Rappel : {lu[1]}") if lu else None


def analyser_raccourci(texte: str, routines_disponibles: set[str] | None = None) -> Raccourci | None:
    """Reconnaît une commande courte et sans ambiguïté ; renvoie None dès qu'il y a un doute."""
    brut = str(texte or "").strip()
    if not brut or len(brut) > MAX_LONGUEUR_CIBLE or "\n" in brut or ";" in brut or "?" in brut:
        return None
    s = _normaliser(brut)
    if not s or len(s) > MAX_LONGUEUR_CIBLE:
        return None
    if len(s) <= MAX_LONGUEUR and (r := _rappel(s)) is not None:
        return r
    bas = s.lower()
    if any(c in bas for c in _CONNECTEURS_BLOQUANTS):
        return None

    # Cible explicite (URL ou chemin, un seul jeton sans espace) : un chemin profond ou nommé « analyse » reste sans ambiguïté.
    if m := _RE_OUVRIR_URL.match(s):
        url = m.group(1).rstrip(".,;)")
        return Raccourci("outil", "ouvrir_sur_pc", {"cible": url}, f"Ouverture de {url}")

    if m := _RE_OUVRIR_CHEMIN.match(s):
        chemin = m.group(1).strip('"\'')
        return Raccourci("outil", "ouvrir_sur_pc", {"cible": chemin}, f"Ouverture de {chemin}")

    if m := _RE_LISTER_CHEMIN.match(s):
        chemin = m.group(1).strip('"\'')
        return Raccourci("outil", "pc_lister", {"dossier": chemin}, f"Contenu de {chemin}")

    if len(brut) > MAX_LONGUEUR or len(s) > MAX_LONGUEUR:
        return None
    if _VERBES_COMPLEXES.search(s):
        return None

    if m := _RE_OUVRIR_SITE.match(s):
        site = m.group(1).lower()
        url = _SITES_CONNUS[site]
        return Raccourci("outil", "ouvrir_sur_pc", {"cible": url}, f"Ouverture de {site}")

    if m := _RE_OUVRIR_DOSSIER_CONNU.match(s):
        chemin = _dossier_utilisateur(m.group(1))
        return Raccourci("outil", "ouvrir_sur_pc", {"cible": chemin}, f"Ouverture de {chemin}")

    if m := _RE_LISTER_DOSSIER_CONNU.match(s):
        chemin = _dossier_utilisateur(m.group(1))
        return Raccourci("outil", "pc_lister", {"dossier": chemin}, f"Contenu de {chemin}")

    if _RE_PRESSE_PAPIERS.match(s):
        return Raccourci("outil", "pc_presse_papiers", {"action": "lire"}, "Lecture du presse-papiers")

    if m := _RE_LANCER_TACHE.match(s):
        nom = m.group(1).lower()
        if routines_disponibles and nom in routines_disponibles:
            return Raccourci("routine", nom, {}, f"Lancement de la routine {nom}")

    return None


def formater_reponse(raccourci: Raccourci, resultat: dict, duree_ms: int) -> str:
    """Met en forme le résultat d'un raccourci instantané en réponse courte et lisible."""
    if resultat.get("erreur"):
        if raccourci.outil == "rappel":
            return i18n.t("rappels.dit.refus", None, erreur=resultat["erreur"])
        return f"Impossible d'exécuter le raccourci ({duree_ms} ms) : {resultat['erreur']}"

    if raccourci.genre == "routine":
        return f"Routine « {raccourci.outil} » lancée ({duree_ms} ms)."

    if raccourci.outil == "rappel":
        if choix := resultat.get("a_preciser"):
            return i18n.t("rappels.dit.preciser", None, a=choix[0]["dit"], b=choix[-1]["dit"])
        return i18n.t("rappels.dit.note", None, texte=resultat["texte"], quand=resultat["quand"], attente=resultat["attente"]) + (" " + resultat["note"] if resultat.get("note") else "")

    if raccourci.outil == "ouvrir_sur_pc":
        cible = resultat.get("cible") or raccourci.arguments.get("cible", "")
        if resultat.get("simule"):
            return f"Ouverture simulée (sans écran) : {cible} ({duree_ms} ms)."
        return f"Ouvert : {cible} ({duree_ms} ms)."

    if raccourci.outil == "pc_lister":
        dossier = resultat.get("dossier") or raccourci.arguments.get("dossier", "")
        entrees = resultat.get("entrees") or []
        nb_d = resultat.get("nb_dossiers", 0)
        nb_f = resultat.get("nb_fichiers", 0)
        tete = f"**{dossier}** — {nb_d} dossier(s), {nb_f} fichier(s) ({duree_ms} ms)"
        if not entrees:
            return f"{tete}\n(dossier vide)"
        lignes = [tete]
        for e in entrees[:30]:
            if e.get("type") == "dossier":
                lignes.append(f"- 📁 {e['nom']}/")
            else:
                taille = e.get("taille_lisible") or f"{e.get('taille', 0)} o"
                lignes.append(f"- {e['nom']} ({taille}, {e.get('modifie_le', '')})")
        if len(entrees) > 30 or resultat.get("tronque"):
            lignes.append(f"… ({resultat.get('total', len(entrees))} affichés)")
        return "\n".join(lignes)

    if raccourci.outil == "pc_presse_papiers":
        if not resultat.get("disponible", True):
            return f"{resultat.get('info') or 'Presse-papiers indisponible.'} ({duree_ms} ms)"
        contenu = resultat.get("contenu") or ""
        if not contenu:
            return f"Presse-papiers vide ({duree_ms} ms)."
        return f"Presse-papiers ({len(contenu)} caractères, {duree_ms} ms) :\n{contenu}"

    return f"{raccourci.libelle} ({duree_ms} ms)."
