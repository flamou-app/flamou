"""Où en est l'IA de ce PC, en vrai : ce que l'interface affiche partout (pastille, accueil, conversation, réglages).

Un état = {code, nom, court, texte, aide, boutons, avance}. boutons : ce qui règle le problème, en un clic ; l'interface
sait faire chaque « action ». Aucun état « prêt » n'est annoncé sans que le modèle ait répondu.

| code            | ce qui se passe                                                            |
|-----------------|----------------------------------------------------------------------------|
| pret, dort      | le modèle répond ; endormi, il se réveille au prochain message             |
| cle             | pas d'IA sur ce PC, mais une IA par clé d'API répond                        |
| aucune          | rien n'est installé ni réglé                                               |
| telechargement  | un modèle (ou le moteur) arrive ; avance : pour cent                       |
| demarrage       | le modèle se charge en mémoire                                             |
| changement      | l'utilisateur vient d'en choisir un autre                                  |
| occupe          | le modèle principal, lancé par un script de l'utilisateur, ne répond pas   |
| arrete          | un modèle est là, mais pas lancé                                           |
| panne           | le moteur est tombé, ou l'IA choisie ne répond pas ; aide : la raison      |
"""

import time

from . import machine as pc
from .ia import FOURNISSEURS, nom_de, nom_lisible
from . import i18n

CACHE = 3.0              # secondes entre deux questions au serveur du modèle
SERVENT = ("pret", "dort", "cle")


