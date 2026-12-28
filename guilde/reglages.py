"""Réglages généraux, choisis dans l'interface : donnees/reglages.yaml.

Autonomie d'un agent (ce qu'il fait sans demander) :
- prudent   : chaque commande, chaque dépôt ajouté et chaque demande de fusion attend un accord. Réglage de départ.
- equilibre : ses commandes partent sans accord tant qu'elles sont dans le bac à sable ; ce qu'elles rapportent d'Internet
              marque la conversation comme contenu externe. Avec « Tout le PC » : comme prudent.
- autonome  : ses commandes partent sans accord, même hors du bac à sable. À choisir exprès, agent par agent.
Dans les trois, une conversation qui contient du contenu externe (marques.py) demande un accord.

Bac à sable (bac.py) : ce que les commandes d'un agent voient du PC. C'est un autre choix que l'autonomie, et il vaut pour les
trois niveaux. Au départ : leur dossier de travail et Internet, rien d'autre.

Ces choix ne sont pas dans la carte de l'agent : le Forgeron écrit les cartes, et un agent ne doit pas pouvoir
s'accorder plus de liberté par une fiche bien tournée.

L'utilisateur : son nom, tu ou vous, ses pronoms. Demandés au premier lancement, jamais supposés. Dans la base, son
identifiant est toujours « utilisateur » : changer de nom ne touche à aucune conversation.
"""

import copy
import re
from pathlib import Path

import yaml

from . import barre
from .produit import PRODUIT
from .fichiers import ecrire_atomique
from .bac import Acces, verifier_dossier
from .systeme import noms_de_variables
from .i18n import LANGUE_DEFAUT, LANGUES_SUPPORTEES, langue_valide, normaliser_langue

NIVEAUX = ("prudent", "equilibre", "autonome")
ENTETE = f"# Réglages de {PRODUIT}, choisis dans l'interface (Profil › Permissions et comptes)\n"


SANS_NOM = "L'utilisateur"
ADRESSES = ("tu", "vous")
LONGUEUR_NOM = 40


PRESENCES_BUREAU = ("jamais", "travail", "toujours")
PETIT_MODELE = ("auto", "oui", "non")       # profil « petit modèle » (profils.petit) : selon le modèle, ou forcé


