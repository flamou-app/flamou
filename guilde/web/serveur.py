"""Serveur web de Guilde : l'API de l'interface (PC et téléphone) et les événements en direct.

Sécurité, dans l'ordre :
1. le serveur n'écoute que sur 127.0.0.1 et, plus tard, sur l'adresse Tailscale du PC ;
2. seuls les noms d'hôte attendus sont acceptés (protection contre le « DNS rebinding ») ;
3. chaque requête de l'API exige un appareil appairé (cookie secret, inaccessible au JavaScript) ;
4. toute requête qui modifie quelque chose exige l'en-tête X-Guilde et une origine identique
   (une page web étrangère ne peut pas agir à la place de l'utilisateur).
Les événements en direct passent par Server-Sent Events (pas de dépendance en plus).
"""

import asyncio
import contextlib
import ipaddress
import json
import os
import mimetypes
import re
import secrets
import sys
import threading
import time
from contextlib import asynccontextmanager, nullcontext
from datetime import datetime, timedelta
from dataclasses import asdict
from pathlib import Path
from urllib.parse import unquote, urlparse

import httpx
import segno
from fastapi import Body, Depends, FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from starlette.background import BackgroundTask

from ..produit import CODE_SOURCE, PRODUIT
from .. import actions, bac, competence_texte, dictee_direct, i18n, bibliotheque, bienvenue, capacites, etalonnage, galerie, liaisons, nouveautes, pannes, permissions, rapport, reglages_chat, sauvegarde, systeme, visuels
from .. import routines as mod_routines
from ..app import Guilde, se_presenter
from ..equipe import STATUTS_OUVERTS
from ..etat_ia import EtatIA
from ..bureau import Bureau
from ..fichiers import FUSEAU, maintenant
from ..fiches import lire_fiche, rangement, ranger
from ..ia import FOURNISSEURS, IA, ErreurIA
from ..montre import Ecran, Montre, vision_locale
from ..orchestrateur import Orchestrateur, arret_global, est_ordre_arret, regler_arret_global
from ..telephone import RESEAUX_LOCAUX, RESEAUX_MODES, Telephone
from ..telephone_appairage import (
    AppairageTelephone,
    est_ip_locale,
    est_ip_tailscale,
    etat_tailscale,
    tester_telephone,
    trouver_apk,
    url_pc_pour_telephone,
    verifier_telephone_http,
)
from ..validations import JAMAIS_TOUJOURS
from . import applications, liaison, mises_a_jour, pastille
from .barre import brancher as brancher_barre
from .acces import Acces, assurer_jeton_overlay, verifier_jeton_overlay
from .connexions import brancher as brancher_connexions, sur_ce_pc
from .premier_plan import PremierPlan
from .rappels import Annonceur, brancher as brancher_rappels
from .cles import Cles
from .ecran import FluxEcran, SourcePipeWire
from .push import Push
from .reseau import MODES as MODES_RESEAU, Reseau

STATIQUE = Path(__file__).parent / "statique"
COOKIE = "guilde"
DICTEES_MAX = 2          # dictées en direct à la fois
VIDEOS_EN_LIGNE = {".mp4": "video/mp4", ".webm": "video/webm", ".ogv": "video/ogg", ".mov": "video/quicktime"}  # lisibles par <video>
PRESENCE = 120.0           # secondes : l'utilisateur est « devant » un appareil vu visible depuis moins longtemps
FICHIERS_PUBLICS = {"index.html", "i18n.js", "app.js", "app.css", "manifest.webmanifest", "icone.svg",
                    "icone-32.png", "icone-192.png", "icone-512.png", "icone-pleine-192.png", "icone-pleine-512.png",
                    "pastille-96.png", "symbole.svg", "flamou-avatar.svg", "avatars.js", "avatars3d.js", "campement.js", "pancarte.js", "decor.js", "forge.js", "bulle.js", "controle-pc.js", "presence-bureau.js", "presence-bureau.css", "overlay-pc.html", "overlay-pc.js", "barre.html", "barre.js", "barre.css", "barre-reglages.js", "nouveautes.js", "montre-bulle.js", "montre.html", "montre.js", "montre.css", "etabli.js", "tente.js", "flamme.js", "feu-vivant.js", "sons.js", "sons/feu-camp.ogg", "sons/zip-tente.ogg", "sons/grillons.ogg", "sons/hibou.ogg", "sons/pas-herbe.ogg", "icones.js", "menu.js", "parcours.js", "maj.js", "rappels.js", "solidite.js", "capacites.js", "bibliotheque.js", "decider.js", "medias.js", "reglages-chat.js", "installations.js", "dictee.js", "visuels.js", "etapes.js", "dictee-worklet.js", "mains-libres.js", "oreille.js", "selecteur-modele.js"}
# blob: : images de l'écran en direct et audio de la voix, créés par la page à partir de réponses de Guilde.
CSP = ("default-src 'self'; img-src 'self' data: blob:; media-src 'self' blob:; style-src 'self' 'unsafe-inline'; script-src 'self'; "
       "connect-src 'self'; manifest-src 'self'; worker-src 'self'; frame-ancestors 'none'; base-uri 'none'")


class Bus:
    """Diffuse les événements aux pages ouvertes. Les messages viennent de la base (donc aussi de ce
    que le terminal écrit) ; le texte « en direct » vient de l'orchestrateur de ce processus."""

    def __init__(self):
        self.abonnes: set[asyncio.Queue] = set()
        self.loop: asyncio.AbstractEventLoop | None = None

    def emettre(self, evt: dict) -> None:
        if self.loop is None:
            return
        for q in list(self.abonnes):
            self.loop.call_soon_threadsafe(q.put_nowait, evt)


NAVIGUE_S = 20      # une action dans le navigateur il y a moins de 20 s : l'agent « navigue »


def etats_agents(g: Guilde) -> dict[str, str]:
    """État affiché par l'avatar : réfléchit, navigue, range sa mémoire, attend l'utilisateur, en file, pause, dort, repos.
    (« écrit » vient de l'interface : c'est quand son texte arrive en direct.)"""
    travaux = {r["agent"]: r["type"] for r in g.base.tous("SELECT agent, type FROM file WHERE etat='en_cours' AND agent IS NOT NULL")}
    en_cours = set(travaux)
    nav = g.outils.navigateur
    navigue = {x["agent"] for x in (nav.activite.values() if nav else []) if time.time() - x.get("quand", 0) < NAVIGUE_S}
    en_file = {r["agent"] for r in g.base.tous("SELECT agent FROM file WHERE etat='attente' AND agent IS NOT NULL")}
    attend = {r["agent"] for r in g.base.tous("SELECT agent FROM validations WHERE etat='attente'")}
    out = {}
    for a in g.equipe.agents():
        e = g.equipe.etat_agent(a)
        out[a] = ("dort" if e == "inactif" else "pause" if e == "pause"
                  else "range" if travaux.get(a) in ("compactage", "rechauffage")
                  else "navigue" if a in en_cours and a in navigue else "reflechit" if a in en_cours
                  else "attend" if a in attend else "en_file" if a in en_file else "repos")
    return out


def instantane(g: Guilde, orch: Orchestrateur | None, ia: EtatIA | None = None, tout_juste=()) -> dict:
    mode = g.mode.etat() if g.mode else None
    actif = g.ia.actif(mode.get("fichier")) if g.ia and mode else None
    return {
        "ia": (ia or EtatIA(g, orch)).lire(),
        # Le modèle principal, lancé par un script de l'utilisateur, a deux modes (normal, grand contexte).
        "modes": bool(g.ia and g.ia.script_principal() and not g.ia.config().get("source") and (actif is None or actif["principal"])),
        "arret_global": arret_global(g.base),
        "presence_bureau": g.reglages.presence_bureau(),      # quand les agents se montrent sur l'écran du PC
        "mode": mode,
        "agents": etats_agents(g),
        # Les conversations où un agent travaille en ce moment : au campement, la tente de leur projet est éclairée.
        "chantiers": sorted({r["fil"] for r in g.base.tous("SELECT fil FROM file WHERE etat='en_cours' AND agent IS NOT NULL AND fil IS NOT NULL")}),
        "validations": g.base.un("SELECT COUNT(*) AS n FROM validations WHERE etat='attente'")["n"],
        "bloquees": g.base.un("SELECT COUNT(*) AS n FROM taches WHERE statut='bloquee'")["n"],
        "lecons": len(g.lecons.en_attente()) + len(g.retours.en_attente()),
        "prs": g.outils.demandes.nombre(),
        "prs_maj": g.outils.demandes.version(),
        "taches_maj": g.base.un("SELECT MAX(maj_le) AS m FROM taches")["m"],
        "souvenirs": g.souvenirs.actifs(),      # souvenirs actifs (non périmés), pour le feu du campement
        "non_lus": non_lus_total(g),
        "finis": pastille.nombre(g.base, {*rangement(g.cfg.donnees)["muets"], *tout_juste}),      # le « 1 » sur l'icône
        # La session téléphone ouverte (bandeau Stop) ; la lire ferme aussi celle qui a expiré.
        "telephone": g.outils.telephone.session.public() if g.outils.telephone else None,
    }


def non_lus(g: Guilde, fil: str) -> int:
    return g.base.un("SELECT COUNT(*) AS n FROM journal WHERE fil=? AND id>? AND type='message' AND auteur<>'utilisateur'",
                     (fil, g.base.lecture("utilisateur", fil)))["n"]


def non_lus_total(g: Guilde) -> int:
    return sum(non_lus(g, f.id) for f in g.fils.lister() if f.type in ("prive", "salon"))


def texte_de_carte(g: Guilde, r) -> str:
    """Une demande d'accord ou sa décision, dans la langue de l'interface (vide en français : « texte » suffit).
    « texte » reste en français : c'est lui que l'interface et les agents reconnaissent."""
    if r["auteur"] != "guilde" or not r["texte"].startswith(("Carte de validation V-", "V-")):
        return ""
    dit = i18n.depuis_source(r["texte"], g.reglages.langue(), unites=False)
    return dit if dit != r["texte"] else ""


VISIBLE = "json_extract(meta, '$.ferme') IS NULL"        # les erreurs fermées par l'utilisateur ne s'affichent plus


def message_json(g: Guilde, r) -> dict:
    meta = json.loads(r["meta"] or "{}") if "meta" in r.keys() else {}
    pieces, dm = meta.get("pieces"), meta.get("dm")
    reactions = g.equipe.reactions_json(meta.get("reactions"))
    return {"id": r["id"], "fil": r["fil"], "auteur": r["auteur"], "nom": g.equipe.nom(r["auteur"]),
            "texte": r["texte"], "cree_le": r["cree_le"], **({"pieces": pieces} if pieces else {}),
            **({"affiche": affiche} if (affiche := texte_de_carte(g, r)) else {}),
            **({"panne": i18n.traduire_champs(p, g.reglages.langue())} if (p := pannes.panne(r, meta)) else {}),
            **({"fermable": True} if pannes.fermable(r, meta) else {}),
            **({"sites": meta["sites"]} if meta.get("sites") else {}),
            **({"dm": dm} if dm else {}), **({"via": meta["via"]} if meta.get("via") else {}),
            **({"reactions": reactions} if reactions else {})}


def carte_agent(g: Guilde, a: str, etats: dict) -> dict:
    meta, _ = lire_fiche(g.cfg.donnees / "agents" / a / "fiche.md")
    c = g.equipe.carte(a)
    lg = g.reglages.langue()
    c["specialite"] = i18n.depuis_source(c["specialite"], lg, unites=False)         # les fiches livrées avec Flamou ; les autres ne changent pas
    c["competences"] = [i18n.depuis_source(x, lg, unites=False) for x in c["competences"]]
    return {**c, "avatar": meta.get("avatar") or {}, "activite": etats.get(a, "repos")}


def choisir_notification(fil_id: str, auteur: str, texte: str, presence: dict, appareils: list[int],
                         maintenant_: float, muets: list[str] | tuple = ()) -> dict | None:
    """Qui prévenir, et comment. Pas de doublon : si l'utilisateur regarde un appareil (visible depuis moins de
    2 minutes), seul celui-ci affiche un rappel discret ; sinon, tous les appareils reçoivent une notification."""
    if auteur == "utilisateur":
        return None
    if auteur == "guilde":
        if not (texte.startswith("ALERTE") or texte.startswith("Carte de validation") or texte.startswith("Message de ") or pastille.tache_finie(texte)):
            return None
    elif fil_id.split(":", 1)[0] not in ("prive", "salon"):
        return None                       # le travail entre agents ne dérange pas l'utilisateur
    if fil_id in muets and (auteur != "guilde" or texte.startswith("Message de ")):
        return None                       # notifications coupées ; une alerte ou une décision à prendre passe toujours
    visibles = sorted(((p["vu"], n) for n, p in presence.items()
                       if p["visible"] and maintenant_ - p["vu"] < PRESENCE), reverse=True)
    if visibles:
        return {"mode": "discret", "appareils": [visibles[0][1]]}
    return {"mode": "systeme", "appareils": appareils}


def debat_de_routine(g: Guilde, r) -> bool:
    """Un agent qui parle dans un salon pendant une routine de salon : pas de notification (seule la
    conclusion en mérite une). Le débat dure jusqu'à ce que l'utilisateur écrive dans le salon."""
    if not (r["fil"].startswith("salon:") and r["auteur"].startswith("agent:")):
        return False
    avant = g.base.un("SELECT auteur, meta FROM journal WHERE fil=? AND id<? AND type='message' "
                      "AND auteur IN ('utilisateur','guilde') ORDER BY id DESC LIMIT 1", (r["fil"], r["id"]))
    return bool(avant and avant["auteur"] == "guilde" and "routine" in json.loads(avant["meta"] or "{}"))


TAILSCALE_V4 = ipaddress.ip_network("100.64.0.0/10")
TAILSCALE_V6 = ipaddress.ip_network("fd7a:115c:a1e0::/48")
ROUTES_OVERLAY = frozenset({"/api/evenements", "/api/agents", "/api/etat"})


def _est_loopback(pair: str) -> bool:
    if pair == "testclient":
        return True
    try:
        return ipaddress.ip_address(pair.split("%")[0]).is_loopback
    except ValueError:
        return False


def _capturer_principal_windows() -> bytes:
    from .. import bureau_windows
    return bureau_windows.capturer(tous=False)


def _capturer_jpeg_windows(largeur: int) -> bytes:
    from .. import bureau_windows
    return bureau_windows.capturer_jpeg(largeur)


