"""Demandes de fusion (PR) ouvertes par les agents : la liste pour « À décider », et la décision de l'utilisateur.

Seules les branches guilde/… du dépôt lui-même sont montrées : une PR ouverte à la main, ou venue de la copie
d'un inconnu, ne se retrouve jamais dans « Tout fusionner ». Aucun outil d'agent ne mène ici : fusionner passe par
l'interface, donc par l'utilisateur. La liste est lue sur GitHub en arrière-plan ; l'interface lit la dernière connue.
"""

import re
import threading
import time
import zlib
from concurrent.futures import ThreadPoolExecutor

import httpx

from .produit import PRODUIT

_AUTEUR = re.compile(r"— Préparé par l'agent ([\w-]+) \(Guilde\)\s*$")
INTERVALLE = 120            # secondes entre deux lectures de GitHub
ETATS = {"dirty": "conflit", "unstable": "verifications", "blocked": "bloquee"}


class Demandes:
    def __init__(self, projets):
        self.projets = projets
        self.attente = 1.5              # secondes entre deux essais (GitHub recalcule après chaque fusion)
        self._groupes: list[dict] = []
        self._lu = 0.0
        self._verrou = threading.Lock()
        self._fond: threading.Thread | None = None
        self._encore = False            # changement arrivé pendant une lecture : relire une fois de plus

    # --- liste -------------------------------------------------------------------

    def nombre(self) -> int:
        return sum(len(x["prs"]) for x in self._groupes)

    def version(self) -> int:
        """Change quand la liste change : l'interface sait qu'elle doit se redessiner."""
        return zlib.crc32(repr(self._groupes).encode())

    def lister(self) -> list[dict]:
        self.surveiller()
        return self._groupes

    def surveiller(self, force: bool = False) -> None:
        """Relit GitHub en arrière-plan si la liste date."""
        if not force and time.monotonic() - self._lu < INTERVALLE and self._lu:
            return
        if self._fond and self._fond.is_alive():
            self._encore = self._encore or force
            return
        self._fond = threading.Thread(target=self._en_fond, daemon=True)
        self._fond.start()

    def _en_fond(self) -> None:
        self.relire()
        while self._encore:
            self._encore = False
            self.relire()

    def relire(self) -> list[dict]:
        with self._verrou:
            self._lu = time.monotonic()
            groupes = []
            for nom in self.projets.config():
                try:
                    groupe = self._projet(nom)
                except Exception as e:
                    # GitHub ou trousseau injoignable : garder ce qu'on savait, en le disant.
                    ancien = next((x for x in self._groupes if x["projet"] == nom), None)
                    groupe = {**(ancien or {"projet": nom, "depot": "", "prs": []}), "erreur": (str(e) or type(e).__name__)[:200]}
                if groupe and (groupe["prs"] or groupe.get("erreur")):
                    groupes.append(groupe)
            self._groupes = groupes
            return groupes

    def _depot(self, nom: str) -> str | None:
        c = self.projets.config().get(nom)
        if c is None:
            raise ValueError(f"projet inconnu : {nom}")
        return self.projets.depot_github(c)

    def _projet(self, nom: str) -> dict | None:
        depot = self._depot(nom)
        if not depot or not self.projets._jeton(nom):
            return None
        prs, page = [], 1
        while True:
            r = self.projets._api(nom, "GET", f"/repos/{depot}/pulls",
                                  params={"state": "open", "sort": "created", "direction": "asc", "per_page": 100, "page": page})
            if r.status_code == 404:
                return None                         # dépôt que ce jeton ne couvre pas
            if r.status_code == 401:
                raise ValueError("jeton GitHub refusé (expiré ?) : remplace-le dans Permissions › Trousseau")
            if r.status_code != 200:
                raise ValueError(f"GitHub répond {r.status_code}")
            prs += r.json()
            if len(r.json()) < 100:
                break
            page += 1
        miennes = [p for p in prs if self._d_un_agent(p, depot)]
        with ThreadPoolExecutor(8) as ex:
            return {"projet": nom, "depot": depot, "prs": sorted(ex.map(lambda p: self._pr(nom, depot, p), miennes),
                                                                  key=lambda p: p["numero"])}

    @staticmethod
    def _d_un_agent(p: dict, depot: str) -> bool:
        tete = p.get("head") or {}
        return (str(tete.get("ref", "")).startswith("guilde/")
                and str((tete.get("repo") or {}).get("full_name", "")).lower() == depot.lower())

    def _pr(self, nom: str, depot: str, p: dict) -> dict:
        r = self.projets._api(nom, "GET", f"/repos/{depot}/pulls/{p['number']}")
        d = r.json() if r.status_code == 200 else p
        auteur = _AUTEUR.search(p.get("body") or "")
        etat = "brouillon" if d.get("draft") else ETATS.get(d.get("mergeable_state"), "prete")
        return {"numero": p["number"], "titre": p["title"], "lien": p["html_url"], "cree_le": p["created_at"],
                "agent": auteur.group(1) if auteur else "", "branche": p["head"]["ref"], "vers": p["base"]["ref"],
                "sha": d["head"]["sha"], "etat": etat, "description": _AUTEUR.sub("", p.get("body") or "").strip()[:2000],
                "ajouts": d.get("additions"), "retraits": d.get("deletions"), "fichiers": d.get("changed_files")}

    # --- décision de l'utilisateur ----------------------------------------------------------

    def _lire(self, nom: str, numero: int) -> tuple[str, dict]:
        depot = self._depot(nom)
        if not depot:
            raise ValueError(f"{nom} n'est pas relié à GitHub")
        r = self.projets._api(nom, "GET", f"/repos/{depot}/pulls/{numero}")
        if r.status_code != 200:
            raise ValueError(f"PR {numero} introuvable ({r.status_code})")
        if not self._d_un_agent(r.json(), depot):
            raise ValueError(f"PR {numero} : elle ne vient pas d'un agent de {PRODUIT}, décide-la sur GitHub")
        return depot, r.json()

    def fusionner(self, nom: str, numero: int, sha: str) -> dict:
        """Fusionne la version que l'utilisateur a vue (sha) : si l'agent a ajouté un commit depuis, GitHub refuse."""
        methode, refus = "merge", "GitHub calcule encore : réessaie dans une minute"
        for essai in range(8):
            if essai:
                time.sleep(self.attente)
            depot, d = self._lire(nom, numero)
            if d.get("merged"):
                return self._retirer(nom, numero, "déjà fusionnée")
            if d.get("state") != "open":
                return self._retirer(nom, numero, "déjà fermée")
            if d["head"]["sha"] != sha:
                self.surveiller(force=True)
                raise ValueError(f"PR {numero} : l'agent a ajouté du travail depuis, relis-la avant de fusionner")
            if d.get("draft"):
                raise ValueError(f"PR {numero} : c'est encore un brouillon")
            if d.get("mergeable") is None:
                continue                            # une autre fusion vient de passer
            if d["mergeable"] is False:
                self.surveiller(force=True)
                raise ValueError(f"PR {numero} : conflit avec {d['base']['ref']}, demande à l'agent de la mettre à jour")
            r = self.projets._api(nom, "PUT", f"/repos/{depot}/pulls/{numero}/merge",
                                  json={"sha": sha, "merge_method": methode})
            if r.status_code == 200:
                return self._retirer(nom, numero, "fusionnée")
            refus = _message(r)
            if r.status_code == 405 and "not allowed" in refus.lower() and methode == "merge":
                methode = "squash"                  # dépôt qui n'accepte que les fusions en un seul commit
            elif not (r.status_code in (405, 409) and "modified" in refus.lower()):
                break
        raise ValueError(f"PR {numero} pas fusionnée : {refus}")

    def refuser(self, nom: str, numero: int) -> dict:
        """Ferme la PR sans la fusionner (l'utilisateur peut la rouvrir sur GitHub, la branche reste)."""
        depot, _ = self._lire(nom, numero)
        r = self.projets._api(nom, "PATCH", f"/repos/{depot}/pulls/{numero}", json={"state": "closed"})
        if r.status_code != 200:
            raise ValueError(f"PR {numero} pas fermée : {_message(r)}")
        return self._retirer(nom, numero, "refusée")

    def _retirer(self, nom: str, numero: int, resultat: str) -> dict:
        with self._verrou:
            self._groupes = [x for x in ({**x, "prs": [p for p in x["prs"] if (x["projet"], p["numero"]) != (nom, numero)]}
                                         for x in self._groupes) if x["prs"] or x.get("erreur")]
            self._lu = 0.0                          # les autres PR ont pu changer d'état : à relire
        return {"ok": True, "numero": numero, "resultat": resultat}


def _message(r: httpx.Response) -> str:
    try:
        return str(r.json().get("message") or r.status_code)[:200]
    except ValueError:
        return f"GitHub répond {r.status_code}"
