"""Interface web de Guilde (PWA pour le PC et le téléphone)."""

import asyncio
import os
import threading

import uvicorn

from .. import application, mise_a_jour
from ..app import Guilde
from ..orchestrateur import Orchestrateur
from .connexions import ouvrir_premier
from .reseau import Reseau, ecouter
from ..telephone_appairage import ip_locale_pc
from .serveur import creer_app


def reglages_reseau() -> dict:
    """Où écouter : 127.0.0.1 toujours ; l'adresse Tailscale en plus quand elle est configurée. Le Wi-Fi et Tailscale
    s'ouvrent aussi depuis l'interface, sans rien configurer (reseau.py).

    GUILDE_PORT (8600), GUILDE_TAILSCALE (adresse 100.x du PC), GUILDE_NOM_TAILSCALE (nom en .ts.net),
    GUILDE_CERT et GUILDE_CLE (certificat de « tailscale cert », pour le HTTPS du téléphone).
    """
    port = int(os.environ.get("GUILDE_PORT", "8600"))
    ts_ip = os.environ.get("GUILDE_TAILSCALE", "").strip()
    ts_nom = os.environ.get("GUILDE_NOM_TAILSCALE", "").strip()
    cert, cle = os.environ.get("GUILDE_CERT", ""), os.environ.get("GUILDE_CLE", "")
    https_ts = bool(cert and cle)
    hotes = {"127.0.0.1", "localhost", f"127.0.0.1:{port}", f"localhost:{port}"}
    for h in (ts_ip, ts_nom):
        if h:
            hotes |= {h, f"{h}:{port}"}
    if ts_nom or ts_ip:
        url = f"{'https' if https_ts else 'http'}://{ts_nom or ts_ip}:{port}"
    else:
        url = f"http://127.0.0.1:{port}"
    lan_ip = "" if os.environ.get("GUILDE_SANS_LAN") else (ip_locale_pc() or "")
    if lan_ip in ("127.0.0.1", ts_ip):
        lan_ip = ""
    return {"port": port, "ts_ip": ts_ip, "lan_ip": lan_ip, "cert": cert, "cle": cle, "hotes": hotes, "url": url, "https_ts": https_ts}


def servir(g: Guilde, orch: Orchestrateur | None, reseau: dict | None = None, fenetre=None) -> bool:
    """Sert jusqu'à l'arrêt. fenetre : l'application de bureau qui nous a lancés (application.py). Vrai : l'interface a demandé un redémarrage (restauration, effacement)."""
    r = reseau or reglages_reseau()
    reseau_tel = Reseau(g.reglages, r["port"], ts_ip=r["ts_ip"], url_fixe=r["url"], sans_lan=bool(os.environ.get("GUILDE_SANS_LAN")))
    app = creer_app(g, orch, r["hotes"], url_publique=r["url"], reseau=reseau_tel)
    # timeout_graceful_shutdown : un écran en direct resté ouvert ne retient pas un redémarrage.
    configs = [uvicorn.Config(app, host="127.0.0.1", port=r["port"], log_level="warning", lifespan="on",
                              timeout_graceful_shutdown=3)]
    tls = {"ssl_certfile": r["cert"], "ssl_keyfile": r["cle"]} if r["https_ts"] else {}
    serveurs = [uvicorn.Server(c) for c in configs]
    relance = []

    def redemarrer() -> None:
        relance.append(True)
        for x in serveurs:
            x.should_exit = True
    app.state.redemarrer = redemarrer

    def arreter() -> None:
        for x in serveurs:
            x.should_exit = True
    app.state.fenetre, app.state.arreter = fenetre, arreter
    app.state.mises_a_jour.active = fenetre is not None

    async def premier_ecran():
        while not serveurs[0].started:
            if serveurs[0].should_exit:
                return
            await asyncio.sleep(0.1)
        if orch is not None:
            app.state.secret = await asyncio.to_thread(application.annoncer, g.cfg.donnees, r["port"])
        if fenetre is not None:
            from .acces import chemin_jeton_overlay
            fenetre.dire(pret=application.adresse_d_entree(g, r["port"]),
                         jeton_overlay=str(chemin_jeton_overlay(g.cfg.donnees)))
            if mise_a_jour.a_confirmer() and not fenetre.discret:      # ouverte avec le PC, elle n'affiche rien
                threading.Thread(target=mise_a_jour.surveiller_l_ecran, name="ecran", daemon=True, args=(
                    lambda: app.state.page_demandee, isinstance(fenetre, application.Navigateur), fenetre.arret)).start()
            await asyncio.to_thread(fenetre.arret.wait)
            arreter()
        elif r.get("premier"):
            await asyncio.to_thread(ouvrir_premier, g, r["port"])

    async def principal():
        app.state.premier_ecran = asyncio.create_task(premier_ecran())
        try:
            telephones = asyncio.create_task(ecouter(app, reseau_tel, serveurs[0], tls))
            try:
                await asyncio.gather(*(x.serve() for x in serveurs))
            finally:
                serveurs[0].should_exit = True
                await telephones
        finally:
            if fenetre is not None:
                fenetre.arret.set()           # arrêt demandé d'ailleurs : ne pas attendre la fenêtre
    try:
        asyncio.run(principal())
    finally:
        if orch is not None:
            application.retirer_annonce(g.cfg.donnees)
    return bool(relance)
