"""Ajouts à l'identité proposés par les agents (leçons) : ils attendent la validation de l'utilisateur.

Chaque proposition a une rubrique (voir memoire/identite.py) et peut être proposée pour toute l'équipe. L'utilisateur
valide pour l'agent, pour toute l'équipe, retouche le texte, ou refuse (voir actions.decider_lecon)."""

import json
import secrets
from pathlib import Path

from ..fichiers import ecrire_atomique, maintenant, verrou


class Lecons:
    def __init__(self, donnees: Path):
        self.fichier = donnees / "a-valider" / "lecons.jsonl"
        self._verrou = donnees / ".ecriture.lock"

    def lire(self) -> list[dict]:
        if not self.fichier.exists():
            return []
        return [json.loads(l) for l in self.fichier.read_text(encoding="utf-8").splitlines() if l.strip()]

    def _ecrire(self, liste: list[dict]) -> None:
        ecrire_atomique(self.fichier, "".join(json.dumps(x, ensure_ascii=False, sort_keys=True) + "\n"
                                              for x in liste))

    def proposer(self, agent: str, texte: str, origine: str | None = None, rubrique: str = "methode",
                 equipe: bool = False, pourquoi: str = "") -> dict:
        with verrou(self._verrou):
            liste = self.lire()
            if origine:
                deja = next((x for x in liste if x.get("origine") == origine), None)
                if deja:
                    return deja
            texte = " ".join(texte.split())
            if not texte:
                raise ValueError("texte vide")
            deja = next((x for x in liste if x["agent"] == agent and x["texte"] == texte and x["etat"] == "en_attente"), None)
            if deja:
                return deja
            l = {"id": "l" + secrets.token_hex(3), "agent": agent, "texte": texte, "rubrique": rubrique,
                 "equipe": bool(equipe), "pourquoi": pourquoi.strip(),
                 "etat": "en_attente", "cree_le": maintenant(), "origine": origine}
            liste.append(l)
            self._ecrire(liste)
            return l

    def en_attente(self) -> list[dict]:
        return [x for x in self.lire() if x["etat"] == "en_attente"]

    def decider(self, id_: str, etat: str, **champs) -> dict:
        assert etat in ("validee", "refusee")
        with verrou(self._verrou):
            liste = self.lire()
            l = next((x for x in liste if x["id"] == id_), None)
            if l is None:
                raise KeyError(f"leçon introuvable : {id_}")
            l["etat"], l["decidee_le"] = etat, maintenant()
            l.update(champs)
            self._ecrire(liste)
            return l
