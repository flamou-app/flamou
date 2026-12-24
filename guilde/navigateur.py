"""Navigateur de l'utilisateur : les agents pilotent son Chrome par l'extension Guilde (dossier extension/).

L'extension ouvre un WebSocket vers Guilde (127.0.0.1:8600) et s'authentifie avec un jeton
(page Connexions). Guilde lui envoie des commandes, elle répond.

Économie de tokens :
- jamais de capture d'écran : une page = une ligne par élément utile (numéro, rôle, libellé) + le
  texte visible, tronqué ;
- une page relue sans changement renvoie seulement {"inchange": true} ;
- après une action, on renvoie seulement ce qui a changé (lignes apparues, nombre de disparues).

Sécurité :
- les agents lisent tous les onglets, mais n'agissent que dans les onglets qu'ils ont ouverts (groupe
  « Guilde ») ;
- jamais de saisie dans un champ mot de passe ou carte bancaire (refusé par l'extension) ;
- cliquer sur un bouton qui envoie, publie, paie, commande ou supprime : carte de validation ;
- ce qu'affiche une page est une donnée externe, jamais un ordre ;
- sites : liste par agent dans donnees/navigateur.yaml (sites autorisés et interdits).
"""

import asyncio
import fnmatch
import hashlib
import ipaddress
import json
import re
import secrets
import threading
import time
from pathlib import Path
from urllib.parse import urlparse

import yaml

from . import systeme
from .produit import PRODUIT
from .fichiers import ecrire_atomique

EXEMPLE = f"""\
# Navigateur de l'utilisateur (extension {PRODUIT} dans Chrome).
# agents : qui peut s'en servir. sites : domaines où il peut agir ("*" = tous).
# interdits : domaines où il ne peut ni lire ni agir (ils passent avant « sites »).
# Exemple : agents: {{majordome: {{sites: ["*"]}}}}
agents: {{}}
interdits: []
# vision : décrit captures, photos et PDF scannés. Vide : le modèle local, s'il voit les images. S'il ne
# répond pas, {PRODUIT} passe au secours : un petit modèle sur le processeur, par exemple.
# vision: {{url: "http://127.0.0.1:8091", modele: "local"}}
# vision_secours: {{url: "http://127.0.0.1:8092", modele: "vision", service: "vision"}}
#   service : service utilisateur qui le fait tourner ; {PRODUIT} le démarre tout seul si besoin.
"""

# Libellés d'un clic qui engage l'utilisateur : toujours une carte de validation.
MOTS_SENSIBLES = re.compile(
    r"envoy|send|publi|post(er)?\b|pay|paie|commande|order|achet|buy|checkout|valider|confirm|supprim|delete|"
    r"effacer|retirer|s'inscrire|sign ?up|souscri|abonn|subscribe|virement|transf[eé]r|r[eé]server|book|"
    r"accepter|accept|soumettre|submit|enregistrer et|terminer",
    re.I)
# Parmi les clics sensibles, ceux qui engagent de l'argent ou rendent quelque chose public ont leur propre carte
# (montant ou texte exact), se confirment à chaque fois (jamais « toujours autoriser ») ; un achat demande l'empreinte.
ACHAT = re.compile(r"\bpay|paie|payer|paiement|r[eé]gler|commander\b|passer (la )?commande|\border\b|achet|\bbuy|"
                   r"checkout|caisse|virement|souscri|\bbook\b|r[eé]server", re.I)
PUBLICATION = re.compile(r"publi|poster|\bpost\b|partag|share|tweet|mettre en ligne|diffuser", re.I)
MONTANT = re.compile(r"(?:[€$£]\s?\d[\d\s.,]*\d|\d[\d\s.,]*\s?(?:€|EUR|\$|£|USD|GBP))(?!\w)")
TOTAL = re.compile(r"total|à payer|a payer|montant|amount due|order total|grand total|net à payer", re.I)
DELAI = 30.0
ATTENTE_RECONNEXION = 20.0
MAX_AJOUTS = 40


