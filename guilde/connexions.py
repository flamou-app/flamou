"""Page Connexions : boîtes mail, services en ligne (MCP), programmes de ce PC et navigateur, au même endroit.

Connecter, tester, choisir les agents, déconnecter. Les réglages restent dans leurs fichiers (comptes.yaml,
outils-mcp.yaml, navigateur.yaml) ; mots de passe, clés et jetons vont au trousseau, jamais ailleurs, et aucune réponse
d'ici ne les redonne. Ce qui vient d'être connecté n'est ouvert à aucun agent : l'utilisateur choisit.
"""

import json
import re
import threading
import unicodedata
from urllib.parse import parse_qsl, urlparse

import yaml

from . import agenda as mod_agenda
from . import comptes as mod_comptes
from . import courrier, permissions, systeme
from .fichiers import ecrire_atomique, maintenant
from .mcp import ErreurMCP
from .mcp_compte import ErreurConnexion, de_ce_pc, verifier_adresse

GENRES = {"mail": "compte", "agenda": "compte", "service": "serveur", "navigateur": "navigateur"}
PRIS = {"gmail", "google", "mcp", "agent", "equipe", "moi", "forge3d"}      # noms qui ont déjà un sens ailleurs
# Services proposés sans chercher leur adresse. Vérifié le 14 décembre 2026, en les interrogeant sans s'y connecter : chacun
# demande un compte et sait inscrire une application. Aucune connexion n'a été faite jusqu'au bout.
CONNUS = [{"nom": n, "url": u, "quoi": q} for n, u, q in (
    ("Notion", "https://mcp.notion.com/mcp", "Notes et bases"), ("Todoist", "https://ai.todoist.net/mcp", "Liste de tâches"),
    ("Evernote", "https://mcp.evernote.com/mcp", "Notes"), ("Dropbox", "https://mcp.dropbox.com/mcp", "Fichiers en ligne"),
    ("Cal.com", "https://mcp.cal.com/mcp", "Rendez-vous"), ("Canva", "https://mcp.canva.com/mcp", "Créations visuelles"),
    ("Airtable", "https://mcp.airtable.com/mcp", "Tableaux"), ("ClickUp", "https://mcp.clickup.com/mcp", "Projets"),
    ("monday", "https://mcp.monday.com/mcp", "Projets"), ("Miro", "https://mcp.miro.com/", "Tableau blanc"),
    ("Linear", "https://mcp.linear.app/mcp", "Suivi de projets"), ("Jira et Confluence", "https://mcp.atlassian.com/v1/mcp", "Projets et documents"))]


