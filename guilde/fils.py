"""Fils de conversation : privé (l'utilisateur ↔ agent), salon, messages entre agents, tâche.

Chaque fil a son propre contexte par agent, son fil rouge, sa mémoire et son dossier partagé :
ce qui se dit dans un salon ou un projet ne fuit pas dans un autre.
"""

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from . import systeme
from .base import Base
from .fichiers import maintenant
from .memoire import FilRouge

NOM_VALIDE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,40}$")


@dataclass
class Fil:
    id: str
    type: str                 # prive | salon | dm | tache | routine
    nom: str
    membres: list = field(default_factory=list)   # identifiants d'agents (l'utilisateur est toujours là)
    animateur: str | None = None
    projet: str | None = None
    origine: str | None = None   # pour une tâche : le fil d'où elle vient
    etat: str = "actif"

    @property
    def suffixe(self) -> str:
        return self.id.split(":", 1)[1]


class Fils:
    def __init__(self, donnees: Path, base: Base):
        self.donnees = donnees
        self.base = base

    def _ligne(self, r) -> Fil:
        return Fil(id=r["id"], type=r["type"], nom=r["nom"], membres=json.loads(r["membres"]),
                   animateur=r["animateur"], projet=r["projet"], origine=r["origine"], etat=r["etat"])

    def _creer(self, fil: Fil) -> Fil:
        self.base.x("INSERT OR IGNORE INTO fils(id, type, nom, membres, animateur, projet, origine, etat, cree_le) "
                    "VALUES(?,?,?,?,?,?,?,?,?)",
                    (fil.id, fil.type, fil.nom, json.dumps(fil.membres), fil.animateur, fil.projet,
                     fil.origine, fil.etat, maintenant()))
        return self.obtenir(fil.id)

    def obtenir(self, id_: str) -> Fil:
        r = self.base.un("SELECT * FROM fils WHERE id=?", (id_,))
        if r:
            return self._ligne(r)
        genre, _, reste = id_.partition(":")
        if genre == "prive" and reste:
            return self._creer(Fil(id=id_, type="prive", nom=f"Toi et {reste}", membres=[reste]))
        if genre == "dm" and "~" in reste:
            a, b = reste.split("~", 1)
            return self._creer(Fil(id=id_, type="dm", nom=f"{a} et {b}", membres=[a, b]))
        raise KeyError(f"fil inconnu : {id_}")

    def lister(self, type_: str | None = None) -> list[Fil]:
        if type_:
            return [self._ligne(r) for r in self.base.tous("SELECT * FROM fils WHERE type=? ORDER BY id", (type_,))]
        return [self._ligne(r) for r in self.base.tous("SELECT * FROM fils ORDER BY type, id")]

    @staticmethod
    def id_dm(a: str, b: str) -> str:
        x, y = sorted((a, b))
        return f"dm:{x}~{y}"

    def creer_salon(self, nom: str, membres: list[str], animateur: str | None = None,
                    projet: str | None = None) -> Fil:
        if not NOM_VALIDE.match(nom) or systeme.nom_reserve(nom):
            raise ValueError("nom de salon : minuscules, chiffres, - et _ seulement")
        if projet is not None and (not NOM_VALIDE.match(projet) or systeme.nom_reserve(projet)):
            raise ValueError("nom de projet : minuscules, chiffres, - et _ seulement")
        if not membres:
            raise ValueError("un salon a besoin d'au moins un agent")
        if self.base.un("SELECT 1 FROM fils WHERE id=?", (f"salon:{nom}",)):
            raise ValueError(f"le salon {nom} existe déjà")
        animateur = animateur or membres[0]
        if animateur not in membres:
            raise ValueError("l'animateur doit être membre du salon")
        return self._creer(Fil(id=f"salon:{nom}", type="salon", nom=nom, membres=list(membres),
                               animateur=animateur, projet=projet))

    def creer_tache(self, numero: int, titre: str, membres: list[str], origine: str) -> Fil:
        projet = self.obtenir(origine).projet if origine else None
        return self._creer(Fil(id=f"tache:{numero}", type="tache", nom=f"T-{numero} {titre}"[:80],
                               membres=list(dict.fromkeys(membres)), origine=origine, projet=projet))

    def ajouter_membre(self, fil: Fil, agent: str) -> None:
        if agent not in fil.membres:
            fil.membres.append(agent)
            self.base.x("UPDATE fils SET membres=? WHERE id=?", (json.dumps(fil.membres), fil.id))

    # --- ce que voit un agent dans un fil ------------------------------------

    def racine(self, fil: Fil) -> Fil:
        """Le fil « porteur » d'une tâche (salon ou privé d'où elle vient), pour la mémoire et le partage."""
        vus = set()
        while fil.type == "tache" and fil.origine and fil.origine not in vus:
            vus.add(fil.id)
            fil = self.obtenir(fil.origine)
        return fil

    def portee_ici(self, fil: Fil) -> str | None:
        """Mémoire propre au travail en cours : celle du projet, sinon celle du salon."""
        r = self.racine(fil)
        if r.projet or fil.projet:
            return f"projet:{r.projet or fil.projet}"
        if r.type == "salon":
            return f"salon:{r.suffixe}"
        return None

    def portees(self, fil: Fil, agent: str) -> list[str]:
        p = ["moi", f"agent:{agent}"]
        ici = self.portee_ici(fil)
        if ici:
            p.append(ici)
        return p

    def fils_lisibles(self, fil: Fil) -> list[str]:
        """Conversations passées où l'agent peut chercher, sans sortir du cloisonnement."""
        ici = self.portee_ici(fil)
        if ici is None:
            return list(dict.fromkeys([fil.id, self.racine(fil).id]))
        return [f.id for f in self.lister() if self.portee_ici(f) == ici]

    def chemin_fil_rouge(self, fil: Fil) -> Path:
        if fil.type == "prive":
            return self.donnees / "agents" / fil.suffixe / "fil-rouge.yaml"
        dossier = {"salon": "salons", "dm": "dm", "tache": "taches", "routine": "routines"}[fil.type]
        return self.donnees / dossier / fil.suffixe / "fil-rouge.yaml"

    def fil_rouge(self, fil: Fil) -> FilRouge:
        return FilRouge.charger(self.chemin_fil_rouge(fil))

    def dossier_partage(self, fil: Fil) -> Path:
        r = self.racine(fil)
        if r.projet:
            return self.donnees / "projets" / r.projet / "partage"
        if r.type == "salon":
            return self.donnees / "salons" / r.suffixe / "partage"
        if r.type == "prive":
            return self.donnees / "agents" / r.suffixe / "partage"
        if r.type == "routine":
            return self.donnees / "agents" / r.membres[0] / "partage"
        return self.donnees / "dm" / r.suffixe / "partage"