def _domaine(url: str) -> str:
    return (urlparse(url).hostname or "").lower().removeprefix("www.")


def guilde_elle_meme(url: str) -> bool:
    """L'interface de Guilde : l'utilisateur y est connecté, un agent y accepterait ses propres cartes."""
    from .web import reglages_reseau
    from .web.reseau import DNS_TAILSCALE, _source_vers
    u = urlparse(url)
    try:
        port = u.port or {"http": 80, "https": 443}.get(u.scheme)
    except ValueError:
        return True
    r, hote = reglages_reseau(), (u.hostname or "").lower().rstrip(".")
    if port != r["port"]:
        return False
    try:
        ip = ipaddress.ip_address(hote)
        boucle = ip.is_loopback or ip.is_unspecified or getattr(ip, "ipv4_mapped", None) is not None
    except ValueError:
        boucle = hote.endswith("localhost") or re.fullmatch(r"[\dxa-f.]+", hote) is not None     # 127.1, 2130706433, 0x7f.1
    return boucle or hote in r["hotes"] or hote in (r["lan_ip"], _source_vers(DNS_TAILSCALE))


def _correspond(domaine: str, motif: str) -> bool:
    motif = motif.lower().removeprefix("www.")
    return motif == "*" or domaine == motif or domaine.endswith("." + motif) or fnmatch.fnmatch(domaine, motif)