class Reglages:
    def __init__(self, donnees: Path):
        self.fichier = donnees / "reglages.yaml"
        self._lu: tuple | None = None       # (date et taille du fichier, son texte) : relu seulement s'il a changé

    def lire(self) -> dict:
        try:
            s = self.fichier.stat()
            if self._lu is None or self._lu[0] != (s.st_mtime_ns, s.st_size, s.st_ino):
                self._lu = ((s.st_mtime_ns, s.st_size, s.st_ino), yaml.safe_load(self.fichier.read_text(encoding="utf-8")))
        except (OSError, ValueError, yaml.YAMLError):
            return {}
        return copy.deepcopy(self._lu[1]) if isinstance(self._lu[1], dict) else {}

    def ecrire(self, d: dict) -> None:
        ecrire_atomique(self.fichier, rendu(d))

    # --- autonomie -----------------------------------------------------------------------

    def _bloc(self, cle: str) -> dict:
        b = self.lire().get(cle)
        return b if isinstance(b, dict) else {}

    def autonomie_par_defaut(self) -> str:
        n = self._bloc("autonomie").get("defaut")
        return n if n in NIVEAUX else "prudent"

    def autonomie(self, agent: str) -> str:
        """Un fichier illisible ou une valeur inconnue : prudent, jamais plus libre que prévu."""
        agents = self._bloc("autonomie").get("agents")
        if not isinstance(agents, dict) or agent not in agents:
            return self.autonomie_par_defaut()
        return agents[agent] if agents[agent] in NIVEAUX else "prudent"

    def regler_autonomie(self, agent: str | None, niveau: str) -> None:
        """agent : None pour le réglage de départ des agents qui n'ont pas le leur."""
        if niveau not in NIVEAUX:
            raise ValueError(f"autonomie : {', '.join(NIVEAUX)}")
        d = self.lire()
        bloc = d.setdefault("autonomie", {})
        if agent is None:
            bloc["defaut"] = niveau
        else:
            bloc.setdefault("agents", {})[agent] = niveau
        self.ecrire(d)

    def variables(self, agent: str) -> list[str]:
        """Variables du PC que les commandes de cet agent voient en plus : « variables: {agent: [NOM]} »."""
        return noms_de_variables(self._bloc("variables").get(agent))

    # --- bac à sable -----------------------------------------------------------------------

    def bac(self, agent: str) -> Acces:
        """Ce que l'utilisateur a ouvert aux commandes de cet agent. Une valeur inconnue n'ouvre rien."""
        b = self._bloc("bac_a_sable").get(agent)
        if b is None:
            return Acces()
        if not isinstance(b, dict):
            return Acces(internet=False)
        dossiers = tuple((d["chemin"], d.get("ecrire") is True) for d in b.get("dossiers") or []
                         if isinstance(d, dict) and isinstance(d.get("chemin"), str)) if isinstance(b.get("dossiers"), list) else ()
        return Acces(b.get("tout_le_pc") is True, b.get("internet", True) is True, dossiers)

    def regler_bac(self, agent: str, quoi: str, valeur) -> Acces:
        """quoi : tout_le_pc ou internet (oui, non) ; ouvrir {chemin, ecrire} ; fermer (chemin)."""
        a = self.bac(agent)
        tout, internet, dossiers = a.tout_le_pc, a.internet, dict(a.dossiers)
        if quoi == "tout_le_pc":
            tout = valeur is True
        elif quoi == "internet":
            internet = valeur is True
        elif quoi == "ouvrir" and isinstance(valeur, dict):
            ecrire = valeur.get("ecrire") is True
            dossiers[str(verifier_dossier(str(valeur.get("chemin") or ""), self.fichier.parent, ecrire))] = ecrire
        elif quoi == "fermer":
            dossiers.pop(str(valeur), None)
        else:
            raise ValueError("réglage du bac à sable inconnu")
        d = self.lire()
        bloc = d["bac_a_sable"] if isinstance(d.get("bac_a_sable"), dict) else {}
        bloc[agent] = {"tout_le_pc": tout, "internet": internet,
                       "dossiers": [{"chemin": c, "ecrire": e} for c, e in dossiers.items()]}
        d["bac_a_sable"] = bloc
        self.ecrire(d)
        return self.bac(agent)


    # --- langue --------------------------------------------------------------------------

    def langue_definie(self) -> str | None:
        """Langue explicitement enregistrée dans reglages.yaml, ou None si pas encore choisie."""
        return langue_valide(self.lire().get("langue"))

    def langue(self) -> str:
        """Langue active de l'application (repli sur le français par défaut)."""
        return self.langue_definie() or LANGUE_DEFAUT

    def regler_langue(self, langue: str) -> str:
        code = langue_valide(langue)
        if not code:
            raise ValueError(f"langue : {', '.join(LANGUES_SUPPORTEES)}")
        self.ecrire({**self.lire(), "langue": code})
        return code

    # --- les agents visibles sur le bureau ------------------------------------------------

    def presence_bureau(self) -> str:
        """Quand les agents se montrent sur l'écran du PC : jamais, au travail (par défaut) ou toujours."""
        v = self.lire().get("presence_bureau")
        return v if v in PRESENCES_BUREAU else PRESENCES_BUREAU[1]

    def regler_presence_bureau(self, quand: str) -> str:
        if quand not in PRESENCES_BUREAU:
            raise ValueError(f"présence : {', '.join(PRESENCES_BUREAU)}")
        self.ecrire({**self.lire(), "presence_bureau": quand})
        return quand

    # --- la barre rapide -----------------------------------------------------------------

    def raccourci(self, quoi: str) -> dict:
        """{actif, touches, refus} : un raccourci clavier global (« barre_rapide », active d'office, ou « montre »). GNOME demande un
        accord quand il est posé. refus : combien de fois cet accord a été refusé. GNOME garde un refus en mémoire sous le nom du
        raccourci : le nombre entre dans ce nom, et la question revient quand l'utilisateur réactive."""
        b = self._bloc(quoi)
        try:
            touches = barre.normaliser(b.get("touches"))
        except ValueError:
            touches = barre.DEFAUTS[quoi]
        refus = b.get("refus")
        return {"actif": b["actif"] is True if "actif" in b else quoi in barre.D_OFFICE, "touches": touches,
                "refus": refus if isinstance(refus, int) and not isinstance(refus, bool) and refus > 0 else 0}

    def raccourci_choisi(self, quoi: str) -> bool:
        """L'utilisateur s'est prononcé (ou la fenêtre du bureau pour lui) : ce n'est plus le réglage de départ."""
        return "actif" in self._bloc(quoi)

    def regler_raccourci(self, quoi: str, actif: bool | None = None, touches: str | None = None, refuse: bool = False) -> dict:
        r = self.raccourci(quoi)
        if actif is not None:
            r["actif"] = actif is True
        if touches is not None:
            r["touches"] = barre.normaliser(touches)
        if refuse:
            r = {**r, "actif": False, "refus": r["refus"] + 1}
        self.ecrire({**self.lire(), quoi: r})
        return r

    def barre_rapide(self) -> dict:
        return self.raccourci("barre_rapide")

    def regler_barre_rapide(self, actif: bool | None = None, touches: str | None = None, refuse: bool = False) -> dict:
        return self.regler_raccourci("barre_rapide", actif, touches, refuse)

    # --- profil « petit modèle » ----------------------------------------------------------

    def petit_modele(self) -> str:
        """auto (selon la taille du modèle local, profils.petit), oui ou non : clé petit_modele de reglages.yaml."""
        v = str(self.lire().get("petit_modele", "auto")).strip().lower()
        return {"true": "oui", "false": "non"}.get(v, v) if v in (*PETIT_MODELE, "true", "false") else "auto"

    def regler_petit_modele(self, choix: str) -> str:
        """Réglé depuis l'interface (Intelligence) : auto, oui ou non."""
        choix = str(choix or "").strip().lower()
        if choix not in PETIT_MODELE:
            raise ValueError(f"petit modèle : {', '.join(PETIT_MODELE)}")
        self.ecrire({**self.lire(), "petit_modele": choix})
        return choix

    # --- l'utilisateur -------------------------------------------------------------------

    def utilisateur(self) -> dict:
        """{nom, adresse, pronoms} ; nom vide : pas encore demandé."""
        b = self._bloc("utilisateur")
        return {"nom": _court(b.get("nom")), "adresse": b.get("adresse") if b.get("adresse") in ADRESSES else "tu",
                "pronoms": _court(b.get("pronoms"))}

    def nom_utilisateur(self) -> str:
        return self.utilisateur()["nom"] or SANS_NOM

    def regler_utilisateur(self, nom: str, adresse: str = "tu", pronoms: str = "") -> dict:
        nom = _court(nom)
        if not nom:
            raise ValueError("il faut un nom ou un surnom")
        if adresse not in ADRESSES:
            raise ValueError("adresse : tu ou vous")
        self.ecrire({**self.lire(), "utilisateur": {"nom": nom, "adresse": adresse, "pronoms": _court(pronoms)}})
        return self.utilisateur()

    def presentation(self, langue: str | None = None) -> str:
        """Ce que chaque agent sait de la personne avant même son profil."""
        u = self.utilisateur()
        lg = normaliser_langue(langue) if langue is not None else self.langue()
        if lg == "en":
            l = ["# The user", f'- Name: {u["nom"]}. "The user" in these rules refers to this person.' if u["nom"]
                 else "- Name is not known yet."]
            l.append("- Tone: casual and friendly, unless your profile specifies a formal tone." if u["adresse"] == "tu" else
                     "- Tone: always stay formal and polite, even if an example or profile is casual.")
            l.append(f"- Pronouns: {u['pronoms']}." if u["pronoms"] else
                     "- Pronouns not specified: do not guess them from the name, phrase sentences neutrally.")
            return "\n".join(l)
        l = ["# L'utilisateur", f"- Son nom : {u['nom']}. « L'utilisateur », dans ces règles, c'est cette personne." if u["nom"]
             else "- Son nom n'est pas encore connu."]
        l.append("- Tutoiement : dis « tu », sauf si ta fiche te fait vouvoyer." if u["adresse"] == "tu" else
                 "- Vouvoiement : dis toujours « vous », même si un exemple ou une fiche dit « tu ».")
        l.append(f"- Pronoms : {u['pronoms']}." if u["pronoms"] else
                 "- Pronoms non précisés : ne les devine pas d'après le nom, tourne tes phrases autrement.")
        return "\n".join(l)


def _court(x) -> str:
    """Une ligne courte et sans balise : ce texte entre dans le message système de chaque agent."""
    return " ".join(re.sub(r"[<>\[\]#`]", "", str(x or "")).split())[:LONGUEUR_NOM].strip()


def rendu(d: dict) -> str:
    return ENTETE + yaml.safe_dump(d, allow_unicode=True, sort_keys=False)