class Connexions:
    def __init__(self, g):
        self.g = g
        self._verrou = threading.RLock()
        self._attente: dict[str, dict] = {}           # service par compte, pendant que l'utilisateur est sur son site
        self._google: dict[str, str] = {}             # compte Gmail → où en est sa connexion

    # --- lecture ---------------------------------------------------------------------------------

    @property
    def comptes(self):
        return self.g.outils.comptes

    @property
    def mcp(self):
        return self.g.outils.mcp

    def etat(self) -> dict:
        return {"connexions": [*self._mails(), *self._agendas(), *self._services(), self._navigateur()], "hebergeurs": courrier.hebergeurs(), "connus": CONNUS,
                "agents": [{"id": a, "nom": self.g.equipe.nom("agent:" + a),
                            "specialite": self.g.equipe.carte(a).get("specialite", "")} for a in self.g.equipe.agents()]}

    def _essai(self, cle: str) -> dict | None:
        return self.g.base.lire_etat(f"connexion:{cle}")

    def _noter_essai(self, cle: str, message: str = "") -> dict:
        r = {"quand": maintenant(), "ok": not message, "message": message}
        self.g.base.ecrire_etat(f"connexion:{cle}", r)
        return r

    def _agents(self, liste) -> list[str]:
        return [a for a in liste or [] if a in self.g.equipe.agents()]

    def _mails(self) -> list[dict]:
        out = []
        for c in self.comptes.etat():
            if c["type"] == "agenda":
                continue
            gmail = c["type"] == "gmail"
            if gmail and not c["connecte"] and not c["adresse"]:
                continue                                        # l'exemple du fichier, jamais connecté
            boite = (self.comptes._gmail.get(c["nom"]) if gmail else (self.comptes._imap.get(c["nom"]) or (None, None))[1])
            essai = self._essai("mail:" + c["nom"])
            souci = "" if c["connecte"] else "pas connecté"
            if boite is not None and boite.refusee:
                souci = "la connexion a expiré ou a été retirée" if gmail else "mot de passe refusé"
            f = {} if gmail else courrier.fournisseur(c["adresse"])
            out.append({"cle": "mail:" + c["nom"], "genre": "mail", "nom": c["adresse"] or c["nom"],
                        "sous": "Gmail" if gmail else f.get("nom") or "Courrier", "agents": self._agents(c["agents"]),
                        "connecte": c["connecte"] and not souci, "souci": souci, "essai": essai,
                        "refaire": "google" if gmail else "motdepasse", "deconnectable": True,
                        "en_cours": self._google.get(c["nom"]) if gmail else None})
        return out

    def _agendas(self) -> list[dict]:
        out = []
        reglages = self.comptes.config()
        for c in self.comptes.etat():
            if c["type"] != "agenda":
                continue
            r = reglages.get(c["nom"]) or {}
            a = self.comptes._agendas.get(c["nom"])
            souci = "" if c["connecte"] else "pas connecté"
            if a is not None and a.refusee:
                souci = "Google refuse la clé : crée une nouvelle clé"
            out.append({"cle": "agenda:" + c["nom"], "genre": "agenda", "nom": c["adresse"] or c["nom"], "sous": "Google Agenda",
                        "agents": self._agents(c["agents"]), "connecte": c["connecte"] and not souci, "souci": souci,
                        "essai": self._essai("agenda:" + c["nom"]), "refaire": "agenda", "deconnectable": True,
                        "compte_service": r.get("compte_service", ""), "droit": r.get("droit", ""),
                        "modifiable": r.get("droit") in ("owner", "writer")})
        return out

    def _services(self) -> list[dict]:
        out = []
        for nom, c in (self.mcp.config() if self.mcp else {}).items():
            acces, url = c.get("acces"), c.get("url")
            souci = ""
            if acces == "compte" and not self.mcp.comptes.connecte(nom, url):
                souci = "pas connecté"
            elif nom in self.mcp.refus:
                souci = self.mcp.refus[nom]
            out.append({"cle": "service:" + nom, "genre": "service" if url and (acces or not de_ce_pc(url)) else "programme",
                        "nom": c.get("nom") or nom[0].upper() + nom[1:], "sous": (urlparse(url).hostname if url else "Programme de ce PC")
                        if acces or c.get("ajoute") else c.get("description", ""),
                        "agents": self._agents(c.get("agents")), "connecte": not souci, "souci": souci,
                        "essai": self._essai("service:" + nom), "refaire": acces if acces in ("compte", "cle") else None,
                        "deconnectable": bool(acces or c.get("ajoute"))})
        return out

    def _navigateur(self) -> dict:
        p = self.g.outils.navigateur
        c = p.config() if p else {}
        return {"cle": "navigateur:chrome", "genre": "navigateur", "nom": "Ton navigateur Chrome", "sous": "Extension",
                "agents": self._agents(c.get("agents") or {}), "connecte": bool(p and p.connecte),
                "souci": "" if p and p.connecte else "pas relié", "essai": None, "refaire": "extension",
                "jamais": not (p and p.base.lire_etat("navigateur:jeton")), "deconnectable": bool(p and p.base.lire_etat("navigateur:jeton"))}

    def _une(self, cle: str) -> tuple[str, str]:
        genre, _, nom = str(cle).partition(":")
        if cle not in [c["cle"] for c in self.etat()["connexions"]]:
            raise ValueError("cette connexion n'existe pas, ou plus")
        return genre, nom

    def detail(self, cle: str) -> dict:
        """Les outils d'un service, et ceux qui demandent l'accord de l'utilisateur."""
        genre, nom = self._une(cle)
        c = next(x for x in self.etat()["connexions"] if x["cle"] == cle)
        if c["refaire"] == "motdepasse":                  # pour se reconnecter sans tout remplir de nouveau
            c.update({k: v for k, v in self.comptes.config()[nom].items() if k in ("imap", "smtp", "identifiant")})
        if genre == "service":
            a = next((x for x in permissions.applications(self.g, nom)), None)
            c.update(ouverte=a["ouverte"], outils=a["outils"], url=self.mcp.config()[nom].get("url"))
        return c

    # --- noms et réglages --------------------------------------------------------------------------

    def _identifiant(self, nom: str, secours: str) -> str:
        t = unicodedata.normalize("NFKD", nom.lower()).encode("ascii", "ignore").decode()
        base = re.sub(r"[^a-z0-9]+", "-", t).strip("-")[:24].strip("-") or secours
        pris = {*PRIS, *self.comptes.config(), *(self.mcp.config() if self.mcp else {}), *self._attente}
        essai, n = base, 2
        while essai in pris:
            essai, n = f"{base}-{n}", n + 1
        return essai

    def _ecrire(self, fichier, nom: str, reglages: dict | None) -> None:
        texte = fichier.read_text(encoding="utf-8") if fichier.exists() else ""
        c = yaml.safe_load(texte) or {}
        if reglages is None:
            c.pop(nom, None)
        else:
            c[nom] = reglages
        ecrire_atomique(fichier, permissions.avec_entete(texte, c) if c else permissions._entete(texte))

    def _journal(self, quoi: str, cle: str, qui: str) -> None:
        self.g.base.auditer("utilisateur", "", "connexion", json.dumps({"connexion": cle}, ensure_ascii=False),
                            f"{quoi} depuis {qui}", None)
        self.g.depot.enregistrer(f"utilisateur : connexion {cle} {quoi}")

    # --- courrier ----------------------------------------------------------------------------------

    def connecter_mail(self, d: dict, qui: str) -> dict:
        """Essaie la lecture et l'envoi (aucun mail lu ni envoyé), puis range le mot de passe au trousseau."""
        adresse = courrier.adresse_valable(str(d.get("adresse") or ""))
        f = courrier.fournisseur(adresse)
        if f.get("impossible"):
            raise ValueError(f["impossible"])
        serveurs = {}
        for q in ("imap", "smtp"):
            voulu = d.get(q) or f.get(q)
            if not voulu:
                raise ValueError("il faut les serveurs de ton fournisseur (réception et envoi)")
            serveurs[q] = courrier.verifier_serveur(voulu, q)
        mdp = courrier.propre(str(d.get("mot_de_passe") or ""))
        if not mdp:
            raise ValueError("il manque le mot de passe")
        with self._verrou:
            ancien = next((n for n, c in self.comptes.config().items()
                           if c.get("type") == "imap" and str(c.get("adresse", "")).lower() == adresse.lower()), None)
            essais = [str(d["identifiant"]).strip()] if str(d.get("identifiant") or "").strip() else [None]
            if essais == [None] and f.get("identifiant_court"):
                essais.append(adresse.split("@")[0])               # iCloud : parfois la partie avant @ seulement
            for i, ident in enumerate(essais):
                reglages = {"type": "imap", "adresse": adresse, "agents": [], **serveurs, **({"identifiant": ident} if ident else {})}
                tr = _Provisoire()
                courrier.BoiteMail.ranger_mot_de_passe(tr, "essai", serveurs["imap"], serveurs["smtp"], mdp)
                boite = courrier.BoiteMail("essai", reglages, tr)
                try:
                    boite.tester()
                    break
                except courrier.Refusee:
                    if i + 1 == len(essais):
                        raise ValueError(f.get("refus") or "Ton fournisseur refuse ce mot de passe. Relis les étapes : il faut souvent un "
                                         "mot de passe créé exprès pour les logiciels de messagerie.") from None
                finally:
                    boite.fermer()
            nom = ancien or self._identifiant(f.get("cle") or adresse.split("@")[1].split(".")[0], "courrier")
            if ancien:                                       # reconnexion : ses agents ne changent pas
                reglages["agents"] = self.comptes.config()[ancien].get("agents") or []
            courrier.BoiteMail.ranger_mot_de_passe(self.comptes.trousseau, nom, serveurs["imap"], serveurs["smtp"], mdp)
            self.comptes.oublier_boite(nom)
            self._ecrire(self.comptes.fichier, nom, reglages)
        self._noter_essai("mail:" + nom)
        self._journal("connectée", "mail:" + nom, qui)
        return self.detail("mail:" + nom)

    def reconnecter_google(self, nom: str, qui: str) -> dict:
        """Gmail déjà réglé : l'adresse de Google à ouvrir sur ce PC. La suite arrive sur un petit serveur d'une demande."""
        gm, pret, recu = self.comptes.gmail(nom), threading.Event(), {}

        def ouvrir(url):
            recu["url"] = url
            pret.set()

        def attendre():
            try:
                mod_comptes.connecter(gm, ouvrir)
                cfg = self.comptes.config()[nom]
                self._ecrire(self.comptes.fichier, nom, {**cfg, "adresse": gm.adresse(), "connecte_le": maintenant()})
                self._google.pop(nom, None)
                self._noter_essai("mail:" + nom)
                self._journal("reconnectée", "mail:" + nom, qui)
            except Exception as e:  # noqa: BLE001 — montré à l'utilisateur
                recu["erreur"] = str(e)
                self._google[nom] = f"Pas connecté : {e}"
            finally:
                pret.set()
        self._google[nom] = "Termine sur la page de Google."
        threading.Thread(target=attendre, name="retour-google", daemon=True).start()
        pret.wait(10)
        if "url" not in recu:
            raise ValueError(recu.get("erreur") or "connexion impossible")
        return {"adresse": recu["url"], "chez": "accounts.google.com"}

    # --- agenda Google (compte de service) -------------------------------------------------------------

    def connecter_agenda(self, d: dict, qui: str) -> dict:
        """Le fichier de clé d'un compte de service et l'adresse de l'agenda : essai de lecture, droit lu, puis la clé va
        au trousseau. Rien n'est écrit dans l'agenda."""
        texte = str(d.get("cle") or "").strip()
        if not texte:
            raise ValueError("il manque le fichier de clé (.json) du compte de service")
        if len(texte) > 20_000:
            raise ValueError("ce fichier est trop gros pour être une clé de compte de service")
        try:
            cle = mod_agenda.lire_cle(texte)
            adresse = mod_agenda.adresse_agenda(str(d.get("adresse") or ""))
        except mod_agenda.ErreurAgenda as e:
            raise ValueError(str(e)) from None
        with self._verrou:
            ancien = str(d.get("refaire") or "")
            if ancien and (self.comptes.config().get(ancien) or {}).get("type") != "agenda":
                raise ValueError("cet agenda n'existe plus : connecte-le comme un nouveau")
            essai = mod_agenda.AgendaGoogle("essai", adresse, None, self.comptes._transport, cle=cle)
            try:
                info = essai.tester()
            except mod_agenda.ErreurAgenda as e:
                raise ValueError(str(e)) from None
            finally:
                essai.fermer()
            nom = ancien or next((n for n, c in self.comptes.config().items() if c.get("type") == "agenda"
                                  and str(c.get("adresse", "")).lower() == adresse.lower()), None) or self._identifiant("agenda", "agenda")
            agents = (self.comptes.config().get(nom) or {}).get("agents") or []          # reconnexion : ses agents restent
            self.comptes.trousseau.mettre(f"agenda:{nom}:cle", texte)
            self.comptes.oublier_agenda(nom)
            self._ecrire(self.comptes.fichier, nom, {"type": "agenda", "adresse": adresse, "titre": info["titre"],
                                                     "compte_service": cle["client_email"], "droit": info["droit"],
                                                     "agents": agents})
        self._noter_essai("agenda:" + nom, "" if info["modifiable"] else self._lecture_seule(cle["client_email"], info))
        self._journal("connecté", "agenda:" + nom, qui)
        return self.detail("agenda:" + nom)

    @staticmethod
    def _lecture_seule(adresse: str, info: dict) -> str:
        droit = info.get("droit_texte") or "inconnu"
        return (f"Les agents peuvent lire l'agenda, pas le modifier (droit actuel : {droit}). Dans le partage de l'agenda, "
                f"donne à {adresse} le droit « Modifier les événements », puis teste de nouveau.")

    # --- services en ligne et programmes -----------------------------------------------------------------

    def sonder(self, url: str) -> dict:
        """Ce que ce service demande : un compte, une clé, ou rien."""
        url = _adresse(url)
        try:
            besoin = self.mcp.comptes.sonder(url)
        except ErreurConnexion as e:
            raise ValueError(str(e)) from e
        if besoin is None:
            return {"url": url, "titre": _titre(url), "acces": "aucun"}
        try:
            return {"url": url, "titre": _titre(url), "acces": "compte", **self.mcp.comptes.apercu(url, besoin)}
        except ErreurConnexion as e:
            return {"url": url, "titre": _titre(url), "acces": "cle", "raison": str(e)}

    def connecter_service(self, d: dict, qui: str, retour: str, ici: bool) -> dict:
        """Un service en ligne : par compte (rend l'adresse à ouvrir), par clé d'accès, ou sans rien."""
        url, acces = _adresse(d.get("url")), str(d.get("acces") or "")
        if acces not in ("compte", "cle", "aucun"):
            raise ValueError("accès : compte, cle ou aucun")
        cfg = self.mcp.config()
        nom = str(d.get("refaire") or "")
        if nom and (nom not in cfg or cfg[nom].get("url") != url or not cfg[nom].get("acces")):
            raise ValueError("ce service a changé : connecte-le comme un nouveau")
        titre = " ".join(str(d.get("nom") or "").split())[:40] or (cfg[nom].get("nom") if nom else "") or _titre(url)
        with self._verrou:
            nom = nom or self._identifiant(titre, "service")
            ancien = cfg.get(nom) or {}
            reglages = {**ancien, "nom": titre, "description": f"Service en ligne {titre}", "url": url, "acces": acces,
                        "confirmer": "ecritures", "agents": ancien.get("agents") or []}
            if acces == "compte":
                if not ici:
                    raise ValueError("Cette connexion se fait sur le PC : le site du service y renvoie sa réponse.")
                client = None
                if str(d.get("client_id") or "").strip():
                    client = {"id": str(d["client_id"]).strip(), **({"secret": str(d["client_secret"]).strip()}
                                                                              if d.get("client_secret") else {})}
                try:
                    r = self.mcp.comptes.commencer(nom, url, retour, client)
                except ErreurConnexion as e:
                    raise ValueError(str(e)) from e
                self._attente[nom] = {"reglages": reglages, "qui": qui}
                return {**r, "cle": "service:" + nom}
            if acces == "cle":
                cle = str(d.get("cle") or "").strip()
                if not cle or not cle.isprintable():
                    raise ValueError("il manque la clé d'accès")
                self.comptes.trousseau.mettre(f"mcp:{nom}:cle", json.dumps({"url": url, "cle": cle}))
            try:
                self._essayer_service(nom, reglages)
            except ValueError:
                if not ancien:
                    self._oublier_service(nom)
                raise
            self._ecrire(self.mcp.fichier, nom, reglages)
        self._noter_essai("service:" + nom)
        self._journal("connectée", "service:" + nom, qui)
        return self.detail("service:" + nom)

    def retour(self, parametres: dict) -> str:
        """Le navigateur revient du site du service. Rend le nom à montrer ; lève ValueError sinon."""
        try:
            nom = self.mcp.comptes.terminer(parametres)
        except ErreurConnexion as e:
            raise ValueError(str(e)) from e
        a = self._attente.pop(nom, None)
        if a is None:
            raise ValueError("cette connexion n'était plus attendue : recommence depuis la page Connexions")
        with self._verrou:
            # Les agents ont pu changer pendant ce temps ; le reste vient d'être choisi.
            agents = (self.mcp.config().get(nom) or {}).get("agents")
            self._ecrire(self.mcp.fichier, nom, {**a["reglages"], **({"agents": agents} if agents else {})})
        self._journal("connectée", "service:" + nom, a["qui"])
        threading.Thread(target=self._essai_discret, args=("service:" + nom, a["qui"]), daemon=True).start()
        return a["reglages"]["nom"]

    def _essai_discret(self, cle: str, qui: str) -> None:
        try:
            self.tester(cle, qui)
        except Exception:  # noqa: BLE001 — le résultat est noté, la page le montre
            pass

    def ajouter_programme(self, d: dict, qui: str) -> dict:
        """Un serveur d'outils installé sur ce PC, lancé avec les droits de l'utilisateur."""
        titre = " ".join(str(d.get("nom") or "").split())[:40]
        commande = systeme.decouper_commande(str(d.get("commande") or ""))
        if not titre or not commande:
            raise ValueError("il faut un nom et une commande")
        secrets = {}
        for k, v in (d.get("variables") or {}).items():
            if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,80}", str(k)):
                raise ValueError(f"nom de variable refusé : {k}")
            if str(v):
                secrets[str(k)] = str(v)
        with self._verrou:
            nom = self._identifiant(titre, "programme")
            reglages = {"nom": titre, "description": f"Programme {titre}", "commande": commande, "ajoute": "page",
                        "confirmer": "ecritures", "agents": []}
            if secrets:
                self.comptes.trousseau.mettre(f"mcp:{nom}:env", json.dumps({"commande": commande, "valeurs": secrets}))
                reglages["env_trousseau"] = True
            try:
                self._essayer_service(nom, reglages)
            except ValueError:
                self._oublier_service(nom)
                raise
            self._ecrire(self.mcp.fichier, nom, reglages)
        self._noter_essai("service:" + nom)
        self._journal("ajoutée", "service:" + nom, qui)
        return self.detail("service:" + nom)

    def _essayer_service(self, nom: str, c: dict) -> int:
        try:
            return len(self.mcp.relire(nom, c))
        except (ErreurMCP, OSError, ValueError) as e:
            raise ValueError(str(e).replace(". L'utilisateur peut le faire dans la page Connexions", "")) from None

    def _oublier_service(self, nom: str) -> None:
        for suite in ("cle", "compte", "env"):
            self.comptes.trousseau.retirer(f"mcp:{nom}:{suite}")
        self.mcp.oublier(nom)

    def verifier(self) -> None:
        """Prévient une fois quand une boîte mail ou un service refuse l'utilisateur (Gmail : voir comptes.py)."""
        refus = {f"mail:{n}": f"La boîte {b.adresse_mail} refuse la connexion : mot de passe changé, ou accès retiré."
                 for n, (_, b) in list(self.comptes._imap.items()) if b.refusee}
        refus |= {f"service:{n}": f"{(self.mcp.config().get(n) or {}).get('nom') or n} refuse la connexion."
                  for n in list(self.mcp.refus if self.mcp else [])}
        dits = self.g.base.lire_etat("connexions:alertes", []) or []
        if sorted(refus) == sorted(dits):
            return
        for cle in set(refus) - set(dits):
            self.g.equipe.prevenir(f"ALERTE : {refus[cle]} Reconnecte-la dans la page Connexions.")
        self.g.base.ecrire_etat("connexions:alertes", sorted(refus))

    # --- essayer, attribuer, déconnecter ----------------------------------------------------------------------

    def tester(self, cle: str, qui: str = "") -> dict:
        genre, nom = self._une(cle)
        message = ""
        try:
            if genre == "mail":
                boite = self.comptes.boite(nom)
                boite.tester() if hasattr(boite, "tester") else boite.adresse()
            elif genre == "agenda":
                a = self.comptes.agenda(nom)
                info = a.tester()
                with self._verrou:
                    cfg = self.comptes.config().get(nom) or {}
                    if cfg and cfg.get("droit") != info["droit"]:
                        self._ecrire(self.comptes.fichier, nom, {**cfg, "droit": info["droit"]})
                if not info["modifiable"]:
                    message = self._lecture_seule(a.adresse_service, info)
            elif genre == "service":
                self._essayer_service(nom, self.mcp.config()[nom])
            elif not self.g.outils.navigateur.connecte:
                message = "L'extension n'est pas reliée : ouvre Chrome, et vérifie son code."
        except (ValueError, OSError) as e:
            message = str(e)[:300]
        except Exception as e:  # noqa: BLE001 — réseau coupé, réponse inattendue : dit, jamais planté
            message = f"pas de réponse ({type(e).__name__})"
        return self._noter_essai(cle, message)

    def attribuer(self, cle: str, agents: list, qui: str) -> dict:
        genre, nom = self._une(cle)
        inconnus = [a for a in agents if a not in self.g.equipe.agents()]
        if inconnus:
            raise ValueError(f"agent inconnu : {', '.join(map(str, inconnus))}")
        avant = next(c for c in self.etat()["connexions"] if c["cle"] == cle)["agents"]
        for a in self.g.equipe.agents():
            if (a in agents) == (a in avant):
                continue
            if genre == "navigateur":
                self.g.outils.navigateur.regler_agent(a, a in agents)
                if a in agents:
                    permissions.donner_famille(self.g, a, "navigateur")
            else:
                permissions.regler(self.g, a, GENRES[genre], nom, a in agents)
        self.g.base.auditer("utilisateur", "", "connexion", json.dumps({"connexion": cle, "agents": agents}, ensure_ascii=False),
                            f"agents choisis depuis {qui}", None)
        return self.detail(cle)

    def deconnecter(self, cle: str, qui: str) -> dict:
        """Retire l'accès chez le service quand il le permet, puis tout ce qui était gardé ici."""
        genre, nom = self._une(cle)
        c = next(x for x in self.etat()["connexions"] if x["cle"] == cle)
        if not c["deconnectable"]:
            raise ValueError("cette application a été réglée à la main dans outils-mcp.yaml : retire-lui ses agents")
        info = ""
        with self._verrou:
            if genre == "navigateur":
                self.g.outils.navigateur.oublier_jeton()
            elif genre == "mail" and (self.comptes.config().get(nom) or {}).get("type") == "gmail":
                info = self.comptes.gmail(nom).deconnecter()
                cfg = self.comptes.config()[nom]
                self._ecrire(self.comptes.fichier, nom, {k: v for k, v in cfg.items() if k not in ("connecte_le", "adresse")})
                self._google.pop(nom, None)
            elif genre == "agenda":
                adresse = (self.comptes.config().get(nom) or {}).get("compte_service", "")
                self.comptes.oublier_agenda(nom)
                self.comptes.trousseau.retirer(f"agenda:{nom}:cle")
                self._ecrire(self.comptes.fichier, nom, None)
                info = (f"Pour couper aussi chez Google : retire {adresse} du partage de ton agenda, et supprime sa clé dans la "
                        "console Google Cloud.") if adresse else ""
            elif genre == "mail":
                self.comptes.oublier_boite(nom)
                self.comptes.trousseau.retirer(f"{nom}:motdepasse")
                self._ecrire(self.comptes.fichier, nom, None)
                info = "Si tu avais créé un mot de passe exprès pour ça, tu peux aussi le supprimer chez ton fournisseur."
            else:
                if c["refaire"] == "compte":
                    self.mcp.comptes.deconnecter(nom)
                self._oublier_service(nom)
                self._ecrire(self.mcp.fichier, nom, None)
                # Un autre service pourrait reprendre ce nom : ses « toujours autoriser » repartent de zéro.
                self.g.base.x("UPDATE regles SET active=0 WHERE outil LIKE ? ESCAPE '\\'",
                              ("utiliser\\_outil:" + nom.replace("_", "\\_") + "/%",))
            self.g.base.ecrire_etat(f"connexion:{cle}", None)
        self._journal("retirée", cle, qui)
        return {"ok": True, "info": info}


