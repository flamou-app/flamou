"""Routes de la barre rapide (guilde/barre.py, docs/BARRE.md).

Deux portes, sans rien ouvrir de nouveau :
- l'interface, appairée : lire et changer le réglage, sur ce PC seulement ;
- (« Montre-moi » a son propre raccourci, réglé de la même façon par /api/montre/raccourci)
- la fenêtre de bureau, avec le secret de <données>/.serveur.json (le même que /api/fenetre) : attendre un changement, dire si
  le raccourci est posé, et demander un code d'appairage pour la barre. La barre est ensuite un appareil comme un autre : même
  cookie, mêmes validations, révocable dans Profil. Le jeton de la fenêtre transparente n'ouvre aucune de ces routes.
"""

import asyncio
import hmac

from fastapi import Body, Depends, HTTPException, Request, Response

from .. import barre, i18n, nouveautes
from ..montre import Montre
from .connexions import sur_ce_pc

ATTENTE_S = 100             # la fenêtre redemande après ce temps : un seul réveil toutes les 100 secondes


def brancher(app, g, acces, appareil, montre: Montre) -> None:
    b = barre.Barre()
    etats = {"barre_rapide": b, "montre": barre.Barre()}
    app.state.barre = b
    attentes: set[asyncio.Event] = set()

    def ici(request: Request) -> None:
        if not sur_ce_pc(request):
            raise HTTPException(403, "La barre rapide se règle sur le PC où elle s'ouvre.")

    def fenetre(request: Request) -> None:
        ici(request)
        secret = getattr(app.state, "secret", "")
        if not secret or not hmac.compare_digest(secret, request.headers.get("x-fenetre", "")):
            raise HTTPException(403)

    def prevenir() -> None:
        b.bouger()
        for e in attentes:
            e.set()

    app.state.prevenir_barre = prevenir         # le premier lancement a répondu
    app.state.finis = 0

    def dire_nombre(n: int) -> None:
        """Le « 1 » de la barre des tâches de Windows, dessiné par l'application de bureau. Appelé hors de la boucle du serveur."""
        app.state.finis = n
        app.state.bus.loop.call_soon_threadsafe(prevenir)

    app.state.dire_a_la_barre = dire_nombre

    def reglage() -> dict:
        r = g.reglages.barre_rapide()
        # Active d'office, mais posée seulement une fois annoncée : sinon GNOME demanderait un accord que rien n'explique.
        annoncee = g.reglages.raccourci_choisi("barre_rapide")
        return {"rev": b.rev, "ouvrir": b.ouvrir, "langue": g.reglages.langue(), "finis": app.state.finis, **r, "actif": r["actif"] and annoncee,
                "montre": {**g.reglages.raccourci("montre"), "ouvrir": etats["montre"].ouvrir}}

    def noter(d: dict) -> None:
        b.noter(d)
        autre = d["montre"] if isinstance(d.get("montre"), dict) else {}
        if autre:
            etats["montre"].noter(autre)
        for quoi, dit in (("barre_rapide", d), ("montre", autre)):
            if dit.get("etat") == "refuse" and g.reglages.raccourci(quoi)["actif"]:
                g.reglages.regler_raccourci(quoi, refuse=True)      # sans quoi GNOME reposerait la question à chaque démarrage
                prevenir()

    def public(quoi: str = "barre_rapide") -> dict:
        r, lg, relie, b = g.reglages.raccourci(quoi), g.reglages.langue(), etats["barre_rapide"].reliee(), etats[quoi]
        prises = barre.prises_gnome()
        posee = b.effectif or r["touches"]
        etat = "coupe" if not r["actif"] and b.etat != "refuse" else "sans_fenetre" if not relie else b.etat or "attente"
        qui = prises.get(posee, "") if etat == "pret" and b.moyen == "portail" else ""
        annoncer = quoi == "barre_rapide" and r["actif"] and relie and not g.reglages.raccourci_choisi(quoi)
        return {"ici": True, "annoncer": annoncer, "actif": r["actif"], "touches": r["touches"], "etat": "pris" if qui else etat, "qui": qui,
                "affiche": barre.lisible(posee if etat == "pret" else r["touches"], lg), "moyen": b.moyen, "appui": b.appui,
                "fenetre": relie, "commande": (etats["barre_rapide"].commande.replace("--barre", "--montre") if quoi == "montre" else b.commande) if etat == "indisponible" else "",
                "libres": [{"touches": x, "affiche": barre.lisible(x, lg)} for x in barre.libres(prises, posee)]}

    # --- l'interface --------------------------------------------------------------------------------------

    async def regler(quoi: str, request: Request, d: dict, a: dict) -> dict:
        ici(request)
        b = etats[quoi]
        actif = d["actif"] is True if "actif" in d else None
        touches = barre.normaliser(str(d["touches"])) if "touches" in d else None
        voulu = touches or g.reglages.raccourci(quoi)["touches"]
        if touches is not None or actif:
            prises = await asyncio.to_thread(barre.prises_gnome)
            for autre, nom in (("barre_rapide", "la barre rapide"), ("montre", "Montre-moi")):
                if autre != quoi and (r := g.reglages.raccourci(autre))["actif"]:
                    prises[r["touches"]] = i18n.depuis_source(nom, g.reglages.langue())
            if qui := prises.get(voulu):
                lg = g.reglages.langue()
                libre = next(iter(barre.libres(prises, voulu)), "")
                raise ValueError(f"{barre.lisible(voulu, lg)} est déjà pris par {qui}." + (f" Essaie {barre.lisible(libre, lg)}." if libre else ""))
        b.etat, b.effectif, b.appui = "", "", 0          # le nouveau raccourci n'a pas encore servi
        g.reglages.regler_raccourci(quoi, actif, touches)
        g.base.auditer("utilisateur", "", quoi, "{}", f"réglée depuis {a['nom']}", None)
        prevenir()
        return await asyncio.to_thread(public, quoi)

    def essayer(quoi: str, request: Request) -> dict:
        ici(request)
        if not b.reliee():
            raise ValueError("La barre rapide s'ouvre avec l'application de bureau, qui n'est pas lancée." if quoi == "barre_rapide"
                             else "« Montre-moi » s'ouvre avec l'application de bureau, qui n'est pas lancée.")
        etats[quoi].ouvrir += 1
        prevenir()
        return {"ok": True}

    @app.get("/api/barre")
    async def barre_lire(request: Request, a=Depends(appareil)):
        return await asyncio.to_thread(public) if sur_ce_pc(request) else {"ici": False}

    @app.post("/api/barre")
    async def barre_regler(request: Request, d: dict = Body(...), a=Depends(appareil)):
        """{actif, touches} : l'un, l'autre ou les deux. Une combinaison déjà prise est refusée tout de suite, avec son occupant."""
        return await regler("barre_rapide", request, d, a)

    @app.post("/api/barre/annoncee")
    async def barre_annoncee(request: Request, a=Depends(appareil)):
        """La carte « Nouveau » est à l'écran : le raccourci d'office peut être posé. Sans effet si l'utilisateur a déjà choisi."""
        ici(request)
        if not g.reglages.raccourci_choisi("barre_rapide"):
            g.reglages.regler_barre_rapide(True, await asyncio.to_thread(barre.au_depart))
            nouveautes.marquer(g, "lues", ["barre-rapide"])      # cette carte l'a déjà dit
            prevenir()
        return await asyncio.to_thread(public)

    @app.post("/api/barre/essayer")
    async def barre_essayer(request: Request, a=Depends(appareil)):
        return essayer("barre_rapide", request)

    @app.get("/api/montre/raccourci")
    async def montre_raccourci_lire(request: Request, a=Depends(appareil)):
        return await asyncio.to_thread(public, "montre") if sur_ce_pc(request) else {"ici": False}

    @app.post("/api/montre/raccourci")
    async def montre_raccourci_regler(request: Request, d: dict = Body(...), a=Depends(appareil)):
        return await regler("montre", request, d, a)

    @app.post("/api/montre/raccourci/essayer")
    async def montre_raccourci_essayer(request: Request, a=Depends(appareil)):
        return essayer("montre", request)

    # --- « Montre-moi » : ce que demandent sa sélection et son panneau, sur ce PC seulement --------------------------

    @app.get("/api/montre/image/{ident}")
    async def montre_image(ident: str, request: Request, a=Depends(appareil)):
        ici(request)
        return Response(await asyncio.to_thread(montre.jpeg, ident), media_type="image/jpeg", headers={"Cache-Control": "no-store"})

    @app.post("/api/montre/question")
    async def montre_question(request: Request, d: dict = Body(...), a=Depends(appareil)):
        """{id, zone, question, agent} : la première ; {question} : la suite, dans la bulle. La réponse arrive par l'événement « bulle »."""
        ici(request)
        if d.get("id"):
            return await asyncio.to_thread(montre.demander, str(d["id"]), d.get("zone"), str(d.get("question") or ""), str(d.get("agent") or ""))
        return montre.continuer(str(d.get("question") or ""))

    @app.get("/api/montre/bulle")
    async def montre_bulle(request: Request, a=Depends(appareil)):
        ici(request)
        return {"bulle": montre.discussion()}

    @app.post("/api/montre/bulle/chercher")
    async def montre_chercher(request: Request, a=Depends(appareil)):
        ici(request)
        return await asyncio.to_thread(montre.chercher)

    @app.post("/api/montre/bulle/fermer")
    async def montre_bulle_fermer(request: Request, a=Depends(appareil)):
        ici(request)
        montre.fermer_discussion()
        return {"ok": True}

    @app.post("/api/montre/oublier")
    async def montre_oublier(request: Request, a=Depends(appareil)):
        ici(request)
        montre.oublier()
        return {"ok": True}

    @app.get("/api/montre")
    async def montre_lire(request: Request, a=Depends(appareil)):
        ici(request)
        return {"guide": montre.etat(), "guides": await asyncio.to_thread(montre.liste)}

    @app.post("/api/montre/guide")
    async def montre_guide(request: Request, d: dict = Body(...), a=Depends(appareil)):
        """{but} : un nouveau guide ; {nom} : un guide enregistré."""
        ici(request)
        return {"guide": await asyncio.to_thread(montre.lancer, str(d.get("but") or ""), str(d.get("nom") or ""))}

    @app.post("/api/montre/suite")
    async def montre_suite(request: Request, d: dict = Body(...), a=Depends(appareil)):
        ici(request)
        return {"guide": montre.suite(str(d.get("geste") or ""))}

    @app.post("/api/montre/guides")
    async def montre_enregistrer(request: Request, d: dict = Body(...), a=Depends(appareil)):
        ici(request)
        return await asyncio.to_thread(montre.enregistrer, str(d.get("nom") or ""))

    @app.post("/api/montre/guides/supprimer")
    async def montre_supprimer(request: Request, d: dict = Body(...), a=Depends(appareil)):
        ici(request)
        await asyncio.to_thread(montre.supprimer, str(d.get("nom") or ""))
        return {"guides": montre.liste()}

    # --- la fenêtre de bureau ------------------------------------------------------------------------------

    @app.post("/api/barre/liaison")
    async def barre_liaison(request: Request, d: dict = Body(...)):
        """Répond dès que le réglage change (ou au bout de ATTENTE_S) : la fenêtre n'a rien à surveiller entre-temps."""
        fenetre(request)
        noter(d)
        if d.get("rev") == b.rev:
            change = asyncio.Event()
            attentes.add(change)
            b.fenetres += 1

            async def partie() -> None:
                while (await request.receive())["type"] != "http.disconnect":
                    pass

            taches = [asyncio.create_task(change.wait()), asyncio.create_task(partie())]
            try:
                await asyncio.wait(taches, timeout=ATTENTE_S, return_when=asyncio.FIRST_COMPLETED)
            finally:
                for t in taches:
                    t.cancel()
                attentes.discard(change)
                b.fenetres -= 1
        return reglage()

    @app.post("/api/barre/etat")
    async def barre_etat(request: Request, d: dict = Body(...)):
        fenetre(request)
        noter(d)
        return {"ok": True}

    @app.post("/api/barre/ouvrir")
    async def barre_ouvrir(request: Request):
        """« flamou --barre », pour un raccourci posé à la main dans les réglages du bureau."""
        fenetre(request)
        if not b.reliee():
            return {"ouverte": False}
        b.ouvrir += 1
        prevenir()
        return {"ouverte": True}

    @app.post("/api/barre/notification")
    async def barre_notification(request: Request, d: dict = Body(...)):
        """« flamou --notification flamou:geste/jeton » : un bouton d'une notification de Windows. Le jeton, tiré au sort pour elle,
        ne sert qu'une fois : un lien flamou: posé sur une page web n'obtient rien."""
        fenetre(request)
        return {"ouverte": await asyncio.to_thread(app.state.notifications.agir, str(d.get("jeton") or ""), str(d.get("geste") or ""))}

    @app.post("/api/barre/code")
    async def barre_code(request: Request):
        """Un code à usage unique pour appairer la barre, comme /api/fenetre en donne un à une seconde fenêtre."""
        fenetre(request)
        return {"code": acces.creer_code("Barre rapide")}

    @app.post("/api/montre/capturer")
    async def montre_capturer(request: Request):
        """L'appui sur le raccourci : fige l'écran avant qu'une fenêtre ne le couvre. Pendant un guide, il vaut « C'est fait »."""
        fenetre(request)
        if montre.en_cours():
            montre.suite("fait")
            return {"guide": True}
        try:
            return {"id": await asyncio.to_thread(montre.figer)}
        except (ValueError, OSError) as e:
            return {"erreur": i18n.depuis_source(str(e), g.reglages.langue())[:300]}

    @app.post("/api/montre/ouvrir")
    async def montre_ouvrir(request: Request):
        """« flamou --montre », pour un raccourci posé à la main."""
        fenetre(request)
        if not b.reliee():
            return {"ouverte": False}
        etats["montre"].ouvrir += 1
        prevenir()
        return {"ouverte": True}
