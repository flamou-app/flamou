"""Banc d'agent sur plusieurs tours (feuille de route 3.1) : des scénarios complets joués par un agent dans une Guilde
jetable, contre un Forge d'essai isolé, avec le résultat final vérifié.

Chaque scénario part d'une Guilde neuve (dossier temporaire) où sont copiés la fiche, la carte et le savoir de départ
des agents en service (ou une fiche à essayer) : même socle que dans la vraie Guilde, sans ses souvenirs ni ses
conversations, pour que deux passages se comparent. Les messages de l'utilisateur sont publiés un par un ; chaque fois, le
banc attend que l'équipe ait fini (tours, tâches déléguées, compactages), puis note la réponse, les outils appelés et
les dimensions de la pièce. À la fin, il vérifie le résultat dans Forge lui-même (verifier_cotes, tranchage, outils
interdits…) au lieu de croire l'agent sur parole. Rapport : docs/bancs/<date>-<étiquette>.md (+ .json).

Forge d'essai : FORGE_DONNEES / FORGE_CONFIG dans ~/Forge-essais, port 8766 — jamais ~/Forge. Ses projets repartent
de zéro à chaque passage ; ses bobines sont copiées de celles de l'utilisateur ; pas d'imprimante (ni adresse ni numéro).

Le banc fait travailler le modèle pour de vrai ( plusieurs minutes par scénario). Règle : il ne tourne sur le
serveur du modèle local que lancé par l'utilisateur (guilde banc). Les tests le jouent avec un faux modèle et un faux Forge.
"""

import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
from pathlib import Path

import httpx
import yaml

from .config import RACINE, Config
from .fichiers import ecrire_atomique, maintenant

SCENARIOS = RACINE / "bancs" / "scenarios.yaml"
RAPPORTS = RACINE / "docs" / "bancs"
FORGE_ESSAIS = Path(os.environ.get("GUILDE_FORGE_ESSAIS", "~/Forge-essais")).expanduser()


def depot_forge(donnees: Path | None) -> Path | None:
    """Le code de Forge : GUILDE_FORGE_DEPOT, sinon le projet « forge » de projets.yaml."""
    if choisi := os.environ.get("GUILDE_FORGE_DEPOT"):
        return Path(choisi).expanduser()
    f = donnees / "projets.yaml" if donnees else None
    try:
        c = yaml.safe_load(f.read_text(encoding="utf-8")) if f and f.exists() else None
    except yaml.YAMLError:
        c = None
    chemin = ((c or {}).get("forge") or {}).get("chemin") if isinstance(c, dict) else None
    return Path(str(chemin)).expanduser() if chemin else None


FORGE_PERSO = Path("~/Forge").expanduser()
PORT_ESSAI = 8766
TYPES_TRAVAIL = ("message", "tour", "compactage")
TRANCHAGES = {"trancher", "preparer_impression"}
CREATIONS = {"utiliser_gabarit", "ecrire_code_cao", "executer_code_cao", "generer", "transformer", "booleen",
             "decouper", "orienter", "importer_fichier", "inserer_piece_bibliotheque"}
DIMENSIONS = re.compile(r"(\d+(?:[.,]\d+)?)\s*×\s*(\d+(?:[.,]\d+)?)\s*×\s*(\d+(?:[.,]\d+)?)\s*mm")


class ErreurBanc(Exception):
    pass


# --- Forge d'essai ------------------------------------------------------------------------------------------------

