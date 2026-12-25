"""Les mises à jour depuis l'application : demander s'il y a du nouveau, le montrer, et l'installer quand la personne clique.

Rien n'est contacté tant qu'elle n'a pas dit oui, et rien ne s'installe sans son clic. Aucun outil ne mène ici : seules les routes de
web/mises_a_jour.py appellent ce module, avec les protections des réglages sensibles.

Le chemin d'une mise à jour :
1. la liste des versions chez GitHub donne un numéro ; la fiche signée de cette version (signature.py) dit quoi télécharger ;
2. téléchargement, puis taille et empreinte ; on attend que les agents aient fini ; les données sont sauvegardées ;
3. le fichier est contrôlé encore une fois et installé selon le paquet : installateur silencieux (Windows), fichier remplacé (AppImage),
   ou demande de mot de passe du système (.deb) ;
4. la nouvelle version s'ouvre et le dit (« confirmee »). Sinon, sous Windows et pour l'AppImage, l'ancienne est remise en place et rouverte ;
   si la nouvelle avait déjà transformé les données, celles d'avant sont remises aussi (reprendre).

Tout ce qui sert entre les deux versions est dans <programme>/mise-a-jour, hors des données et des sauvegardes.
"""

import errno
import json
import os
import secrets
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

import httpx

from . import application, mise_a_jour_source as source, sauvegarde, signature, systeme
from .config import PROGRAMME
from .fichiers import ecrire_atomique, maintenant
from .produit import PRODUIT
from .signature import Refusee
from .telechargement import Arrete, ErreurTelechargement, telecharger

CLE = "mises-a-jour"              # dans la base : {accepte, contactee, plus_tard: {version, jusqua}}
JOUR = 24 * 3600
REOUVERTURE = 600                 # rouvert plusieurs fois de suite : pas une demande à GitHub à chaque fois
PLUS_TARD = 7 * JOUR              # « Plus tard » : le message ne revient pas avant, sauf pour une version encore plus récente
DELAI = 600                       # la nouvelle version a ce temps pour s'ouvrir et s'afficher ; après, l'ancienne revient
DELAI_ECRAN = 180                 # une fois prête, sa page a ce temps pour s'afficher (un PC lent met parfois plus d'une minute)
MARGE = 700 << 20                 # place pour déplier la nouvelle version à côté de l'ancienne
AIDE_DEB = "installer-mise-a-jour"
HORS_LIGNE = "impossible de joindre GitHub : vérifie ta connexion, puis réessaie"

# Attend la fin de l'ancienne version, ouvre la nouvelle, et remet l'ancienne si la nouvelle ne dit pas qu'elle marche.
RELANCEUR = """#!/bin/sh
d=$1 app=$2 avant=$3 delai=$4
shift 4
n=0
for p; do
    while kill -0 "$p" 2>/dev/null && ! grep -q "^State:.Z" "/proc/$p/status" 2>/dev/null && [ "$n" -lt 900 ]; do sleep 0.1; n=$((n + 1)); done
done
setsid "$app" </dev/null >/dev/null 2>&1 &
neuf=$!
[ -n "$avant" ] || exit 0
n=0
while [ ! -e "$d/confirmee" ] && [ ! -e "$d/echec" ] && kill -0 "$neuf" 2>/dev/null && [ "$n" -lt $((delai * 2)) ]; do
    sleep 0.5; n=$((n + 1))
done
[ -e "$d/confirmee" ] && exit 0
kill -TERM -"$neuf" 2>/dev/null
n=0
while kill -0 -"$neuf" 2>/dev/null && [ "$n" -lt 100 ]; do sleep 0.1; n=$((n + 1)); done
kill -KILL -"$neuf" 2>/dev/null
mv -f "$avant" "$app" || exit 1
setsid "$app" </dev/null >/dev/null 2>&1 &
"""


def dossier() -> Path:
    return systeme.dossier_programme() / "mise-a-jour"


# --- entre deux versions -----------------------------------------------------------------------------