class Pont:
    """Relie Guilde à l'extension. Les outils (fil de l'orchestrateur) attendent la réponse ici."""

    def __init__(self, donnees: Path, base):
        self.donnees = donnees
        self.fichier = donnees / "navigateur.yaml"
        self.base = base
        self._ws = None
        self._boucle: asyncio.AbstractEventLoop | None = None
        self._attentes: dict[str, tuple[threading.Event, dict]] = {}
        self._pages: dict[int, dict] = {}      # onglet → dernière lecture {lignes, libelles, empreinte}
        self.connecte_le: float | None = None
        self.competences = None
        self.modele_local = None         # le modèle en service, s'il voit les images et qu'aucun autre n'est réglé (app.py)
        # onglet → agent qui y travaille et sa dernière action (écran en direct) ; gardé après un redémarrage
        self.activite: dict[int, dict] = {int(k): v for k, v in (base.lire_etat("navigateur:activite", {}) or {}).items()}
        self._flux: dict[int, dict] = {}       # onglet → dernière image du direct et spectateurs
        self.sur_competence = None       # prévient l'utilisateur qu'une compétence est apprise
        self._saisies: dict[int, dict[int, tuple[str, str]]] = {}   # onglet → champ → (libellé, texte écrit)

    # --- réglages et appairage ----------------------------------------------------

    def creer_exemple(self) -> None:
        if not self.fichier.exists():
            ecrire_atomique(self.fichier, EXEMPLE)

    def config(self) -> dict:
        if not self.fichier.exists():
            return {}
        return yaml.safe_load(self.fichier.read_text(encoding="utf-8")) or {}

    def nouveau_jeton(self) -> str:
        jeton = "gn_" + secrets.token_urlsafe(24)
        self.base.ecrire_etat("navigateur:jeton", hashlib.sha256(jeton.encode()).hexdigest())
        return jeton

    def oublier_jeton(self) -> None:
        """L'extension est déconnectée, et son code ne marche plus."""
        self.base.ecrire_etat("navigateur:jeton", None)
        ws, self._ws = self._ws, None
        if ws is not None and self._boucle is not None:
            asyncio.run_coroutine_threadsafe(ws.close(code=4401), self._boucle)

    def regler_agent(self, agent: str, acces: bool) -> None:
        """Donne le navigateur à cet agent (tous les sites, sauf les interdits), ou le lui retire."""
        texte = self.fichier.read_text(encoding="utf-8") if self.fichier.exists() else ""
        c = yaml.safe_load(texte) or {}
        agents = c["agents"] = dict(c.get("agents") or {})
        if acces:
            agents.setdefault(agent, {"sites": ["*"]})
        else:
            agents.pop(agent, None)
        from .permissions import avec_entete
        ecrire_atomique(self.fichier, avec_entete(texte, c))

    def jeton_valide(self, jeton: str) -> bool:
        attendu = self.base.lire_etat("navigateur:jeton")
        return bool(attendu) and secrets.compare_digest(attendu, hashlib.sha256(str(jeton).encode()).hexdigest())

    def verifier_acces(self, agent: str, url: str | None = None) -> None:
        c = self.config()
        regle = (c.get("agents") or {}).get(agent)
        if regle is None:
            raise ValueError("tu n'as pas accès au navigateur de l'utilisateur : demande-lui (page Connexions)")
        if url:
            if guilde_elle_meme(url):
                raise ValueError(f"l'interface de {PRODUIT} est réservée à l'utilisateur : aucun agent n'y va")
            d = _domaine(url)
            if any(_correspond(d, m) for m in c.get("interdits") or []):
                raise ValueError(f"site interdit par l'utilisateur : {d}")
            if not any(_correspond(d, m) for m in regle.get("sites") or []):
                raise ValueError(f"site non autorisé pour toi : {d} (sites : {', '.join(regle.get('sites') or [])})")

    # --- connexion (côté serveur web, boucle asyncio) ------------------------------

    @property
    def connecte(self) -> bool:
        return self._ws is not None

    async def servir(self, ws) -> None:
        """Tient la connexion d'une extension authentifiée ; une seule à la fois (la dernière gagne)."""
        ancien = self._ws
        self._ws, self._boucle, self.connecte_le = ws, asyncio.get_running_loop(), time.time()
        if ancien is not None:
            try:
                await ancien.close()
            except Exception:  # noqa: BLE001
                pass
        try:
            while True:
                d = json.loads(await ws.receive_text())
                if d.get("type") == "ping":
                    self.base.ecrire_etat("navigateur:vu", time.time())
                    continue
                if d.get("type") == "image":
                    self._image_recue(int(d.get("onglet") or 0), d.get("data") or "")
                    continue
                if d.get("type") == "enregistrement":
                    await ws.send_text(json.dumps({"type": "enregistre", **self._recevoir_enregistrement(d)},
                                                  ensure_ascii=False))
                    continue
                attente = self._attentes.get(str(d.get("id")))
                if attente:
                    attente[1].update(d)
                    attente[0].set()
        finally:
            if self._ws is ws:
                self._ws = None
                for ev, rep in list(self._attentes.values()):
                    rep.setdefault("erreur", "l'extension s'est déconnectée")
                    ev.set()

    def _recevoir_enregistrement(self, d: dict) -> dict:
        """L'utilisateur a montré une manipulation : elle devient une compétence (voir competences.py)."""
        if self.competences is None:
            return {"erreur": "compétences indisponibles"}
        try:
            nom = self.competences.enregistrer(str(d.get("nom", "")), str(d.get("description", "")), d.get("etapes") or [])
        except ValueError as e:
            return {"erreur": str(e)}
        self.base.auditer("utilisateur", "", "competence", json.dumps({"nom": nom}), "compétence apprise", None)
        if self.sur_competence:
            self.sur_competence(nom)
        return {"ok": True, "nom": nom}

    def demander(self, action: str, delai: float = DELAI, **args) -> dict:
        """Envoie une commande à l'extension et attend sa réponse (appelé depuis un autre fil)."""
        fin = time.monotonic() + ATTENTE_RECONNEXION   # coupure brève (redémarrage, veille de Chrome) : on patiente
        while (self._ws is None or self._boucle is None) and time.monotonic() < fin:
            time.sleep(0.5)
        if self._ws is None or self._boucle is None:
            raise ValueError(f"le navigateur de l'utilisateur n'est pas connecté (Chrome fermé ou extension {PRODUIT} arrêtée)")
        n = secrets.token_hex(6)
        ev, rep = threading.Event(), {}
        self._attentes[n] = (ev, rep)
        try:
            asyncio.run_coroutine_threadsafe(
                self._ws.send_text(json.dumps({"id": n, "action": action, **args}, ensure_ascii=False)),
                self._boucle).result(5)
            if not ev.wait(delai):
                raise ValueError(f"le navigateur n'a pas répondu en {int(delai)} s")
        finally:
            self._attentes.pop(n, None)
        if rep.get("erreur"):
            raise ValueError(str(rep["erreur"]))
        return rep.get("resultat") or {}

    # --- lecture compacte et différences -------------------------------------------

    def _memoriser(self, onglet: int, page: dict) -> dict:
        """Garde la lecture pour la comparaison suivante et les libellés des éléments (contrôle des clics)."""
        lignes = page.get("elements", [])
        precedent = self._pages.get(onglet)
        empreinte = hashlib.sha1(json.dumps([page.get("url"), lignes, page.get("texte")]).encode()).hexdigest()
        libelles = {}
        for l in lignes:
            m = re.match(r"\[(\d+)\] (\S+) \"(.*?)\"", l)
            if m:
                libelles[int(m.group(1))] = (m.group(2), m.group(3))
        # Liens dans le texte : « fab lab[8] » → l'élément 8 est un lien « fab lab ».
        for m in re.finditer(r"([^\[\]\n]{1,40})\[(\d+)\]", page.get("texte", "")):
            libelles.setdefault(int(m.group(2)), ("lien", m.group(1).strip()))
        self._pages[onglet] = {"lignes": lignes, "libelles": libelles, "empreinte": empreinte,
                               "url": page.get("url", ""), "texte": page.get("texte", "")}
        return {"precedent": precedent, "empreinte": empreinte}

    def lire(self, onglet: int, tout: bool = False) -> dict:
        page = self.demander("lire", onglet=int(onglet), tout=bool(tout))
        m = self._memoriser(int(onglet), page)
        if m["precedent"] and m["precedent"]["empreinte"] == m["empreinte"]:
            return {"onglet": onglet, "inchange": True}
        return {"onglet": onglet, **{k: page[k] for k in ("titre", "url", "position") if k in page},
                "elements": "\n".join(page.get("elements", [])), "texte": page.get("texte", "")}

    def apres_action(self, onglet: int, reponse: dict) -> dict:
        """Ce qui a changé après une action : lignes apparues, nombre de lignes disparues, nouveau texte."""
        page = reponse.get("page") or {}
        avant = self._pages.get(int(onglet))
        self._memoriser(int(onglet), page)
        out = {"ok": True, "onglet": onglet, **{k: page[k] for k in ("titre", "url") if k in page}}
        if not avant or avant["url"] != page.get("url"):
            out.update(elements="\n".join(page.get("elements", [])), texte=page.get("texte", ""))
            return out
        a, b = set(avant["lignes"]), page.get("elements", [])
        ajouts = [l for l in b if l not in a]
        out["nouveaux_elements"] = "\n".join(ajouts[:MAX_AJOUTS]) + (
            f"\n… (+{len(ajouts) - MAX_AJOUTS})" if len(ajouts) > MAX_AJOUTS else "")
        out["elements_disparus"] = len(a - set(b))
        if page.get("texte") != avant["texte"]:
            out["texte"] = page.get("texte", "")
        if not ajouts and out["elements_disparus"] == 0 and "texte" not in out:
            out["info"] = "rien n'a changé à l'écran"
        return out

    def libelle(self, onglet: int, ref: int) -> tuple[str, str] | None:
        p = self._pages.get(int(onglet))
        return p["libelles"].get(int(ref)) if p else None

    def envoi_possible(self, onglet, champ, bouton) -> bool:
        """nav_envoyer_message passe toujours par une carte, une fois le champ et le bouton connus (lus).
        Sinon, l'outil refuse tout de suite (« lis d'abord la page ») : pas de carte inutile."""
        try:
            return all(self.libelle(int(onglet), int(x)) is not None for x in (champ, bouton))
        except (TypeError, ValueError):
            return False

    def ecriture_sensible(self, onglet, ref, entree) -> bool:
        """Entrée dans un champ peut envoyer un message ou un formulaire : carte, sauf pour une recherche."""
        if not entree:
            return False
        try:
            lib = self.libelle(int(onglet), int(ref))
        except (TypeError, ValueError):
            return True
        return lib is not None and not re.search(r"recherch|search|cherch|rechercher|query|\bq\b|filtr|ville|adresse",
                                            lib[1], re.I)

    def clic_sensible(self, onglet, ref) -> bool:
        """Un clic qui engage l'utilisateur (envoyer, payer, publier…) ou dont on ne connaît pas la cible."""
        try:
            lib = self.libelle(int(onglet), int(ref))
        except (TypeError, ValueError):
            return True
        if lib is None:
            return False     # cible inconnue : l'outil refuse de cliquer à l'aveugle (« lis d'abord la page »)
        role, texte = lib
        return bool(MOTS_SENSIBLES.search(texte) or ACHAT.search(texte) or PUBLICATION.search(texte)) or role == "envoi"

    def noter_saisie(self, onglet: int, ref: int, texte: str) -> None:
        """Ce qu'un agent a écrit dans un champ : la carte « publier » montre le texte exact qui partira."""
        lib = self.libelle(onglet, ref)
        self._saisies.setdefault(int(onglet), {})[int(ref)] = (lib[1] if lib else f"[{ref}]", str(texte))

    def genre_clic(self, onglet, ref) -> str | None:
        """achat, publication, ou None (autre clic)."""
        try:
            lib = self.libelle(int(onglet), int(ref))
        except (TypeError, ValueError):
            return None
        if lib is None:
            return None
        return "achat" if ACHAT.search(lib[1]) else "publication" if PUBLICATION.search(lib[1]) else None

    def details_clic(self, onglet, ref) -> dict | None:
        """Ce que la carte montre à l'utilisateur : pour un achat, le montant lu sur la page (au mieux : la page reste la
        référence) ; pour une publication, le texte écrit par l'agent dans les champs de l'onglet."""
        genre = self.genre_clic(onglet, ref)
        if genre is None:
            return None
        o = int(onglet)
        page = self._pages.get(o) or {}
        url = page.get("url", "")
        d = {"genre": genre, "site": _domaine(url) if url else "", "url": url,
             "bouton": (self.libelle(o, int(ref)) or ("", ""))[1], "onglet": o}
        if genre == "achat":
            lignes = [l.strip() for l in page.get("texte", "").splitlines() if l.strip()]
            prix, total = [], None
            for i, l in enumerate(lignes):
                if MONTANT.search(l):
                    prix.append(l[:160])
                    if TOTAL.search(l) or (i and TOTAL.search(lignes[i - 1]) and not MONTANT.search(lignes[i - 1])):
                        total = MONTANT.findall(l)[-1].strip()      # le dernier « total » de la page : souvent le bon
            d.update(total=total, prix=prix[:12])
        else:
            d["textes"] = [{"champ": c, "texte": t} for c, t in (self._saisies.get(o) or {}).values()]
        return d

    # --- vision (recours) ---------------------------------------------------------------

    @staticmethod
    def _demarrer_vision(v: dict, httpx) -> None:
        """Si le modèle de vision dort et qu'il a un service (vision.service), Guilde le
        démarre tout seul et attend qu'il réponde. Guilde ne lance jamais llama-server lui-même."""
        base = v["url"].rstrip("/")
        try:
            if httpx.get(f"{base}/health", timeout=3).status_code == 200:
                return
        except httpx.HTTPError:
            pass
        if not v.get("service"):
            raise ValueError("le modèle de vision ne répond pas (et aucun service à démarrer n'est déclaré)")
        systeme.demarrer_service_utilisateur(str(v["service"]))
        fin = time.monotonic() + float(v.get("demarrage_s", 120))
        while time.monotonic() < fin:
            try:
                if httpx.get(f"{base}/health", timeout=3).status_code == 200:
                    return
            except httpx.HTTPError:
                pass
            time.sleep(2)
        raise ValueError(f"le modèle de vision ({v['service']}) n'a pas démarré à temps")

    def voir(self, onglet: int, question: str) -> str:
        """Fait décrire l'écran d'un onglet par le modèle de vision."""
        self._peut_voir()
        image = self.demander("capture", onglet=int(onglet), delai=45).get("image", "")
        return self.decrire(image, "Décris en français cette page web. Lis les textes et les boutons, sois factuel. "
                                   f"Question : {question or 'que montre la page ?'}")

    def _peut_voir(self, outil_texte: str = "nav_lire") -> None:
        if (self.config().get("vision") or {}).get("url") or (self.modele_local is not None and self.modele_local.voit):
            return
        self._vision_config(outil_texte)

    def _vision_config(self, outil_texte: str = "nav_lire") -> dict:
        v = self.config().get("vision") or {}
        if not v.get("url"):
            cible = "la page" if outil_texte == "nav_lire" else "l'écran"
            raise ValueError("pas de modèle de vision branché (l'utilisateur doit en brancher un) : "
                             f"lis {cible} en texte avec {outil_texte}")
        return v

    def decrire(self, image: str, consigne: str, au_plus: int = 200) -> str:
        """Une image (data-URL) décrite par le modèle de vision. Réglage : vision: {url: http://127.0.0.1:PORT,
        modele: …} dans navigateur.yaml (serveur compatible OpenAI). Sert aussi aux photos
        envoyées par l'utilisateur. Par le modèle local : ~17 s par image (les autres agents attendent). Si la vision principale
        échoue (mode grand contexte : « image input is not supported »), on passe à vision_secours :
        petit modèle sur le processeur, ~30 s, jusqu'à ~100 s quand le modèle local écrit déjà. au_plus : tokens de la
        réponse (une description tient dans 200 ; le texte d'une page entière, non)."""
        if not (self.config().get("vision") or {}).get("url") and self.modele_local is not None and self.modele_local.voit:
            from .llm import ErreurModele, ServeurIndisponible
            try:
                return self.modele_local.decrire(image, consigne, max_tokens=au_plus)
            except (ErreurModele, ServeurIndisponible) as e:
                raise ValueError(f"le modèle local n'a pas pu lire l'image ({e})") from e
        v = self._vision_config()
        secours = self.config().get("vision_secours")
        try:
            return self._decrire(v, image, consigne, au_plus)
        except ValueError:
            if not secours or not secours.get("url") or secours == v:
                raise
            return self._decrire(secours, image, consigne, au_plus)

    def _decrire(self, v: dict, image: str, consigne: str, au_plus: int = 200) -> str:
        import httpx
        self._demarrer_vision(v, httpx)
        from .llm import place_annexe
        corps = {"model": v.get("modele", "vision"), "max_tokens": max(int(v.get("max_tokens", 200)), au_plus), "temperature": 0.1,
                 "chat_template_kwargs": {"enable_thinking": False},
                 "messages": [{"role": "user", "content": [
                     {"type": "text", "text": consigne}, {"type": "image_url", "image_url": {"url": image}}]}]}
        # Sur le modèle local : la place réservée aux appels annexes, jamais celle d'un agent (sa mémoire de travail serait effacée).
        if (place := place_annexe(v["url"])) is not None:
            corps["id_slot"] = place
        try:
            r = httpx.post(f"{v['url'].rstrip('/')}/v1/chat/completions", timeout=float(v.get("delai_s", 150)), json=corps)
        except httpx.HTTPError as e:
            raise ValueError(f"modèle de vision injoignable ou trop lent ({type(e).__name__})") from e
        if r.status_code >= 400:
            raise ValueError(f"modèle de vision : HTTP {r.status_code} {r.text[:200]}")
        return (r.json()["choices"][0]["message"].get("content") or "").strip()

    # --- écran en direct ------------------------------------------------------------------

    def noter_activite(self, onglet: int, agent: str, action: str) -> None:
        self.activite[int(onglet)] = {"agent": agent, "action": action, "quand": time.time()}
        self.base.ecrire_etat("navigateur:activite", self.activite)

    def onglets_agents(self) -> list[dict]:
        """Les onglets ouverts par les agents, avec qui y travaille et sa dernière action."""
        out = []
        for o in self.demander("onglets").get("onglets", []):
            if o.get("guilde"):
                act = self.activite.get(o["id"], {})
                out.append({**o, **{k: act[k] for k in ("agent", "action", "quand") if k in act}})
        ouverts = {o["id"] for o in out}
        if any(n not in ouverts for n in self.activite):          # onglets fermés : on oublie
            self.activite = {n: v for n, v in self.activite.items() if n in ouverts}
            self.base.ecrire_etat("navigateur:activite", self.activite)
        return sorted(out, key=lambda o: -o.get("quand", 0))

    def image(self, onglet: int, largeur: int = 900) -> bytes:
        import base64
        d = self.demander("capture", onglet=int(onglet), qualite=55, largeur=int(largeur), delai=15)
        return base64.b64decode(d.get("image", "").split(",", 1)[-1])

    # --- flux en direct (diffusion d'écran de Chrome, relayée en MJPEG) ---------------------

    def _image_recue(self, onglet: int, data: str) -> None:
        import base64
        try:
            image = base64.b64decode(data)
        except ValueError:
            return
        f = self._flux.setdefault(onglet, {"image": b"", "n": 0, "spectateurs": 0, "cond": asyncio.Condition()})
        f["image"], f["n"] = image, f["n"] + 1

        async def prevenir():
            async with f["cond"]:
                f["cond"].notify_all()
        asyncio.ensure_future(prevenir())

    async def flux(self, onglet: int, largeur: int = 1000):
        """Générateur MJPEG : une image à chaque changement à l'écran (10 par seconde au plus)."""
        onglet = int(onglet)
        f = self._flux.setdefault(onglet, {"image": b"", "n": 0, "spectateurs": 0, "cond": asyncio.Condition()})
        f["spectateurs"] += 1
        await asyncio.to_thread(self.demander, "flux_debut", onglet=onglet, largeur=int(largeur), qualite=50)
        vu, dernier_garde = -1, time.monotonic()
        try:
            while True:
                async with f["cond"]:
                    try:
                        await asyncio.wait_for(f["cond"].wait_for(lambda: f["n"] != vu), 1.0)
                    except asyncio.TimeoutError:
                        pass
                if f["n"] == vu:
                    # Chrome ne redessine pas un onglet en arrière-plan : la diffusion se tait. On force une capture
                    # (elle marche même en arrière-plan) et on ne l'envoie que si l'écran a changé.
                    try:
                        d = await asyncio.to_thread(self.demander, "capture", onglet=onglet, qualite=50, largeur=int(largeur),
                                                    delai=10)
                        import base64
                        image = base64.b64decode(d.get("image", "").split(",", 1)[-1])
                        if image and image != f["image"]:
                            f["image"], f["n"] = image, f["n"] + 1
                    except ValueError:
                        pass
                if time.monotonic() - dernier_garde > 5:
                    dernier_garde = time.monotonic()
                    await asyncio.to_thread(self.demander, "flux_garder", onglet=onglet)
                if f["image"] and f["n"] != vu:
                    vu = f["n"]
                    yield (b"--image\r\nContent-Type: image/jpeg\r\nContent-Length: " + str(len(f["image"])).encode()
                           + b"\r\n\r\n" + f["image"] + b"\r\n")
                    await asyncio.sleep(0.1)
        finally:
            f["spectateurs"] -= 1
            if f["spectateurs"] <= 0 and self.connecte:
                try:
                    await asyncio.to_thread(self.demander, "flux_fin", onglet=onglet)
                except ValueError:
                    pass
