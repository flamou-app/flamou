"""Identité apprise d'un agent : ce qui fait sa personnalité, au-delà de sa fiche.

Quatre rubriques, plus son expérience :
- personnalite : caractère, ton, style ;
- metier : spécialité, mission, limites ;
- methode : sa façon de travailler ;
- relation : ce que l'utilisateur attend de lui, sa façon de faire avec l'utilisateur ;
- experience : les tâches menées à bien (ajoutée par Guilde, factuelle).

Rien n'y entre sans l'accord de l'utilisateur, sauf l'expérience. Un ajout peut valoir pour un agent ou pour toute
l'équipe (donnees/equipe/identite.jsonl). Le tout est placé dans le socle de l'agent : la même identité, quel
que soit le modèle qui répond. Toute l'équipe peut la lire (outil consulter_collegue) ; personne d'autre que
l'utilisateur ne l'écrit. L'expérience, elle, est rappelée au début de chaque conversation, hors du socle.
"""

import json
import re
import secrets
from pathlib import Path

from ..fichiers import ecrire_atomique, maintenant, verrou

RUBRIQUES = {"personnalite": "Personnalité", "metier": "Métier", "methode": "Façon de travailler",
             "relation": "Relation avec l'utilisateur", "experience": "Expérience"}
EXPERIENCE_RAPPELEE = 8      # les plus récentes : le reste se consulte


class Identites:
    def __init__(self, donnees: Path):
        self.donnees = donnees
        self._verrou = donnees / ".ecriture.lock"

    def fichier(self, qui: str) -> Path:
        if qui == "equipe":
            return self.donnees / "equipe" / "identite.jsonl"
        if not re.fullmatch(r"[a-z0-9_-]+", qui):
            raise ValueError(f"agent invalide : {qui}")
        return self.donnees / "agents" / qui / "identite.jsonl"

    def lire(self, qui: str, avec_retires: bool = False) -> list[dict]:
        f = self.fichier(qui)
        if not f.exists():
            return []
        tous = [json.loads(l) for l in f.read_text(encoding="utf-8").splitlines() if l.strip()]
        return tous if avec_retires else [x for x in tous if not x.get("retire_le")]

    def ajouter(self, qui: str, rubrique: str, texte: str, source: str) -> dict:
        if rubrique not in RUBRIQUES:
            raise ValueError(f"rubrique : {', '.join(RUBRIQUES)}")
        texte = " ".join(str(texte).split())
        if not texte:
            raise ValueError("texte vide")
        with verrou(self._verrou):
            tous = self.lire(qui, avec_retires=True)
            deja = next((x for x in tous if x["texte"] == texte and x["rubrique"] == rubrique and not x.get("retire_le")), None)
            if deja:
                return deja
            x = {"id": "i" + secrets.token_hex(4), "rubrique": rubrique, "texte": texte, "source": source,
                 "cree_le": maintenant(), "retire_le": None}
            self._ecrire(qui, tous + [x])
            return x

    def retirer(self, qui: str, id_: str) -> dict:
        with verrou(self._verrou):
            tous = self.lire(qui, avec_retires=True)
            x = next((x for x in tous if x["id"] == id_ and not x.get("retire_le")), None)
            if x is None:
                raise KeyError(f"élément d'identité introuvable : {id_}")
            x["retire_le"] = maintenant()
            self._ecrire(qui, tous)
            return x

    def _ecrire(self, qui: str, liste: list[dict]) -> None:
        ecrire_atomique(self.fichier(qui), "".join(json.dumps(x, ensure_ascii=False, sort_keys=True) + "\n" for x in liste))

    def par_rubrique(self, qui: str) -> dict[str, list[dict]]:
        out = {r: [] for r in RUBRIQUES}
        for x in self.lire(qui):
            out[x["rubrique"]].append(x)
        return out

    def rendu(self, agent: str) -> str:
        """Texte du socle : ce que l'agent a appris (validé par l'utilisateur), puis ce qui vaut pour toute l'équipe.
        Ordre stable (date d'ajout) : le socle ne change qu'à un ajout ou un retrait. L'expérience n'y est pas : elle
        s'allonge à chaque tâche menée à bien, et le modèle relirait alors toutes les conversations de l'agent."""
        blocs = []
        propre = {r: xs for r, xs in self.par_rubrique(agent).items() if r != "experience"}
        lignes = [f"## {RUBRIQUES[r]}\n" + "\n".join(f"- {x['texte']}" for x in xs) for r, xs in propre.items() if xs]
        if lignes:
            blocs.append("# Ce que tu as appris (validé par l'utilisateur : fait partie de qui tu es)\n" + "\n\n".join(lignes))
        equipe = [x for x in self.lire("equipe") if x["rubrique"] != "experience"]
        if equipe:
            blocs.append("# Pour toute l'équipe (validé par l'utilisateur)\n"
                         + "\n".join(f"- {RUBRIQUES[x['rubrique']]} : {x['texte']}" for x in equipe))
        return "\n\n".join(blocs)

    def experience(self, agent: str) -> str:
        """Ses dernières tâches menées à bien, pour le début de chaque conversation (figé jusqu'au prochain résumé)."""
        xs = self.par_rubrique(agent)["experience"][-EXPERIENCE_RAPPELEE:]
        return "Ton expérience récente : " + " ; ".join(x["texte"] for x in xs) + "." if xs else ""

    def resume_public(self, agent: str) -> dict:
        """Ce qu'un collègue peut lire de cet agent : rubriques apprises et expérience."""
        return {RUBRIQUES[r]: [x["texte"] for x in xs] for r, xs in self.par_rubrique(agent).items() if xs}
