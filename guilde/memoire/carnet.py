"""Carnet de notes d'un agent : son travail en cours, à part de sa mémoire et de son identité.

À faire, brouillons, pistes, observations. Jamais placé dans le socle ni mêlé aux souvenirs : l'agent le relit
quand il en a besoin (outil carnet). Privé par défaut ; une note « publiée » peut être lue par ses collègues
(outil consulter_collegue). L'utilisateur lit tout le carnet dans le panneau de l'agent.
"""

import json
import re
import secrets
from pathlib import Path

from ..fichiers import ecrire_atomique, maintenant, verrou

MAX_NOTE = 2000


class Carnet:
    def __init__(self, donnees: Path):
        self.donnees = donnees
        self._verrou = donnees / ".ecriture.lock"

    def fichier(self, agent: str) -> Path:
        if not re.fullmatch(r"[a-z0-9_-]+", agent):
            raise ValueError(f"agent invalide : {agent}")
        return self.donnees / "agents" / agent / "carnet.jsonl"

    def lire(self, agent: str, avec_rayees: bool = False) -> list[dict]:
        f = self.fichier(agent)
        if not f.exists():
            return []
        tous = [json.loads(l) for l in f.read_text(encoding="utf-8").splitlines() if l.strip()]
        return tous if avec_rayees else [n for n in tous if not n.get("rayee_le")]

    def _ecrire(self, agent: str, liste: list[dict]) -> None:
        ecrire_atomique(self.fichier(agent), "".join(json.dumps(n, ensure_ascii=False, sort_keys=True) + "\n" for n in liste))

    def noter(self, agent: str, texte: str, fil: str = "", publiee: bool = False, externe: bool = False) -> dict:
        texte = str(texte).strip()
        if not texte:
            raise ValueError("note vide")
        if len(texte) > MAX_NOTE:
            raise ValueError(f"note trop longue ({MAX_NOTE} caractères au plus) : mets le détail dans un fichier")
        with verrou(self._verrou):
            n = {"id": "n" + secrets.token_hex(3), "texte": texte, "fil": fil, "cree_le": maintenant(),
                 "publiee": bool(publiee), "rayee_le": None, **({"externe": True} if externe else {})}
            self._ecrire(agent, self.lire(agent, avec_rayees=True) + [n])
            return n

    def _changer(self, agent: str, id_: str, **champs) -> dict:
        with verrou(self._verrou):
            tous = self.lire(agent, avec_rayees=True)
            n = next((n for n in tous if n["id"] == id_ and not n.get("rayee_le")), None)
            if n is None:
                raise KeyError(f"note introuvable : {id_}")
            n.update(champs)
            self._ecrire(agent, tous)
            return n

    def rayer(self, agent: str, id_: str) -> dict:
        return self._changer(agent, id_, rayee_le=maintenant())

    def publier(self, agent: str, id_: str, publiee: bool = True) -> dict:
        return self._changer(agent, id_, publiee=publiee)

    def chercher(self, agent: str, requete: str = "", publiees_seulement: bool = False) -> list[dict]:
        notes = [n for n in self.lire(agent) if n["publiee"] or not publiees_seulement]
        mots = [m for m in re.findall(r"[\wÀ-ÿ]{3,}", requete.lower())]
        if mots:
            notes = [n for n in notes if any(m in n["texte"].lower() for m in mots)]
        return notes[-30:]