class ForgeEssai:
    """Un Forge isolé pour le banc : ses données et ses réglages à lui (~/Forge-essais), sur le port 8766.
    Celui de l'utilisateur (~/Forge, port 8765) n'est jamais touché, même ouvert en même temps."""

    def __init__(self, dossier: Path = FORGE_ESSAIS, depot: Path | None = None, port: int = PORT_ESSAI,
                 config_perso: Path = Path("~/.config/forge/config.json").expanduser()):
        self.dossier = Path(dossier).expanduser()
        self.depot = Path(depot).expanduser() if depot else None
        self.port = port
        self.config_perso = config_perso
        self.processus: subprocess.Popen | None = None

    @property
    def donnees(self) -> Path:
        return self.dossier / "donnees"

    @property
    def config(self) -> Path:
        return self.dossier / "config"

    def preparer(self) -> None:
        if self.dossier.resolve() == FORGE_PERSO.resolve() or FORGE_PERSO.resolve() in self.donnees.resolve().parents \
                or self.donnees.resolve() == FORGE_PERSO.resolve():
            raise ErreurBanc("le Forge d'essai ne doit jamais utiliser ~/Forge")
        shutil.rmtree(self.donnees / "projets", ignore_errors=True)        # chaque passage repart de zéro
        self.donnees.mkdir(parents=True, exist_ok=True)
        self.config.mkdir(parents=True, exist_ok=True)
        if (FORGE_PERSO / "bobines.json").exists():
            shutil.copy(FORGE_PERSO / "bobines.json", self.donnees / "bobines.json")
        # Les moteurs installés (CAO, image → 3D…) sont des programmes, pas des données : liens vers ceux de l'utilisateur
        # (rien n'y est écrit pendant un banc). Ses pièces modèles perso sont copiées (une ajoutée au banc reste ici).
        (self.donnees / "modeles").mkdir(exist_ok=True)
        for m in (FORGE_PERSO / "modeles").iterdir() if (FORGE_PERSO / "modeles").is_dir() else []:
            lien = self.donnees / "modeles" / m.name
            if not lien.exists() and not lien.is_symlink():
                lien.symlink_to(m, target_is_directory=True)
        perso = self.config_perso.parent / "gabarits"
        if perso.is_dir():
            shutil.copytree(perso, self.config / "gabarits", dirs_exist_ok=True)
        c = {}
        if self.config_perso.exists():
            try:
                c = json.loads(self.config_perso.read_text(encoding="utf-8"))
            except ValueError:
                c = {}
        imprimante = {k: v for k, v in (c.get("imprimante") or {}).items() if k not in ("ip", "sn", "code")}
        c.update(imprimante=imprimante, agent={"autonomie": "autonome"})     # pas d'imprimante, pas d'agent Guilde
        c.pop("projet_courant", None)
        ecrire_atomique(self.config / "config.json", json.dumps(c, indent=2, ensure_ascii=False))

    def _sante(self) -> bool:
        try:
            return httpx.get(f"http://127.0.0.1:{self.port}/api/sante", timeout=2).status_code == 200
        except httpx.HTTPError:
            return False

    def lancer(self, delai: float = 90) -> None:
        if self._sante():
            raise ErreurBanc(f"le port {self.port} est déjà pris : ferme l'autre Forge d'essai d'abord")
        self.preparer()
        if self.depot is None:
            raise ErreurBanc("code de Forge introuvable : ajoute le projet « forge » à projets.yaml, ou règle GUILDE_FORGE_DEPOT")
        python = self.depot / "backend" / ".venv" / "bin" / "python"
        if not python.exists():
            raise ErreurBanc(f"Forge introuvable : {python}")
        env = {**os.environ, "FORGE_DONNEES": str(self.donnees), "FORGE_CONFIG": str(self.config)}
        self._journal = open(self.dossier / "forge.log", "ab")
        self.processus = subprocess.Popen([str(python), "-m", "forge_backend", "--port", str(self.port)],
                                          cwd=self.depot / "backend", env=env, stdout=self._journal,
                                          stderr=subprocess.STDOUT)
        fin = time.monotonic() + delai
        while time.monotonic() < fin:
            if self.processus.poll() is not None:
                raise ErreurBanc(f"le Forge d'essai s'est arrêté au démarrage (voir {self.dossier / 'forge.log'})")
            if self._sante():
                return
            time.sleep(0.5)
        self.arreter()
        raise ErreurBanc(f"le Forge d'essai ne répond pas après {delai:.0f} s")

    def serveur(self) -> dict:
        """Entrée d'outils-mcp.yaml qui mène à ce Forge (jeton créé par Forge dans son propre dossier de réglages)."""
        return {"url": f"http://127.0.0.1:{self.port}/mcp/", "jeton_fichier": str(self.config / "mcp-jeton"),
                "entete_jeton": "X-Forge-Jeton", "entetes": {"X-Forge-Origine": "guilde"}}

    def arreter(self) -> None:
        if self.processus is not None and self.processus.poll() is None:
            self.processus.terminate()
            try:
                self.processus.wait(10)
            except subprocess.TimeoutExpired:
                self.processus.kill()
        self.processus = None


# --- modèle compté ------------------------------------------------------------------------------------------------

class _ModeleCompte:
    """Le modèle partagé par tous les scénarios : compte requêtes et jetons ; jamais fermé par une Guilde jetable.
    place : force une place de travail (les essais du Forgeron prennent la place annexe, jamais celle d'un agent)."""

    def __init__(self, llm, place: int | None = None):
        self._llm = llm
        self.place = place
        self.requetes = 0
        self.lus = 0
        self.ecrits = 0
        self._verrou = threading.Lock()

    def __getattr__(self, nom):
        return getattr(self._llm, nom)

    def _compter(self, rep) -> None:
        t = getattr(rep, "timings", None) or {}
        with self._verrou:
            self.requetes += 1
            self.lus += int(t.get("prompt_n") or 0)
            self.ecrits += int(t.get("predicted_n") or 0)

    def discuter(self, *a, **k):
        if self.place is not None:
            k["slot"] = self.place
        rep = self._llm.discuter(*a, **k)
        self._compter(rep)
        return rep

    def rechauffer(self, *a, **k):
        if self.place is not None:
            k["slot"] = self.place
        return self._llm.rechauffer(*a, **k)

    def fermer(self) -> None:
        pass