class _Provisoire(dict):
    """Un trousseau d'un instant, en mémoire : essayer un mot de passe avant de le garder."""

    def mettre(self, cle: str, valeur: str) -> None:
        self[cle] = valeur

    def lire(self, cle: str) -> str | None:
        return self.get(cle)


def _adresse(url) -> str:
    """Une adresse sans secret : elle est écrite dans les réglages, montrée à l'écran et copiée dans les sauvegardes."""
    url = verifier_adresse(str(url or ""))
    u = urlparse(url)
    if any(re.search(r"key|token|secret|pass|auth|cle|jeton", k, re.I) for k, _ in parse_qsl(u.query, keep_blank_values=True)) or any(
            re.fullmatch(r"(?=.*\d)(?=.*[A-Za-z])\w{32,}", p) for p in re.split(r"[/=&;.-]", f"{u.path}?{u.query}")):
        raise ValueError("cette adresse contient une clé secrète : écris l'adresse sans elle, et la clé dans sa case")
    return url


def _titre(url: str) -> str:
    """https://mcp.exemple.com/mcp → Exemple"""
    hote = (urlparse(url).hostname or "service").split(".")
    if hote[-1].isdigit() or ":" in hote[0]:          # une adresse en chiffres ne fait pas un nom
        return "Service"
    utiles = [p for p in hote[:-1] if p not in ("mcp", "api", "www", "app")] or hote
    return utiles[-1].capitalize()[:40]
