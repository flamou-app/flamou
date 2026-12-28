"""Routes du premier lancement, de « Créer un agent » et de la page Connexions."""

import hmac
import html
import re
import time

from fastapi import Body, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse

from .. import application, courrier, galerie, i18n, systeme
from ..application import adresse_d_entree
from ..mcp_compte import RETOUR
from ..produit import PRODUIT

OUVERTURES = 4          # par minute : de quoi recliquer, pas de quoi remplir l'écran d'onglets
RELAIS = ("forwarded", "via", "x-forwarded-for", "x-forwarded-host", "x-forwarded-proto", "x-real-ip")


def sur_ce_pc(request: Request) -> bool:
    """La demande vient d'un navigateur de ce PC : liaison locale, adresse locale, et aucun relais entre les deux."""
    hote = re.sub(r":\d+$", "", request.headers.get("host", "").lower())
    return (request.client is not None and request.client.host in ("127.0.0.1", "::1") and hote in ("127.0.0.1", "localhost")
            and not any(h in RELAIS or h.startswith("tailscale-") for h in request.headers.keys()))


def page_retour(titre: str, texte: str) -> HTMLResponse:
    """La page vue en revenant d'un service. Rien de ce que l'adresse contient n'y est recopié."""
    return HTMLResponse(f"""<!doctype html><html lang="fr"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>{PRODUIT}</title><link rel="stylesheet" href="/s/app.css"><body style="display:grid;place-items:center;overflow:auto">
<div class="page" style="text-align:center"><img src="/s/flamou-avatar.svg" alt="" width="66" height="89"><h2>{html.escape(titre)}</h2>
<p>{html.escape(texte)}</p><p class="doux">Tu peux fermer cet onglet, ou <a href="/#/connexions">revenir à {PRODUIT}</a>.</p></div></body></html>""", headers={"Cache-Control": "no-store"})