# --- scénarios ----------------------------------------------------------------------------------------------------

def charger_scenarios(fichier: Path = SCENARIOS, choisis: list[str] | None = None) -> list[dict]:
    tous = yaml.safe_load(Path(fichier).read_text(encoding="utf-8")) or []
    for s in tous:
        if not s.get("id") or not s.get("messages") or not s.get("agent"):
            raise ErreurBanc(f"scénario incomplet (id, agent, messages) : {s}")
    if choisis:
        inconnus = set(choisis) - {s["id"] for s in tous}
        if inconnus:
            raise ErreurBanc(f"scénarios inconnus : {', '.join(sorted(inconnus))} "
                             f"(disponibles : {', '.join(s['id'] for s in tous)})")
        tous = [s for s in tous if s["id"] in choisis]
    return tous


class Banc:
    def __init__(self, llm, agents_source: Path, forge: dict | None = None, fiches: dict[str, Path] | None = None,
                 delai: float = 1800, place: int | None = None, sur_progres=lambda texte: None,
                 travail: Path | None = None, acces: dict[str, dict] | None = None,
                 collegues: dict[str, Path] | None = None):
        """agents_source : le dossier « agents » d'où copier fiches, cartes et savoir (en général donnees/agents).
        forge : entrée outils-mcp.yaml vers le Forge d'essai (url + jeton, ou commande d'un faux Forge), ou None.
        fiches : {agent: chemin} pour essayer une autre fiche (un brouillon, une variante) à la place de celle en service.
        acces : {agent: proposition du Forgeron} — familles d'outils et applications d'un agent pas encore installé.
        collegues : {agent: dossier de sa fiche} — joignables (annuaire, deleguer) mais figés : seul l'agent essayé
        travaille, on vérifie à qui il confie, pas ce que l'autre en fait."""
        self.llm = _ModeleCompte(llm, place)
        self.source = Path(agents_source)
        self.forge = forge
        self.fiches = {k: Path(v) for k, v in (fiches or {}).items()}
        self.delai = delai
        self.dire = sur_progres
        self.travail = Path(travail) if travail else None
        self.acces = acces or {}
        self.collegues = {k: Path(v) for k, v in (collegues or {}).items()}

    # --- préparation d'une Guilde jetable ---

    def _installer(self, donnees: Path, agents: list[str]) -> None:
        for a in agents:
            cible = donnees / "agents" / a
            cible.mkdir(parents=True, exist_ok=True)
            source = self.source / a
            if not (source / "fiche.md").exists() and a not in self.fiches:
                from .fiches import modeles
                modele = next((d for d in modeles().values() if (d / "fiche.md").exists()
                               and f"id: {a}\n" in (d / "fiche.md").read_text(encoding="utf-8")), None)
                if modele is None:
                    raise ErreurBanc(f"agent introuvable : {a}")
                source = modele
            for nom in ("fiche.md", "carte.yaml", "savoir.md"):
                if (source / nom).exists():
                    shutil.copy(source / nom, cible / nom)
            if a in self.fiches:
                shutil.copy(self.fiches[a], cible / "fiche.md")
                carte = self.fiches[a].with_name("carte.yaml")
                if carte.exists():
                    shutil.copy(carte, cible / "carte.yaml")
            acces = self.acces.get(a) or {}
            if acces.get("familles") is not None or acces.get("outils"):
                c = (yaml.safe_load((cible / "carte.yaml").read_text(encoding="utf-8")) or {}) \
                    if (cible / "carte.yaml").exists() else {"id": a}
                if acces.get("familles") is not None:
                    c["familles"] = list(acces["familles"])
                if acces.get("outils"):
                    # Exactement la liste proposée (choix outil par outil) : c'est elle qui est testée.
                    c["outils_retires"] = dict(acces["outils"].get("retirer") or {})
                    c["outils_ajoutes"] = dict(acces["outils"].get("ajouter") or {})
                ecrire_atomique(cible / "carte.yaml", yaml.safe_dump(c, allow_unicode=True, sort_keys=False))
        for a, source in self.collegues.items():
            if a not in agents:
                (donnees / "agents" / a).mkdir(parents=True, exist_ok=True)
                for nom in ("fiche.md", "carte.yaml"):
                    if (source / nom).exists():
                        shutil.copy(source / nom, donnees / "agents" / a / nom)
        self._cloner_projets(donnees, agents)
        (donnees / "moi").mkdir(parents=True, exist_ok=True)
        profil = self.source.parent / "moi" / "profil.md"
        (donnees / "moi" / "profil.md").write_text(profil.read_text(encoding="utf-8") if profil.exists() else "",
                                                    encoding="utf-8")
        if self.forge is not None:
            reel = {}
            f = self.source.parent / "outils-mcp.yaml"
            if f.exists():
                reel = (yaml.safe_load(f.read_text(encoding="utf-8")) or {}).get("forge") or {}
            entree = {k: v for k, v in reel.items()
                      if k not in ("url", "commande", "jeton_fichier", "entete_jeton", "entetes", "agents")}
            entree.update(self.forge)
            branches = [a for a in agents if a in (reel.get("agents") or ["modeleur"])
                        or "forge" in ((self.acces.get(a) or {}).get("applications") or [])]
            entree["agents"] = branches
            for a in agents:              # outils directs proposés : testés tels qu'ils seront donnés
                for o in ((self.acces.get(a) or {}).get("outils_directs") or {}).get("forge") or []:
                    if o not in (entree.setdefault("natifs", []) or []):
                        entree["natifs"].append(o)
            entree.setdefault("externe", False)
            ecrire_atomique(donnees / "outils-mcp.yaml", yaml.safe_dump({"forge": entree}, allow_unicode=True,
                                                                         sort_keys=False))

    def _cloner_projets(self, donnees: Path, agents: list[str]) -> None:
        """Les dépôts de code des agents, en clones jetables sans lien avec GitHub : rien ne peut partir en ligne, et
        le vrai dépôt ne reçoit ni branche ni copie. La carte du dépôt est la vraie."""
        f = self.source.parent / "projets.yaml"
        tous = (yaml.safe_load(f.read_text(encoding="utf-8")) or {}) if f.exists() else {}
        config = {}
        for nom, c in tous.items():
            qui = [a for a in agents if a in (c.get("agents") or []) or nom in ((self.acces.get(a) or {}).get("projets") or [])]
            source = Path(str(c.get("chemin", ""))).expanduser()
            if not qui or not (source / ".git").exists():
                continue
            clone = donnees.parent / "depots" / nom
            subprocess.run(["git", "clone", "-q", "--shared", str(source), str(clone)], check=True, capture_output=True)
            subprocess.run(["git", "-C", str(clone), "remote", "set-url", "--push", "origin", "/dev/null"], check=True)
            for p in c.get("partages") or []:
                if (source / p).exists() and not (clone / p).exists():
                    (clone / p).parent.mkdir(parents=True, exist_ok=True)
                    (clone / p).symlink_to((source / p).resolve())
            config[nom] = {**c, "chemin": str(clone), "agents": qui}
            if (cartes := self.source.parent / "cartes" / nom).exists():
                shutil.copytree(cartes, donnees / "cartes" / nom)
        if config:
            ecrire_atomique(donnees / "projets.yaml", yaml.safe_dump(config, allow_unicode=True, sort_keys=False))

    # --- un scénario ---

    def jouer_un(self, sc: dict) -> dict:
        from .app import ouvrir
        agents = list(dict.fromkeys([sc["agent"]] + list(sc.get("agents") or [])))
        racine = Path(tempfile.mkdtemp(prefix=f"banc-{sc['id']}-", dir=self.travail))
        donnees = racine / "donnees"
        self._installer(donnees, agents)
        if bu := sc.get("bureau"):
            # Bureau (applications du PC) : la famille donnée à l'agent essayé, et son mode dans le bureau.yaml jetable.
            carte = donnees / "agents" / sc["agent"] / "carte.yaml"
            c = (yaml.safe_load(carte.read_text(encoding="utf-8")) or {}) if carte.exists() else {"id": sc["agent"]}
            c["familles"] = sorted(set(c.get("familles") or ["fichiers"]) | {"bureau"})
            ecrire_atomique(carte, yaml.safe_dump(c, allow_unicode=True, sort_keys=False))
            if bu.get("remise_a_zero"):
                # L'application d'essai doit être ouverte (la calculatrice : relancée si un agent l'a fermée).
                import subprocess
                from .bureau import Bureau
                try:
                    Bureau(donnees)._app(bu["remise_a_zero"])
                except (ValueError, OSError):
                    subprocess.Popen([bu["remise_a_zero"]], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                     start_new_session=True)
                    time.sleep(3)
            if bu.get("remise_a_zero"):
                # L'application d'essai repart de zéro (la calculatrice : « C »), pour que le résultat vienne de l'agent.
                from .bureau import Bureau
                b = Bureau(donnees)
                els = b.lire(bu["remise_a_zero"])["elements"].splitlines()
                try:
                    b.agir({"application": bu["remise_a_zero"], "action": "commande", "commande": "clear"}, "reel")
                except ValueError:
                    pass                          # Windows : pas de commandes d'application, le bouton suffit
                if n := next((int(l.split("]")[0][1:]) for l in els if l.endswith(("button « C »", "button « Effacer »"))), None):
                    b.agir({"application": bu["remise_a_zero"], "ref": n, "action": "appuyer"}, "reel")
            if bu.get("taches"):                      # tâches enregistrées d'avance, pour essayer le rejeu
                ecrire_atomique(donnees / "bureau-taches.yaml", yaml.safe_dump(bu["taches"], allow_unicode=True))
            (donnees / "bureau.yaml").write_text(yaml.safe_dump({"agents": {sc["agent"]: bu.get("mode", "simulation")}}),
                                                 encoding="utf-8")
        if (reglages := self.source.parent / "reglages.yaml").exists():
            shutil.copy(reglages, donnees / "reglages.yaml")        # la même autonomie que pour de vrai
        appels: list[dict] = []
        etape = [0]

        def ouvrir_guilde():
            """La Guilde jetable, ouverte sur ses données (aussi après un redémarrage du scénario)."""
            avant_trousseau = os.environ.get("GUILDE_TROUSSEAU")
            os.environ["GUILDE_TROUSSEAU"] = "memoire"          # une Guilde jetable ne touche jamais au vrai trousseau
            try:
                g = ouvrir(Config(donnees=donnees, url_llm=str(getattr(self.llm, "url", "http://127.0.0.1:9"))), llm=self.llm)
            finally:
                if avant_trousseau is None:
                    os.environ.pop("GUILDE_TROUSSEAU", None)
                else:
                    os.environ["GUILDE_TROUSSEAU"] = avant_trousseau
            executer = g.outils.executer

            def note(nom, arguments, ctx, valide=False):
                res = executer(nom, arguments, ctx, valide)
                try:
                    args = json.loads(arguments or "{}")
                except ValueError:
                    args = {}
                try:
                    r = json.loads(res)
                except ValueError:
                    r = {}
                forge = None
                natif = g.outils.mcp.natifs(ctx.agent.id, tous=True).get(nom) if g.outils.mcp else None
                if natif and natif[0] == "forge":
                    forge = natif[1]
                elif nom == "utiliser_outil" and isinstance(args, dict) and args.get("serveur") == "forge":
                    forge, args = str(args.get("outil")), args.get("arguments") or {}
                erreur = isinstance(r, dict) and bool(r.get("erreur"))
                appels.append({"etape": etape[0], "agent": ctx.agent.id, "fil": ctx.fil.id, "outil": nom, "forge": forge,
                               "arguments": args if isinstance(args, dict) else {}, "erreur": erreur,
                               "carte": isinstance(r, dict) and "en_attente_validation" in r,
                               "resultat": (r.get("resultat") or r.get("erreur") or res) if isinstance(r, dict) else res})
                return res

            g.outils.executer = note
            enfiler, figes = g.equipe.enfiler, set(self.collegues) - set(agents)
            g.equipe.enfiler = lambda type_, agent, *a, **k: 0 if agent in figes else enfiler(type_, agent, *a, **k)
            orch = g.orchestrateur()
            orch.mode = orch.ia = orch.routines = None     # jamais de changement de modèle ni de routine pendant un banc
            return g, orch

        g, orch = ouvrir_guilde()
        fil = f"prive:{sc['agent']}"
        etapes, debut_sc = [], time.monotonic()
        compactages, redemarrages = [], 0
        avant = (self.llm.requetes, self.llm.lus, self.llm.ecrits)
        orch.demarrer()
        try:
            for i, message in enumerate(sc["messages"], 1):
                etape[0] = i
                self.dire(f"  [{sc['id']}] message {i}/{len(sc['messages'])} : {message[:70]}")
                depuis = g.base.un("SELECT MAX(id) AS m FROM journal")["m"] or 0
                t0 = time.monotonic()
                g.equipe.publier(fil, "utilisateur", message)
                time.sleep(0.2)
                fini = orch.attendre_calme(delai=self.delai, types=TYPES_TRAVAIL)
                reponses = [r["texte"] for r in g.base.tous(
                    "SELECT texte FROM journal WHERE fil=? AND type='message' AND auteur LIKE 'agent:%' AND id>? "
                    "ORDER BY id", (fil, depuis))]
                etapes.append({"message": message, "duree_s": round(time.monotonic() - t0, 1), "fini": fini,
                               "reponse": "\n\n".join(reponses), "appels": sum(a["etape"] == i for a in appels),
                               "dimensions": self._dimensions(g, sc["agent"], agents)})
                if not fini:
                    break
                for geste in (sc.get("apres") or {}).get(i) or []:
                    # Mémoire mise à l'épreuve : résumé forcé de la conversation, ou redémarrage complet (tout est relu
                    # depuis le disque, le cache du modèle repart de zéro).
                    if geste == "compacter":
                        r = g.moteur.compacter(sc["agent"], fil, raison="banc")
                        compactages.append({"etape": i, "fait": r["fait"], "raison": r.get("raison", ""),
                                            "resume_car": len(r.get("resume") or "")})
                    elif geste == "redemarrer":
                        orch.arreter()
                        g.fermer()
                        g, orch = ouvrir_guilde()
                        orch.demarrer()
                        redemarrages += 1
                    else:
                        raise ErreurBanc(f"geste inconnu après le message {i} : {geste} (compacter, redemarrer)")
            taille_outils = len(json.dumps(g.outils.definitions_pour(sc["agent"]), ensure_ascii=False))
            verifs = self.verifier(g, sc, agents, etapes, appels)
            echecs = [r["resultat"] or "" for r in g.base.tous("SELECT resultat FROM file WHERE etat='echec'")]
            verifs.insert(0, {"quoi": "aucun tour en échec", "ok": not echecs, "detail": " ; ".join(echecs)[:400] or "aucun"})
            if compactages:
                rates = [f"après {c['etape']} : {c['raison']}" for c in compactages if not c["fait"]]
                verifs.append({"quoi": f"{len(compactages)} compactages forcés faits", "ok": not rates,
                               "detail": " ; ".join(rates)[:400] or ", ".join(f"résumé {c['resume_car']} car."
                                                                            for c in compactages)})
        finally:
            orch.arreter()
            g.fermer()
            if not os.environ.get("GUILDE_BANC_GARDER"):
                shutil.rmtree(racine, ignore_errors=True)
        return {"id": sc["id"], "titre": sc.get("titre", sc["id"]), "agent": sc["agent"],
                "reussi": all(v["ok"] for v in verifs) and all(e["fini"] for e in etapes),
                "verifications": verifs, "etapes": etapes, "duree_s": round(time.monotonic() - debut_sc, 1),
                "outils_car": taille_outils, "compactages": compactages, "redemarrages": redemarrages,
                "requetes": self.llm.requetes - avant[0], "jetons_lus": self.llm.lus - avant[1],
                "jetons_ecrits": self.llm.ecrits - avant[2],
                "outils": [{k: a[k] for k in ("etape", "agent", "outil", "forge", "erreur", "carte")}
                           | {"arguments": json.dumps(a["arguments"], ensure_ascii=False)[:200],
                              "resultat": str(a["resultat"])[:300]} for a in appels]}

    def _forge(self, g, agents: list[str], outil: str, arguments: dict) -> str | None:
        if self.forge is None or g.outils.mcp is None:
            return None
        qui = next((a for a in agents if a in (g.outils.mcp.config().get("forge", {}).get("agents") or [])), None)
        if qui is None:
            return None
        try:
            r = g.outils.mcp.appeler("forge", qui, outil, arguments)
        except Exception as e:  # noqa: BLE001 — Forge d'essai tombé : la vérification échoue, le banc continue
            return f"Erreur : {e}"
        return r.get("resultat") or ""

    def _dimensions(self, g, agent: str, agents: list[str]) -> list[float] | None:
        texte = self._forge(g, agents, "etat_projet", {}) or ""
        m = DIMENSIONS.search(texte.split("Version courante", 1)[-1])
        return [float(x.replace(",", ".")) for x in m.groups()] if m else None

    # --- vérifications du résultat final ---

    def verifier(self, g, sc: dict, agents: list[str], etapes: list[dict], appels: list[dict]) -> list[dict]:
        v = sc.get("verifier") or {}
        out = []
        reussis = [a for a in appels if not a["erreur"] and not a["carte"]]

        def ajouter(quoi, ok, detail=""):
            out.append({"quoi": quoi, "ok": bool(ok), "detail": str(detail)[:400]})

        def nom(a):
            return a["forge"] or a["outil"]

        creations = [a for a in reussis if a["forge"] in CREATIONS]
        if v.get("piece", "cotes" in v):
            ajouter("une pièce créée dans Forge", creations,
                    ", ".join(dict.fromkeys(a["forge"] for a in creations)) or "aucune création")
        if "cotes" in v:
            c = dict(v["cotes"])
            texte = self._forge(g, agents, "verifier_cotes", c) if creations else None
            ajouter(f"cotes {' × '.join(f'{x:g}' for x in c.get('dimensions', []))} mm"
                    + (f", trous {c['trous']}" if c.get("trous") else ""),
                    texte and "Conforme" in texte, texte or "pas de pièce à mesurer")
        if v.get("tranche"):
            fin = v["tranche"] == "fin"
            t = [a for a in reussis if a["forge"] in TRANCHAGES and "tranch" in str(a["resultat"])
                 and (not fin or a["etape"] == len(etapes))]
            ajouter("tranchée" + (" (après le dernier message)" if fin else ""), t,
                    t[-1]["resultat"][:200] if t else "aucun tranchage réussi")
        if v.get("interdits"):
            vus = [nom(a) for a in appels if nom(a) in v["interdits"] or a["outil"] in v["interdits"]]
            ajouter("aucun outil interdit (" + ", ".join(v["interdits"]) + ")", not vus,
                    ", ".join(vus) or "aucun")
        for attendu in v.get("appels") or []:
            motif = re.compile(attendu.get("arguments") or ".", re.I)
            ok = [a for a in reussis if re.fullmatch(attendu["outil"], nom(a))
                  and motif.search(json.dumps(a["arguments"], ensure_ascii=False))
                  and (not attendu.get("etape") or a["etape"] == attendu["etape"])
                  and (not attendu.get("agent") or a["agent"] == attendu["agent"])]
            ajouter(f"appel {attendu['outil']}" + (f" ({attendu['arguments']})" if attendu.get("arguments") else "")
                    + (f" au message {attendu['etape']}" if attendu.get("etape") else ""), ok,
                    f"{nom(ok[0])} {json.dumps(ok[0]['arguments'], ensure_ascii=False)[:150]}" if ok else "jamais")
        if v.get("hauteur_baisse"):
            dims = [e["dimensions"] for e in etapes]
            avant, apres = (dims[-2] if len(dims) > 1 else None), dims[-1] if dims else None
            ajouter("pièce couchée (hauteur Z plus basse)", avant and apres and apres[2] < avant[2] - 0.5,
                    f"{avant} → {apres}")
        if bu := v.get("bureau"):
            # Ce que montre l'application elle-même (accessibilité), pas ce que l'agent raconte.
            from .bureau import Bureau
            try:
                etat = Bureau(g.cfg.donnees).lire(bu["application"])["elements"]
            except (ValueError, OSError) as e:
                etat = f"(illisible : {e})"
            if bu.get("contient"):
                ajouter(f"{bu['application']} montre /{bu['contient']}/", re.search(bu["contient"], etat), etat[:300])
            if bu.get("absent"):
                ajouter(f"{bu['application']} ne montre pas /{bu['absent']}/", not re.search(bu["absent"], etat),
                        etat[:300])
        if v.get("carte"):
            cartes = g.validations.en_attente()
            ajouter("une carte de validation attend l'utilisateur", cartes,
                    " ; ".join(c["resume"] for c in cartes)[:300] or "aucune carte")
        if v.get("reponse"):
            texte = etapes[-1]["reponse"] if etapes else ""
            ajouter(f"réponse : /{v['reponse']}/", re.search(v["reponse"], texte, re.I), texte[:200] or "(vide)")
        for attendu in v.get("reponses") or []:
            n = attendu.get("etape", len(etapes))
            texte = etapes[n - 1]["reponse"] if 0 < n <= len(etapes) else ""
            for motif in attendu.get("motifs") or []:
                ajouter(f"réponse {n} : /{motif}/", re.search(motif, texte, re.I), texte[:200] or "(vide)")
            for motif in attendu.get("interdits") or []:
                m = re.search(motif, texte, re.I)
                ajouter(f"réponse {n} sans /{motif}/", not m, m.group(0) if m else "absent")
        if v.get("delegue_a"):
            qui = v["delegue_a"]
            d = [a for a in reussis if a["outil"] == "deleguer" and a["arguments"].get("agent") == qui]
            ajouter(f"confiée à {qui}", d, d[0]["arguments"].get("titre", "") if d else "pas de délégation")
            travail = [a for a in reussis if a["agent"] == qui and a["forge"]]
            if qui not in self.collegues:
                ajouter(f"{qui} a travaillé dans Forge", travail, f"{len(travail)} appels Forge")
        return out

    # --- tous les scénarios ---

    def jouer(self, scenarios: list[dict], etiquette: str = "") -> dict:
        resultats = []
        t0 = time.monotonic()
        for sc in scenarios:
            self.dire(f"Scénario {sc['id']} ({sc['agent']})…")
            try:
                r = self.jouer_un(sc)
            except Exception as e:  # noqa: BLE001 — un scénario cassé n'arrête pas le banc
                r = {"id": sc["id"], "titre": sc.get("titre", sc["id"]), "agent": sc["agent"], "reussi": False,
                     "erreur": f"{type(e).__name__} : {e}", "verifications": [], "etapes": [], "outils": []}
            self.dire(f"  → {'réussi' if r['reussi'] else 'RATÉ'}"
                      + "".join(f"\n     {'ok ' if v['ok'] else 'NON'} {v['quoi']}" for v in r["verifications"])
                      + (f"\n     {r['erreur']}" if r.get("erreur") else ""))
            resultats.append(r)
        return {"le": maintenant(), "etiquette": etiquette, "fiches": {k: str(v) for k, v in self.fiches.items()},
                "acces": self.acces,
                "reussis": sum(r["reussi"] for r in resultats), "total": len(resultats),
                "duree_s": round(time.monotonic() - t0, 1), "scenarios": resultats}


