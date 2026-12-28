"""Créer un agent depuis l'interface : un modèle tout prêt, ou une description confiée au Forgeron."""

import re
import unicodedata

from . import i18n, systeme
from .fiches import charger_agent, copier_agent, installer_modele, lire_fiche, modeles, nommer, regler_avatar

# Modèles montrés, dans l'ordre. besoin : la connexion sans laquelle l'agent ne sert pas à grand-chose.
GALERIE = [
    {"modele": "majordome", "quoi": "Répond, organise, et passe le travail aux autres.", "conseille": True},
    {"modele": "secretaire", "quoi": "Trie ton courrier et prépare les réponses. Rien ne part sans ton accord.", "besoin": "mail"},
    {"modele": "chercheur", "quoi": "Cherche sur le web et résume, avec ses sources.", "besoin": "navigateur"},
    {"modele": "organisation", "quoi": "Tient ton agenda Google : créneaux, rendez-vous ajoutés et déplacés. Tu confirmes chaque changement.",
     "besoin": "agenda"},
    {"modele": "redacteur", "quoi": "Écrit, corrige et raccourcit tes textes."},
    {"modele": "chef-de-projet", "quoi": "Découpe un projet, répartit le travail et rend compte."},
    {"modele": "developpeur", "quoi": "Travaille sur tes logiciels, dans sa propre copie."},
    {"modele": "relecteur", "quoi": "Relit le travail des autres avant toi."},
]
PREMIERS = ("majordome", "secretaire", "chercheur")        # les trois proposés au premier lancement


def _modele(m: dict) -> dict:
    return lire_fiche(modeles()[m["modele"]] / "fiche.md")[0]


def lister(g) -> list[dict]:
    presents = g.equipe.agents()
    out = []
    for m in GALERIE:
        meta = _modele(m)
        out.append({"besoin": None, "conseille": False, **m, "id": meta["id"], "nom": meta["nom"], "avatar": meta.get("avatar") or {},
                    "premier": m["modele"] in PREMIERS, "present": meta["id"] in presents})
    return out


def _identifiant(g, nom: str) -> str:
    t = unicodedata.normalize("NFKD", nom.lower()).encode("ascii", "ignore").decode()
    base = re.sub(r"[^a-z0-9]+", "-", t).strip("-")[:30].strip("-") or "agent"
    if systeme.nom_reserve(base) or base in ("utilisateur", "guilde", "agent", "tous", "equipe", "moi"):          # ces noms ont déjà un sens
        base = "agent-" + base
    id_, n = base, 2
    while (g.cfg.donnees / "agents" / id_).exists():
        id_, n = f"{base}-{n}", n + 1
    return id_


def preparer_forgeron(g) -> None:
    """Le Forgeron est installé d'office : c'est lui qui crée les agents décrits par l'utilisateur."""
    if "forgeron" not in g.equipe.agents():
        installer_modele(g.cfg.donnees, "forgeron")
        g.depot.enregistrer("installation de l'agent forgeron")
    elif g.equipe.etat_agent("forgeron") != "actif":
        g.equipe.regler_etat("forgeron", "actif")


def equipe_de_base(g) -> list[str]:
    """Flamou (majordome) et le Forgeron sont là d'office. N'ajoute que ceux qui manquent, sans toucher à un agent en pause."""
    manquants = [m for m in ("majordome", "forgeron") if m not in g.equipe.agents()]
    for modele in manquants:
        installer_modele(g.cfg.donnees, modele)
    _profil_vide(g)
    if manquants:
        g.depot.enregistrer("installation de l'équipe de base")
    return manquants


def _profil_vide(g) -> None:
    profil = g.cfg.donnees / "moi" / "profil.md"
    if not profil.exists():
        profil.parent.mkdir(parents=True, exist_ok=True)
        profil.write_text("", encoding="utf-8")


def _nom_libre(g, nom: str, sauf: str = "") -> str:
    nom = " ".join((nom or "").split())[:30].strip()
    if not re.fullmatch(r"[\w][\w '’.-]*", nom):
        raise ValueError("nom d'agent : des lettres, des chiffres et des espaces")
    if any(a != sauf and g.equipe.nom("agent:" + a).lower() == nom.lower() for a in g.equipe.agents()):
        raise ValueError(f"{nom} est déjà dans l'équipe : choisis un autre nom")
    return nom


def renommer(g, id_: str, nom: str) -> str:
    """Le nom affiché seulement : l'identifiant, les conversations et la mémoire ne bougent pas."""
    dossier = charger_agent(g.cfg.donnees, id_).dossier
    nom = _nom_libre(g, nom, sauf=id_)
    nommer(dossier, nom)
    g.depot.enregistrer(f"utilisateur : {id_} s'appelle {nom}")
    return nom


# Un seul Majordome accueille, un seul Forgeron crée les agents : leur rôle tient à leur identifiant.
UNIQUES = ("majordome", "forgeron")


def dupliquer(g, id_: str, nom: str) -> str:
    """Le même métier sous un autre nom et une autre apparence. Ni mémoire, ni comptes, ni autonomie : il repart de zéro."""
    charger_agent(g.cfg.donnees, id_)
    if id_ in UNIQUES:
        raise ValueError(f"{g.equipe.nom('agent:' + id_)} est unique : il ne se duplique pas")
    nom = _nom_libre(g, nom)
    copie = _identifiant(g, nom)
    nommer(copier_agent(g.cfg.donnees, id_, copie), nom)
    regler_avatar(g.cfg.donnees, copie, None)
    g.depot.enregistrer(f"utilisateur : nouvel agent {copie}, copie de {id_}")
    return copie


def creer(g, modele: str, nom: str = "") -> str:
    """Installe un agent de la galerie, sous le nom choisi. Il n'a accès à aucun compte : l'utilisateur les choisit après."""
    m = next((m for m in GALERIE if m["modele"] == modele), None)
    if m is None:
        raise ValueError("ce modèle n'est pas dans la galerie")
    meta = _modele(m)
    propose = i18n.depuis_source(meta["nom"], g.reglages.langue())         # « Rédacteur », ou « Writer » en anglais
    nom = _nom_libre(g, nom or propose)
    libre = not (g.cfg.donnees / "agents" / meta["id"]).exists()
    id_ = meta["id"] if nom in (meta["nom"], propose) and libre else _identifiant(g, nom)
    dossier = installer_modele(g.cfg.donnees, modele, id_)
    if nom != meta["nom"]:
        nommer(dossier, nom)
    preparer_forgeron(g)
    _profil_vide(g)
    g.depot.enregistrer(f"utilisateur : nouvel agent {id_}")
    return id_


def decrire(g, besoin: str) -> str:
    """Confie la création au Forgeron : il pose ses questions, prépare l'agent, le teste, puis demande l'accord."""
    besoin = (besoin or "").strip()
    if len(besoin) < 8:
        raise ValueError("décris en une phrase ou deux ce que cet agent doit faire")
    preparer_forgeron(g)
    fil = g.fils.obtenir("prive:forgeron").id
    g.equipe.publier(fil, "utilisateur", i18n.t("galerie.besoin", g.reglages.langue(), besoin=besoin[:2000]))
    return fil