def brancher(app, g, acces, appareil) -> None:
    cx = g.connexions
    ouvertures: list[float] = []

    def ici(request: Request) -> None:
        if not sur_ce_pc(request):
            raise HTTPException(403, f"Cette étape se fait sur le PC où {PRODUIT} est installé.")

    def adresse_retour(request: Request) -> str:
        return f"http://127.0.0.1:{request.url.port or 80}{RETOUR}"

    # --- premier appareil : seulement sur ce PC ---------------------------------------------------

    @app.get("/api/ici")
    def ici_(request: Request):
        """Avant d'être appairée, la page demande si elle est sur le PC, et si c'est le tout premier lancement."""
        local = sur_ce_pc(request)
        return {"ici": local, "premier": local and not acces.appareils()}

    @app.post("/api/ouvrir-ici")
    def ouvrir_ici(request: Request):
        """Ouvre un onglet appairé sur ce PC. Le code part dans le navigateur de la personne assise devant : celui qui
        fait la demande (une autre page, un programme, un relais) ne le voit jamais."""
        ici(request)
        t = time.time()
        ouvertures[:] = [x for x in ouvertures if t - x < 60]
        if len(ouvertures) >= OUVERTURES:
            raise HTTPException(429, "trop d'essais, attends une minute")
        ouvertures.append(t)
        fenetre = getattr(app.state, "fenetre", None)
        if not ouvrir_premier(g, int(request.url.port or 80), *([fenetre.ouvrir] if fenetre else [])):
            raise ValueError(f"Aucun navigateur ne s'ouvre. Relance {PRODUIT} : son adresse d'ouverture s'affichera au démarrage.")
        return {"ok": True}

    # --- application de bureau --------------------------------------------------------------------------

    @app.post("/api/fenetre")
    def fenetre(request: Request, d: dict = Body(...)):
        """Pour une seconde fenêtre, ou le désinstallateur : le secret est dans un fichier que seul cet utilisateur peut lire."""
        ici(request)
        secret = getattr(app.state, "secret", "")
        if not secret or not hmac.compare_digest(secret, request.headers.get("x-fenetre", "")):
            raise HTTPException(403)
        f = getattr(app.state, "fenetre", None)
        if d.get("faire") == "quitter":
            app.state.arreter()
            return {"ok": True}
        if f is not None:
            f.dire(montrer=True)
            return {"montre": True}
        return {"montre": False, "adresse": adresse_d_entree(g, int(request.url.port or 80))}

    @app.get("/api/application")
    def application_voir(request: Request, a=Depends(appareil)):
        """Réglages de l'application de bureau. Vide quand Guilde tourne sans elle, ou vue d'un autre appareil."""
        if getattr(app.state, "fenetre", None) is None or not sur_ce_pc(request):
            return {}
        p = application.paquet()
        return {"genre": p.get("genre", ""), "version": p.get("version", ""), "demarrage": systeme.demarre_avec_le_pc(),
                "raccourci": systeme.raccourci_sur_le_bureau(), "donnees": str(g.cfg.donnees)}

    @app.post("/api/application/demarrage")
    def application_demarrage(request: Request, d: dict = Body(...), a=Depends(appareil)):
        ici(request)
        if not systeme.programme_de_bureau():
            raise ValueError(f"{PRODUIT} n'est pas lancé par son application de bureau")
        systeme.regler_demarrage(systeme.a_ouvrir_avec_le_pc() if d.get("actif") else None)
        return {"demarrage": systeme.demarre_avec_le_pc()}

    @app.post("/api/application/raccourci")
    def application_raccourci(request: Request, d: dict = Body(...), a=Depends(appareil)):
        ici(request)
        if not systeme.programme_de_bureau():
            raise ValueError(f"{PRODUIT} n'est pas lancé par son application de bureau")
        systeme.regler_raccourci(systeme.a_ouvrir_avec_le_pc() if d.get("actif") else None)
        return {"raccourci": systeme.raccourci_sur_le_bureau()}

    @app.post("/api/application/quitter")
    def application_quitter(request: Request, a=Depends(appareil)):
        """Sur les bureaux sans icône près de l'horloge, c'est le seul moyen de tout arrêter."""
        ici(request)
        if getattr(app.state, "fenetre", None) is None:
            raise ValueError(f"{PRODUIT} n'est pas lancé par son application de bureau")
        app.state.arreter()
        return {"ok": True}

    @app.post("/api/application/desinstaller")
    def application_desinstaller(request: Request, d: dict = Body(...), a=Depends(appareil)):
        """AppImage : le système n'a pas de désinstallateur pour elle. Windows et .deb ont le leur."""
        ici(request)
        f = getattr(app.state, "fenetre", None)
        if f is None or application.paquet().get("genre") != "appimage":
            raise ValueError(f"{PRODUIT} se désinstalle depuis les réglages de ton système")
        if d.get("tout") and d.get("confirmation") != "EFFACER":
            raise ValueError("écris EFFACER pour confirmer")
        app.state.empreinte_exigee(a)
        f.a_desinstaller = {"tout": bool(d.get("tout"))}
        app.state.arreter()
        return {"ok": True}

    # --- agents : galerie et Forgeron ----------------------------------------------------------------

    @app.get("/api/galerie")
    def galerie_voir(a=Depends(appareil)):
        return {"modeles": i18n.traduire_champs(galerie.lister(g), g.reglages.langue())}

    @app.post("/api/agents")
    def agent_creer(d: dict = Body(...), a=Depends(appareil)):
        """{modele, nom, connexions: [clés]} : les connexions cochées sont ouvertes à ce seul agent."""
        id_ = galerie.creer(g, str(d.get("modele") or ""), str(d.get("nom") or ""))
        for cle in d.get("connexions") or []:
            cx.attribuer(str(cle), [*cx.detail(str(cle))["agents"], id_], a["nom"])
        g.base.auditer("utilisateur", "", "agent", "{}", f"{id_} créé depuis {a['nom']}", None)
        return {"id": id_, "fil": f"prive:{id_}"}

    @app.post("/api/agents/decrire")
    def agent_decrire(d: dict = Body(...), a=Depends(appareil)):
        return {"fil": galerie.decrire(g, str(d.get("besoin") or ""))}

    # --- connexions -------------------------------------------------------------------------------------

    @app.get("/api/connexions")
    def connexions(request: Request, a=Depends(appareil)):
        return {**cx.etat(), "ici": sur_ce_pc(request)}

    @app.get("/api/connexions/{cle}")
    def connexion(cle: str, request: Request, a=Depends(appareil)):
        return {**cx.detail(cle), "ici": sur_ce_pc(request)}

    @app.post("/api/connexions/mail/aide")
    def mail_aide(d: dict = Body(...), a=Depends(appareil)):
        return courrier.fournisseur(str(d.get("adresse") or ""))

    @app.post("/api/connexions/mail")
    def mail_connecter(d: dict = Body(...), a=Depends(appareil)):
        return cx.connecter_mail(d, a["nom"])

    @app.post("/api/connexions/agenda")
    def agenda_connecter(d: dict = Body(...), a=Depends(appareil)):
        return cx.connecter_agenda(d, a["nom"])

    @app.post("/api/connexions/google/{nom}")
    def google(nom: str, request: Request, a=Depends(appareil)):
        ici(request)
        return cx.reconnecter_google(nom, a["nom"])

    @app.post("/api/connexions/service/sonder")
    def service_sonder(request: Request, d: dict = Body(...), a=Depends(appareil)):
        return {**cx.sonder(d.get("url")), "retour": adresse_retour(request)}

    @app.post("/api/connexions/service")
    def service_connecter(request: Request, d: dict = Body(...), a=Depends(appareil)):
        return cx.connecter_service(d, a["nom"], adresse_retour(request), sur_ce_pc(request))

    @app.post("/api/connexions/programme")
    def programme_ajouter(request: Request, d: dict = Body(...), a=Depends(appareil)):
        ici(request)                     # lancer un programme se décide devant le PC
        return cx.ajouter_programme(d, a["nom"])

    @app.post("/api/connexions/{cle}/tester")
    def tester(cle: str, a=Depends(appareil)):
        return cx.tester(cle, a["nom"])

    @app.post("/api/connexions/{cle}/agents")
    def attribuer(cle: str, d: dict = Body(...), a=Depends(appareil)):
        return cx.attribuer(cle, [str(x) for x in d.get("agents") or []], a["nom"])

    @app.delete("/api/connexions/{cle}")
    def deconnecter(cle: str, a=Depends(appareil)):
        return cx.deconnecter(cle, a["nom"])

    @app.get("/api/navigateur/dossier")
    def navigateur_dossier(a=Depends(appareil)):
        return {"dossier": str(systeme.dossier_extension())}

    @app.post("/api/navigateur/code")
    def navigateur_code(a=Depends(appareil)):
        code = g.outils.navigateur.nouveau_jeton()
        g.base.auditer("utilisateur", "", "navigateur", "{}", f"nouveau code d'extension depuis {a['nom']}", None)
        return JSONResponse({"code": code}, headers={"Cache-Control": "no-store"})

    @app.get(RETOUR)
    def retour(request: Request):
        """Le site du service renvoie ici le navigateur du PC. Sans cookie (il vient d'un autre site) : c'est l'état à
        usage unique, créé par l'utilisateur, qui prouve que la réponse était attendue."""
        if not sur_ce_pc(request):
            raise HTTPException(403)
        try:
            nom = cx.retour(dict(request.query_params))
        except ValueError:
            return page_retour("Pas connecté", f"La connexion n'a pas abouti. Recommence depuis la page Connexions de {PRODUIT}.")
        return page_retour(f"{nom} est connecté", f"Retourne dans {PRODUIT} pour choisir les agents qui peuvent s'en servir.")


def ouvrir_premier(g, port: int, ouvrir=None) -> str:
    """Ouvre, dans le navigateur de ce PC (ou dans la fenêtre de l'application), l'interface avec un code à usage unique. Rend l'adresse, vide si rien ne s'ouvre."""
    adresse = adresse_d_entree(g, port)
    return adresse if (ouvrir or systeme.ouvrir_page)(adresse) else ""
