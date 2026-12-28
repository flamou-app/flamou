"""Rappels côté interface : la page (créer, modifier, reporter, terminer) et l'annonce sur chaque appareil, une seule fois.

Qui montre quoi, appareil par appareil :
  abonné aux notifications push   le push ; son service worker se tait si la page est sous les yeux de l'utilisateur
  le PC sans push                 la notification du bureau (notification_pc.py), sauf si une page y est sous ses yeux
  une page ouverte                la carte du rappel, avec ses boutons
Le texte n'est jamais envoyé à un appareil protégé par une empreinte : la notification resterait lisible une fois verrouillé.
Il ne l'est pas non plus s'il vient d'un contenu externe, ni si l'utilisateur l'a masqué.
"""

import threading
import time

from fastapi import Body, Depends

from .. import i18n
from ..heures import HeureAmbigue
from ..notification_pc import NotificationsPC
from ..produit import PRODUIT

REGARDE = 45              # secondes : la page dit toutes les 30 s si elle est sous les yeux de l'utilisateur
CLE_PC = "appareils_pc"   # appareils vus sur ce PC même : pour ne pas y doubler le push


class Annonceur:
    def __init__(self, g, bus, push, cles, acces, presence: dict):
        self.g, self.bus, self.push, self.cles, self.acces, self.presence = g, bus, push, cles, acces, presence
        self.rappels = g.routines.rappels
        self.pc = NotificationsPC()
        self.ouvrir = lambda: None                 # montre la fenêtre de Flamou (serveur.py)
        self._sur_pc: dict[str, tuple[int, str]] = {}

    def noter_presence(self, appareil: int, d: dict, sur_pc: bool) -> None:
        # « regarde » absent : une page d'avant cette version ; visible en tient lieu.
        self.presence[appareil] = {"visible": bool(d.get("visible")), "regarde": bool(d.get("regarde", d.get("visible"))), "vu": time.time()}
        if sur_pc and appareil not in (connus := self.g.base.lire_etat(CLE_PC, []) or []):
            self.g.base.ecrire_etat(CLE_PC, [*connus, appareil])

    def passer(self) -> None:
        """Appelé par la veille du serveur, deux fois par seconde."""
        self._fermer_traites()
        pris = self.rappels.a_annoncer()
        manques = [r for r in pris if r["manque"] and not r["tache"]]
        seuls = pris if len(manques) < 2 else [r for r in pris if r not in manques]
        if len(manques) > 1:                # PC éteint longtemps : une notification, pas dix
            self._annoncer(None, self._t("notif.manques", n=len(manques)), self._t("notif.manques_corps"), "/#/rappels", manques)
        for r in seuls:
            if r["tache"]:
                self._annoncer(r, self._t("notif.tache", agent=self.g.equipe.nom("agent:" + r["agent"])), r["texte"], f"/#/tache/{r['tache']}", [r])
            else:
                titre = self._t("notif.manque", quand=self.rappels.dire(r["instant"])) if r["manque"] else self._t("notif.titre")
                self._annoncer(r, titre, r["texte"], "/#/rappels", [r])

    def _t(self, cle: str, **v) -> str:
        return i18n.t("rappels." + cle, self.g.reglages.langue(), **v)

    def _annoncer(self, r: dict | None, titre: str, corps: str, url: str, groupe: list[dict]) -> None:
        prefs = self.rappels.preferences()
        appareils = [a["id"] for a in self.acces.appareils()]
        abonnes = [a for a in appareils if self.push.abonne(a)]
        sur_pc = set(self.g.base.lire_etat(CLE_PC, []) or [])
        montrable = r is None or prefs["texte_visible"] and not r["externe"]
        proteges = {a for a in appareils if self.cles.a_une_cle(a)}
        cle = f"rappel-{r['id']}" if r else "rappels-manques"
        boutons = r is not None and not r["tache"] and not r["agent"]
        def message(cache: bool) -> dict:
            m = {"titre": titre if not cache else PRODUIT, "corps": corps if not cache else self._t("notif.cache"), "url": url if not cache else "/#/rappels", "tag": cle}
            if boutons and not cache:
                m.update(rappel=r["id"], sonnerie=r["sonne_le"], actions=[{"action": "reporter", "title": self._t("notif.reporter")},
                                                                          {"action": "terminer", "title": self._t("notif.terminer")}])
            return m
        for cache in (False, True):
            if ids := [a for a in abonnes if (a in proteges or not montrable) == cache]:
                m = message(cache)
                threading.Thread(target=self.push.envoyer, args=(ids, m.pop("titre"), m.pop("corps"), m.pop("url")), kwargs={"plus": m}, daemon=True).start()
        regarde = {a for a, p in self.presence.items() if p.get("regarde") and time.time() - p["vu"] < REGARDE}
        servis = set(abonnes)
        if prefs["notification_pc"] and not sur_pc & (servis | regarde):
            m = message(not montrable or bool(sur_pc & proteges))
            actions = [("default", self._t("notif.ouvrir")), *((x["action"], x["title"]) for x in m.get("actions", []))]
            if self.pc.montrer(cle, m["titre"], m["corps"], actions, lambda quoi: self._agir(quoi, r)):
                servis |= sur_pc
                self._sur_pc[cle] = (r["id"], r["sonne_le"]) if r else (0, "")
        # La page va lire le texte elle-même (/api/rappels) : verrouillée, elle ne l'obtient pas.
        self.bus.emettre({"type": "rappel", "rappels": [x["id"] for x in groupe], "servis": sorted(servis)})

    def _agir(self, quoi: str, r: dict | None) -> None:
        if quoi == "reporter" and r:
            self.rappels.reporter(r["id"], sonnerie=r["sonne_le"])
        elif quoi == "terminer" and r:
            self.rappels.terminer(r["id"], sonnerie=r["sonne_le"])
        else:
            self.ouvrir()

    def _fermer_traites(self) -> None:
        """Fait ou reporté ailleurs (téléphone, page) : la notification du bureau s'en va aussi."""
        for cle in self.pc.ouvertes():
            n, sonnerie = self._sur_pc.get(cle, (0, ""))
            if n:
                x = self.g.base.un("SELECT etat, sonne_le, tache FROM rappels WHERE id=?", (n,))
                if x is None or x["sonne_le"] != sonnerie or x["etat"] != "sonne" and not x["tache"]:
                    self.pc.fermer(cle)
            elif not self.rappels.lister("sonne"):
                self.pc.fermer(cle)