class EtatIA:
    def __init__(self, g, orch):
        self.g, self.orch = g, orch
        self._sante: tuple[bool, float] = (False, 0.0)

    def repond(self) -> bool:
        ok, quand = self._sante
        if time.monotonic() - quand > CACHE or not quand:
            ok = self.g.llm.sante()
            self._sante = (ok, time.monotonic())
        return ok

    def lire(self) -> dict:
        """L'état, et de quoi mettre le modèle de secours en route quand celui de ce PC ne répond pas (secours.py)."""
        e = self._lire()
        claude = getattr(self.g, "claude", None)
        secours = getattr(claude, "secours", None)
        if secours is None or e["code"] not in ("panne", "occupe", "arrete"):
            return e
        lg = self.g.reglages.langue() if getattr(self.g, "reglages", None) else i18n.langue_active()
        if (b := secours.bouton()) and not any(x.get("id") == b.get("id") and x["action"] == b["action"] for x in e["boutons"]):
            e["boutons"].append({**b, "texte": i18n.t("etat_ia.btn_secours", lg, nom=b["nom"])})
        return {**e, "secours": {"nom": secours.nom(), "accords": secours.accords(), "d_office": secours.config()["sans_demander"] and bool(secours.en_ligne())}}

    def _lire(self) -> dict:
        g, ia = self.g, self.g.ia
        lg = g.reglages.langue() if getattr(g, "reglages", None) else i18n.langue_active()
        tr = lambda cle, **kw: i18n.t(cle, lg, **kw)
        mode = g.mode.etat() if g.mode else {}
        nom = (ia.nom_local(mode.get("fichier")) if ia else "") or tr("nav.modele_local")
        if bascule := mode.get("bascule"):
            if ia and ia.moteur.etat == "installation":
                return self._arrive(tr("etat_ia.le_moteur"), ia.moteur.fait, ia.moteur.total, lg)
            ident = bascule.split(":", 1)[-1]
            vise = nom if ":" not in bascule else (nom_lisible if ia and ident == ia.config().get("principal") else nom_de)(ident)
            return _etat("changement", vise, tr("etat_ia.change_court"), tr("etat_ia.change_texte", nom=vise),
                         tr("etat_ia.change_aide"))
        source = (ia.config().get("source") if ia else None) or None
        if self.repond():
            if ia and not source and (f := self._cle_seule()):
                return _etat("cle", f, tr("etat_ia.pret_court"), tr("etat_ia.cle_texte", nom=f), tr("etat_ia.cle_aide"))
            if self.orch is not None and self.orch.sommeil:
                return _etat("dort", nom, tr("etat_ia.dort_court"), tr("etat_ia.dort_texte", nom=nom), tr("etat_ia.dort_aide"))
            return _etat("pret", nom, tr("etat_ia.pret_court"), tr("etat_ia.pret_texte", nom=nom), tr("etat_ia.pret_aide", nom=nom))
        if ia is None:
            return _etat("occupe", nom, tr("etat_ia.occupe_court"), tr("etat_ia.ne_repond_pas", nom=nom), "")
        if source:
            ou = {"ollama": "Ollama", "lmstudio": "LM Studio"}.get(source.get("genre"), tr("etat_ia.adresse_choisie"))
            cible = tr("etat_ia.cette_adresse") if source.get("genre") == "openai" else ou
            return _etat("panne", nom, tr("etat_ia.panne_court"), tr("etat_ia.ne_repond_pas", nom=ou),
                         tr("etat_ia.source_aide", nom=nom, cible=cible),
                         {"texte": tr("etat_ia.btn_choisir_ia"), "action": "ouvrir-ia"})
        m = ia.moteur
        if m.etat == "demarrage":
            return _etat("demarrage", nom, tr("etat_ia.demarre_court"), tr("etat_ia.demarre_texte", nom=nom),
                         tr("etat_ia.demarre_aide"))
        if m.etat == "panne":
            return _etat("panne", nom, tr("etat_ia.panne_court"), tr("etat_ia.panne_texte", nom=nom), m.erreur,
                         {"texte": tr("etat_ia.btn_relancer"), "action": "relancer-moteur"},
                         {"texte": tr("etat_ia.btn_autre_ia"), "action": "ouvrir-ia"})
        if en_cours := next((t for t in ia.telechargements.values() if t["etat"] == "en cours"), None):
            return self._arrive(en_cours["nom"], en_cours["fait"], en_cours["total"], lg)
        if ia.script_principal() is not None:
            return _etat("occupe", nom, tr("etat_ia.occupe_court"), tr("etat_ia.occupe_texte", nom=nom),
                         tr("etat_ia.occupe_aide"))
        if f := self._cle_prete():
            return _etat("cle", f, tr("etat_ia.pret_court"), tr("etat_ia.cle_texte", nom=f), tr("etat_ia.cle_aide"))
        if (d := ia.defaut().removeprefix("api:")) and ia.pret(d):
            return _etat("panne", FOURNISSEURS[d]["nom"], tr("etat_ia.pause_court"), tr("etat_ia.pause_texte", nom=FOURNISSEURS[d]["nom"]),
                         tr("etat_ia.budget_aide", raison=(ia.budget_atteint() or tr("etat_ia.plafond_defaut")).capitalize()),
                         {"texte": tr("etat_ia.btn_budget"), "action": "ouvrir-ia"})
        if coupe := next((t for t in ia.telechargements.values() if t["etat"] in ("interrompu", "échec")), None):
            return _etat("panne", coupe["nom"], tr("etat_ia.coupe_court"), tr("etat_ia.dl_arrete", nom=coupe["nom"]),
                         coupe["erreur"] or tr("etat_ia.dl_reprendre_aide"),
                         {"texte": tr("etat_ia.btn_reprendre"), "action": "ia-reprendre", "id": coupe["id"]},
                         {"texte": tr("etat_ia.btn_autre_ia"), "action": "ouvrir-ia"})
        if la := next((x for x in ia.locaux() if x["complet"]), None):
            return _etat("arrete", la["nom"], tr("etat_ia.arrete_court"), tr("etat_ia.arrete_texte", nom=la["nom"]),
                         tr("etat_ia.arrete_aide"),
                         {"texte": tr("etat_ia.btn_lancer"), "action": "ci-local", "id": la["id"], "nom": la["nom"]})
        if pc.mesuree() and (c := ia.conseil())["conseille"] != "cle":
            m = next(x for x in c["choix"] if x["conseille"])
            return _etat("aucune", "", tr("etat_ia.aucune_court"), tr("etat_ia.aucune_texte"),
                         tr("etat_ia.aucune_conseil_aide", phrase=c["phrase"], taille=m["taille"]),
                         {"texte": tr("etat_ia.btn_installer", nom=m["nom"]), "action": "ia-conseil", "id": m["id"], "nom": m["nom"]},
                         {"texte": tr("etat_ia.btn_autres_choix"), "action": "ouvrir-ia"})
        return _etat("aucune", "", tr("etat_ia.aucune_court"), tr("etat_ia.aucune_texte"),
                     tr("etat_ia.aucune_aide"),
                     {"texte": tr("etat_ia.btn_choisir_ia"), "action": "ouvrir-ia"})

    def _cle_seule(self) -> str:
        """Le modèle « de ce PC » est en fait l'IA à clé par défaut (rien d'autre n'est installé)."""
        from .liaisons import ClientCle
        autre = self.g.ia.source()
        return FOURNISSEURS[autre.fournisseur]["nom"] if isinstance(autre, ClientCle) else ""

    def _cle_prete(self) -> str:
        d = self.g.ia.defaut().removeprefix("api:")
        return FOURNISSEURS[d]["nom"] if d and self.g.ia.disponible(d) else ""

    @staticmethod
    def _arrive(nom: str, fait: int, total: int, lg: str | None = None) -> dict:
        pct = min(99, round(100 * fait / total)) if total else 0
        return {**_etat("telechargement", nom, f"{pct} %", i18n.t("etat_ia.dl_texte", lg, pct=pct),
                        i18n.t("etat_ia.dl_aide", lg, nom=nom),
                        {"texte": i18n.t("etat_ia.btn_voir", lg), "action": "ouvrir-ia"}), "avance": pct}


def _etat(code: str, nom: str, court: str, texte: str, aide: str, *boutons) -> dict:
    return {"code": code, "nom": nom, "court": court, "texte": texte, "aide": aide, "boutons": list(boutons), "avance": None}