def _note() -> dict:
    try:
        d = json.loads((dossier() / "etat.json").read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _noter(d: dict | None) -> None:
    f = dossier() / "etat.json"
    if d is None:
        f.unlink(missing_ok=True)
    else:
        f.parent.mkdir(parents=True, exist_ok=True)
        ecrire_atomique(f, json.dumps(d, ensure_ascii=False))


def reprendre(donnees: Path) -> None:
    """Au démarrage, avant d'ouvrir les données. L'ancienne version revient après un échec : si la nouvelle avait déjà transformé
    les données, l'ancienne ne saurait plus les lire ; la sauvegarde faite juste avant la mise à jour les remplace."""
    n = _note()
    if a_confirmer():
        (dossier() / "echec").unlink(missing_ok=True)      # d'un essai précédent, coupé par l'arrêt du PC : celui-ci a sa chance
    if n.get("etape") != "installee" or n.get("de") != application.paquet().get("version") or n.get("donnees") != str(donnees):
        return
    from .base import VERSION
    base = donnees / "guilde.sqlite"
    if base.exists() and sauvegarde._version(base) > VERSION:
        try:
            sauvegarde.demander(donnees, sauvegarde.trouver(donnees, str(n.get("sauvegarde"))))
        except (KeyError, ValueError) as e:
            print(f"{PRODUIT} : la sauvegarde d'avant la mise à jour n'a pas pu être remise ({e})", flush=True)


def a_confirmer() -> bool:
    """Cette version vient d'être installée et n'a pas encore montré qu'elle marche."""
    n = _note()
    return n.get("etape") == "installee" and n.get("vers") == application.paquet().get("version")


_confirmation = threading.Lock()
SEANCE = secrets.token_hex(8)     # ce démarrage-ci


def confirmer() -> None:
    """L'écran s'est affiché : cette version marche. Si elle vient d'être installée, l'ancienne peut partir."""
    with _confirmation:                              # deux pages ouvertes en même temps
        _confirmer()


def _confirmer() -> None:
    n = _note()
    if n.get("etape") != "installee" or n.get("seance") == SEANCE:
        return                                       # rien à dire, ou c'est nous qui venons de l'installer : la nouvelle parlera pour elle-même
    version = application.paquet().get("version")
    if version == n.get("vers"):
        if n.get("genre") != "deb" and (dossier() / "echec").exists():
            return                                   # trop tard : l'ancienne est en train de revenir
        (dossier() / "confirmee").touch()
        if n.get("avant"):
            Path(n["avant"]).unlink(missing_ok=True)
        _noter({"etape": "reussie", "version": version})
        if n.get("genre") == "appimage":
            systeme.installer_dans_le_menu(str(version), PROGRAMME / "web" / "statique" / "icone-512.png")
    elif version == n.get("de"):
        _noter({"etape": "annulee", "version": n.get("vers")})
    else:
        _noter(None)
    _menage()


def signaler_echec() -> None:
    """Cette version ne démarre pas : inutile d'attendre pour remettre l'ancienne."""
    with _confirmation:
        if a_confirmer():
            try:
                (dossier() / "echec").touch()
            except OSError:
                pass


def surveiller_l_ecran(page_demandee, navigateur: bool, arret: threading.Event) -> None:
    """Le programme répond, mais la personne voit-elle quelque chose ? La page le dit elle-même (/api/mises-a-jour/affichee). Sans nouvelles
    d'elle, l'ancienne version revient. Dans le navigateur du PC, une page jamais demandée n'est pas la faute de cette version :
    c'est le navigateur qui ne s'est pas ouvert."""
    if arret.wait(DELAI_ECRAN) or not a_confirmer():
        return
    if navigateur and not page_demandee():
        confirmer()
    else:
        print(f"{PRODUIT} : l'interface de la nouvelle version ne s'est pas affichée", flush=True)
        signaler_echec()


def _menage() -> None:
    """Les paquets téléchargés ne servent plus."""
    for f in dossier().glob("paquet-*"):
        try:
            f.unlink()
        except OSError:                             # Windows : l'installateur finit peut-être
            pass


# --- parler à GitHub ------------------------------------------------------------------------------------

def _garder(requete: httpx.Request) -> None:
    """Chaque demande, redirections comprises : HTTPS et les hôtes prévus, rien d'autre. Aucun cookie, aucun identifiant."""
    u = requete.url
    if u.scheme != source.SCHEMA or u.netloc.decode("ascii", "replace") not in source.HOTES or u.userinfo:
        raise Refusee("GitHub renvoie vers une adresse inconnue : refusée, par sécurité")
    for h in ("cookie", "authorization"):
        requete.headers.pop(h, None)


def _client() -> httpx.Client:
    return httpx.Client(follow_redirects=True, max_redirects=5, timeout=httpx.Timeout(20.0), event_hooks={"request": [_garder]},
                        headers={"User-Agent": PRODUIT, "Accept-Encoding": "identity"})


def _recevoir(http: httpx.Client, url: str, maximum: int) -> bytes:
    recu = b""
    with http.stream("GET", url) as r:
        if r.status_code in (403, 429):
            raise ErreurTelechargement("GitHub demande d'attendre un peu : réessaie dans une heure")
        if r.status_code >= 500:
            raise httpx.ReadError(f"le site répond {r.status_code}")
        if r.status_code != 200:
            raise ErreurTelechargement("la liste des versions n'est pas accessible pour l'instant")
        for bloc in r.iter_bytes():
            recu += bloc
            if len(recu) > maximum:
                raise Refusee("GitHub envoie une réponse trop grosse : refusée, par sécurité")
    return recu


def chercher(http: httpx.Client, actuelle: str) -> tuple[dict, bytes, bytes] | None:
    """La version la plus récente après « actuelle » : (fiche lue, fiche, signature). None : rien de neuf.
    Une version finale ne propose jamais une préversion."""
    try:
        liste = json.loads(_recevoir(http, source.LISTE, 8 << 20))
    except ValueError as e:
        raise e if isinstance(e, Refusee) else Refusee("GitHub envoie une réponse illisible") from e
    trouvees = []
    for v in liste if isinstance(liste, list) else []:
        etiquette = v.get("tag_name") if isinstance(v, dict) else None
        if not isinstance(etiquette, str) or v.get("draft") or not etiquette.startswith("v"):
            continue
        try:
            o = signature.ordre(etiquette[1:])
        except Refusee:
            continue
        if o > signature.ordre(actuelle) and (signature.preversion(actuelle) or not signature.preversion(etiquette[1:])):
            trouvees.append((o, etiquette, {x.get("name") for x in v.get("assets") or [] if isinstance(x, dict)}))
    if not trouvees:
        return None
    _, etiquette, fichiers = max(trouvees, key=lambda x: x[0])
    if not {signature.FICHE, signature.SIGNATURE} <= fichiers:
        raise Refusee("la dernière version n'est pas signée : refusée, par sécurité")
    fiche = _recevoir(http, f"{source.FICHIERS}/{etiquette}/{signature.FICHE}", signature.FICHE_MAX)
    sig = _recevoir(http, f"{source.FICHIERS}/{etiquette}/{signature.SIGNATURE}", signature.SIGNATURE_MAX)
    d = signature.lire(fiche, sig)
    if d["version"] != etiquette[1:]:
        raise Refusee("la fiche de cette mise à jour ne correspond pas à sa version : refusée, par sécurité")
    return d, fiche, sig


# --- pour l'interface -------------------------------------------------------------------------------------

class MisesAJour:
    """Une seule par Guilde. dire(etat) : prévient l'interface. arreter() : quitte proprement, la suite est prise en main ailleurs."""

    def __init__(self, g, orch=None, dire=lambda etat: None, arreter=lambda: None, client=_client, attentes=(2, 5, 15, 30)):
        self.g, self.orch, self.dire, self.arreter, self._client, self._attentes = g, orch, dire, arreter, client, attentes
        self.active = True                          # faux : pas dans l'application de bureau
        self.redemander = False                     # le premier lancement est derrière nous : la question passée peut être reposée
        self.travail: dict | None = None
        self._annuler, self._verrou, self._verification = threading.Event(), threading.Lock(), threading.Lock()
        self._dernier_envoi = 0.0

    # --- état et réglage ---

    @property
    def paquet(self) -> dict:
        p = application.paquet()
        try:
            signature.ordre(p.get("version"))
        except Refusee:
            return {}
        return p if p.get("genre") in signature.GENRES else {}

    @property
    def disponible(self) -> bool:
        """Copie de développement ou installation sans paquet : rien n'est proposé."""
        return self.active and bool(self.paquet)

    def _reglage(self) -> dict:
        d = self.g.base.lire_etat(CLE)
        return d if isinstance(d, dict) else {}

    def _regler(self, **k) -> None:
        self.g.base.ecrire_etat(CLE, {**self._reglage(), **k})

    def accepter(self, oui: bool) -> None:
        self._regler(accepte=bool(oui))
        self.g.base.auditer("utilisateur", "", "mises-a-jour", "{}", "vérification acceptée" if oui else "vérification refusée", None)

    def nouvelle(self) -> dict | None:
        """La mise à jour déjà trouvée, signature revérifiée. Oubliée si elle ne concerne plus cette version."""
        p = self.paquet
        try:
            d = signature.lire((dossier() / signature.FICHE).read_bytes(), (dossier() / signature.SIGNATURE).read_bytes())
        except (OSError, Refusee):
            return None
        return d if p and signature.ordre(d["version"]) > signature.ordre(p["version"]) and p["genre"] in d["paquets"] else None

    def etat(self) -> dict:
        if not self.disponible:
            return {"disponible": False}
        r, n, p = self._reglage(), self.nouvelle(), self.paquet
        note = _note()
        tard = r.get("plus_tard") or {}
        return {"disponible": True, "version": p["version"], "genre": p["genre"], "accepte": r.get("accepte"), "contactee": r.get("contactee"),
                "demander": self.redemander and r.get("accepte") is None,
                "nouvelle": n and {"version": n["version"], "date": n["date"], "nouveautes": n["nouveautes"], "poids": n["paquets"][p["genre"]]["taille"]},
                "montrer": bool(n) and r.get("accepte") is True and not (tard.get("version") == n["version"] and time.time() < (tard.get("jusqua") or 0)),
                "travail": self.travail, "page": source.PAGE,
                "resultat": {"fin": note["etape"], "version": note.get("version")} if note.get("etape") in ("reussie", "annulee") else None}

    def _avancer(self, etape: str, **k) -> None:
        self.travail = {"etape": etape, **k}
        self.dire(self.etat())

    def plus_tard(self) -> None:
        if n := self.nouvelle():
            self._regler(plus_tard={"version": n["version"], "jusqua": time.time() + PLUS_TARD})
        if self.travail and self.travail["etape"] in ("erreur", "a_la_main"):
            self.travail = None

    def vu(self) -> None:
        """Le résultat de la dernière mise à jour a été lu."""
        note = _note()
        if note.get("etape") in ("reussie", "annulee"):
            if note["etape"] == "annulee":
                self._regler(plus_tard={"version": note.get("version"), "jusqua": time.time() + PLUS_TARD})      # elle vient de rater : pas tout de suite
            _noter(None)

    # --- chercher ---

    def verifier(self, manuel: bool = False) -> dict:
        """manuel : la personne a cliqué, elle a donc une réponse même quand ça rate. Sinon : silence."""
        if not self.disponible or not (manuel or self._reglage().get("accepte") is True):
            return self.etat()
        with self._verification:
            try:
                with self._client() as http:
                    trouve = chercher(http, self.paquet["version"])
                self._regler(contactee=maintenant(), essai=time.time())
                if self.en_cours():
                    return self.etat()
                d = dossier()
                if trouve:
                    d.mkdir(parents=True, exist_ok=True)
                    for nom, octets in ((signature.FICHE, trouve[1]), (signature.SIGNATURE, trouve[2])):
                        tmp = d / f".{nom}"
                        tmp.write_bytes(octets)
                        systeme.remplacer(tmp, d / nom)
                else:
                    (d / signature.FICHE).unlink(missing_ok=True)
            except httpx.HTTPError as e:            # hors ligne : nouvel essai dans une heure, sans rien dire
                self._regler(essai=time.time() - JOUR + 3600)
                if manuel:
                    raise ValueError(HORS_LIGNE) from e
            except (Refusee, ErreurTelechargement, OSError) as e:
                self._regler(essai=time.time())
                print(f"{PRODUIT} : mise à jour non proposée ({e})", flush=True)
                if manuel:
                    raise ValueError(str(e)) from e
        etat = self.etat()
        if etat["montrer"]:
            self.dire(etat)
        return etat

    def veiller(self, arret: threading.Event, delai: float = 20) -> None:
        """À chaque ouverture, puis au plus une fois par jour, et seulement si la personne l'a accepté."""
        repos = REOUVERTURE
        while not arret.wait(delai):
            delai = 60
            r = self._reglage()
            if self.disponible and r.get("accepte") is True and not self.en_cours() and not 0 <= time.time() - (r.get("essai") or 0) < repos:
                try:
                    self.verifier()
                except Exception as e:  # noqa: BLE001 — la veille ne s'arrête jamais
                    print(f"{PRODUIT} : vérification des mises à jour impossible ({e})", flush=True)
            repos = JOUR

    # --- installer ---

    def en_cours(self) -> bool:
        return bool(self.travail) and self.travail["etape"] not in ("erreur", "a_la_main")

    def installer(self, attendre: bool = False) -> dict:
        """Le clic sur « Mettre à jour ». Un agent travaille : la personne choisit d'abord d'attendre qu'il ait fini."""
        with self._verrou:
            if self.en_cours():
                return self.etat()
            n = self.nouvelle()
            if not self.disponible or n is None:
                raise ValueError("aucune mise à jour à installer : vérifie d'abord")
            if (occupes := self._occupes()) and not attendre:
                return {**self.etat(), "occupes": occupes}
            self._annuler.clear()
            self.travail = {"etape": "telechargement", "fait": 0, "total": n["paquets"][self.paquet["genre"]]["taille"]}
        threading.Thread(target=self._travailler, args=(n,), name="mise-a-jour", daemon=True).start()
        return self.etat()

    def annuler(self) -> None:
        """Possible jusqu'à la sauvegarde. Ce qui est déjà téléchargé reste, pour reprendre."""
        self._annuler.set()

    def _occupes(self) -> list[str]:
        return self.orch.occupes() if self.orch is not None else []

    def _travailler(self, n: dict) -> None:
        genre = self.paquet["genre"]
        p = n["paquets"][genre]
        try:
            fichier = self._telecharger(n, p, genre)
            self._attendre_les_agents()
            self._avancer("sauvegarde")
            copie = sauvegarde.sauvegarder(self.g.cfg.donnees, raison=f"avant-version-{n['version']}")
            self.g.base.auditer("utilisateur", "", "mise-a-jour", "{}", f"{self.paquet['version']} → {n['version']}", None)
            self._avancer("installation")
            note = {"etape": "installee", "seance": SEANCE, "de": self.paquet["version"], "vers": n["version"], "genre": genre,
                    "donnees": str(self.g.cfg.donnees), "sauvegarde": copie.name}
            for f in ("confirmee", "echec"):
                (dossier() / f).unlink(missing_ok=True)
            {"windows": installer_windows, "appimage": installer_appimage, "deb": installer_deb}[genre](fichier, p, note)
            self._avancer("redemarrage", version=n["version"])
            time.sleep(1.2)                         # l'interface l'a affiché
            self.arreter()
            return
        except Arrete:
            fin = None
        except ALaMain as e:
            fin = {"etape": "a_la_main", "texte": str(e)}
        except (Refusee, ErreurTelechargement, ValueError) as e:
            fin = {"etape": "erreur", "texte": str(e)}
        except OSError as e:
            texte = ("il n'y a plus assez de place sur le disque : libères-en, puis réessaie" if e.errno in (errno.ENOSPC, errno.EDQUOT)
                     else "un fichier n'a pas pu être écrit sur ce PC : rien n'a été changé")
            print(f"{PRODUIT} : mise à jour impossible ({e})", flush=True)
            fin = {"etape": "erreur", "texte": texte}
        except Exception as e:  # noqa: BLE001 — la personne doit savoir, et ses agents repartir
            print(f"{PRODUIT} : mise à jour impossible ({type(e).__name__} : {e})", flush=True)
            fin = {"etape": "erreur", "texte": "la mise à jour a échoué : rien n'a été changé"}
        if self.orch is not None:
            self.orch.retenir(False)              # les agents repartent avant qu'on l'annonce
        self.travail = fin
        self.dire(self.etat())

    def _telecharger(self, n: dict, p: dict, genre: str) -> Path:
        if genre == "appimage":
            verifier_dossier_appimage(fichier_appimage())
        d = dossier()
        d.mkdir(parents=True, exist_ok=True)
        cible = d / f"paquet-{n['version']}-{p['nom']}"
        for vieux in d.glob("paquet-*"):
            if vieux.name not in (cible.name, cible.name + ".part"):
                vieux.unlink()
        voulu = p["taille"] + MARGE + sum(f.stat().st_size for f in sauvegarde._fichiers(self.g.cfg.donnees)) + _poids(self.g.cfg.donnees / "guilde.sqlite")
        if min(shutil.disk_usage(x).free for x in (d, self.g.cfg.donnees)) < voulu:
            raise ValueError(f"il faut {voulu / 1e9:.1f} Go libres pour cette mise à jour : fais un peu de place, puis réessaie".replace(".", ",", 1))
        if cible.exists():
            try:
                signature.controler(cible, p)
            except Refusee:
                cible.unlink()

        def avance(fait: int) -> None:
            self.travail = {"etape": "telechargement", "fait": fait, "total": p["taille"]}
            if time.monotonic() - self._dernier_envoi > 0.4:
                self._dernier_envoi = time.monotonic()
                self.dire(self.etat())
        with self._client() as http:
            telecharger(http, f"{source.FICHIERS}/v{n['version']}/{p['nom']}", cible, p["taille"], p["sha256"], avance, self._annuler.is_set, self._attentes)
        self._avancer("controle")
        signature.controler(cible, p)
        return cible

    def _attendre_les_agents(self) -> None:
        """Personne n'est coupé : on attend, puis plus rien de nouveau ne commence."""
        while True:
            if self._annuler.is_set():
                raise Arrete()
            if self.orch is None:
                return
            self.orch.retenir(True)
            occupes = self.orch.occupes()
            if not occupes:
                return
            self.orch.retenir(False)                # il a peut-être besoin d'un autre agent pour finir
            if self.travail != {"etape": "attente", "occupes": occupes}:
                self._avancer("attente", occupes=occupes)
            self._annuler.wait(1)


def _poids(f: Path) -> int:
    return f.stat().st_size if f.exists() else 0


# --- un paquet, une façon ------------------------------------------------------------------------------------

class ALaMain(Exception):
    """Le système n'a pas pu installer : le fichier est là, la personne finit elle-même."""


def _env_neuf() -> dict:
    """L'environnement de la personne, sans ce que l'ancienne version y avait ajouté pour elle."""
    ici = str(PROGRAMME.parent)
    env = {k: v for k, v in os.environ.items() if k not in ("APPIMAGE", "APPDIR", "ARGV0", "OWD", "GUILDE_APPLICATION")}
    env["PATH"] = os.pathsep.join(x for x in env.get("PATH", "").split(os.pathsep) if not x.startswith(ici))
    return env


def _a_attendre() -> list[str]:
    """Nous, et la fenêtre qui nous a lancés."""
    parent = os.getppid()
    return [str(os.getpid()), *([str(parent)] if (systeme.nom_du_processus(parent) or "").lower().startswith(PRODUIT.lower()) else [])]


def _relancer(programme: Path, avant: Path | None) -> None:
    script = dossier() / "relancer.sh"
    script.write_text(RELANCEUR, encoding="utf-8")
    systeme.demarrer(["/bin/sh", str(script), str(dossier()), str(programme), str(avant or ""), str(DELAI), *_a_attendre()], env=_env_neuf(),
                     cwd=Path.home(), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)


def fichier_appimage() -> Path:
    f = Path(os.environ.get("APPIMAGE", ""))
    if not f.is_absolute() or not f.is_file():
        raise ValueError(f"le fichier de {PRODUIT} a été déplacé : ferme {PRODUIT}, rouvre-le, puis réessaie")
    return f.resolve()


def verifier_dossier_appimage(f: Path) -> None:
    if not os.access(f.parent, os.W_OK | os.X_OK):
        raise ValueError(f"{PRODUIT} n'a pas le droit d'écrire dans le dossier où il se trouve. Déplace {f.name} dans ton dossier personnel, ouvre-le de là, puis réessaie.")


def installer_appimage(fichier: Path, attendu: dict, note: dict) -> None:
    f = fichier_appimage()
    verifier_dossier_appimage(f)
    neuf, avant = f.with_name(f".{f.name}.neuf"), f.with_name(f".{f.name}.precedente")
    try:
        shutil.copyfile(fichier, neuf)
        neuf.chmod(0o755)
        with open(neuf, "rb") as lu:
            os.fsync(lu.fileno())
        avant.unlink(missing_ok=True)
        try:
            os.link(f, avant)
        except OSError:                             # clé USB, dossier réseau : pas de liens
            shutil.copy2(f, avant)
        signature.controler(neuf, attendu)
        _noter({**note, "avant": str(avant)})
        systeme.remplacer(neuf, f)
        try:
            _relancer(f, avant)
        except BaseException:
            systeme.remplacer(avant, f)
            raise
    except BaseException:
        _noter(None)
        neuf.unlink(missing_ok=True)
        avant.unlink(missing_ok=True)
        raise


def installer_windows(fichier: Path, attendu: dict, note: dict) -> None:
    """L'installateur attend que nous soyons partis, garde l'ancienne version de côté, installe, rouvre, et la remet si ça ne marche pas."""
    signature.controler(fichier, attendu)
    _noter(note)
    try:
        systeme.demarrer(f'"{fichier}" /S /MAJ="{dossier()}" /D={PROGRAMME.parent}', env=_env_neuf(), cwd=dossier(), stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) | getattr(subprocess, "DETACHED_PROCESS", 0))
    except BaseException:
        _noter(None)
        raise