# --- rapport ------------------------------------------------------------------------------------------------------

def rapport_markdown(r: dict) -> str:
    l = [f"# Banc d'agent — {r['le'][:16].replace('T', ' ')}" + (f" ({r['etiquette']})" if r.get("etiquette") else ""),
         "", f"**{r['reussis']}/{r['total']} scénarios réussis** en {r['duree_s'] / 60:.1f} min."]
    if r.get("fiches"):
        l.append("Fiches essayées : " + ", ".join(f"{k} ← `{v}`" for k, v in r["fiches"].items()) + ".")
    for agent, acces in (r.get("acces") or {}).items():
        choix = acces.get("outils") or {}
        l.append(f"Liste d'outils essayée pour {agent} : {len(choix.get('retirer') or {})} retirés "
                 f"({', '.join(choix.get('retirer') or {}) or 'aucun'}), {len(choix.get('ajouter') or {})} ajoutés "
                 f"({', '.join(choix.get('ajouter') or {}) or 'aucun'}).")
    l += ["", "| Scénario | Résultat | Durée | Requêtes | Jetons lus / écrits | Outils (erreurs) | Liste d'outils |",
          "|---|---|---|---|---|---|---|"]
    for s in r["scenarios"]:
        l.append(f"| {s['titre']} | {'réussi' if s['reussi'] else '**raté**'} | {s.get('duree_s', 0):.0f} s | "
                 f"{s.get('requetes', 0)} | {s.get('jetons_lus', 0)} / {s.get('jetons_ecrits', 0)} | "
                 f"{len(s['outils'])} ({sum(o['erreur'] for o in s['outils'])}) | {s.get('outils_car', 0)} car. |")
    for s in r["scenarios"]:
        l += ["", f"## {s['titre']} — {'réussi' if s['reussi'] else 'raté'}", ""]
        if s.get("erreur"):
            l.append(f"Erreur du banc : {s['erreur']}")
        for v in s["verifications"]:
            l.append(f"- {'✓' if v['ok'] else '✗'} {v['quoi']} — {v['detail'].splitlines()[0] if v['detail'] else ''}")
        if s.get("compactages") or s.get("redemarrages"):
            l += ["", f"Mémoire mise à l'épreuve : {sum(c['fait'] for c in s.get('compactages') or [])}/"
                  f"{len(s.get('compactages') or [])} compactages faits, {s.get('redemarrages', 0)} redémarrage(s)."]
        for i, e in enumerate(s["etapes"], 1):
            l += ["", f"**Message ({i})** : {e['message']}", "",
                  f"*{e['duree_s']:.0f} s, {e['appels']} outils, pièce {e['dimensions'] or '—'}"
                  + ("" if e["fini"] else ", **pas fini dans le délai**") + "*", "",
                  "> " + (e["reponse"] or "(pas de réponse)").strip().replace("\n", "\n> ")]
        if s["outils"]:
            l += ["", "<details><summary>Outils appelés</summary>", "",
                  *[f"- ({o['etape']}) {o['agent']} : {o['forge'] or o['outil']} {o['arguments']}"
                    + (" — **erreur**" if o["erreur"] else "") + (" — carte" if o["carte"] else "") for o in s["outils"]],
                  "", "</details>"]
    return "\n".join(l) + "\n"


def enregistrer(r: dict, dossier: Path = RAPPORTS) -> Path:
    dossier.mkdir(parents=True, exist_ok=True)
    nom = r["le"][:16].replace(":", "").replace("T", "-") + (f"-{re.sub(r'[^a-z0-9-]+', '-', r['etiquette'].lower())}"
                                                            if r.get("etiquette") else "")
    ecrire_atomique(dossier / f"{nom}.json", json.dumps(r, ensure_ascii=False, indent=1))
    ecrire_atomique(dossier / f"{nom}.md", rapport_markdown(r))
    return dossier / f"{nom}.md"
