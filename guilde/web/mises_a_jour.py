"""Routes des mises à jour. Comme les autres réglages de l'application de bureau : sur ce PC, dans l'interface, par un appareil
autorisé, et l'empreinte est redemandée s'il en a une. Aucun outil d'agent ne mène ici."""

import asyncio
import threading

from fastapi import Body, Depends, HTTPException, Request

from .. import bienvenue, i18n
from ..application import Navigateur
from ..mise_a_jour import MisesAJour, confirmer
from ..produit import PRODUIT
from .connexions import sur_ce_pc


def brancher(app, g, orch, appareil, emettre) -> MisesAJour:
    def lisible(etat: dict) -> dict:
        """Nos phrases dans la langue de l'interface ; les nouveautés, écrites par les auteurs, dans la leur."""
        lg = g.reglages.langue()
        etat = dict(etat)
        if n := etat.get("nouvelle"):
            etat["nouvelle"] = {**n, "nouveautes": n["nouveautes"].get(lg) or n["nouveautes"].get("en") or n["nouveautes"].get("fr") or []}
        if (t := etat.get("travail")) and t.get("texte"):
            etat["travail"] = {**t, "texte": i18n.depuis_source(t["texte"], lg)}
        for cle in ("travail", "occupes"):          # les agents fournis ont un nom dans chaque langue
            noms = etat.get(cle) if cle == "occupes" else (etat.get(cle) or {}).get("occupes")
            if noms:
                noms = [i18n.depuis_source(x, lg) for x in noms]
                etat[cle] = noms if cle == "occupes" else {**etat[cle], "occupes": noms}
        return etat

    maj = MisesAJour(g, orch, dire=lambda etat: emettre({"type": "mise_a_jour", "maj": lisible(etat)}), arreter=lambda: app.state.arreter())
    app.state.mises_a_jour = g.mises_a_jour = maj
    maj.redemander = bienvenue.termine(g)    # question passée au premier lancement : reposée à une ouverture suivante, jusqu'à un oui ou un non
    maj.active = False                       # servir() la rallume quand une fenêtre nous a lancés

    def permis(request: Request, a: dict) -> None:
        if not sur_ce_pc(request):
            raise HTTPException(403, f"Cette étape se fait sur le PC où {PRODUIT} est installé.")
        if not maj.disponible:
            raise ValueError(f"{PRODUIT} n'a pas été installé par son installateur : il ne se met pas à jour tout seul")
        app.state.empreinte_exigee(a)
    maj.permis = permis                      # la même question est posée au premier lancement

    @app.get("/api/mises-a-jour")
    def voir(request: Request, a=Depends(appareil)):
        return lisible(maj.etat()) if sur_ce_pc(request) else {"disponible": False}

    @app.post("/api/mises-a-jour/affichee")
    def affichee(request: Request, d: dict = Body(default={})):
        """La page dit qu'elle est à l'écran. Même verrouillée ou pas encore autorisée : elle ne lit rien et ne lance rien, elle dit seulement que
        cette version sait s'afficher. Dans notre fenêtre, l'écran « pas autorisé » est une panne ; dans un navigateur, il est normal."""
        if maj.active and sur_ce_pc(request) and (d.get("porte") is not True or isinstance(app.state.fenetre, Navigateur)):
            confirmer()
        return {"ok": True}

    @app.post("/api/mises-a-jour/reglage")
    def regler(request: Request, d: dict = Body(...), a=Depends(appareil)):
        permis(request, a)
        if not isinstance(d.get("actif"), bool):
            raise ValueError("réponse attendue : oui ou non")
        maj.accepter(d["actif"])
        return lisible(maj.etat())

    @app.post("/api/mises-a-jour/verifier")
    async def verifier(request: Request, a=Depends(appareil)):
        permis(request, a)
        return lisible(await asyncio.to_thread(maj.verifier, True))

    @app.post("/api/mises-a-jour/installer")
    def installer(request: Request, d: dict = Body(default={}), a=Depends(appareil)):
        permis(request, a)
        return lisible(maj.installer(attendre=d.get("attendre") is True))

    @app.post("/api/mises-a-jour/annuler")
    def annuler(request: Request, a=Depends(appareil)):
        permis(request, a)
        maj.annuler()
        return {"ok": True}

    @app.post("/api/mises-a-jour/plus-tard")
    def plus_tard(request: Request, a=Depends(appareil)):
        permis(request, a)
        maj.plus_tard()
        return lisible(maj.etat())

    @app.post("/api/mises-a-jour/vu")
    def vu(request: Request, a=Depends(appareil)):
        permis(request, a)
        maj.vu()
        return {"ok": True}

    return maj


def veiller(maj: MisesAJour, arret: threading.Event) -> None:
    threading.Thread(target=maj.veiller, args=(arret,), name="mises-a-jour", daemon=True).start()