def creer_app(g: Guilde, orch: Orchestrateur | None, hotes: set[str],
              url_publique: str = "http://127.0.0.1:8600", reseau: Reseau | None = None) -> FastAPI:
    acces = Acces(g.base)
    jeton_overlay = assurer_jeton_overlay(g.cfg.donnees)
    cles = Cles(g.base)
    applications.preparer(g.base)
    push = Push(g.base, url_publique)
    bus = Bus()
    if g.outils.bureau is not None:
        g.outils.bureau.sur_guide = bus.emettre
    presence: dict[int, dict] = {}
    annonceur = Annonceur(g, bus, push, cles, acces, presence)
    devant = PremierPlan(bus.emettre)
    etat_ia = EtatIA(g, orch)
    etapes: dict[str, dict] = {}       # dernier outil appelé par chaque agent (panneau « En ce moment »)
    arret = threading.Event()
    flux_ecran = FluxEcran(
        lambda: g.outils.bureau.capturer(),
        arret=arret,
        disponible_si=lambda: g.outils.bureau is not None,
        donnees=g.cfg.donnees,
        capturer_jpeg=_capturer_jpeg_windows if sys.platform == "win32" else None,
    )
    # « Montre-moi » : la même source que l'écran en direct, à sa taille réelle et sans la souris.
    source_montre = SourcePipeWire(g.cfg.donnees, curseur=False, largeur=None, fps=4, qualite=88) if flux_ecran.mode() == "pipewire" else None

    def vision_permise() -> None:
        if g.outils.bureau is None or g.outils.navigateur is None:
            raise ValueError("le bureau du PC n'est pas disponible")
        g.outils.navigateur._peut_voir("bureau_lire")
        if not vision_locale(g.outils.navigateur):
            raise ValueError("« Montre-moi » demande un modèle de vision installé sur ce PC : l'image de ton écran n'est jamais envoyée en ligne")

    def agent_de_bulle(agent: str = "") -> str:
        """L'agent choisi pour répondre dans la bulle ; le Majordome si aucun ne l'est."""
        noms = list(g.equipe.agents())
        if agent:
            if agent not in noms:
                raise KeyError("cet agent n'est plus là : choisis-en un autre")
            return agent
        return "majordome" if "majordome" in noms or not noms else noms[0]

    def confier_a_l_agent(texte: str, externe: bool, agent: str) -> dict:
        """« Montre-moi » passe la main : même conversation, mêmes validations. Un texte lu à l'écran est marqué externe."""
        agent = agent_de_bulle(agent)
        f = g.fils.obtenir(f"prive:{agent}")
        jid = g.equipe.publier(f.id, "utilisateur", texte, meta={"externe": True} if externe else None)
        g.base.marquer_lu("utilisateur", f.id, jid or 0)
        return {"agent": agent, "fil": f.id, "id": jid or 0}

    def agent_sur_ce_pc(agent: str) -> bool:
        return g.claude is None or g.claude.modele(f"prive:{agent}") == "local"

    def presenter_agent(agent: str) -> str:
        c = g.equipe.carte(agent)
        return f"Tu es {c['nom']}" + (f", {str(c['specialite'])[:160]}" if c["specialite"] else "") + ". "

    montre = Montre(g.cfg.donnees, confier=confier_a_l_agent, agent_local=agent_sur_ce_pc, agent=agent_de_bulle, presenter=presenter_agent, decrire=lambda image, consigne, n: g.outils.navigateur.decrire(image, consigne, n),
                    ecran=lambda: Ecran(g.outils.bureau, source_montre, suivi_direct=sys.platform == "win32", capturer=_capturer_principal_windows if sys.platform == "win32" else None), emettre=bus.emettre,
                    permis=vision_permise, arret=lambda: arret_global(g.base), langue=g.reglages.langue, masquer=Bureau.masquer,
                    traduire=lambda texte: i18n.depuis_source(texte, g.reglages.langue()))
    g.outils.montre = montre
    appairage_tel = AppairageTelephone()
    preter_wifi = reseau.preter_wifi if reseau is not None else (lambda: None)
    dernier_diag_tel: dict[str, object] = {}
    port_serveur = urlparse(url_publique).port or int(os.environ.get("GUILDE_PORT", "8600"))
    # Forge installé sur ce PC : son entrée d'outils-mcp.yaml suit son annonce (docs/LIAISON-FORGE.md).
    veille_forge = liaison.Veille(g.cfg.donnees / "outils-mcp.yaml",
                                  lambda: {x: g.equipe.carte(x) for x in g.equipe.agents()})

    def suivre_forge() -> None:
        try:
            veille_forge.verifier()
        except Exception as e:  # noqa: BLE001 — une annonce bizarre ne doit pas empêcher Flamou de tourner
            bus.emettre({"type": "erreur", "texte": f"liaison avec Forge : {e}"})

    def diffuseur(fil, type_, auteur, texte):
        if type_ == "outil":
            info = json.loads(texte)
            etapes[auteur.removeprefix("agent:")] = {**info, "fil": fil, "quand": time.time()}
        if type_ in ("debut", "texte", "rien", "reveil", "outil"):
            bus.emettre({"type": type_, "fil": fil, "auteur": auteur, "nom": g.equipe.nom(auteur), "texte": texte})

    def notification(fil_id: str, auteur: str, texte: str) -> dict | None:
        return choisir_notification(fil_id, auteur, texte, presence, [a["id"] for a in acces.appareils()], time.time(),
                                    rangement(g.cfg.donnees)["muets"])

    def envoyer_push(r, appareils: list[int]) -> None:
        """Le strict minimum, jamais le texte des agents : qui, où, et un lien."""
        fil = g.fils.obtenir(r["fil"])
        if r["auteur"] == "guilde":
            if r["texte"].startswith("Message de "):
                corps = r["texte"].split(" :", 1)[0].removeprefix("Message de ") + " t'a écrit."
            else:
                corps = "Une carte de validation t'attend." if r["texte"].startswith("Carte") else "Une tâche est terminée." if pastille.tache_finie(r["texte"]) else "Une tâche est bloquée."
        else:
            corps = f"{g.equipe.nom(r['auteur'])} t'a écrit" + (f" dans {fil.nom}" if fil.type == "salon" else "") + "."
        threading.Thread(target=push.envoyer, args=(appareils, PRODUIT, i18n.depuis_source(corps, g.reglages.langue(), unites=False), f"/#/fil/{fil.id}"), daemon=True).start()

    def veiller():
        """Surveille la base : nouveaux messages (de tous les processus) et changements d'état."""
        dernier = g.base.un("SELECT MAX(id) AS m FROM journal")["m"] or 0
        dernier_signal = g.base.un("SELECT MAX(id) AS m FROM signaux")["m"] or 0
        precedent = None
        tic = 0
        cible_avant = g.base.lire_etat("bureau:cible", None)
        fins, dock = pastille.Fins(g.base, bus.emettre), pastille.Dock(fenetre=lambda n: app.state.dire_a_la_barre(n))
        while not arret.wait(0.5):
            tic += 1
            if tic % 10 == 0:            # toutes les 5 secondes : Forge a-t-il réécrit son annonce ?
                suivre_forge()
            try:
                for r in g.base.tous("SELECT * FROM journal WHERE id>? AND type='message' ORDER BY id", (dernier,)):
                    dernier = r["id"]
                    notif = None if debat_de_routine(g, r) else notification(r["fil"], r["auteur"], r["texte"])
                    bus.emettre({"type": "message", **message_json(g, r), "notif": notif})
                    if notif and notif["mode"] == "systeme":
                        envoyer_push(r, notif["appareils"])
                    fins.noter(r, notif)
                for s in g.base.tous("SELECT * FROM signaux WHERE id>? ORDER BY id", (dernier_signal,)):
                    dernier_signal = s["id"]
                    bus.emettre({"type": s["type"], **json.loads(s["donnees"])})
                annonceur.passer()
                devant.passer()
                fins.passer()
                cible = g.base.lire_etat("bureau:cible", None)
                if cible and cible != cible_avant:      # un agent agit sur le bureau : pour le compagnon à l'écran
                    cible_avant = cible
                    bus.emettre({"type": "bureau_cible", **cible})
                inst = instantane(g, orch, etat_ia, fins.tout_juste())
                if inst != precedent:
                    precedent = inst
                    bus.emettre({"type": "etat", **inst})
                dock.montrer(inst["finis"])
            except Exception as e:  # noqa: BLE001 — la veille ne doit jamais s'arrêter
                bus.emettre({"type": "erreur", "texte": str(e)})
        dock.fermer()

    @asynccontextmanager
    async def cycle(app):
        bus.loop = asyncio.get_running_loop()
        try:
            liaison.annoncer(port_serveur)
        except OSError as e:
            bus.emettre({"type": "erreur", "texte": f"annonce pour Forge impossible : {e}"})
        suivre_forge()
        if orch is not None:
            orch.diffuseurs.append(diffuseur)
        t = threading.Thread(target=veiller, name="veille-web", daemon=True)
        t.start()
        mises_a_jour.veiller(maj, arret)
        yield
        arret.set()
        flux_ecran.arreter()
        if source_montre is not None:
            source_montre.terminer()
        await asyncio.to_thread(montre.fermer)
        if orch is not None and diffuseur in orch.diffuseurs:
            orch.diffuseurs.remove(diffuseur)

    i18n.definir_langue_active(g.reglages.langue())
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=cycle)
    app.state.bus = bus
    app.state.notifications = annonceur.pc

    ROUTES_APPAIRAGE_TEL = {"/api/telephone/appairage/confirmer", "/api/telephone/apk"}

    def pair_permis(pair: str, route_tel_lan: bool = False) -> bool:
        if pair == "testclient":
            return True
        try:
            ip = ipaddress.ip_address(pair.split("%")[0])
        except ValueError:
            return False
        return ip.is_loopback or ip in TAILSCALE_V4 or ip in TAILSCALE_V6 or (route_tel_lan and any(ip in r for r in RESEAUX_LOCAUX)) \
            or (reseau is not None and reseau.pair_permis(ip))

    def hote_permis(hote: str) -> bool:
        seul = hote.rsplit(":", 1)[0].strip("[]") if ":" in hote and not hote.startswith("[") else hote.strip("[]")
        return hote in hotes or seul in hotes or (reseau is not None and reseau.hote_permis(seul))

    @app.middleware("http")
    async def garde(request: Request, appel_suivant):
        # Ce PC et le réseau Tailscale (100.64.0.0/10, fd7a:115c:a1e0::/48). Le Wi-Fi de la maison seulement si l'utilisateur
        # l'a ouvert en affichant son QR code (reseau.py) ; il faut de toute façon être un appareil appairé.
        # Exception bornée : les deux routes d'installation/appairage du téléphone Android acceptent aussi le Wi-Fi local.
        route_tel_lan = request.url.path in ROUTES_APPAIRAGE_TEL
        if not pair_permis(request.client.host if request.client else "", route_tel_lan):
            return JSONResponse({"erreur": i18n.t("api.err.acces_local", g.reglages.langue())}, status_code=403)
        hote = request.headers.get("host", "")
        hote_seul = hote.rsplit(":", 1)[0].strip("[]") if ":" in hote and not hote.startswith("[") else hote.strip("[]")
        if not hote_permis(hote):
            if not (route_tel_lan and (est_ip_locale(hote_seul) or est_ip_tailscale(hote_seul) or hote_seul in ("127.0.0.1", "localhost", "::1"))):
                return JSONResponse({"erreur": i18n.t("api.err.hote_non_autorise", g.reglages.langue())}, status_code=421)
        if request.method not in ("GET", "HEAD", "OPTIONS"):
            if request.headers.get("x-guilde") != "1":
                return JSONResponse({"erreur": i18n.t("api.err.requete_refusee", g.reglages.langue())}, status_code=403)
            origine = request.headers.get("origin")
            if origine and urlparse(origine).netloc != hote:
                return JSONResponse({"erreur": i18n.t("api.err.origine_refusee", g.reglages.langue())}, status_code=403)
        rep = await appel_suivant(request)
        rep.headers.setdefault("Content-Security-Policy", CSP)        # une pièce jointe garde « sandbox »
        rep.headers["X-Guilde-Version"] = version_interface()
        rep.headers["X-Content-Type-Options"] = "nosniff"
        rep.headers["Referrer-Policy"] = "no-referrer"
        rep.headers["X-Frame-Options"] = "DENY"
        return rep

    def dans_la_langue(objet):
        """Les phrases écrites en français par nos modules, dans la langue de l'interface."""
        return i18n.traduire_champs(objet, g.reglages.langue())

    def resume_traduit(texte: str) -> str:
        """Ce qu'un agent demande (« envoyer un mail à … »), dans la langue de l'interface ; ses mots à lui ne changent pas."""
        return i18n.depuis_source(texte, g.reglages.langue(), unites=False)

    def emettre_traduit(evt: dict) -> None:
        bus.emettre(dans_la_langue(evt))

    @app.exception_handler(HTTPException)
    async def erreur_http(request, e):
        detail = i18n.depuis_source(e.detail, g.reglages.langue()) if isinstance(e.detail, str) else e.detail
        return JSONResponse({"detail": detail}, status_code=e.status_code, headers=e.headers)

    @app.exception_handler(ValueError)
    async def erreur_valeur(request, e):
        return JSONResponse({"erreur": i18n.depuis_source(str(e), g.reglages.langue())}, status_code=400)

    @app.exception_handler(KeyError)
    async def erreur_cle(request, e):
        return JSONResponse({"erreur": i18n.depuis_source(str(e.args[0]), g.reglages.langue()) if e.args else i18n.t("api.err.introuvable", g.reglages.langue())}, status_code=404)

    PERMIS_VERROUILLE = {"/api/moi", "/api/cle/options-connexion", "/api/cle/verifier", "/api/stop",
                         "/api/telephone/stop", "/api/telephone/arreter"}

    def _est_overlay_local(request: Request) -> bool:
        return request.method == "GET" and request.url.path in ROUTES_OVERLAY and _jeton_overlay_valable(request)

    def _jeton_overlay_valable(request: Request) -> bool:
        pair = request.client.host if request.client else ""
        if not _est_loopback(pair):
            return False
        candidat = request.headers.get("x-guilde-overlay") or request.query_params.get("overlay")
        return verifier_jeton_overlay(candidat, jeton_overlay)

    def appareil(request: Request) -> dict:
        a = acces.verifier(request.cookies.get(COOKIE))
        if a is not None:
            # Un appareil qui a une clé d'accès doit être déverrouillé (empreinte) ; l'arrêt d'urgence reste permis.
            if request.url.path not in PERMIS_VERROUILLE and cles.verrouille(a["id"]):
                raise HTTPException(423, "appareil verrouillé : empreinte demandée")
            return a
        if _est_overlay_local(request):
            return {"id": 0, "nom": "overlay-local"}
        raise HTTPException(401, "appareil non appairé")

    def hote_origine(request: Request) -> tuple[str, str]:
        hote = request.headers.get("host", "")
        return hote.rsplit(":", 1)[0] if ":" in hote else hote, f"{request.url.scheme}://{hote}"

    # --- pages ------------------------------------------------------------------

    types = {".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8",
             ".html": "text/html; charset=utf-8", ".webmanifest": "application/manifest+json",
             ".svg": "image/svg+xml", ".png": "image/png", ".ogg": "audio/ogg"}

    def version_interface() -> str:
        """Change dès qu'un fichier de l'interface change : une page restée ouverte se recharge alors."""
        return format(max(int((STATIQUE / n).stat().st_mtime) for n in ("index.html", "i18n.js", "app.js", "app.css", "avatars.js", "avatars3d.js", "campement.js", "pancarte.js", "decor.js", "forge.js", "bulle.js", "controle-pc.js", "presence-bureau.js", "presence-bureau.css", "overlay-pc.html", "overlay-pc.js", "barre.html", "barre.js", "barre.css", "barre-reglages.js", "nouveautes.js", "montre-bulle.js", "montre.html", "montre.js", "montre.css", "etabli.js", "tente.js", "flamme.js", "feu-vivant.js", "sons.js", "sons/feu-camp.ogg", "sons/zip-tente.ogg", "sons/grillons.ogg", "sons/hibou.ogg", "sons/pas-herbe.ogg", "icones.js", "menu.js", "parcours.js", "maj.js", "rappels.js", "solidite.js", "capacites.js", "bibliotheque.js", "decider.js", "medias.js", "reglages-chat.js", "installations.js", "dictee.js", "visuels.js", "etapes.js", "dictee-worklet.js", "mains-libres.js", "oreille.js", "selecteur-modele.js")), "x")

    def page(nom: str, **entetes) -> Response:
        if nom == "manifest.webmanifest":
            lg = g.reglages.langue()
            contenu = ((STATIQUE / nom).read_text(encoding="utf-8")
                       .replace("{{PRODUIT}}", PRODUIT)
                       .replace('"lang": "fr"', f'"lang": "{lg}"')
                       .replace("Tes agents IA locaux, en équipe.", i18n.t("manifest.description", lg)))
            return Response(contenu, media_type=types[".webmanifest"], headers={"Cache-Control": "no-cache", **entetes})
        if nom == "index.html":          # la langue enregistrée est connue dès le premier affichage
            definie = g.reglages.langue_definie()
            contenu = (STATIQUE / nom).read_text(encoding="utf-8").replace("{{PRODUIT}}", PRODUIT)
            if definie:
                contenu = contenu.replace('<html lang="fr">', f'<html lang="{definie}" data-langue="{definie}">', 1)
            return Response(contenu, media_type=types[".html"], headers={"Cache-Control": "no-cache", **entetes})
        if nom == "sw.js":
            contenu = (STATIQUE / nom).read_text(encoding="utf-8").replace("Du nouveau dans {{PRODUIT}}.", i18n.t("sw.du_nouveau", g.reglages.langue()))
            return Response(contenu.replace("{{PRODUIT}}", PRODUIT), media_type=types[".js"], headers={"Cache-Control": "no-cache", **entetes})
        if Path(nom).suffix in (".html", ".js", ".webmanifest"):     # le nom du produit n'est écrit que dans produit.py
            return Response((STATIQUE / nom).read_text(encoding="utf-8").replace("{{PRODUIT}}", PRODUIT),
                            media_type=types[Path(nom).suffix], headers={"Cache-Control": "no-cache", **entetes})
        return FileResponse(STATIQUE / nom, media_type=types[Path(nom).suffix],
                            headers={"Cache-Control": "no-cache", **entetes})

    app.state.page_demandee = False

    @app.get("/")
    @app.get("/appairer")
    def accueil():
        app.state.page_demandee = True
        return page("index.html")

    @app.get("/sw.js")
    def service_worker():
        return page("sw.js", **{"Service-Worker-Allowed": "/"})

    @app.get("/s/{nom:path}")
    def statique(nom: str):
        if nom not in FICHIERS_PUBLICS:
            raise HTTPException(404)
        return page(nom)

    @app.get("/locales/{lang}.json")
    def locale_json(lang: str):
        code = i18n.langue_valide(lang)
        if not code:
            raise HTTPException(404)
        fichier = i18n.DOSSIER_LOCALES / f"{code}.json"
        if not fichier.is_file():
            raise HTTPException(404)
        return Response(fichier.read_text(encoding="utf-8").replace("{{PRODUIT}}", PRODUIT),
                        media_type="application/json; charset=utf-8",
                        headers={"Cache-Control": "no-cache"})

    @app.get("/api/langue")
    def langue_lire():
        return {
            "langue": g.reglages.langue(),
            "definie": g.reglages.langue_definie(),
            "supportees": list(i18n.LANGUES_SUPPORTEES),
            "noms": dict(i18n.NOMS_LANGUES),
        }

    @app.post("/api/langue")
    def langue_regler(d: dict = Body(...), a=Depends(appareil)):
        code = i18n.langue_valide(str(d.get("langue") or ""))
        if not code:
            raise HTTPException(400, i18n.t("langue.invalide", g.reglages.langue()))
        g.reglages.regler_langue(code)
        i18n.definir_langue_active(code)
        return {"ok": True, "langue": code}

    @app.post("/api/presence-bureau")
    def presence_bureau_regler(d: dict = Body(...), a=Depends(appareil)):
        """Quand les agents se montrent sur l'écran du PC ; la fenêtre transparente l'apprend par l'événement « etat »."""
        return {"presence_bureau": g.reglages.regler_presence_bureau(str(d.get("quand") or ""))}

    @app.post("/api/bureau/ouvrir-conversation")
    def ouvrir_conversation(request: Request, d: dict = Body(...)):
        """Un clic sur un agent à l'écran : la page de Flamou va à sa conversation. Son jeton local suffit, et ne permet rien d'autre."""
        if not _jeton_overlay_valable(request):
            appareil(request)
        agent = str(d.get("agent") or "")
        if agent not in g.equipe.agents():
            raise HTTPException(404, "agent inconnu")
        devant.ouvrir(f"prive:{agent}")
        return {"ok": True}

    # --- appairage et appareils ---------------------------------------------------

    tentatives: list[float] = []

    @app.post("/api/appairer")
    def appairer(request: Request, d: dict = Body(...)):
        # Freine qui essaierait de deviner un code (déjà impossible : 80 bits, 10 minutes).
        t = time.time()
        tentatives[:] = [x for x in tentatives if t - x < 60] + [t]
        if len(tentatives) > 10:
            raise HTTPException(429, "trop d'essais, attends une minute")
        n, jeton = acces.appairer(str(d.get("code", "")), d.get("nom"))
        rep = JSONResponse({"ok": True, "appareil": n})
        rep.set_cookie(COOKIE, jeton, max_age=365 * 24 * 3600, httponly=True,
                       secure=request.url.scheme == "https", samesite="strict", path="/")
        return rep

    @app.get("/api/moi")
    def moi(a=Depends(appareil)):
        return {"appareil": a, "url": url_publique, "cle": cles.a_une_cle(a["id"]),
                "verrouille": cles.verrouille(a["id"]), "push": push.abonne(a["id"]), "vapid": push.cle_publique(),
                "utilisateur": g.reglages.utilisateur(), "langue": g.reglages.langue(), "langue_definie": g.reglages.langue_definie(), "code_source": CODE_SOURCE}

    @app.post("/api/utilisateur")
    def utilisateur_regler(d: dict = Body(...), a=Depends(appareil)):
        """Nom, tu ou vous, pronoms : demandés au premier lancement, modifiables dans Profil."""
        return se_presenter(g, str(d.get("nom") or ""), str(d.get("adresse") or "tu"), str(d.get("pronoms") or ""))

    # --- empreinte (clé d'accès) -------------------------------------------------------

    @app.post("/api/cle/options-creation")
    def cle_options_creation(request: Request, a=Depends(appareil)):
        hote, _ = hote_origine(request)
        return JSONResponse(json.loads(cles.options_creation(a, hote)))

    @app.post("/api/cle/creer")
    def cle_creer(request: Request, d: dict = Body(...), a=Depends(appareil)):
        hote, origine = hote_origine(request)
        try:
            cles.creer(a, hote, origine, d)
        except Exception as e:  # noqa: BLE001 — la bibliothèque lève ses propres erreurs
            raise ValueError(f"clé refusée : {e}") from e
        g.base.auditer("utilisateur", "", "cle_acces", "{}", f"clé d'accès ajoutée pour {a['nom']}")
        return {"ok": True}

    @app.post("/api/cle/options-connexion")
    def cle_options_connexion(request: Request, a=Depends(appareil)):
        hote, _ = hote_origine(request)
        return JSONResponse(json.loads(cles.options_connexion(a["id"], hote)))

    @app.post("/api/cle/verifier")
    def cle_verifier(request: Request, d: dict = Body(...), a=Depends(appareil)):
        hote, origine = hote_origine(request)
        try:
            cles.verifier(a["id"], hote, origine, d)
        except Exception as e:  # noqa: BLE001
            raise ValueError(f"empreinte refusée : {e}") from e
        return {"ok": True}

    @app.post("/api/cle/verrouiller")
    def cle_verrouiller(a=Depends(appareil)):
        cles.verrouiller(a["id"])
        return {"ok": True}

    @app.delete("/api/cle")
    def cle_retirer(a=Depends(appareil)):
        cles.retirer(a["id"])
        g.base.auditer("utilisateur", "", "cle_acces", "{}", f"clé d'accès retirée pour {a['nom']}")
        return {"ok": True}

    # --- notifications push ------------------------------------------------------------

    @app.post("/api/push")
    def push_abonner(d: dict = Body(...), a=Depends(appareil)):
        push.abonner(a["id"], d)
        return {"ok": True}

    @app.delete("/api/push")
    def push_desabonner(a=Depends(appareil)):
        push.desabonner(a["id"])
        return {"ok": True}

    @app.post("/api/push/essai")
    def push_essai(a=Depends(appareil)):
        n = push.envoyer([a["id"]], PRODUIT, "Les notifications marchent, même application fermée.", "/#/plus")
        return {"envoyes": n}

    @app.post("/api/presence")
    def signaler_presence(request: Request, d: dict = Body(...), a=Depends(appareil)):
        ici = sur_ce_pc(request)
        annonceur.noter_presence(a["id"], d, ici)
        if ici and d.get("page"):
            agent = str(d.get("agent") or "")
            devant.noter(str(d["page"]), bool(d.get("devant")), agent if agent in g.equipe.agents() else None)
        return {"ok": True}

    @app.get("/api/appareils")
    def appareils(a=Depends(appareil)):
        return {"appareils": acces.appareils(), "moi": a["id"], "reseau": reseau.etat() if reseau else None}

    @app.post("/api/acces-telephone")
    def acces_telephone(d: dict = Body(...), a=Depends(appareil)):
        """Ouvre ou ferme le Wi-Fi (ou Tailscale) aux appareils appairés. Fermer coupe tout de suite ceux qui y sont."""
        if reseau is None:
            raise HTTPException(404, "réseau non géré ici")
        reseau.ouvrir(str(d.get("reseau") or ""), d.get("ouvert") is True)
        g.base.auditer("utilisateur", "", "acces_telephone", "{}", f"{d.get('reseau')} : {'ouvert' if d.get('ouvert') is True else 'fermé'}", None)
        return reseau.etat()

    @app.delete("/api/appareils/{n}")
    def revoquer(n: int, a=Depends(appareil)):
        acces.revoquer(n)
        cles.retirer(n)
        push.desabonner(n)
        presence.pop(n, None)
        return {"ok": True}

    @app.post("/api/appairages")
    def nouveau_code(d: dict = Body(default={}), a=Depends(appareil)):
        """QR code pour un nouvel appareil. reseau : wifi ou tailscale ; sans choix, le premier qui marche sur ce PC.
        Jamais l'adresse 127.0.0.1, qui n'existe que sur ce PC : sans réseau, « raison » dit ce qui manque."""
        racine, mode = url_publique, None
        if reseau is not None:
            etat = reseau.etat()
            mode = str(d.get("reseau") or "") or next(
                (m for m in ("tailscale", "wifi") if etat[m]["fixe"] or m == "wifi" and etat[m]["disponible"]),
                "tailscale" if etat["tailscale"]["disponible"] else "wifi")
            if mode not in MODES_RESEAU:
                raise ValueError("réseau : wifi ou tailscale")
            vide = {"code": "", "url": "", "qr": "", "mode": mode, "reseau": etat}
            if not etat[mode]["disponible"]:
                return {**vide, "raison": "absent"}
            reseau.ouvrir(mode)
            if not etat[mode]["fixe"] and not reseau.attendre(mode):
                return {**vide, "raison": "bloque"}
            racine, etat = reseau.url(mode), reseau.etat()
        code = acces.creer_code(str(d.get("nom") or "téléphone"))
        url = f"{racine}/appairer#{code}"
        return {"code": code, "url": url, "qr": segno.make(url, error="m").svg_inline(scale=5, dark="#111", light="#fff"),
                **({"mode": mode, "reseau": etat} if mode else {})}

    # --- état, arrêt ----------------------------------------------------------------

    @app.get("/api/etat")
    def etat(a=Depends(appareil)):
        return instantane(g, orch, etat_ia)

    @app.post("/api/stop")
    def stop(a=Depends(appareil)):
        regler_arret_global(g.base, True)
        g.base.auditer("utilisateur", "", "arret_global", "{}", f"activé depuis {a['nom']}")
        return {"ok": True}

    @app.post("/api/reprendre")
    def reprendre(a=Depends(appareil)):
        regler_arret_global(g.base, False)
        g.equipe.reveil()
        g.base.auditer("utilisateur", "", "arret_global", "{}", f"levé depuis {a['nom']}")
        return {"ok": True}

    @app.post("/api/ia/mode")
    def changer_mode(d: dict = Body(...), a=Depends(appareil)):
        """Grand contexte (131 072, sans vision) ou normal (65 536, vision) : pour toute l'équipe."""
        if g.mode is None:
            raise HTTPException(503, "changement de mode indisponible")
        try:
            g.mode.basculer(str(d.get("mode", "")), orch, qui=f"utilisateur ({a['nom']})")
        except ValueError as e:
            raise HTTPException(409, str(e)) from e
        return {"ok": True}

    # --- agents et mémoire -----------------------------------------------------------

    @app.get("/api/telephone")
    def telephone(a=Depends(appareil)):
        """La vue du téléphone en une requête : l'état de chaque agent, les cartes qui attendent (avec ce qu'elles
        montrent), les tâches bloquées et l'arrêt d'urgence. Décider une carte : POST /api/validations/{n} ;
        écrire à un agent : POST /api/fils/prive:<agent>/messages ; suivre : GET /api/evenements."""
        etats = etats_agents(g)
        cartes = []
        for v in g.validations.en_attente():
            d = g.validations.details(v["id"]) or {}
            cartes.append({"id": v["id"], "agent": v["agent"], "nom": g.equipe.nom("agent:" + v["agent"]),
                           "outil": v["outil"], "resume": resume_traduit(v["resume"]), "fil": v["fil"], "genre": d.get("genre"),
                           "empreinte": d.get("genre") == "achat",
                           "toujours": v["outil"] not in JAMAIS_TOUJOURS and d.get("genre") not in ("achat", "publication")})
        bloquees = [{"id": t["id"], "agent": t["responsable"], "titre": t["titre"]}
                    for t in g.base.tous("SELECT id, responsable, titre FROM taches WHERE statut='bloquee' ORDER BY id")]
        return {"arret_global": arret_global(g.base),
                "agents": [{"id": x, "nom": g.equipe.nom("agent:" + x), "etat": etats.get(x), "fil": f"prive:{x}",
                            "non_lus": non_lus(g, f"prive:{x}")} for x in g.equipe.agents()],
                "cartes": cartes, "bloquees": bloquees}

    @app.get("/api/agents")
    def agents(a=Depends(appareil)):
        etats = etats_agents(g)
        return {"agents": [carte_agent(g, x, etats) for x in g.equipe.agents()]}

    @app.post("/api/agents/{agent}/etat")
    def regler_etat(agent: str, d: dict = Body(...), a=Depends(appareil)):
        g.equipe.regler_etat(agent, str(d.get("etat")))
        return {"ok": True}

    @app.post("/api/agents/{agent}/nom")
    def renommer_agent(agent: str, d: dict = Body(...), a=Depends(appareil)):
        nom = galerie.renommer(g, agent, str(d.get("nom") or ""))
        bus.emettre({"type": "equipe"})
        return {"nom": nom}

    @app.post("/api/agents/{agent}/dupliquer")
    def dupliquer_agent(agent: str, d: dict = Body(...), a=Depends(appareil)):
        id_ = galerie.dupliquer(g, agent, str(d.get("nom") or ""))
        g.base.auditer("utilisateur", "", "agent", "{}", f"{id_} créé depuis {a['nom']}, copie de {agent}", None)
        bus.emettre({"type": "equipe"})
        return {"id": id_, "fil": f"prive:{id_}"}

    @app.post("/api/agents/{agent}/avatar")
    def regler_avatar_agent(agent: str, d: dict = Body(...), a=Depends(appareil)):
        from ..fiches import regler_avatar
        g.moteur.agent(agent)
        av = regler_avatar(g.cfg.donnees, agent, None if d.get("hasard") else d)
        g.depot.enregistrer(f"utilisateur : avatar de {agent}")
        return {"avatar": av}

    # --- panneau de l'agent et accueil (refonte) -------------------------------------------

    def depuis_visite(agent: str) -> dict:
        """Ce que l'agent a fait depuis la dernière fois que l'utilisateur a lu sa conversation : des faits, sans modèle."""
        prive = f"prive:{agent}"
        jid = g.base.lecture("utilisateur", prive)
        r = g.base.un("SELECT cree_le FROM journal WHERE id=?", (jid,)) if jid else None
        depuis = r["cree_le"] if r else (datetime.now(FUSEAU) - timedelta(days=1)).isoformat(timespec="seconds")
        lignes = []
        n = g.base.un("SELECT COUNT(*) AS n FROM journal WHERE fil=? AND id>? AND type='message' AND auteur<>'utilisateur'",
                      (prive, jid))["n"]
        if n:
            lignes.append(f"{n} message{'s' if n > 1 else ''} non lu{'s' if n > 1 else ''} ici")
        for x in g.base.tous("SELECT fil, COUNT(*) AS n FROM journal WHERE auteur=? AND type='message' AND cree_le>? AND fil<>? "
                             "GROUP BY fil ORDER BY MAX(id) DESC LIMIT 2", (f"agent:{agent}", depuis, prive)):
            try:
                nom = g.fils.obtenir(x["fil"]).nom
            except KeyError:
                nom = x["fil"]
            lignes.append(f"{x['n']} message{'s' if x['n'] > 1 else ''} dans {nom}")
        for h in g.base.tous("SELECT h.tache, h.evenement, t.titre FROM taches_historique h JOIN taches t ON t.id=h.tache "
                             "WHERE t.responsable=? AND h.cree_le>? AND h.evenement IN ('terminee','bloquee') ORDER BY h.id DESC LIMIT 3",
                             (agent, depuis)):
            lignes.append(f"T-{h['tache']} « {h['titre'][:40]} » {'terminée' if h['evenement'] == 'terminee' else 'bloquée'}")
        siennes = [nom for nom, r_ in g.routines.config().items() if r_.get("agent") == agent]
        for nom in siennes[:3]:
            ex = g.base.tous("SELECT resultat FROM routines_execs WHERE nom=? AND fin>?", (nom, depuis))
            if ex:
                signale = sum(1 for e in ex if e["resultat"] == "signale")
                lignes.append(f"routine « {nom} » : " + (f"{signale} message{'s' if signale > 1 else ''} pour toi" if signale
                                                          else "rien à signaler"))
        cartes = g.base.un("SELECT COUNT(*) AS n FROM validations WHERE agent=? AND etat='attente'", (agent,))["n"]
        if cartes:
            lignes.append(f"{cartes} carte{'s' if cartes > 1 else ''} t'attend{'ent' if cartes > 1 else ''}")
        return {"depuis": depuis, "lignes": [i18n.depuis_source(x, g.reglages.langue(), unites=False) for x in lignes[:5]]}

    def journee(agent: str) -> list[dict]:
        """Tokens par heure aujourd'hui : q (modèle local), c (Claude), r (routines)."""
        heures = [{"q": 0, "c": 0, "r": 0} for _ in range(24)]
        jour = datetime.now(FUSEAU).date().isoformat()
        for m in g.base.tous("SELECT type, fil, prompt_n, predicted_n, cree_le FROM mesures WHERE agent=? AND cree_le>=?",
                             (agent, jour)):
            if m["type"] in ("rechauffage", "reserve"):       # lectures d'avance, pas du travail
                continue
            qui = "c" if m["type"].endswith("-claude") else "r" if (m["fil"] or "").startswith("routine:") else "q"
            heures[int(m["cree_le"][11:13])][qui] += (m["prompt_n"] or 0) + (m["predicted_n"] or 0)
        return heures

    def souvenirs_recents(agent: str, n: int = 3) -> list[dict]:
        tous = [s for p in ("moi", f"agent:{agent}") for s in g.souvenirs.lire(p) if not s.perime]
        tous.sort(key=lambda s: s.cree_le, reverse=True)
        return [{"texte": s.texte, "type": s.type, "cree_le": s.cree_le} for s in tous[:n]]

    def onglet_de(agent: str) -> dict | None:
        p = g.outils.navigateur
        for o, x in sorted(p.activite.items(), key=lambda kv: -kv[1].get("quand", 0)):
            if x.get("agent") == agent:
                return {"id": o, "action": x.get("action"), "connecte": p.connecte}
        return None

    @app.get("/api/panneau")
    def panneau(fil: str, a=Depends(appareil)):
        """Le panneau de droite d'une conversation : l'agent (privé), le salon ou la tâche."""
        f = g.fils.obtenir(fil)
        etats = etats_agents(g)
        base_ = {"fil": f.id, "type": f.type, "nom": f.nom, "modele": g.claude.modele(f.id) if g.claude else "local",
                 "membres": [{"id": m, "activite": etats.get(m, "repos")} for m in f.membres]}
        agent = f.membres[0] if f.type == "prive" else None
        if f.type == "tache":
            t = g.equipe.tache(int(f.suffixe))
            base_["tache"] = {k: t[k] for k in ("id", "titre", "statut", "responsable", "passations")} if t else None
            # Une tâche terminée revient à l'utilisateur : on montre alors l'agent qui l'a faite.
            agent = (t["responsable"] if t and t["responsable"] in g.equipe.agents() else (f.membres or [None])[0])
        if f.type in ("salon", "tache"):
            fr = g.fils.fil_rouge(f).rendu()
            base_["fil_rouge"] = fr[:1200]
        if f.type in ("salon", "tache", "prive"):
            base_["tableau"] = g.equipe.tableau(f.id)["taches"]
            base_["renfort"] = renfort_de(f)
        if agent:
            # Ses échanges avec les autres agents (questions et réponses), du plus récent au plus ancien.
            echanges = []
            for e in g.fils.lister("dm"):
                if agent not in e.membres:
                    continue
                d = g.base.un("SELECT texte, cree_le FROM journal WHERE fil=? AND type='message' ORDER BY id DESC LIMIT 1", (e.id,))
                if d:
                    autre = next((m for m in e.membres if m != agent), agent)
                    echanges.append({"fil": e.id, "avec": autre, "texte": d["texte"][:120], "cree_le": d["cree_le"]})
            echanges.sort(key=lambda x: x["cree_le"], reverse=True)
            base_["agent"] = {"id": agent, "activite": etats.get(agent, "repos"), "etat": g.equipe.etat_agent(agent),
                              "echanges": echanges[:5],
                              "travail": travail_de(agent), "onglet": onglet_de(agent),
                              "etape": etapes.get(agent) if travail_de(agent) and time.time() - etapes.get(agent, {}).get("quand", 0) < 900 else None, "depuis": depuis_visite(agent),
                              "journee": journee(agent), "souvenirs": souvenirs_recents(agent),
                              "identite": {k: [x["texte"] for x in v][-3:] for k, v in g.identites.par_rubrique(agent).items() if v},
                              "propositions": sum(1 for l in g.lecons.en_attente() if l["agent"] == agent),
                              "carnet": len(g.carnet.lire(agent))}
        return base_

    def renfort_de(f) -> dict:
        """Le renfort externe du projet (ses tâches partent chez une IA externe) et les choix possibles."""
        racine = g.fils.racine(f)
        choix = []
        if g.claude and g.claude.actif():
            choix.append({"modele": "claude", "nom": "Claude (abonnement)"})
        if g.ia:
            choix += [{"modele": f"api:{e['id']}", "nom": f"{e['nom']} (clé d'API)"} for e in
                      (g.ia.etat_externe(x) for x in FOURNISSEURS) if e["pret"]]
        return {"fil": racine.id, "nom": racine.nom, "actuel": g.base.lire_etat(f"fil:{racine.id}:renfort"), "choix": choix}

    @app.post("/api/fils/{fil}/renfort")
    def regler_renfort(fil: str, d: dict = Body(...), a=Depends(appareil)):
        """Les nouvelles tâches de ce projet partent chez une IA externe : elles avancent pendant que le local travaille."""
        f = g.fils.racine(g.fils.obtenir(fil))
        m = d.get("modele") or None
        if m and m not in {c["modele"] for c in renfort_de(f)["choix"]}:
            raise ValueError("cette IA externe n'est pas prête : ajoute sa clé ou active Claude d'abord")
        if m:
            g.base.ecrire_etat(f"fil:{f.id}:renfort", m)
        else:
            g.base.x("DELETE FROM etat WHERE cle=?", (f"fil:{f.id}:renfort",))
        g.base.auditer("utilisateur", f.id, "renfort", json.dumps({"modele": m}), "réglé", None)
        return renfort_de(f)

    @app.get("/api/tableau")
    def tableau(fil: str, a=Depends(appareil)):
        return g.equipe.tableau(g.fils.obtenir(fil).id)

    # --- identité apprise, savoir de métier, carnet ------------------------------------

    def agent_connu(agent: str) -> str:
        if agent != "equipe" and agent not in g.equipe.agents():
            raise KeyError(f"agent inconnu : {agent}")
        return agent

    @app.get("/api/agents/{agent}/identite")
    def identite(agent: str, a=Depends(appareil)):
        agent_connu(agent)
        from ..memoire.identite import RUBRIQUES
        return {"rubriques": RUBRIQUES,
                "propre": g.identites.par_rubrique(agent),
                "equipe": [x for x in g.identites.lire("equipe") if agent == "equipe" or x["rubrique"] != "experience"],
                "propositions": [l for l in g.lecons.en_attente() if agent == "equipe" or l["agent"] == agent],
                "savoir": [asdict(s) for s in g.souvenirs.lire(f"agent:{agent}") if not s.perime] if agent != "equipe" else [],
                "carnet": g.carnet.lire(agent) if agent != "equipe" else []}

    @app.post("/api/agents/{agent}/identite")
    def identite_ajouter(agent: str, d: dict = Body(...), a=Depends(appareil)):
        """L'utilisateur ajoute lui-même un trait (pour cet agent, ou « equipe » pour tous) : il entre aussitôt dans le socle."""
        agent_connu(agent)
        if d.get("rubrique") == "experience":
            raise ValueError("l'expérience s'ajoute seule, à chaque tâche menée à bien")
        x = g.identites.ajouter(agent, str(d.get("rubrique", "")), str(d.get("texte", "")), "utilisateur")
        g.base.evenement("equipe" if agent == "equipe" else f"agent:{agent}", "utilisateur", f"Ajouté par l'utilisateur : {x['texte']}")
        g.depot.enregistrer(f"utilisateur : identité {x['id']} ajoutée ({agent})")
        return x

    @app.delete("/api/agents/{agent}/identite/{ident}")
    def identite_retirer(agent: str, ident: str, a=Depends(appareil)):
        agent_connu(agent)
        x = g.identites.retirer(agent, ident)
        g.base.evenement("equipe" if agent == "equipe" else f"agent:{agent}", "utilisateur", f"Retiré par l'utilisateur : {x['texte']}")
        g.depot.enregistrer(f"utilisateur : identité {ident} retirée ({agent})")
        return {"ok": True}

    @app.post("/api/agents/{agent}/carnet/{note}")
    def carnet_note(agent: str, note: str, d: dict = Body(...), a=Depends(appareil)):
        agent_connu(agent)
        if d.get("action") == "rayer":
            return g.carnet.rayer(agent, note)
        if d.get("action") in ("publier", "privee"):
            return g.carnet.publier(agent, note, d["action"] == "publier")
        raise ValueError("action : rayer, publier ou privee")

    @app.get("/api/agents/{agent}/memoire")
    def memoire(agent: str, perimes: int = 0, a=Depends(appareil)):
        g.moteur.agent(agent)
        portees = ["moi", f"agent:{agent}"]
        for f in g.fils.lister():
            if agent in f.membres:
                ici = g.fils.portee_ici(f)
                if ici and ici not in portees:
                    portees.append(ici)
        return {"portees": [{"portee": p, "souvenirs": [asdict(s) for s in g.souvenirs.lire(p) if perimes or not s.perime]}
                            for p in portees]}

    @app.post("/api/souvenirs")
    def ajouter_souvenir(d: dict = Body(...), a=Depends(appareil)):
        s = actions.retenir(g, str(d.get("portee", "moi")), str(d.get("type", "fait")), str(d.get("texte", "")))
        return asdict(s)

    @app.put("/api/souvenirs/{id_}")
    def corriger_souvenir(id_: str, d: dict = Body(...), a=Depends(appareil)):
        _, n = actions.corriger(g, id_, str(d.get("texte", "")))
        return asdict(n)

    @app.post("/api/souvenirs/{id_}/confirmer")
    def confirmer_souvenir(id_: str, a=Depends(appareil)):
        return asdict(actions.confirmer(g, id_)[1])

    @app.delete("/api/souvenirs/{id_}")
    def oublier_souvenir(id_: str, a=Depends(appareil)):
        return asdict(actions.oublier(g, id_))

    @app.get("/api/lecons")
    def lecons(a=Depends(appareil)):
        """Ajouts à l'identité proposés par les agents, en attente de l'utilisateur."""
        return {"lecons": g.lecons.en_attente()}

    @app.post("/api/lecons/{id_}")
    def decider_lecon(id_: str, d: dict = Body(...), a=Depends(appareil)):
        x = actions.decider_lecon(g, id_, d.get("decision") == "valider", pour_equipe=d.get("pour_equipe"),
                                  texte=d.get("texte") or None, rubrique=d.get("rubrique") or None)
        return {"ok": True, "identite": x["id"] if x else None}

    @app.get("/api/retours-impression")
    def retours_impression(a=Depends(appareil)):
        """Pièces tranchées par un agent : l'utilisateur dit comment l'impression s'est passée (savoir de l'agent)."""
        from ..retours import DEFAUTS, VERDICTS
        return {"retours": [{**x, "code": bool(x.get("code"))} for x in g.retours.en_attente()],
                "verdicts": VERDICTS, "defauts": DEFAUTS}

    @app.post("/api/retours-impression/{id_}")
    def repondre_retour(id_: int, d: dict = Body(...), a=Depends(appareil)):
        try:
            return g.retours.repondre(id_, str(d.get("verdict", "")), d.get("defauts") or [], str(d.get("note") or ""),
                                      bool(d.get("garder_modele")), str(d.get("titre") or ""))
        except KeyError as e:
            raise HTTPException(404, str(e)) from e
        except ValueError as e:
            raise HTTPException(400, str(e)) from e

    # --- fils et messages --------------------------------------------------------------

    @app.get("/api/fils")
    def fils(a=Depends(appareil)):
        out, espaces = [], g.outils.espaces.en_service() if g.outils.espaces else {}
        for f in g.fils.lister():
            d = g.base.un(f"SELECT * FROM journal WHERE fil=? AND type='message' AND {VISIBLE} ORDER BY id DESC LIMIT 1", (f.id,))
            t = g.equipe.tache(int(f.suffixe)) if f.type == "tache" else None
            out.append({"id": f.id, "type": f.type, "nom": f.nom, "membres": f.membres, "animateur": f.animateur,
                        "projet": f.projet, "dernier": message_json(g, d) if d else None, "non_lus": non_lus(g, f.id),
                        **({"titre": str(espaces[f.projet].get("nom") or f.projet)} if f.type == "salon" and f.projet in espaces else {}),
                        **({"statut": t["statut"], "responsable": t["responsable"] if t["responsable"] in g.equipe.agents()
                            else (f.membres or [""])[0]} if t else {})})
        out.sort(key=lambda x: (x["dernier"] or {}).get("id", 0), reverse=True)
        return {"fils": out, "rangement": rangement(g.cfg.donnees)}

    def fil_connu(fil: str):
        f = g.fils.obtenir(fil) if not fil.startswith("prive:") else None
        if f is None:                     # une conversation privée existe dès que l'agent existe
            g.moteur.agent(fil.removeprefix("prive:"))
            f = g.fils.obtenir(fil)
        return f

    @app.get("/api/fils/{fil}/etabli")
    def etabli(fil: str, a=Depends(appareil)):
        """Le lieu de travail d'un projet : son équipe et ses vraies tâches."""
        return g.equipe.taches_du_projet(fil)

    @app.post("/api/fils/{fil}/rangement")
    def ranger_fil(fil: str, d: dict = Body(...), a=Depends(appareil)):
        """quoi : epingles (en haut), masques (hors de la liste), muets (sans notification) ; oui : mettre ou retirer."""
        r = ranger(g.cfg.donnees, fil_connu(fil).id, str(d.get("quoi") or ""), d.get("oui") is True)
        bus.emettre({"type": "equipe"})
        return {"rangement": r}

    @app.post("/api/fils/{fil}/non-lu")
    def non_lu(fil: str, a=Depends(appareil)):
        if not g.base.marquer_non_lu("utilisateur", fil_connu(fil).id):
            raise ValueError("rien à marquer : tu n'as pas encore reçu de message ici")
        bus.emettre({"type": "equipe"})
        return {"ok": True}

    @app.get("/api/fils/{fil}/messages")
    def messages(fil: str, avant: int = 0, n: int = 60, a=Depends(appareil)):
        f = g.fils.obtenir(fil)
        cond, params = ("AND id<?", (avant,)) if avant else ("", ())
        lignes = g.base.tous(f"SELECT * FROM journal WHERE fil=? AND type='message' AND {VISIBLE} {cond} ORDER BY id DESC LIMIT ?",
                             (f.id, *params, min(n, 200)))
        msgs = [message_json(g, r) for r in reversed(lignes)]
        if msgs and not avant:
            g.base.marquer_lu("utilisateur", f.id, msgs[-1]["id"])
        return {"fil": {"id": f.id, "type": f.type, "nom": f.nom, "membres": f.membres, "animateur": f.animateur,
                        "projet": f.projet, "modele": g.claude.modele(f.id) if g.claude else "local",
                        "externe": g.base.fil_externe(f.id)},
                "messages": msgs, "en_cours": bool(g.base.un(
                    "SELECT 1 FROM file WHERE fil=? AND type IN ('message','tour') AND etat IN ('attente','en_cours')", (f.id,)))}

    @app.post("/api/fils/{fil}/lu")
    def lu(fil: str, d: dict = Body(...), a=Depends(appareil)):
        g.base.marquer_lu("utilisateur", fil, int(d.get("id", 0)))
        return {"ok": True}

    @app.post("/api/fils/{fil}/messages/{message_id}/reactions")
    def reagir_message_api(fil: str, message_id: int, d: dict = Body(...), a=Depends(appareil)):
        """Pose, bascule, remplace ou retire la réaction emoji de l'utilisateur sur un message (sans réveiller d'agent)."""
        f = fil_connu(fil)
        reactions = g.equipe.reagir(f.id, message_id, "utilisateur", emoji=d.get("emoji"),
                                    retirer=bool(d.get("retirer", False)))
        return {"ok": True, "fil": f.id, "message": message_id, "reactions": reactions}

    @app.post("/api/fils/{fil}/messages/{message_id}/fermer")
    def fermer_message_api(fil: str, message_id: int, a=Depends(appareil)):
        """La croix d'un message d'erreur."""
        f = fil_connu(fil)
        pannes.fermer(g.base, f.id, message_id)
        bus.emettre({"type": "message_ferme", "fil": f.id, "message": message_id})
        return {"ok": True}

    @app.post("/api/fils/{fil}/messages/{message_id}/reessayer")
    def reessayer_message_api(fil: str, message_id: int, a=Depends(appareil)):
        """« Réessayer » sur une erreur : l'agent reprend, et l'erreur disparaît."""
        f = fil_connu(fil)
        r = g.base.un("SELECT auteur, texte, meta FROM journal WHERE id=? AND fil=? AND type='message'", (message_id, f.id))
        p = pannes.panne(r, json.loads(r["meta"] or "{}")) if r else None
        if p is None:
            raise KeyError(f"erreur introuvable : {message_id}")
        agent = p["agent"] or next((m for m in f.membres if f.type == "prive" or g.equipe.nom("agent:" + m) == p["qui"]), None)      # renommé depuis, peut-être
        if agent is None:
            raise ValueError("cet agent n'est plus dans l'équipe")
        g.moteur.reprendre_echec(agent, f.id)
        return fermer_message_api(f.id, message_id, a)

    verrou_quiz = threading.Lock()

    @app.post("/api/fils/{fil}/messages/{message_id}/quiz")
    def completer_quiz_api(fil: str, message_id: int, a=Depends(appareil)):
        """Un quiz déjà publié où l'agent a oublié des bonnes réponses : elles sont retrouvées une fois, puis gardées."""
        f = fil_connu(fil)
        with verrou_quiz:       # le PC et le téléphone peuvent le demander ensemble
            r = g.base.un("SELECT texte, auteur FROM journal WHERE id=? AND fil=? AND type='message'", (message_id, f.id))
            if r is None or not r["auteur"].startswith("agent:"):
                raise KeyError(f"message introuvable : {message_id}")
            with orch.passer_devant() if orch is not None else nullcontext():
                texte = g.moteur.completer_quiz(r["texte"], r["auteur"][6:], f.id)
            if texte != r["texte"]:
                g.base.x("UPDATE journal SET texte=? WHERE id=?", (texte, message_id))      # seuls des « - » deviennent « + »
        return {"texte": texte}

    def _interrompre_fil(fil_id: str) -> bool:
        if orch is not None:
            return orch.interrompre_fil(fil_id)
        if not g.base.un("SELECT 1 FROM file WHERE fil=? AND etat IN ('attente','en_cours') AND type IN ('message','tour')", (fil_id,)):
            return False
        maint = maintenant()
        g.base.x("UPDATE file SET etat='annule', maj_le=? WHERE fil=? AND etat='attente' AND type IN ('message','tour')", (maint, fil_id))
        if g.base.un("SELECT 1 FROM file WHERE fil=? AND etat='en_cours'", (fil_id,)):
            g.base.ecrire_etat(f"interrompre:{fil_id}", maint)
        return True

    @app.post("/api/fils/{fil}/messages")
    def poster(fil: str, d: dict = Body(...), a=Depends(appareil)):
        texte = str(d.get("texte", "")).strip()
        pieces = [g.outils.pieces.info(str(x)) for x in (d.get("pieces") or [])[:10]]
        if not texte and not pieces:
            raise ValueError("message vide")
        f = g.fils.obtenir(fil)
        if f.type == "dm":
            raise ValueError("les échanges entre agents se lisent, on n'y écrit pas")
        if not pieces and est_ordre_arret(texte) and _interrompre_fil(f.id):
            jid = g.equipe.publier(f.id, "utilisateur", texte, cibles=[])
            g.equipe.publier(f.id, "guilde", "Arrêté.", cibles=[])
            g.base.marquer_lu("utilisateur", f.id, jid or 0)
            return {"ok": True, "id": jid, "arrete": True, "reponse": "Arrêté."}
        texte = texte or "📎 " + ", ".join(x["nom"] for x in pieces)
        meta = {"pieces": [{k: x[k] for k in ("id", "nom", "type", "taille")} for x in pieces]} if pieces else None
        if d.get("bref") is True and f.type == "prive":
            # Réponse brève pour ce tour seulement (bulle de BD du campement) : noté avec le message, jamais dans son texte.
            meta = {**(meta or {}), "bref": True}
        jid = g.equipe.publier(f.id, "utilisateur", texte, meta=meta)
        g.base.marquer_lu("utilisateur", f.id, jid or 0)
        return {"ok": True, "id": jid}

    # --- pièces jointes : photos, PDF, fichiers ------------------------------------------------

    @app.post("/api/pieces")
    async def piece_envoyer(request: Request, a=Depends(appareil)):
        if int(request.headers.get("content-length") or 0) > 25 * 1024 * 1024:
            raise ValueError("fichier trop gros (25 Mo au plus)")
        contenu = await request.body()
        nom = unquote(request.headers.get("x-nom", "fichier"))
        return g.outils.pieces.ajouter(nom, request.headers.get("content-type", ""), contenu)

    @app.get("/api/pieces/{pid}")
    def piece_voir(pid: str, a=Depends(appareil)):
        p = g.outils.pieces
        i, f = p.info(pid), p.fichier(pid)
        # Seules les photos, les PDF et les vidéos sûres s'affichent dans l'application ; le reste se télécharge (pas de
        # HTML d'ailleurs exécuté sous l'adresse de Guilde).
        video = VIDEOS_EN_LIGNE.get(f.suffix.lower())
        en_ligne = i["type"] == "image" and f.suffix.lower() != ".svg" or i["type"] == "pdf" or video is not None
        mime = video or (mimetypes.guess_type(i["nom"])[0] or "application/octet-stream") if en_ligne else "application/octet-stream"
        return FileResponse(f, media_type=mime, filename=i["nom"], content_disposition_type="inline" if en_ligne else "attachment",
                            headers={"Cache-Control": "private, max-age=86400", "Content-Security-Policy": "sandbox"})

    @app.get("/api/fils/{fil}/contenu-externe")
    def contenu_externe(fil: str, a=Depends(appareil)):
        """Du contenu venu de l'extérieur est-il encore dans ce que les agents relisent ici ? (marques.py)"""
        return {"externe": g.base.fil_externe(g.fils.obtenir(fil).id)}

    @app.post("/api/fils/{fil}/contenu-externe/retirer")
    def contenu_externe_retirer(fil: str, a=Depends(appareil)):
        f = g.fils.obtenir(fil)
        agents = g.base.agents_du_contexte(f.id)
        r = g.moteur.retirer_externe(f.id)
        g.base.auditer("utilisateur", f.id, "contenu_externe_retire", "{}", json.dumps(r, ensure_ascii=False), None)
        if not r["fait"]:
            raise ValueError(r["raison"])
        if orch is not None:
            for x in agents:
                orch.chauds.discard(g.moteur.cle(x, f.id))
        return {"externe": g.base.fil_externe(f.id)}

    @app.post("/api/fils/{fil}/modele")
    def fil_modele(fil: str, d: dict = Body(...), a=Depends(appareil)):
        """Qui répond ici : local (le modèle local en service), claude (abonnement), auto ou api:<fournisseur>."""
        f = g.fils.obtenir(fil)
        if g.claude is None:
            raise HTTPException(503, "Claude indisponible")
        g.claude.choisir(f.id, str(d.get("modele")))
        g.base.auditer("utilisateur", f.id, "modele_fil", json.dumps({"modele": d.get("modele")}), "choisi", None)
        return {"modele": g.claude.modele(f.id)}

    @app.get("/api/claude")
    def claude_etat(a=Depends(appareil)):
        if g.claude is None:
            raise HTTPException(503, "Claude indisponible")
        return g.claude.etat()

    @app.post("/api/claude")
    def claude_regler(d: dict = Body(...), a=Depends(appareil)):
        if g.claude is None or not g.claude.propose():
            raise HTTPException(404, "Claude par abonnement n'est pas proposé ici : utilise une clé d'API")
        changements = {}
        if "actif" in d:
            changements["actif"] = bool(d["actif"])
        if "par_defaut" in d:
            if d["par_defaut"] not in ("local", "auto"):
                raise ValueError("par défaut : local ou auto")
            changements["par_defaut"] = d["par_defaut"]
        g.claude.regler(**changements)
        g.base.auditer("utilisateur", "", "claude", json.dumps(changements), "réglé", None)
        g.depot.enregistrer(f"utilisateur : réglages de Claude {changements}")
        return g.claude.etat()

    # --- IA : locales (sur ce PC) et externes (abonnement ou clé d'API) ------------------------

    def ia() -> "IA":
        if g.ia is None:
            raise HTTPException(503, "choix des IA indisponible")
        return g.ia

    @app.get("/api/ia")
    def ia_etat(a=Depends(appareil)):
        m = g.mode.etat() if g.mode else {}
        return {"locaux": dans_la_langue(ia().locaux(m.get("fichier"))), "bascule": m.get("bascule"), "dernier": m.get("dernier"),
                "etat": etat_ia.lire(), "moteur": {"a_telecharger": ia().moteur.a_telecharger()},
                "source": ia().config().get("source"), "defaut": ia().defaut(), "depenses": ia().depenses(),
                "secours": g.claude.secours.etat() if g.claude and g.claude.secours else None,
                "abonnement": g.claude.etat(attendre=False) if g.claude and g.claude.propose() else None,
                "externes": [ia().etat_externe(f) for f in FOURNISSEURS],
                "telechargements": dans_la_langue([{k: v for k, v in t.items() if k != "dossier"} for t in ia().telechargements.values()]),
                "petit_modele": petit_modele()}

    def petit_modele() -> dict:
        """Le profil « petit modèle » : le choix (auto, oui, non) et s'il sert en ce moment."""
        return {"choix": g.reglages.petit_modele(), "actif": g.outils.petit()}

    @app.post("/api/ia/petit-modele")
    def petit_modele_regler(d: dict = Body(...), a=Depends(appareil)):
        """Consignes courtes et outils du métier pour un petit modèle (contexte.py, outils.py) : dès le prochain tour."""
        g.reglages.regler_petit_modele(str(d.get("choix") or ""))
        return petit_modele()

    @app.get("/api/rapport")
    def rapport_de_panne(a=Depends(appareil)):
        """Écrit à la demande, montré à l'utilisateur, envoyé nulle part."""
        return {"texte": rapport.Rapport(g, orch).texte()}

    @app.get("/api/ia/machine")
    def ia_machine(a=Depends(appareil)):
        """Ce que ce PC peut faire tourner : mesuré ici, montré ici, envoyé nulle part."""
        return ia().machine()

    @app.get("/api/ia/conseil")
    def ia_conseil(a=Depends(appareil)):
        """Les modèles conseillés pour ce PC, du plus rapide au meilleur."""
        return dans_la_langue(ia().conseil())

    @app.post("/api/ia/conseil")
    def ia_conseil_installer(d: dict = Body(...), a=Depends(appareil)):
        """En un clic : le moteur, le modèle, puis sa mise en service."""
        ident = ia().installer_conseil(str(d.get("id", "")), bool(d.get("quand_meme")))
        g.base.auditer("utilisateur", "", "modele_telecharge", json.dumps({"conseil": d.get("id")}), "lancé", None)
        return {"id": ident}

    @app.get("/api/ia/etalonner")
    def ia_etalonner_etat(a=Depends(appareil)):
        """Dernier résultat d'étalonnage connu pour ce PC."""
        return dans_la_langue(etalonnage.dernier_etat(ia()))

    @app.post("/api/ia/etalonner")
    async def ia_etalonner(d: dict = Body(default={}), a=Depends(appareil)):
        """Étalonnage éclair : mesure tok/s + marge VRAM et ajuste -ncmoe (émet SSE ia.etalonnage)."""
        cible_ctx = int(d["contexte"]) if d.get("contexte") else None
        ident = str(d["ident"]) if d.get("ident") else None
        if d.get("async"):
            threading.Thread(target=etalonnage.etalonner, args=(ia(), emettre_traduit),
                             kwargs={"cible_contexte": cible_ctx, "ident": ident}, daemon=True).start()
            return {"ok": True, "etat": "mesure"}
        return dans_la_langue(await asyncio.to_thread(etalonnage.etalonner, ia(), emettre_traduit, None, cible_ctx, ident))

    # --- parcours de premiers pas sans IA (/api/bienvenue/*) ------------------------------

    @app.get("/api/bienvenue/etat")
    def bienvenue_etat(a=Depends(appareil)):
        return bienvenue.etat(g)

    @app.get("/api/bienvenue/question/{etape}")
    def bienvenue_question(etape: str, a=Depends(appareil)):
        return dans_la_langue(bienvenue.question(g, etape))

    @app.post("/api/bienvenue/question/{etape}")
    def bienvenue_repondre(etape: str, request: Request, d: dict = Body(default={}), a=Depends(appareil)):
        if etape == "mises_a_jour" and d.get("passer") is not True:
            maj.permis(request, a)
        r = dans_la_langue(bienvenue.repondre(g, etape, d, emettre=emettre_traduit))
        if etape == "barre":
            app.state.prevenir_barre()
        return r

    @app.get("/api/bienvenue/resume")
    def bienvenue_resume(a=Depends(appareil)):
        return dans_la_langue(bienvenue.resume(g))

    @app.post("/api/bienvenue/terminer")
    def bienvenue_terminer(a=Depends(appareil)):
        return bienvenue.terminer(g)


    @app.post("/api/ia/moteur/relancer")
    def ia_relancer(a=Depends(appareil)):
        ia().relancer_moteur()
        return {"ok": True}

    @app.delete("/api/ia/locaux/{ident}")
    def ia_retirer(ident: str, a=Depends(appareil)):
        fichier = (g.mode.etat() if g.mode else {}).get("fichier")
        if any(m["id"] == ident and m["actif"] for m in ia().locaux(fichier)):
            raise ValueError("ce modèle est en service : choisis-en un autre d'abord")
        ia().retirer_modele(ident)
        g.base.auditer("utilisateur", "", "modele_retire", json.dumps({"id": ident}), "fait", None)
        return {"ok": True}

    @app.get("/api/ia/detecter")
    def ia_detecter(a=Depends(appareil)):
        return {"trouvees": liaisons.detecter()}

    @app.post("/api/ia/source/modeles")
    def ia_source_modeles(d: dict = Body(...), a=Depends(appareil)):
        genre, url = str(d.get("genre", "")), str(d.get("url", "")).strip().rstrip("/")
        if not re.match(r"^https?://[^\s/]+", url):
            raise ValueError("adresse attendue : http://… ou https://…")
        return {"modeles": liaisons.modeles(genre, url, str(d.get("cle") or "") or None)}

    @app.post("/api/ia/source")
    def ia_source(d: dict = Body(...), a=Depends(appareil)):
        """Une IA déjà installée (Ollama, LM Studio, adresse compatible OpenAI) devient le modèle de toute l'équipe."""
        if g.mode is None:
            raise HTTPException(503, "changement de modèle indisponible")
        modele = str(d.get("modele", ""))
        action = ia().action_source(str(d.get("genre", "")), str(d.get("url", "")), modele, str(d.get("cle") or ""))
        try:
            g.mode.basculer(f"modele:{modele}", orch, qui=f"utilisateur ({a['nom']})", action=action)
        except ValueError as e:
            raise HTTPException(409, str(e)) from e
        return {"ok": True}

    @app.delete("/api/ia/source")
    def ia_source_quitter(a=Depends(appareil)):
        ia().quitter_source()
        g.base.auditer("utilisateur", "", "modele_local", "{}", "autre IA locale retirée", None)
        return {"ok": True}

    @app.post("/api/ia/budget")
    def ia_budget(d: dict = Body(...), a=Depends(appareil)):
        """Dollars par jour et par mois, pour toutes les IA par clé d'API ensemble (0 : pas de limite)."""
        depenses = ia().regler_budget(d.get("jour"), d.get("mois"))
        g.base.auditer("utilisateur", "", "budget_ia", json.dumps(d), "réglé", None)
        return depenses

    @app.post("/api/ia/defaut")
    def ia_defaut(d: dict = Body(...), a=Depends(appareil)):
        """Qui répond dans les conversations où rien n'est choisi : le modèle de ce PC ("") ou api:<fournisseur>."""
        ia().regler_defaut(str(d.get("choix") or ""))
        g.base.auditer("utilisateur", "", "ia_par_defaut", json.dumps({"choix": d.get("choix")}), "réglé", None)
        return {"defaut": ia().defaut()}

    @app.post("/api/ia/secours")
    def ia_secours(d: dict = Body(...), a=Depends(appareil)):
        """Qui prend le relais quand l'IA de ce PC ne répond plus. sans_demander : l'utilisateur accepte d'avance."""
        r = g.claude.secours.regler(str(d.get("choix") or ""), d.get("sans_demander") is True)
        g.base.auditer("utilisateur", "", "ia_de_secours", json.dumps({k: r[k] for k in ("choix", "sans_demander")}), "réglé", None)
        return r

    @app.post("/api/fils/{fil}/secours")
    def fil_secours(fil: str, a=Depends(appareil)):
        """L'utilisateur accepte que cette conversation parte chez l'IA de secours, jusqu'au retour du modèle de ce PC."""
        f = g.fils.obtenir(fil)
        nom = g.claude.secours.accorder(f.id)
        g.base.auditer("utilisateur", f.id, "ia_de_secours", json.dumps({"nom": nom}), "accordé", None)
        if orch is not None:
            orch.relance.set()               # la demande en attente repart tout de suite
        return {"ok": True, "nom": nom}

    @app.post("/api/ia/local")
    def ia_local(d: dict = Body(...), a=Depends(appareil)):
        """Met un autre modèle local en service : pour toutes les conversations locales (une seule carte graphique)."""
        if g.mode is None:
            raise HTTPException(503, "changement de modèle indisponible")
        ident = str(d.get("id", ""))
        try:
            g.mode.basculer(f"modele:{ident}", orch, qui=f"utilisateur ({a['nom']})", action=ia().action_changer(ident))
        except ValueError as e:
            raise HTTPException(409, str(e)) from e
        return {"ok": True}

    @app.get("/api/ia/hf/chercher")
    def ia_hf_chercher(q: str, a=Depends(appareil)):
        try:
            return {"depots": ia().chercher_hf(q[:100])}
        except httpx.HTTPError as e:
            raise HTTPException(502, "Hugging Face ne répond pas") from e

    @app.get("/api/ia/hf/fichiers")
    def ia_hf_fichiers(depot: str, a=Depends(appareil)):
        try:
            return {"fichiers": ia().fichiers_hf(depot)}
        except httpx.HTTPError as e:
            raise HTTPException(502, "Hugging Face ne répond pas") from e

    @app.post("/api/ia/hf/telecharger")
    def ia_hf_telecharger(d: dict = Body(...), a=Depends(appareil)):
        try:
            ident = ia().telecharger(str(d.get("depot", "")), str(d.get("fichier", "")), utiliser=bool(d.get("utiliser")))
        except httpx.HTTPError as e:
            raise HTTPException(502, "Hugging Face ne répond pas") from e
        g.base.auditer("utilisateur", "", "modele_telecharge", json.dumps({"depot": d.get("depot"), "fichier": d.get("fichier")}),
                       "lancé", None)
        return {"id": ident}

    @app.delete("/api/ia/telechargements/{ident}")
    def ia_annuler(ident: str, a=Depends(appareil)):
        ia().annuler(ident)
        return {"ok": True}

    @app.post("/api/ia/telechargements/{ident}/reprendre")
    def ia_reprendre(ident: str, a=Depends(appareil)):
        return {"id": ia().relancer(ident)}

    @app.post("/api/ia/importer")
    async def ia_importer(request: Request, nom: str, a=Depends(appareil)):
        """Un fichier .gguf envoyé tel quel (corps brut), écrit au fil de l'eau dans le dossier des modèles."""
        cible = ia().destination_import(nom)
        partiel = cible.with_name(cible.name + ".part")
        try:
            with open(partiel, "wb") as sortie:
                async for bloc in request.stream():
                    sortie.write(bloc)
            if partiel.stat().st_size < 1_000_000:
                raise ValueError("fichier trop petit pour être un modèle")
            with open(partiel, "rb") as f:
                if f.read(4) != b"GGUF":
                    raise ValueError("ce fichier n'est pas un modèle .gguf")
            partiel.rename(cible)
        except BaseException:
            partiel.unlink(missing_ok=True)
            if not any(cible.parent.iterdir()):
                cible.parent.rmdir()
            raise
        g.base.auditer("utilisateur", "", "modele_importe", json.dumps({"nom": cible.name}), "fait", None)
        return {"ok": True}

    @app.get("/api/ia/externes/{f}/modeles")
    def ia_ext_modeles(f: str, a=Depends(appareil)):
        try:
            return {"modeles": ia().modeles_externes(f)}
        except ErreurIA as e:
            raise HTTPException(400, str(e)) from e
        except httpx.HTTPError as e:
            raise HTTPException(502, f"{FOURNISSEURS[f]['nom']} ne répond pas") from e

    @app.post("/api/ia/externes/{f}/cle")
    def ia_ext_cle(f: str, d: dict = Body(...), a=Depends(appareil)):
        """La clé est vérifiée auprès du fournisseur puis rangée dans le trousseau ; elle n'est jamais renvoyée."""
        try:
            etat = ia().enregistrer_cle(f, str(d.get("cle", "")))
        except ErreurIA as e:
            raise HTTPException(400, str(e)) from e
        except httpx.HTTPError as e:
            raise HTTPException(502, f"{FOURNISSEURS[f]['nom']} ne répond pas : clé non vérifiée") from e
        g.base.auditer("utilisateur", "", "cle_ia", json.dumps({"ia": f}), "ajoutée", None)
        if not ia().defaut() and etat["pret"] and ia().rien_ici() and not etat_ia.repond():
            ia().regler_defaut(f"api:{f}")               # aucune IA sur ce PC : c'est elle qui répond partout
        return etat

    @app.delete("/api/ia/externes/{f}/cle")
    def ia_ext_retirer(f: str, a=Depends(appareil)):
        ia().retirer_cle(f)
        g.base.auditer("utilisateur", "", "cle_ia", json.dumps({"ia": f}), "retirée", None)
        return ia().etat_externe(f)

    @app.post("/api/ia/externes/{f}")
    def ia_ext_regler(f: str, d: dict = Body(...), a=Depends(appareil)):
        etat = ia().regler_externe(f, modele=d.get("modele"), max_par_jour=d.get("max_par_jour"), prix=d.get("prix"))
        g.base.auditer("utilisateur", "", "reglage_ia", json.dumps({"ia": f, **d}), "réglé", None)
        return etat

    # --- applications de ce PC (Forge) : parler à un agent depuis leur propre interface ------------

    def appli(request: Request) -> str:
        """Une application de ce PC, reconnue par son jeton (en-tête X-Guilde-Jeton), seulement depuis 127.0.0.1."""
        if request.client is None or request.client.host not in ("127.0.0.1", "::1", "testclient"):
            raise HTTPException(403, "accès réservé aux applications de ce PC")
        nom = applications.application(g.base, request.headers.get("x-guilde-jeton"))
        if nom is None:
            raise HTTPException(401, "jeton d'application inconnu")
        return nom

    def agents_de(nom: str) -> list[str]:
        """Les agents branchés au serveur d'outils de l'application (outils-mcp.yaml) : eux seuls y sont joignables."""
        branches = ((g.outils.mcp.config() if g.outils.mcp else {}).get(nom) or {}).get("agents") or []
        return [x for x in branches if x in g.equipe.agents()]

    def agent_de(nom: str, agent: str) -> str:
        """On discute avec tout agent de l'équipe depuis l'application ; seuls les branchés ont ses outils."""
        if agent not in g.equipe.agents():
            raise HTTPException(403, f"{agent} n'est pas un agent de l'équipe")
        return agent

    @app.get("/api/externe/agents")
    def externe_agents(nom=Depends(appli)):
        branches = set(agents_de(nom))
        return {"agents": [{"id": x, "nom": g.equipe.nom(f"agent:{x}"),
                            "local": not (g.claude and g.claude.modele(f"prive:{x}") != "local"),
                            "specialite": g.equipe.carte(x).get("specialite", ""), "outils_forge": x in branches}
                           for x in g.equipe.agents()]}

    @app.post("/api/externe/messages")
    def externe_message(d: dict = Body(...), nom=Depends(appli)):
        """Un message de l'utilisateur écrit depuis l'application : il arrive dans la conversation privée de l'agent."""
        agent = agent_de(nom, str(d.get("agent", "")))
        texte = str(d.get("texte", "")).strip()
        if not texte:
            raise ValueError("message vide")
        contexte = " ".join(str(d.get("contexte") or "").split())[:300]
        fil = f"prive:{agent}"
        jid = g.equipe.publier(fil, "utilisateur", texte + (f"\n[{nom.capitalize()}] {contexte}" if contexte else ""),
                               meta={"via": nom})
        g.base.marquer_lu("utilisateur", fil, jid or 0)
        return {"ok": True, "id": jid}

    @app.get("/api/externe/reponse")
    def externe_reponse(agent: str, apres: int = 0, nom=Depends(appli)):
        """Ce qui est arrivé dans la conversation depuis le message `apres`, et si l'agent travaille encore."""
        agent = agent_de(nom, agent)
        fil = f"prive:{agent}"
        lignes = g.base.tous("SELECT id, auteur, texte, cree_le FROM journal WHERE fil=? AND id>? AND type='message' "
                             "AND auteur<>'utilisateur' ORDER BY id", (fil, apres))
        occupe = bool(g.base.un("SELECT 1 FROM file WHERE agent=? AND fil=? AND etat IN ('attente','en_cours') "
                                "AND type IN ('message','tour')", (agent, fil)))
        cartes = [{"id": v["id"], "outil": v["outil"], "resume": resume_traduit(v["resume"]),
                   # Un achat demande l'empreinte de l'utilisateur : il ne se valide que dans Guilde.
                   "dans_guilde": (g.validations.details(v["id"]) or {}).get("genre") == "achat"}
                  for v in g.base.tous("SELECT id, outil, resume FROM validations WHERE agent=? AND etat='attente' ORDER BY id",
                                       (agent,))]
        return {"messages": [dict(r) for r in lignes], "occupe": occupe, "validations": len(cartes), "cartes": cartes}

    @app.post("/api/externe/arreter")
    def externe_arreter(d: dict = Body(...), nom=Depends(appli)):
        """Le bouton Arrêter de l'application : l'agent arrête ce qu'il fait dans cette conversation (rien ne reprend)."""
        agent = agent_de(nom, str(d.get("agent", "")))
        fil = f"prive:{agent}"
        g.base.x("UPDATE file SET etat='annule', maj_le=? WHERE fil=? AND etat='attente' AND type IN ('message','tour')",
                 (maintenant(), fil))
        if g.base.un("SELECT 1 FROM file WHERE fil=? AND etat='en_cours'", (fil,)):
            g.base.ecrire_etat(f"interrompre:{fil}", maintenant())     # l'orchestrateur coupe et clôt le tour
        else:
            g.moteur.clore_interrompu(agent, fil)
        return {"ok": True}

    @app.post("/api/externe/impression-finie")
    def externe_impression_finie(d: dict = Body(...), nom=Depends(appli)):
        """Forge a vu l'impression d'un projet se terminer : les cartes de retour apparaissent (ici et dans Forge)."""
        from ..retours import DEFAUTS, VERDICTS
        branches = set(agents_de(nom))
        retours = [r for r in g.retours.imprime(str(d.get("projet", "")), str(d.get("nom", ""))) if r["agent"] in branches]
        return {"retours": [{**r, "agent_nom": g.equipe.nom(f"agent:{r['agent']}")} for r in retours],
                "verdicts": VERDICTS, "defauts": DEFAUTS}

    @app.post("/api/externe/retours/{n}")
    def externe_retour(n: int, d: dict = Body(...), nom=Depends(appli)):
        r = g.base.un("SELECT agent FROM retours_impression WHERE id=?", (n,))
        if r is None or r["agent"] not in agents_de(nom):
            raise HTTPException(404, "retour introuvable")
        try:
            return g.retours.repondre(n, str(d.get("verdict", "")), d.get("defauts") or [], str(d.get("note") or ""),
                                      bool(d.get("garder_modele")), str(d.get("titre") or ""))
        except KeyError as e:
            raise HTTPException(404, str(e)) from e
        except ValueError as e:
            raise HTTPException(400, str(e)) from e

    @app.post("/api/externe/validations/{n}")
    def externe_decider(n: int, d: dict = Body(...), nom=Depends(appli)):
        """L'utilisateur décide d'une carte depuis l'application (bouton Appliquer / Ignorer), sauf un achat."""
        agent = agent_de(nom, str(d.get("agent", "")))
        v = g.base.un("SELECT agent, etat FROM validations WHERE id=?", (n,))
        if v is None or v["agent"] != agent:
            raise HTTPException(404, f"carte V-{n} introuvable pour {agent}")
        if (g.validations.details(n) or {}).get("genre") == "achat":
            raise HTTPException(403, f"un achat se valide dans {PRODUIT} (empreinte)")
        decision = str(d.get("decision"))
        if decision not in ("confirmer", "refuser"):
            raise HTTPException(400, "décision : confirmer ou refuser")
        return g.decider(n, decision)

    @app.get("/api/fils/{fil}/fil-rouge")
    def fil_rouge(fil: str, a=Depends(appareil)):
        fr = g.fils.fil_rouge(g.fils.obtenir(fil))
        return {"rendu": fr.rendu(), "fil_rouge": asdict(fr)}

    @app.post("/api/salons")
    def creer_salon(d: dict = Body(...), a=Depends(appareil)):
        membres = [m for m in d.get("membres") or [] if m]
        for m in membres:
            g.moteur.agent(m)
        f = g.fils.creer_salon(str(d.get("nom", "")).strip(), membres, d.get("animateur") or None,
                               d.get("projet") or None)
        return {"id": f.id}

    # --- tâches, validations, règles, audit ------------------------------------------

    @app.get("/api/taches")
    def taches(toutes: int = 0, a=Depends(appareil)):
        cond = "" if toutes else f"WHERE statut IN ({','.join(repr(s) for s in STATUTS_OUVERTS)}, 'bloquee')"
        lignes = [dict(t) for t in g.base.tous(f"SELECT * FROM taches {cond} ORDER BY id DESC LIMIT 200")]
        for t in lignes:
            t["nom_responsable"] = g.equipe.nom_qui(t["responsable"])
            t["nom_demandeur"] = g.equipe.nom_qui(t["demandeur"])
        return {"taches": lignes}

    @app.get("/api/taches/{n}")
    def tache(n: int, a=Depends(appareil)):
        t = g.equipe.tache(n)
        if t is None:
            raise KeyError(f"T-{n} introuvable")
        hist = g.equipe.historique(n)
        for h in hist:
            h["nom"] = g.equipe.nom_qui(h["qui"])
            if h["evenement"] == "passation":
                h["texte"] = g.equipe.texte_passation(h["details"])
        return {"tache": {**t, "nom_responsable": g.equipe.nom_qui(t["responsable"]),
                          "nom_demandeur": g.equipe.nom_qui(t["demandeur"])}, "historique": hist}

    @app.post("/api/taches")
    def creer_tache(d: dict = Body(...), a=Depends(appareil)):
        pour, fil = str(d.get("pour", "")), str(d.get("fil") or "")
        if fil:      # confiée depuis l'établi d'un projet : elle naît dans son salon, et n'en sort pas
            f = g.fils.obtenir(fil)
            if f.type != "salon" or pour not in f.membres:
                raise ValueError("cet agent ne fait pas partie de ce salon")
        n = g.equipe.creer_tache(str(d.get("titre", "")), str(d.get("demande") or d.get("titre", "")), pour, "utilisateur",
                                 fil or f"prive:{pour}", criteres=str(d.get("criteres", "")),
                                 importance=str(d.get("importance") or "normale"))
        return {"tache": n}

    @app.post("/api/taches/{n}/relancer")
    def relancer(n: int, d: dict = Body(default={}), a=Depends(appareil)):
        g.equipe.relancer(n, str(d.get("consigne", "")))
        return {"ok": True}

    @app.post("/api/taches/{n}/annuler")
    def annuler(n: int, a=Depends(appareil)):
        g.equipe.annuler(n)
        return {"ok": True}

    @app.get("/api/validations")
    def validations(a=Depends(appareil)):
        out = []
        for v in g.validations.en_attente():
            d = {**v, "resume": resume_traduit(v["resume"]), "arguments": json.loads(v["arguments"]), "nom": g.equipe.nom("agent:" + v["agent"]),
                 "details": g.validations.details(v["id"])}
            if v["outil"] == "mail_envoyer" and g.outils.comptes:
                siens = g.outils.comptes.comptes_pour(v["agent"])          # sans nom : la seule boîte de l'agent
                nom = d["arguments"].get("compte") or (siens[0] if len(siens) == 1 else "gmail")
                d["de"] = (g.outils.comptes.config().get(str(nom)) or {}).get("adresse", "")
            if v["outil"] == "nav_envoyer_message" and g.outils.navigateur:
                p = g.outils.navigateur
                o = int(d["arguments"].get("onglet") or 0)
                d["site"] = (p._pages.get(o) or {}).get("url", "")
                d["bouton"] = (p.libelle(o, int(d["arguments"].get("bouton") or 0)) or ("", ""))[1]
            if v["outil"] == "reviser_outils":
                from guilde.outils import SOCLE
                a = d["arguments"]
                apres = [x for x in g.outils.noms_outils(v["agent"]) if x not in (a.get("retirer") or {})]
                apres += [x for x in (a.get("ajouter") or {}) if x not in apres]
                d["liste_outils"] = {"nombre": len(apres), "socle": [x for x in apres if x in SOCLE],
                                     "autres": [x for x in apres if x not in SOCLE and x not in (a.get("ajouter") or {})],
                                     "retires": a.get("retirer") or {}, "ajoutes": a.get("ajouter") or {}}
            if v["outil"] == "forge_installer":
                try:
                    if projet := d["arguments"].get("projet"):
                        d["equipe"] = g.outils.carte_equipe(str(projet), str(d["arguments"].get("resume") or ""))
                    else:
                        d["avant_apres"] = g.outils.forgeron.comparer(str(d["arguments"].get("agent")))
                except (ValueError, OSError) as e:
                    d["avant_apres"] = {"erreur": str(e)}
            out.append(d)
        return {"validations": out}

    @app.post("/api/validations/{n}")
    def decider(n: int, d: dict = Body(...), a=Depends(appareil)):
        details = g.validations.details(n) or {}
        if details.get("genre") == "achat" and d.get("decision") != "refuser":
            empreinte_exigee(a)       # payer engage de l'argent : redemandée, même si Guilde est déverrouillé
        t = g.outils.telephone
        if details.get("genre") == "telephone_secret" and t is not None and d.get("decision") == "confirmer":
            # Le mot de passe va droit au téléphone (injecter_secret) puis est oublié : ni base, ni journal, ni agent.
            # Sans mot de passe : « Déjà fait », l'utilisateur l'a tapé lui-même.
            with t.verrou:
                t.secret = str(d.pop("secret", "") or "") or None
                try:
                    return g.decider(n, "confirmer")
                finally:
                    t.secret = None
        r = g.decider(n, str(d.get("decision")), d.get("arguments") or None)
        return r

    def _tel() -> Telephone:
        if g.outils.telephone is None:
            g.outils.telephone = Telephone(g.cfg.donnees, base=g.base)
        return g.outils.telephone

    def _etat_tel(t: Telephone) -> dict:
        return t.etat_public(
            latence_ms=dernier_diag_tel.get("latence_ms"),
            diagnostic=dernier_diag_tel.get("diagnostic"),
        )

    def _emettre_etat_tel(t: Telephone) -> dict:
        etat = t.signaler_etat(
            latence_ms=dernier_diag_tel.get("latence_ms"),
            diagnostic=dernier_diag_tel.get("diagnostic"),
        )
        bus.emettre({"type": "telephone.etat", **etat})
        return etat

    @app.get("/api/telephone/etat")
    def telephone_etat(a=Depends(appareil)):
        """État public du téléphone Android (Réglages > Téléphone). Ne renvoie jamais le jeton."""
        return _etat_tel(_tel())

    @app.post("/api/telephone/appairage/demarrer")
    def telephone_appairage_demarrer(d: dict = Body(default={}), a=Depends(appareil)):
        """Démarre une session d'appairage (5 min) : QR d'installation APK, QR d'appairage et code 6 caractères."""
        t = _tel()
        reseau = str(d.get("reseau") or t.reseau_config() or "wifi").strip().lower()
        if reseau not in RESEAUX_MODES:
            reseau = "wifi"
        preter_wifi()
        url_pc = url_pc_pour_telephone(port_serveur, reseau=reseau, url_publique=url_publique)
        apk = trouver_apk(g.cfg.donnees)
        url_apk = f"{url_pc}/api/telephone/apk" if apk is not None else ""       # pas encore publiée : le dire, plutôt qu'un lien mort
        return appairage_tel.demarrer(url_pc=url_pc, url_apk=url_apk, reseau=reseau)

    @app.post("/api/telephone/appairage/confirmer")
    def telephone_appairage_confirmer(d: dict = Body(...)):
        """Appelé par l'appli Android après scan du QR ou saisie du code 6 caractères (protégé par code temporaire)."""
        session_app = appairage_tel.verifier(
            code=str(d.get("code") or ""),
            jeton_appairage=str(d.get("jeton_appairage") or ""),
        )
        url_tel = str(d.get("url_telephone") or "").strip()
        jeton_tel = str(d.get("jeton_telephone") or "").strip()
        modele = str(d.get("modele") or "").strip()[:80]
        reseau = str(d.get("reseau") or session_app["reseau"] or "wifi").strip().lower()
        if reseau not in RESEAUX_MODES:
            reseau = "wifi"
        if not url_tel or not jeton_tel:
            raise ValueError("url_telephone et jeton_telephone sont requis")
        ok, latence_ms, infos = verifier_telephone_http(url_tel, jeton_tel, reseau=reseau, delai=5.0)
        if not ok:
            return JSONResponse(
                {"ok": False, "erreur": infos.get("message_fr") or i18n.t("api.err.telephone_injoignable", g.reglages.langue()), "diagnostic": infos},
                status_code=400,
            )
        appairage_tel.consommer()
        t = _tel()
        modele_final = modele or str(infos.get("modele") or "").strip()[:80]
        t.enregistrer_appli(url_tel, jeton_tel, modele=modele_final, reseau=reseau)
        dernier_diag_tel.clear()
        if latence_ms is not None:
            dernier_diag_tel["latence_ms"] = latence_ms
        _emettre_etat_tel(t)
        g.base.auditer("utilisateur", "", "telephone_appairage", "{}", f"associé ({reseau})", None)
        return {"ok": True}

    @app.get("/api/telephone/apk")
    def telephone_apk():
        """Sert l'APK pré-compilé de Flamou Téléphone s'il est disponible sur ce PC."""
        apk = trouver_apk(g.cfg.donnees)
        if apk is None:
            raise HTTPException(404, "APK Flamou Téléphone introuvable sur ce PC")
        return FileResponse(apk, media_type="application/vnd.android.package-archive", filename="flamou-telephone.apk")

    @app.post("/api/telephone/tester")
    def telephone_tester(a=Depends(appareil)):
        """Teste la connexion vers le téléphone et renvoie un diagnostic structuré en français."""
        t = _tel()
        rep = tester_telephone(t)
        dernier_diag_tel.clear()
        if rep.get("latence_ms") is not None:
            dernier_diag_tel["latence_ms"] = rep["latence_ms"]
        if not rep.get("ok"):
            dernier_diag_tel["diagnostic"] = {
                k: rep[k] for k in ("erreur_code", "message_fr", "conseil_fr") if k in rep
            }
        _emettre_etat_tel(t)
        return rep

    @app.post("/api/telephone/dissocier")
    def telephone_dissocier(a=Depends(appareil)):
        """Supprime la configuration d'appairage du téléphone, ferme la session et notifie l'interface."""
        t = _tel()
        dissocie = t.dissocier_appli()
        dernier_diag_tel.clear()
        _emettre_etat_tel(t)
        g.base.auditer("utilisateur", "", "telephone_dissocier", "{}", "dissocié" if dissocie else "aucun téléphone", None)
        return {"ok": True, "dissocie": dissocie}

    @app.post("/api/telephone/arreter")
    def telephone_arreter(a=Depends(appareil)):
        """Coupe immédiatement la session téléphone active (PC + téléphone) et émet telephone.etat."""
        t = _tel()
        arrete = bool(t.session.fermer("arret", "stop"))
        _emettre_etat_tel(t)
        g.base.auditer("utilisateur", "", "telephone_arreter", "{}", "session arrêtée" if arrete else "aucune session", None)
        return {"ok": True, "arrete": arrete}

    @app.post("/api/telephone/tailscale")
    def telephone_tailscale(d: dict = Body(default={}), a=Depends(appareil)):
        """Lit ou active/désactive le mode distance (Tailscale) pour le téléphone."""
        t = _tel()
        actif = d.get("actif") if isinstance(d, dict) and "actif" in d else None
        if actif is not None and not isinstance(actif, bool):
            raise ValueError("actif doit être un booléen")
        rep = etat_tailscale(t, actif=actif)
        if actif is not None:
            _emettre_etat_tel(t)
        return rep

    @app.post("/api/telephone/stop")
    def telephone_stop(a=Depends(appareil)):
        """Le bouton Stop : la session téléphone se ferme tout de suite (événement telephone_session, etat arret)."""
        t = g.outils.telephone
        arrete = bool(t and t.session.fermer("arret", "stop"))
        if t is not None:
            _emettre_etat_tel(t)
        g.base.auditer("utilisateur", "", "telephone_stop", "{}", "session arrêtée" if arrete else "aucune session", None)
        return {"arrete": arrete}

    # --- demandes de fusion (PR) des agents ----------------------------------------------

    @app.get("/api/pr")
    def prs(a=Depends(appareil)):
        return {"projets": [{**x, "prs": [{**p, "nom": g.equipe.nom("agent:" + p["agent"]) if p["agent"] else "",
                                           "relecture": g.equipe.relecture(p["agent"], p["branche"], x["projet"], p["numero"])}
                                          for p in x["prs"]]} for x in g.outils.demandes.lister()]}

    @app.post("/api/pr/{projet}/{numero}")
    def decider_pr(projet: str, numero: int, d: dict = Body(...), a=Depends(appareil)):
        decision = d.get("decision")
        if decision not in ("fusionner", "refuser"):
            raise ValueError("decision : fusionner ou refuser")
        try:
            r = (g.outils.demandes.fusionner(projet, numero, str(d.get("sha") or "")) if decision == "fusionner"
                 else g.outils.demandes.refuser(projet, numero))
        except httpx.HTTPError as e:
            raise ValueError(f"GitHub injoignable ({type(e).__name__}) : vérifie la PR {numero} avant de réessayer")
        g.base.auditer("utilisateur", "", "pr_" + decision, json.dumps({"projet": projet, "numero": numero, "sha": d.get("sha")}),
                       r["resultat"], None)
        return r

    # --- routines et activité ---------------------------------------------------------

    @app.get("/api/routines")
    def routines(a=Depends(appareil)):
        return {"routines": g.routines.lister(), "agents": g.equipe.agents(),
                "salons": [{"nom": f.nom, "membres": f.membres, "animateur": f.animateur}
                           for f in g.fils.lister("salon")]}

    @app.post("/api/routines/{nom}")
    def routine_enregistrer(nom: str, d: dict = Body(...), a=Depends(appareil)):
        champs = ("agent", "salon", "genre", "quand", "evenement", "consigne", "actif")
        r = {k: d.get(k) for k in champs if k in d}
        if r.get("quand"):
            r["quand"] = mod_routines.en_francais(r["quand"])       # « every day 07:30 » : l'interface anglaise montre et accepte ces mots-là
        g.routines.enregistrer(nom, r)
        g.depot.enregistrer(f"utilisateur : routine {nom}")
        return {"ok": True}

    @app.post("/api/routines/{nom}/actif")
    def routine_actif(nom: str, d: dict = Body(...), a=Depends(appareil)):
        g.routines.regler(nom, actif=bool(d.get("actif")))
        g.depot.enregistrer(f"utilisateur : routine {nom} {'reprise' if d.get('actif') else 'en pause'}")
        return {"ok": True}

    @app.post("/api/routines/{nom}/lancer")
    def routine_lancer(nom: str, d: dict = Body(default={}), a=Depends(appareil)):
        g.routines.declencher(nom, str(d.get("evenement") or "") or None)
        return {"ok": True}

    @app.delete("/api/routines/{nom}")
    def routine_retirer(nom: str, a=Depends(appareil)):
        g.routines.enregistrer(nom, None)
        g.depot.enregistrer(f"utilisateur : routine {nom} retirée")
        return {"ok": True}

    @app.get("/api/activite")
    def activite(a=Depends(appareil)):
        taches = [dict(t) for t in g.base.tous(
            "SELECT id, titre, statut, responsable, maj_le FROM taches WHERE statut IN ('a_faire','en_cours','relecture','bloquee') "
            "ORDER BY maj_le DESC")]
        recents = [dict(r) for r in g.base.tous(
            "SELECT * FROM routines_execs WHERE resultat IN ('signale','echec') ORDER BY id DESC LIMIT 15")]
        finies = [dict(t) for t in g.base.tous(
            "SELECT id, titre, responsable, maj_le FROM taches WHERE statut='terminee' ORDER BY maj_le DESC LIMIT 10")]
        resp = [r for r in g.routines.lister() if r["genre"] == "responsabilite"]
        hier = (datetime.now(FUSEAU) - timedelta(days=1)).isoformat(timespec="seconds")
        silences = g.base.un("SELECT COUNT(*) AS n FROM routines_execs WHERE resultat='rien' AND fin > ?", (hier,))["n"]
        return {"taches": taches, "recents": recents, "finies": finies, "responsabilites": resp, "silences": silences}

    # --- écran en direct : voir l'onglet où travaille un agent, reprendre la main ----------

    def travail_de(agent: str) -> dict | None:
        """Sur quoi l'agent travaille : le fil de son tour en cours ou en attente, sinon sa tâche ouverte."""
        r = g.base.un("SELECT fil FROM file WHERE agent=? AND etat IN ('en_cours','attente') AND fil IS NOT NULL "
                      "AND type IN ('message','tour','routine') ORDER BY etat='en_cours' DESC, priorite, id LIMIT 1", (agent,))
        fil = r["fil"] if r else None
        if fil is None:
            t = g.base.un("SELECT id FROM taches WHERE responsable=? AND statut IN ('en_cours','a_faire') "
                          "ORDER BY maj_le DESC LIMIT 1", (agent,))
            fil = f"tache:{t['id']}" if t else None
        if fil is None:
            return None
        if fil.startswith("tache:"):
            t = g.equipe.tache(int(fil.split(":")[1]))
            if t:
                return {"fil": fil, "tache": t["id"], "titre": t["titre"], "statut": t["statut"]}
        try:
            return {"fil": fil, "titre": g.equipe.fils.obtenir(fil).nom}
        except KeyError:
            return {"fil": fil, "titre": fil}

    @app.get("/api/direct")
    def direct_onglets(a=Depends(appareil)):
        """Qui travaille, sur quoi, et dans quels onglets : pour suivre et aider un agent plutôt qu'un autre."""
        p = g.outils.navigateur
        onglets = p.onglets_agents() if p.connecte else []
        etats = etats_agents(g)
        agents = []
        for x in g.equipe.agents():
            siens = [o for o in onglets if o.get("agent") == x]
            if not siens and etats[x] not in ("reflechit", "en_file", "attend", "pause"):
                continue
            agents.append({"id": x, "etat": etats[x], "travail": travail_de(x), "onglets": siens,
                           "action": siens[0].get("action") if siens else None,
                           "quand": siens[0].get("quand") if siens else None})
        ordre = {"reflechit": 0, "pause": 1, "attend": 2, "en_file": 3}
        agents.sort(key=lambda x: (ordre.get(x["etat"], 4), -(x["quand"] or 0)))
        return {"connecte": p.connecte, "au_travail": next((x["id"] for x in agents if x["etat"] == "reflechit"), None),
                "agents": agents, "libres": [o for o in onglets if not o.get("agent")],
                "pauses": [x for x in g.equipe.agents() if g.equipe.etat_agent(x) == "pause"],
                "ecran": flux_ecran.disponibilite()}

    @app.post("/api/direct/aider")
    def direct_aider(d: dict = Body(...), a=Depends(appareil)):
        """Un mot de l'utilisateur à un agent, là où il travaille (sa tâche, sinon sa conversation privée)."""
        agent, texte = d.get("agent", ""), (d.get("texte") or "").strip()
        if agent not in g.equipe.agents() or not texte:
            raise ValueError("agent ou message manquant")
        t = travail_de(agent)
        fil = t["fil"] if t and (t["fil"].startswith("tache:") or t["fil"] == f"prive:{agent}") else f"prive:{agent}"
        if fil.startswith("tache:") and g.equipe.tache(int(fil.split(":")[1]))["statut"] not in ("a_faire", "en_cours", "relecture"):
            fil = f"prive:{agent}"
        if est_ordre_arret(texte) and _interrompre_fil(fil):
            g.equipe.publier(fil, "utilisateur", texte, cibles=[])
            g.equipe.publier(fil, "guilde", "Arrêté.", cibles=[])
            return {"ok": True, "fil": fil, "arrete": True, "reponse": "Arrêté.", "pause": g.equipe.etat_agent(agent) == "pause"}
        g.equipe.publier(fil, "utilisateur", texte)
        return {"ok": True, "fil": fil, "pause": g.equipe.etat_agent(agent) == "pause"}

    @app.get("/api/direct/ecran/image")
    async def direct_ecran_image(largeur: int = 900, a=Depends(appareil)):
        try:
            image = await asyncio.to_thread(flux_ecran.image, largeur)
        except (ValueError, OSError) as e:
            raise HTTPException(503, detail=str(e))
        return Response(image, media_type="image/jpeg", headers={"Cache-Control": "no-store"})

    @app.get("/api/direct/ecran/flux")
    async def direct_ecran_flux(request: Request, largeur: int = 1000, fps: float = 10.0, a=Depends(appareil)):
        try:
            client, premiere = await asyncio.to_thread(flux_ecran.ouvrir_flux, largeur)
        except (ValueError, OSError) as e:
            raise HTTPException(503, detail=str(e))
        return StreamingResponse(
            flux_ecran.flux(request, largeur=largeur, fps=fps, premiere_image=premiere, client=client),
            media_type="multipart/x-mixed-replace; boundary=image",
            headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
            background=BackgroundTask(client.fermer),
        )

    @app.get("/api/direct/{onglet}/image")
    def direct_image(onglet: int, largeur: int = 900, a=Depends(appareil)):
        try:
            image = g.outils.navigateur.image(onglet, max(300, min(largeur, 1600)))
        except ValueError as e:
            print(f"{PRODUIT} : capture de l'onglet {onglet} impossible ({e})", flush=True)
            raise
        return Response(image, media_type="image/jpeg", headers={"Cache-Control": "no-store"})

    @app.get("/api/direct/{onglet}/flux")
    async def direct_flux(onglet: int, largeur: int = 1000, a=Depends(appareil)):
        p = g.outils.navigateur
        if not p.connecte:
            raise ValueError(f"Chrome n'est pas relié à {PRODUIT}")
        return StreamingResponse(p.flux(onglet, max(300, min(largeur, 1600))),
                                 media_type="multipart/x-mixed-replace; boundary=image",
                                 headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})

    @app.post("/api/direct/{onglet}/main")
    def direct_main(onglet: int, d: dict = Body(...), a=Depends(appareil)):
        p = g.outils.navigateur
        agent = d.get("agent") or (p.activite.get(onglet) or {}).get("agent")
        if d.get("prendre"):
            if agent:
                g.equipe.regler_etat(agent, "pause")
            if onglet:                                   # 0 : l'agent travaille sans onglet
                p.demander("montrer", onglet=onglet)
            g.base.auditer("utilisateur", "", "navigateur", json.dumps({"onglet": onglet, "agent": agent}), "L'utilisateur reprend la main", None)
        elif agent:
            g.equipe.regler_etat(agent, "actif")
            g.base.auditer("utilisateur", "", "navigateur", json.dumps({"onglet": onglet, "agent": agent}), "L'utilisateur rend la main", None)
        return {"ok": True, "agent": agent}

    # --- voix : dictée et lecture à voix haute (modèles annexes) ------------------

    @app.get("/api/voix")
    def voix_etat(a=Depends(appareil)):
        dispo = g.outils.annexes.disponibles()
        return {**dispo, "dictee_direct": dispo["transcription"]}

    @app.get("/api/voix/omnivoice")
    def omnivoice_etat(a=Depends(appareil)):
        """La voix locale OmniVoice : réglages et état. Son installation est à lire dans /api/installations/omnivoice."""
        return {**g.outils.voix.etat(), "installation": g.outils.installations.etat("omnivoice")}

    @app.post("/api/voix/omnivoice")
    def omnivoice_regler(d: dict = Body(...), a=Depends(appareil)):
        """Active ou règle la voix : {"actif": bool, "quant": "auto"|"Q4_K_M"|"Q8_0", "inactivite_s": 30..3600, "langue", "voix"}."""
        etat = g.outils.voix.regler(**{k: d.get(k) for k in ("actif", "quant", "inactivite_s", "langue", "voix") if k in d})
        g.base.auditer("utilisateur", "", "voix", json.dumps({k: d[k] for k in d if k != "voix"}, ensure_ascii=False), "réglée", None)
        return etat

    @app.get("/api/sens")
    def sens_etat(a=Depends(appareil)):
        """La dictée et la recherche par le sens locales : réglages et état. L'installation est dans /api/installations/{dictee|embeddings}."""
        return {n: {**o.etat(), "installation": g.outils.installations.etat(o.ident)}
                for n, o in (("dictee", g.outils.dictee), ("embeddings", g.outils.embeddings_locaux))}

    @app.post("/api/sens/{nom}")
    def sens_regler(nom: str, d: dict = Body(...), a=Depends(appareil)):
        """Règle l'un des deux : {"actif": bool, "inactivite_s": 30..3600} ; la dictée : aussi "langue", "vocabulaire" ; les embeddings : "instruction"."""
        o = {"dictee": g.outils.dictee, "embeddings": g.outils.embeddings_locaux}.get(nom)
        if o is None:
            raise HTTPException(404, "inconnu : dictee ou embeddings")
        reglages = {k: v for k, v in d.items() if k in o.defauts()}
        etat = o.regler(**reglages)
        g.base.auditer("utilisateur", "", "sens", json.dumps({"nom": nom, "reglages": list(reglages)}), "réglé", None)
        return etat

    @app.get("/api/telechargements")
    def telechargements_tous(a=Depends(appareil)):
        """Tout ce qui se télécharge, en une liste : modèles de conversation (type « modele », comme dans /api/ia) et outils
        installés par le moteur d'installation (type « outil »). Chaque ligne dit comment l'annuler et la reprendre."""
        modeles = [{**{k: v for k, v in t.items() if k != "dossier"}, "type": "modele",
                    "annuler": {"methode": "DELETE", "url": f"/api/ia/telechargements/{t['id']}"},
                    "reprendre": {"methode": "POST", "url": f"/api/ia/telechargements/{t['id']}/reprendre"}}
                   for t in ia().telechargements.values()]
        outils = [{**t, "type": "outil", "annuler": {"methode": "POST", "url": f"/api/installations/{t['id']}/annuler"},
                   "reprendre": {"methode": "POST", "url": f"/api/installations/{t['id']}/reprendre"}}
                  for t in g.outils.installations.suivis()]
        return {"telechargements": modeles + outils}

    @app.post("/api/voix/transcrire")
    async def voix_transcrire(request: Request, a=Depends(appareil)):
        audio = await request.body()
        if not audio or len(audio) > 25 * 1024 * 1024:
            raise ValueError("enregistrement vide ou trop long")
        texte = await asyncio.to_thread(g.outils.annexes.transcrire, audio, request.headers.get("content-type", "audio/webm"))
        fil = (request.query_params.get("fil") or "").strip()
        if fil and est_ordre_arret(texte) and _interrompre_fil(fil):
            return {"texte": texte, "arrete": True, "reponse": "Arrêté."}
        return {"texte": texte}

    dictees: set[int] = set()            # dictées en direct ouvertes ; un seul modèle les sert toutes, on en garde peu

    @app.websocket("/api/voix/dictee")
    async def voix_dictee(ws: WebSocket):
        """Dictée en direct, contrat dans docs/DICTEE-DIRECT.md. Le navigateur ne peut pas mettre d'en-tête X-Guilde sur un WebSocket :
        la garde est le cookie d'appairage (SameSite strict), l'origine identique à l'hôte et l'accès réservé à ce PC / Tailscale."""
        hote, origine = ws.headers.get("host", ""), ws.headers.get("origin", "")
        a = acces.verifier(ws.cookies.get(COOKIE))
        if (not pair_permis(ws.client.host if ws.client else "") or not hote_permis(hote)
                or (origine and urlparse(origine).netloc != hote) or a is None or cles.verrouille(a["id"])):
            await ws.close(code=4403)
            return
        await ws.accept()
        annexes = g.outils.annexes
        refus = (("indisponible", "La dictée n'est pas installée ou pas activée.") if not annexes.disponibles()["transcription"]
                 else ("occupe", "Une autre dictée est déjà en cours.") if len(dictees) >= DICTEES_MAX else None)
        if refus:
            await ws.send_json({"type": "erreur", "code": refus[0], "message": refus[1], "texte": ""})
            await ws.close(code=1000)
            return
        session, cle = dictee_direct.Session(lambda wav: annexes.transcrire(wav, "audio/wav")), id(ws)
        dictees.add(cle)
        etat = {"fin": False, "annule": False, "limite": False, "erreur": None}       # ce que le lecteur apprend au travailleur
        reveil = asyncio.Event()
        await asyncio.to_thread(annexes.demarrer_en_fond, "transcription")             # le modèle chauffe pendant que l'utilisateur commence à parler

        async def lire():
            try:
                while True:
                    m = await asyncio.wait_for(ws.receive(), dictee_direct.INACTIF_S)
                    if m["type"] == "websocket.disconnect":
                        etat["annule"] = True
                    elif m.get("bytes") is not None:
                        if len(m["bytes"]) > dictee_direct.MORCEAU_MAX:
                            etat["erreur"] = ("morceau", "Morceau de son trop gros.")
                        else:
                            session.ajouter(m["bytes"])
                            if session.duree() >= dictee_direct.SESSION_MAX_S:
                                etat["fin"] = etat["limite"] = True
                    elif m.get("text") is not None:
                        ordre = (json.loads(m["text"]) if m["text"].startswith("{") else {}).get("type")
                        if ordre == "fin":
                            etat["fin"] = True
                        elif ordre == "annuler":
                            etat["annule"] = True
                    if etat["fin"] or etat["annule"] or etat["erreur"]:
                        return
                    reveil.set()
            except asyncio.TimeoutError:
                etat["erreur"] = ("inactif", "Plus de son reçu depuis un moment : dictée arrêtée.")
            except (WebSocketDisconnect, RuntimeError, ValueError):
                etat["annule"] = True
            finally:
                reveil.set()

        async def travailler():
            n = 0
            while True:
                await reveil.wait()
                reveil.clear()
                if etat["annule"]:
                    return await ws.send_json({"type": "annule"})
                if etat["erreur"]:
                    return await ws.send_json({"type": "erreur", "code": etat["erreur"][0], "message": etat["erreur"][1], "texte": session.texte()})
                if not (etat["fin"] or session.a_faire()):
                    continue
                fin = etat["fin"]
                try:
                    change = await asyncio.to_thread(session.avancer, fin)
                except (ValueError, OSError, httpx.HTTPError) as e:
                    return await ws.send_json({"type": "erreur", "code": "transcription", "message": str(e), "texte": session.texte()})
                if etat["annule"]:                      # annulée pendant le calcul : rien n'est renvoyé
                    return await ws.send_json({"type": "annule"})
                if fin:
                    return await ws.send_json({"type": "final", "texte": session.texte(), "duree_s": round(session.duree(), 1), "limite": etat["limite"]})
                if change:
                    n += 1
                    await ws.send_json({"type": "partiel", "n": n, "stable": session.texte(), "provisoire": session.provisoire,
                                        "duree_s": round(session.duree(), 1), "traite_s": round(session.couvert_s(), 1)})

        lecteur = asyncio.create_task(lire())
        try:
            await ws.send_json({"type": "pret", "format": "pcm16", "taux": dictee_direct.TAUX, "duree_max_s": int(dictee_direct.SESSION_MAX_S)})
            await travailler()
        except (WebSocketDisconnect, RuntimeError):
            pass                                         # le client est parti : plus personne à qui répondre
        finally:
            lecteur.cancel()
            dictees.discard(cle)
        with contextlib.suppress(RuntimeError):
            await ws.close(code=1000)

    @app.get("/api/voix/lire/{n}")
    def voix_lire(n: int, a=Depends(appareil)):
        m = g.base.un("SELECT texte FROM journal WHERE id=?", (n,))
        if m is None:
            raise KeyError("message introuvable")
        texte = re.sub(r"[*_`#>]|\[(.*?)\]\(.*?\)", lambda x: x.group(1) or "", visuels.en_mots(m["texte"], g.reglages.langue()))
        audio, mime = g.outils.annexes.synthese(texte)
        return Response(audio, media_type=mime, headers={"Cache-Control": "private, max-age=3600"})

    @app.post("/api/voix/phrase")
    def voix_phrase(d: dict = Body(...), a=Depends(appareil)):
        """Une phrase dite tout de suite : le mode mains libres lit la réponse pendant qu'elle s'écrit, avant qu'elle soit un message."""
        texte = str(d.get("texte") or "").strip()
        if not texte or len(texte) > 600:
            raise ValueError("une phrase de 600 signes au plus")
        audio, mime = g.outils.annexes.synthese(texte)
        return Response(audio, media_type=mime, headers={"Cache-Control": "no-store"})

    @app.post("/api/voix/reveil")
    def voix_reveil(a=Depends(appareil)):
        """Le mode mains libres commence : la dictée et la voix se chargent maintenant, pas à la première phrase (jusqu'à 20 s à froid)."""
        annexes, dispo = g.outils.annexes, g.outils.annexes.disponibles()
        if not dispo["transcription"]:
            raise ValueError("La dictée n'est pas installée ou pas activée.")
        essais = [lambda: annexes.transcrire(dictee_direct.wav(b"\0" * 2 * dictee_direct.TAUX), "audio/wav")]
        if dispo["synthese"]:
            essais.append(lambda: annexes.synthese("Oui."))
        for essai in essais:
            def go(essai=essai):
                with contextlib.suppress(ValueError, OSError, httpx.HTTPError):       # une vraie phrase dira l'erreur, s'il y en a une
                    essai()
            threading.Thread(target=go, daemon=True).start()
        return {"ok": True}

    # --- import de mémoire (ChatGPT, Claude, texte) ---------------------------------------

    @app.post("/api/import")
    async def import_fichier(request: Request, a=Depends(appareil)):
        nom = re.sub(r"[^A-Za-z0-9._-]", "_", request.headers.get("x-nom-fichier", "import.txt"))[-80:]
        corps = await request.body()
        if not corps or len(corps) > 300 * 1024 * 1024:
            raise ValueError("fichier vide ou trop gros (300 Mo au plus)")
        g.importation.dossier.mkdir(parents=True, exist_ok=True)
        chemin = g.importation.dossier / f"{int(time.time())}-{nom}"
        chemin.write_bytes(corps)
        r = await asyncio.to_thread(g.importation.preparer, chemin)
        if r["travail"]:
            g.equipe.enfiler("importation", None, f"import:{r['import']}", charge={"import": r["import"], "origine": r["origine"]})
        return r

    @app.get("/api/import")
    def import_attente(a=Depends(appareil)):
        return {"propositions": g.importation.en_attente()}

    @app.post("/api/import/decider")
    def import_decider(d: dict = Body(...), a=Depends(appareil)):
        n = g.importation.decider([str(x) for x in d.get("ids") or []], str(d.get("etat")), d.get("textes") or None)
        if d.get("etat") == "validee" and n:
            g.depot.enregistrer(f"utilisateur : {n} souvenir(s) importé(s) validé(s)")
        return {"ok": True, "decides": n}

    # --- compétences (apprises en montrant une manipulation dans Chrome) -------------------

    @app.get("/api/competences")
    def competences_liste(a=Depends(appareil)):
        return {"competences": g.equipe.competences.lister()}

    @app.post("/api/competence-ecrite/relire")
    def competence_relire(d: dict = Body(...), a=Depends(appareil)):
        """Un SKILL.md collé, ou lu sur GitHub : montré en entier avec ses passages à risque. Rien n'est enregistré."""
        lien = str(d.get("lien") or "").strip()
        return competence_texte.relire(competence_texte.telecharger(lien) if lien else str(d.get("texte") or ""), lien)

    @app.post("/api/competence-ecrite/ajouter")
    def competence_ajouter(d: dict = Body(...), a=Depends(appareil)):
        nom = competence_texte.ajouter(g.equipe.competences, d)
        g.base.auditer("utilisateur", "", "competence_ajoutee", json.dumps({"nom": nom, "origine": str(d.get("origine") or "")[:300],
                                                                            "malgre_tout": d.get("malgre_tout") is True}), "relue, ajoutée", None)
        g.depot.enregistrer(f"utilisateur : compétence {nom} ajoutée")
        return {"ok": True, "nom": nom}

    @app.get("/api/competences/{nom}")
    def competence_voir(nom: str, a=Depends(appareil)):
        c = g.equipe.competences
        d = c.lire(nom)
        return {**d, "texte": c.texte(d)}

    @app.post("/api/competences/{nom}")
    def competence_modifier(nom: str, d: dict = Body(...), a=Depends(appareil)):
        cible = g.equipe.competences.modifier(nom, d.get("description"), d.get("nom"))
        g.depot.enregistrer(f"utilisateur : compétence {cible} modifiée")
        return {"ok": True, "nom": cible}

    @app.delete("/api/competences/{nom}")
    def competence_supprimer(nom: str, a=Depends(appareil)):
        g.equipe.competences.supprimer(nom)
        g.depot.enregistrer(f"utilisateur : compétence {nom} supprimée")
        return {"ok": True}

    brancher_connexions(app, g, acces, appareil)
    brancher_barre(app, g, acces, appareil, montre)

    @app.get("/api/nouveautes")
    def nouveautes_lire(a=Depends(appareil)):
        return nouveautes.liste(g)

    @app.post("/api/nouveautes/vues")
    def nouveautes_vues(d: dict = Body(...), a=Depends(appareil)):
        if d.get("quoi") not in ("lues", "annoncees"):
            raise HTTPException(400, "lues ou annoncees")
        nouveautes.marquer(g, d["quoi"])
        return nouveautes.liste(g)

    brancher_rappels(app, g, appareil)

    def montrer_flamou() -> None:
        fenetre = getattr(app.state, "fenetre", None)
        if fenetre is not None:
            fenetre.dire(montrer=True)
        else:
            systeme.ouvrir_page(f"http://127.0.0.1:{port_serveur}/#/rappels")
    annonceur.ouvrir = montrer_flamou

    # --- permissions et trousseau (les valeurs des secrets ne sont jamais renvoyées) ------

    @app.get("/api/capacites")
    def capacites_voir(a=Depends(appareil)):
        return capacites.lister(g)

    @app.post("/api/capacites/attribuer")
    def capacites_attribuer(d: object = Body(None), a=Depends(appareil)):
        r = capacites.attribuer(g, d)
        bus.emettre({"type": "etat", **instantane(g, orch, etat_ia)})
        return r

    @app.patch("/api/agents/{agent}/capacites")
    def agent_capacites_regler(agent: str, d: object = Body(None), a=Depends(appareil)):
        r = capacites.regler_agent(g, agent, d)
        bus.emettre({"type": "etat", **instantane(g, orch, etat_ia)})
        return r

    # Réglages d'une conversation (autonomie, recherche en ligne, raisonnement) : guilde/reglages_chat.py.
    @app.get("/api/fils/{fil}/reglages-chat")
    def fil_reglages_chat(fil: str, a=Depends(appareil)):
        return dans_la_langue(reglages_chat.lire(g, fil))

    @app.patch("/api/fils/{fil}/reglages-chat")
    def fil_reglages_chat_regler(fil: str, d: object = Body(None), a=Depends(appareil)):
        r = reglages_chat.regler(g, fil, d)
        g.base.auditer("utilisateur", r["fil"], "reglages_chat", json.dumps(d, ensure_ascii=False), f"réglé depuis {a['nom']}", None)
        bus.emettre({"type": "reglages_chat", **r})
        return r

    @app.get("/api/agents/{agent}/reglages-chat")
    def agent_reglages_chat(agent: str, a=Depends(appareil)):
        return dans_la_langue(reglages_chat.lire(g, f"prive:{agent}"))

    @app.patch("/api/agents/{agent}/reglages-chat")
    def agent_reglages_chat_regler(agent: str, d: object = Body(None), a=Depends(appareil)):
        return fil_reglages_chat_regler(f"prive:{agent}", d, a)

    @app.get("/api/agents/{agent}/bibliotheque")
    def agent_bibliotheque(agent: str, categorie: str = "", favoris: str = "", q: str = "", limite: int | None = None,
                           a=Depends(appareil)):
        """Photos, vidéos, fichiers et liens échangés avec cet agent ; ne marque rien comme lu."""
        return bibliotheque.lister(g, agent, categorie, favoris, q, limite)

    @app.post("/api/agents/{agent}/bibliotheque/favori")
    def agent_bibliotheque_favori(agent: str, d: object = Body(None), a=Depends(appareil)):
        return bibliotheque.definir_favori(g, agent, d)

    @app.get("/api/permissions")
    def permissions_voir(a=Depends(appareil)):
        vu = permissions.tableau(g)
        for x in vu["agents"]:
            for f in x["acces"].get("famille") or []:
                f["libelle"] = i18n.depuis_source(f["libelle"], g.reglages.langue())
        return vu

    @app.get("/api/outils-3d")
    def outils_3d_etat(a=Depends(appareil)):
        etat = g.outils.modele_3d.etat() if g.outils.modele_3d is not None else {"active": False}
        return {**etat, "visage": g.outils.visage_3d.etat() if g.outils.visage_3d is not None else {"pret": False}}

    # --- outils à installer à la demande (installation.py) : voir docs/INSTALLATION-OUTILS.md -----------

    def _installation(ident: str):
        try:
            g.outils.installations.manifeste(ident)
        except ValueError as e:
            raise HTTPException(404, str(e)) from e
        return g.outils.installations

    @app.get("/api/installations")
    def installations_liste(a=Depends(appareil)):
        return {"installations": g.outils.installations.liste()}

    @app.get("/api/installations/{ident}")
    def installations_etat(ident: str, a=Depends(appareil)):
        return _installation(ident).etat(ident)

    @app.post("/api/installations/{ident}/accepter")
    def installations_accepter(ident: str, d: dict | None = Body(None), a=Depends(appareil)):
        """Le clic de l'utilisateur : sans lui, rien ne se télécharge. tous_agents : donner l'outil à toute l'équipe."""
        inst = _installation(ident)
        inst.regler_tous_agents(ident, bool((d or {}).get("tous_agents")))
        carte = inst.carte_en_attente(ident)
        g.base.auditer("utilisateur", "", "installation", json.dumps({"id": ident, "carte": carte}), f"accepté depuis {a['nom']}", carte)
        if carte is not None:
            g.decider(carte, "confirmer")             # la carte lance l'installation et garde l'appel de l'agent
        else:
            inst.lancer(ident)
        return inst.etat(ident)

    @app.post("/api/installations/{ident}/refuser")
    def installations_refuser(ident: str, a=Depends(appareil)):
        inst = _installation(ident)
        carte = inst.carte_en_attente(ident)
        if carte is None:
            raise HTTPException(409, "aucune demande d'installation en attente pour cet outil")
        g.decider(carte, "refuser")
        g.base.signaler("installation_refusee", id_installation=ident, carte=carte)
        return inst.etat(ident)

    @app.post("/api/installations/{ident}/annuler")
    def installations_annuler(ident: str, a=Depends(appareil)):
        return _installation(ident).annuler(ident)

    @app.post("/api/installations/{ident}/reprendre")
    def installations_reprendre(ident: str, a=Depends(appareil)):
        return _installation(ident).reprendre(ident)

    @app.post("/api/permissions")
    def permissions_regler(d: dict = Body(...), a=Depends(appareil)):
        permissions.regler(g, str(d.get("agent")), str(d.get("genre")), str(d.get("nom")), bool(d.get("acces")))
        return {"ok": True}

    @app.post("/api/permissions/autonomie")
    def autonomie_regler(d: dict = Body(...), a=Depends(appareil)):
        agent, niveau = d.get("agent") or None, str(d.get("niveau"))
        permissions.regler_autonomie(g, agent, niveau)
        g.base.auditer("utilisateur", "", "autonomie", json.dumps({"agent": agent, "niveau": niveau}), f"réglé depuis {a['nom']}", None)
        return {"ok": True}

    @app.post("/api/permissions/bac")
    def bac_regler(d: dict = Body(...), a=Depends(appareil)):
        agent, quoi = str(d.get("agent")), str(d.get("quoi"))
        r = permissions.regler_bac(g, agent, quoi, d.get("valeur"))
        g.base.auditer("utilisateur", "", "bac_a_sable", json.dumps({"agent": agent, "quoi": quoi, "valeur": d.get("valeur")},
                                                                    ensure_ascii=False), f"réglé depuis {a['nom']}", None)
        return r

    @app.post("/api/permissions/bac/installer")
    def bac_installer(d: dict = Body(...), a=Depends(appareil)):
        etape = str(d.get("etape"))
        g.base.auditer("utilisateur", "", "bac_a_sable", json.dumps({"installer": etape}), f"demandé depuis {a['nom']}", None)
        try:
            return {"ok": True, "suite": bac.installer(etape)}
        except ValueError as e:
            raise HTTPException(400, str(e)) from None

    @app.post("/api/permissions/bac/verifier")
    def bac_verifier(a=Depends(appareil)):
        return bac.etat(relire=True)

    @app.get("/api/applications")
    def applications_voir(a=Depends(appareil)):
        return {"applications": permissions.applications(g)}

    @app.post("/api/applications/{serveur}/outils/{outil}")
    def applications_regler(serveur: str, outil: str, d: dict = Body(...), a=Depends(appareil)):
        permissions.regler_outil(g, serveur, outil, str(d.get("quoi")), bool(d.get("oui")))
        g.base.auditer("utilisateur", "", "outil_application", json.dumps({"serveur": serveur, "outil": outil, **d}),
                       f"réglé depuis {a['nom']}", None)
        return {"ok": True}

    @app.post("/api/secrets")
    def secret_mettre(d: dict = Body(...), a=Depends(appareil)):
        valeur = str(d.get("valeur") or "")
        if not valeur:
            raise ValueError("valeur vide")
        g.outils.comptes.trousseau.mettre(str(d.get("cle", "")), valeur)
        g.base.auditer("utilisateur", "", "secret", json.dumps({"cle": d.get("cle")}), "rangé dans le trousseau", None)
        return {"ok": True}

    @app.delete("/api/secrets/{cle}")
    def secret_retirer(cle: str, a=Depends(appareil)):
        if not g.outils.comptes.trousseau.retirer(cle):
            raise ValueError(f"secret inconnu : {cle}")
        g.base.auditer("utilisateur", "", "secret", json.dumps({"cle": cle}), "retiré du trousseau", None)
        return {"ok": True}

    # --- navigateur de l'utilisateur : l'extension Guilde se connecte ici --------------------------

    @app.websocket("/api/navigateur/ws")
    async def navigateur_ws(ws: WebSocket):
        hote = ws.headers.get("host", "")
        origine = ws.headers.get("origin", "")
        if (hote not in hotes and hote.split(":")[0] not in hotes) or not origine.startswith("chrome-extension://"):
            await ws.close(code=4403)
            return
        await ws.accept()
        try:
            d = json.loads(await asyncio.wait_for(ws.receive_text(), 10))
            if g.outils.navigateur is None or not g.outils.navigateur.jeton_valide(d.get("jeton", "")):
                await ws.close(code=4401, reason="code refusé")
                return
            await ws.send_text(json.dumps({"type": "bienvenue"}))
            # Chrome endort l'extension de temps en temps : on ne note que les vraies reconnexions (> 10 min).
            if time.time() - float(g.base.lire_etat("navigateur:vu", 0) or 0) > 600:
                g.base.auditer("utilisateur", "", "navigateur", json.dumps({"origine": origine}), "extension connectée", None)
            g.base.ecrire_etat("navigateur:vu", time.time())
            await g.outils.navigateur.servir(ws)
        except (WebSocketDisconnect, asyncio.TimeoutError, ValueError):
            pass

    @app.get("/api/regles")
    def regles(a=Depends(appareil)):
        return {"regles": g.validations.regles()}

    @app.delete("/api/regles/{n}")
    def retirer_regle(n: int, a=Depends(appareil)):
        g.validations.retirer_regle(n)
        return {"ok": True}

    @app.get("/api/audit")
    def audit(n: int = 60, a=Depends(appareil)):
        return {"audit": [dict(r) for r in g.base.tous("SELECT * FROM audit ORDER BY id DESC LIMIT ?", (min(n, 500),))]}

    # --- sauvegarder, restaurer, déplacer, tout effacer ------------------------------------

    def empreinte_exigee(a: dict) -> None:
        """Ce qui engage tout (payer, remplacer ou effacer les données) : l'empreinte est redemandée si l'appareil en a une."""
        if cles.a_une_cle(a["id"]) and not cles.empreinte_recente(a["id"]):
            raise HTTPException(428, "empreinte")

    app.state.empreinte_exigee = empreinte_exigee
    maj = mises_a_jour.brancher(app, g, orch, appareil, bus.emettre)

    def relancer() -> bool:
        """Guilde redémarre, pour appliquer la demande avant d'ouvrir les données. Faux : à relancer à la main."""
        faire = getattr(app.state, "redemarrer", None)
        if faire:
            faire()
        return bool(faire)

    @app.get("/api/sauvegardes")
    def sauvegardes(a=Depends(appareil)):
        return {"sauvegardes": sauvegarde.lister(g.cfg.donnees), "dossier": str(g.cfg.donnees)}

    @app.post("/api/sauvegardes")
    def sauvegarder(a=Depends(appareil)):
        f = sauvegarde.sauvegarder(g.cfg.donnees)
        g.base.auditer("utilisateur", "", "sauvegarde", "{}", f.name, None)
        return {"fichier": f.name}

    @app.get("/api/sauvegardes/{nom}")
    def telecharger_sauvegarde(nom: str, a=Depends(appareil)):
        return FileResponse(sauvegarde.trouver(g.cfg.donnees, nom), media_type="application/zip", filename=nom,
                            headers={"Cache-Control": "no-store"})

    @app.delete("/api/sauvegardes/{nom}")
    def retirer_sauvegarde(nom: str, a=Depends(appareil)):
        sauvegarde.trouver(g.cfg.donnees, nom).unlink()
        g.base.auditer("utilisateur", "", "sauvegarde_retiree", "{}", nom, None)
        return {"ok": True}

    @app.post("/api/sauvegardes/importer")
    async def importer_sauvegarde(request: Request, a=Depends(appareil)):
        """Une sauvegarde venue d'un autre PC (corps brut). Elle est vérifiée, puis rejoint la liste ; rien n'est remplacé."""
        dossier = g.cfg.donnees / sauvegarde.DOSSIER
        dossier.mkdir(exist_ok=True)
        cible = dossier / f"guilde-importee-{time.strftime('%Y-%m-%d-%Hh%Mm%S')}-{secrets.token_hex(2)}.zip"
        partiel = cible.with_name(f".{cible.name}.tmp")
        try:
            with open(partiel, "xb") as sortie:
                partiel.chmod(0o600)
                async for bloc in request.stream():
                    sortie.write(bloc)
            await asyncio.to_thread(sauvegarde.lire, partiel)
            partiel.rename(cible)
        finally:
            partiel.unlink(missing_ok=True)
        g.base.auditer("utilisateur", "", "sauvegarde_importee", "{}", cible.name, None)
        return {"fichier": cible.name}

    @app.post("/api/sauvegardes/{nom}/restaurer")
    def restaurer(nom: str, a=Depends(appareil)):
        empreinte_exigee(a)
        sauvegarde.demander(g.cfg.donnees, sauvegarde.trouver(g.cfg.donnees, nom))
        g.base.auditer("utilisateur", "", "restauration", "{}", nom, None)
        return {"relance": relancer()}

    @app.post("/api/tout-effacer")
    def tout_effacer(d: dict = Body(...), a=Depends(appareil)):
        if d.get("confirmation") != "EFFACER":
            raise ValueError("écris EFFACER pour confirmer")
        empreinte_exigee(a)
        sauvegarde.demander(g.cfg.donnees, None)
        return {"relance": relancer()}

    # --- événements en direct -----------------------------------------------------------

    @app.get("/api/evenements")
    async def evenements(request: Request, page: str = "", a=Depends(appareil)):
        q: asyncio.Queue = asyncio.Queue()
        bus.abonnes.add(q)

        async def flux():
            try:
                yield "retry: 3000\n\n"
                yield f"data: {json.dumps({'type': 'etat', **instantane(g, orch, etat_ia)}, ensure_ascii=False)}\n\n"
                yield f"data: {json.dumps(devant.etat())}\n\n"
                while not await request.is_disconnected():
                    try:
                        evt = await asyncio.wait_for(q.get(), timeout=15)
                        yield f"data: {json.dumps(evt, ensure_ascii=False)}\n\n"
                    except asyncio.TimeoutError:
                        yield ": ping\n\n"
            finally:
                bus.abonnes.discard(q)
                if page and sur_ce_pc(request):
                    devant.partir(page)
        return StreamingResponse(flux(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    app.state.bus = bus
    app.state.acces = acces
    app.state.presence = presence
    app.state.cles = cles
    app.state.push = push
    app.state.appairage_telephone = appairage_tel
    return app