def brancher(app, g, appareil) -> None:
    rp = g.routines.rappels

    def rendre(r: dict, m=None) -> dict:
        return {"rappel": rp.fiche(r), "note": rp.notes(m) if m else ""}

    def noter(quoi: str, r: dict) -> None:
        g.base.auditer("utilisateur", "", f"rappel_{quoi}", "{}", f"R-{r['id']} {r['texte']}")

    def dit(d: dict, cle: str) -> str | None:
        return None if d.get(cle) is None else str(d[cle])

    def choisir(e: HeureAmbigue) -> dict:
        return {"choix": rp.choix(e)}

    @app.get("/api/rappels")
    def rappels(a=Depends(appareil)):
        return {**{cle: [rp.fiche(r) for r in rp.lister(etat)] for cle, etat in (("sonnes", "sonne"), ("prevus", "prevu"), ("finis", "termine"))},
                "agents": [{"id": x, "nom": g.equipe.nom("agent:" + x)} for x in g.equipe.agents()], "reglages": rp.preferences()}

    @app.post("/api/rappels/comprendre")
    def comprendre(d: dict = Body(...), a=Depends(appareil)):
        """Ce que Flamou a compris de l'heure, pendant qu'on l'écrit. Rien n'est enregistré."""
        try:
            m, regle = rp.apercevoir(str(d.get("quand") or ""), str(d.get("repete") or ""), d.get("id"))
        except HeureAmbigue as e:
            return choisir(e)
        return {"quand": rp.dire(m.instant), "attente": rp.attente(m.instant), "note": rp.notes(m), "repetition": regle}

    @app.post("/api/rappels")
    def creer(d: dict = Body(...), a=Depends(appareil)):
        try:
            r, m = rp.creer(d.get("texte"), str(d.get("quand") or ""), dit(d, "repete") or "", dit(d, "agent") or "")
        except HeureAmbigue as e:
            return choisir(e)
        noter("cree", r)
        return rendre(r, m)

    @app.post("/api/rappels/reglages")
    def regler(d: dict = Body(...), a=Depends(appareil)):
        return rp.regler(str(d.get("quoi") or ""), bool(d.get("oui")))

    @app.post("/api/rappels/{n}")
    def modifier(n: int, d: dict = Body(...), a=Depends(appareil)):
        try:
            r, m = rp.modifier(n, dit(d, "texte"), dit(d, "quand"), dit(d, "repete"), dit(d, "agent"))
        except HeureAmbigue as e:
            return choisir(e)
        noter("modifie", r)
        return rendre(r, m)

    @app.post("/api/rappels/{n}/reporter")
    def reporter(n: int, d: dict = Body(default={}), a=Depends(appareil)):
        try:
            r, m = rp.reporter(n, dit(d, "quand") or "10 min", dit(d, "sonnerie"))
        except HeureAmbigue as e:
            return choisir(e)
        noter("reporte", r)
        return rendre(r, m)

    @app.post("/api/rappels/{n}/terminer")
    def terminer(n: int, d: dict = Body(default={}), a=Depends(appareil)):
        r = rp.terminer(n, dit(d, "sonnerie"))
        noter("termine", r)
        return rendre(r)

    @app.post("/api/rappels/{n}/lancer")
    def lancer(n: int, a=Depends(appareil)):
        r = rp.lancer(n)
        noter("lance", r)
        return rendre(r)

    @app.delete("/api/rappels/{n}")
    def supprimer(n: int, a=Depends(appareil)):
        noter("supprime", rp.supprimer(n))
        return {"ok": True}