def installer_deb(fichier: Path, attendu: dict, note: dict) -> None:
    """Le mot de passe est demandé par le système (pkexec) ; mise_a_jour_root.py refait tous les contrôles avec ses propres copies."""
    signature.controler(fichier, attendu)
    pkexec, aide = shutil.which("pkexec"), PROGRAMME.parent / AIDE_DEB
    code = 127
    if pkexec and aide.is_file():
        code = systeme.courir([pkexec, str(aide), str(fichier), str(dossier() / signature.FICHE), str(dossier() / signature.SIGNATURE)],
                              stdin=subprocess.DEVNULL).returncode
    if code == 126:
        raise ValueError("la demande de mot de passe a été fermée : rien n'a été changé")
    if code == 3:
        raise Refusee("le fichier de la mise à jour a été modifié ou est incomplet : refusé, par sécurité")
    if code != 0 or application.paquet().get("version") != note["vers"]:
        ouvert = systeme.demarrer(["xdg-open", str(fichier)], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) if shutil.which("xdg-open") else None
        raise ALaMain("ton système n'a pas pu l'installer tout seul. Le fichier téléchargé vient de s'ouvrir : clique sur Installer, puis quitte et rouvre Flamou" if ouvert
                      else f"ton système n'a pas pu l'installer tout seul. Ouvre ce fichier pour l'installer, puis quitte et rouvre Flamou : {fichier}")
    _noter(note)
    _relancer(Path("/usr/bin") / PRODUIT.lower(), None)
