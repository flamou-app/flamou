"""Flamou est-il devant toi, sur ce PC ? Les agents à l'écran (fenêtre transparente) se cachent quand sa page l'est, puisqu'ils
sont déjà dans la conversation, et reviennent quand elle est réduite ou passée derrière. Un clic sur l'un d'eux ramène à sa
conversation. Rien n'est gardé : seulement les pages ouvertes en ce moment sur ce PC."""

import time

VALABLE_S = 75          # une page devant toi le redit toutes les 30 s ; muette depuis plus longtemps, elle ne compte plus
ATTENTE_S = 30          # une demande d'ouverture attend la page qu'on vient de lancer
PAGES_MAX = 20


class PremierPlan:
    def __init__(self, emettre, horloge=time.time):
        self._emettre, self._heure = emettre, horloge
        self._pages: dict[str, dict] = {}
        self._dit: dict | None = None
        self._voulu: tuple[str, float] | None = None

    def etat(self) -> dict:
        t = self._heure()
        devant = any(p["devant"] and t - p["vu"] < VALABLE_S for p in self._pages.values())
        derniere = max(self._pages.values(), key=lambda p: p["quand"], default=None)
        return {"type": "devant", "devant": devant, "agent": derniere["agent"] if derniere else None}

    def noter(self, page: str, devant: bool, agent: str | None) -> None:
        """Une page de ce PC dit si elle est devant, et avec quel agent la conversation est ouverte."""
        if not page or len(page) > 40 or (page not in self._pages and len(self._pages) >= PAGES_MAX):
            return
        t, avant = self._heure(), self._pages.get(page)
        self._pages[page] = {"devant": devant, "agent": agent, "vu": t, "quand": t if devant or avant is None else avant["quand"]}
        self.passer()
        if avant is None and self._voulu and t - self._voulu[1] < ATTENTE_S:
            self._emettre({"type": "aller", "page": page, "fil": self._voulu[0]})
            self._voulu = None

    def partir(self, page: str) -> None:
        if self._pages.pop(page, None) is not None:
            self.passer()

    def passer(self) -> None:
        """Prévient la fenêtre des agents si quelque chose a changé (appelé aussi par la veille du serveur)."""
        if (e := self.etat()) != self._dit:
            self._dit = e
            self._emettre(e)

    def ouvrir(self, fil: str) -> None:
        """La dernière page utilisée va à cette conversation ; sans page ouverte, la prochaine ira."""
        page = max(self._pages, key=lambda n: self._pages[n]["quand"], default=None)
        if page is None:
            self._voulu = (fil, self._heure())
        else:
            self._emettre({"type": "aller", "page": page, "fil": fil})
