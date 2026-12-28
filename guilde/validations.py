"""Cartes de validation : avant toute action sensible, l'utilisateur confirme, modifie, refuse ou autorise toujours.

Actions sensibles (cahier des charges) : envoyer, publier, acheter, supprimer, installer.
En phase 2, seule « supprimer_fichier » existe ; les connecteurs des phases suivantes s'y ajouteront.
Une règle « toujours autoriser » ne vaut jamais dans une conversation qui contient du contenu externe.
Les cartes « achat » et « publication » (clics du navigateur) gardent leurs détails (montant lu sur la page,
texte qui partira) ; elles se confirment à chaque fois, et un achat demande l'empreinte (voir web/serveur.py).
"""

import json
from typing import Callable

from .base import Base
from .equipe import Equipe
from .fichiers import maintenant
from .marques import BALISE

SENSIBLES = {"supprimer_fichier", "forge_installer", "mail_envoyer", "mail_corbeille", "agenda_modifier", "agenda_supprimer",
             "demander_outil"}
# Ce qui touche à la liste d'outils d'un agent se décide carte par carte : jamais de « toujours autoriser ».
JAMAIS_TOUJOURS = {"demander_outil", "reviser_outils", "telephone_agir", "modeler_3d_local", "mail_envoyer", "installer_outil"}     # téléphone : une carte par geste ; 3D : activation unique
SILENCIEUX = {"reviser_outils"}     # la décision ne réveille pas l'agent (révision de nuit : rien à faire pour lui)
DECISIONS = {"confirmer": "confirmee", "modifier": "modifiee", "refuser": "refusee", "toujours": "toujours"}


def cle_regle(outil: str, arguments: str) -> str:
    """Le nom sous lequel « toujours autoriser » est gardé : l'outil, ou « utiliser_outil:service/outil »."""
    if outil == "utiliser_outil":
        try:
            a = json.loads(arguments or "{}")
        except ValueError:
            return outil
        if isinstance(a, dict) and a.get("serveur"):
            return f"{outil}:{a['serveur']}/{a.get('outil')}"
    return outil


class Validations:
    def __init__(self, base: Base, equipe: Equipe):
        self.base = base
        self.equipe = equipe

    def regle(self, agent: str, outil: str) -> int | None:
        r = self.base.un("SELECT id FROM regles WHERE agent=? AND outil=? AND active=1", (agent, outil))
        return r["id"] if r else None

    def demander(self, agent: str, fil: str, outil: str, arguments: str, resume: str,
                 details: dict | None = None, externe: bool = False) -> int:
        n = self.base.x("INSERT INTO validations(agent, fil, outil, arguments, resume, cree_le, externe) VALUES(?,?,?,?,?,?,?)",
                        (agent, fil, outil, arguments, resume, maintenant(), int(externe))).lastrowid
        if details:
            self.base.ecrire_etat(f"validation:{n}:details", details)
            if str(details.get("genre", "")).startswith("telephone"):     # la fenêtre du téléphone s'ouvre tout de suite
                self.base.signaler("telephone_demande", validation=n, **details)
        self.equipe.publier(fil, "guilde",
                            f"Carte de validation V-{n} : {self.equipe.nom('agent:' + agent)} veut {resume}. "
                            "En attente de l'utilisateur (page « À décider »).",
                            meta={"externe": True} if externe else None, cibles=[])
        return n

    def details(self, n: int) -> dict | None:
        return self.base.lire_etat(f"validation:{n}:details")

    def en_attente(self) -> list[dict]:
        return [dict(r) for r in self.base.tous("SELECT * FROM validations WHERE etat='attente' ORDER BY id")]

    def decider(self, n: int, decision: str, executer: Callable[[str, str, str, str], str],
                nouveaux_arguments: dict | None = None) -> dict:
        """executer(agent, fil, outil, arguments_json) fait l'action pour de vrai et renvoie son résultat."""
        if decision not in DECISIONS:
            raise ValueError(f"décision : {', '.join(DECISIONS)}")
        v = self.base.un("SELECT * FROM validations WHERE id=?", (n,))
        if v is None:
            raise ValueError(f"carte V-{n} introuvable")
        if v["etat"] != "attente":
            raise ValueError(f"carte V-{n} déjà décidée ({v['etat']})")
        nom = self.equipe.nom("agent:" + v["agent"])
        genre = (self.details(n) or {}).get("genre")
        if decision == "toujours" and v["outil"] in JAMAIS_TOUJOURS:
            raise ValueError("un outil se donne carte par carte : confirmer ou refuser (pas de « toujours »)")
        if genre and decision in ("toujours", "modifier"):
            if genre in ("installation_3d", "installation"):
                raise ValueError("cette installation se confirme ou se refuse")
            raise ValueError(f"{'un achat' if genre == 'achat' else 'une publication'} se confirme ou se refuse, "
                             "à chaque fois")
        if decision == "refuser":
            self.base.x("UPDATE validations SET etat='refusee', decide_le=? WHERE id=?", (maintenant(), n))
            self.base.auditer(v["agent"], v["fil"], v["outil"], v["arguments"], "refusé par l'utilisateur", n)
            self.equipe.publier(v["fil"], "guilde", f"V-{n} refusée par l'utilisateur : {v['resume']} n'a pas été fait.",
                                meta={"externe": True} if v["externe"] else None,
                                cibles=[] if v["outil"] in SILENCIEUX else [v["agent"]], priorite=2)
            return {"etat": "refusee"}
        arguments = v["arguments"]
        if decision == "modifier":
            if not nouveaux_arguments:
                raise ValueError("modifier : donne les nouveaux arguments")
            arguments = json.dumps({**json.loads(v["arguments"]), **nouveaux_arguments}, ensure_ascii=False)
        if decision == "toujours":
            self.base.x("INSERT INTO regles(agent, outil, cree_le) VALUES(?,?,?)", (v["agent"], cle_regle(v["outil"], v["arguments"]), maintenant()))
        resultat = executer(v["agent"], v["fil"], v["outil"], arguments)
        self.base.x("UPDATE validations SET etat=?, arguments=?, resultat=?, decide_le=? WHERE id=?",
                    (DECISIONS[decision], arguments, resultat, maintenant(), n))
        self.base.auditer(v["agent"], v["fil"], v["outil"], arguments, resultat, n)
        libelle = {"confirmer": "confirmée", "modifier": "modifiée puis confirmée",
                   "toujours": f"confirmée (et toujours autorisée pour {nom})"}[decision]
        self.equipe.publier(v["fil"], "guilde", f"V-{n} {libelle} par l'utilisateur. Résultat : {resultat}",
                            meta={"externe": True} if BALISE in resultat else None,
                            cibles=[] if v["outil"] in SILENCIEUX else [v["agent"]], priorite=2)
        return {"etat": DECISIONS[decision], "resultat": resultat}

    def regles(self) -> list[dict]:
        return [dict(r) for r in self.base.tous("SELECT * FROM regles WHERE active=1 ORDER BY id")]

    def retirer_regle(self, n: int) -> None:
        if not self.base.x("UPDATE regles SET active=0 WHERE id=? AND active=1", (n,)).rowcount:
            raise ValueError(f"règle {n} introuvable")
