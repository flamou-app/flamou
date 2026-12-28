"""Claude dans les conversations, avec l'abonnement de l'utilisateur : jamais de clé API, aucune dépense en plus.

Guilde lance le programme officiel Claude Code (« claude -p », connecté au compte de l'utilisateur), sans aucun de ses
outils : Claude ne fait que répondre. Il reçoit la conversation et la liste des outils de Guilde, et rend une
réponse structurée (texte + outils à appeler). C'est Guilde qui exécute ces outils, exactement comme pour le modèle local :
mêmes garde-fous, mêmes cartes de validation, même mémoire.

- Choisi conversation par conversation : local (défaut), claude, ou auto : le modèle local, et Claude prend le
  relais quand il est arrêté (un autre logiciel occupe la carte…) ou en erreur. « par_defaut » vaut pour les conversations sans choix.
  Désactivé tant que actif: false.
- Plafonné par jour (chaque réponse compte dans les limites de l'abonnement, partagées avec l'utilisateur).
- Variables d'environnement d'une clé API retirées au lancement : Claude Code ne peut utiliser que la connexion
  de l'utilisateur à son abonnement.
- La conversation part chez Anthropic : c'est pour ça que c'est un choix explicite.
- Pas proposé dans une installation neuve : Anthropic n'autorise pas un produit tiers à faire passer ses requêtes par
  l'abonnement de ses utilisateurs (clé d'API seulement). « propose: true » dans claude.yaml garde l'option à qui l'avait
  déjà (mise à niveau 6) ou l'ajoute à la main, sous sa responsabilité.

Réglages : donnees/claude.yaml.
"""

import json
import os
import secrets
import subprocess
import tempfile
import threading
import time
from datetime import date
from pathlib import Path

import yaml

from .produit import PRODUIT
from .fichiers import ecrire_atomique
from .llm import Annule, Reponse
from .systeme import claude_code, courir, demarrer, sans_cmd

EXEMPLE = """\
# Claude dans les conversations, avec l'abonnement de l'utilisateur (Claude Code ; jamais de clé API).
# Désactivé tant que actif: false. Chaque conversation choisit ensuite le modèle local ou Claude.
actif: false
commande: ""        # vide : Claude Code est cherché sur ce PC
modele: sonnet
max_par_jour: 60
delai_s: 300
# Conversations sans choix : local, ou auto (Claude prend le relais quand le modèle local est arrêté ou en erreur)
par_defaut: local
"""

# Variables qui feraient passer Claude Code par une clé API (facturée) ou par un autre hôte : jamais transmises.
INTERDITES = ("ANTHROPIC_", "CLAUDE_CODE_", "CLAUDECODE")

SCHEMA = {
    "type": "object",
    "properties": {
        "texte": {"type": "string", "description": "Ce que tu écris (vide si tu appelles seulement des outils)."},
        "appels": {"type": "array", "description": f"Outils de {PRODUIT} à appeler maintenant ; vide si tu as fini.",
                   "items": {"type": "object",
                             "properties": {"outil": {"type": "string"}, "arguments": {"type": "object"}},
                             "required": ["outil", "arguments"]}},
    },
    "required": ["texte", "appels"],
}

CONSIGNE = f"""

# Comment tu réponds (sortie structurée)
Tu reçois la conversation en cours, puis tu rends une réponse structurée :
- « texte » : ce que tu écris, comme tu l'écrirais dans la conversation ;
- « appels » : les outils de {PRODUIT} à appeler maintenant (nom exact et arguments selon leur schéma). {PRODUIT} les
  exécute et te rend leurs résultats ; tu continues ensuite. Laisse « appels » vide quand tu as fini.
Tu n'as pas d'autres outils que ceux-ci. Les actions sensibles passent par une carte de validation de l'utilisateur.

# Outils de {PRODUIT}
"""


PAS_CONNECTE = ("Claude Code n'est pas connecté à ton abonnement : dans un terminal, lance claude-code puis tape "
                "/login (compte Claude avec abonnement)")


MODELES = ("local", "claude", "auto")


class ErreurClaude(ValueError):
    """Claude n'est pas utilisable maintenant (désactivé, plafond, pas connecté, limite d'usage…)."""


def env_abonnement() -> dict:
    return {k: v for k, v in os.environ.items() if not k.startswith(INTERDITES)}


def _outils(definitions: list) -> str:
    lignes = []
    for d in definitions or []:
        f = d.get("function", d)
        lignes.append(json.dumps({"nom": f["name"], "description": f.get("description", ""),
                                  "arguments": f.get("parameters", {})}, ensure_ascii=False))
    return "\n".join(lignes)


def transcrire(messages: list, structure: bool = True) -> tuple[str, str]:
    """(consigne système, conversation) à partir des messages au format du modèle local."""
    systeme = "\n\n".join(m["content"] for m in messages if m["role"] == "system")
    morceaux = []
    for m in messages:
        if m["role"] == "user":
            morceaux.append(f"<message de=\"conversation\">\n{m['content']}\n</message>")
        elif m["role"] == "assistant":
            t = (m.get("content") or "").strip()
            appels = "".join(f"\n<appel id=\"{a.get('id', '')}\" outil=\"{a['function']['name']}\">"
                             f"{a['function'].get('arguments', '')}</appel>" for a in m.get("tool_calls") or [])
            morceaux.append(f"<toi>\n{t}{appels}\n</toi>")
        elif m["role"] == "tool":
            morceaux.append(f"<resultat id=\"{m.get('tool_call_id', '')}\">\n{m['content']}\n</resultat>")
    morceaux.append("Ta réponse maintenant (sortie structurée : texte et appels)." if structure else "Ta réponse maintenant.")
    return systeme, "\n\n".join(morceaux)


def message_structure(r: dict, prefixe: str) -> dict:
    """Le message assistant (texte et appels d'outils au format OpenAI) tiré d'une réponse {texte, appels}."""
    message = {"role": "assistant", "content": str(r.get("texte") or "")}
    appels = [{"id": f"{prefixe}-" + secrets.token_hex(6), "type": "function",
               "function": {"name": str(a.get("outil", "")),
                            "arguments": json.dumps(a.get("arguments") or {}, ensure_ascii=False)}}
              for a in r.get("appels") or [] if isinstance(a, dict) and a.get("outil")]
    if appels:
        message["tool_calls"] = appels
    return message


class Claude:
    def __init__(self, donnees: Path, base, lancer=demarrer):
        self.fichier = donnees / "claude.yaml"
        self.travail = donnees / "claude-travail"     # dans donnees/ : Claude Code en snap ne voit pas /tmp
        self.base = base
        self._lancer = lancer
        self.secours = None       # le modèle de secours (guilde/secours.py)
        self.externes = None      # IA externes par clé d'API (guilde/ia.py), choisies conversation par conversation

    def config(self) -> dict:
        """Les réglages de claude.yaml ; ce qui manque reprend les valeurs de l'exemple (désactivé)."""
        lu = yaml.safe_load(self.fichier.read_text(encoding="utf-8")) if self.fichier.exists() else None
        return {**yaml.safe_load(EXEMPLE), **(lu or {})}

    def regler(self, **changements) -> None:
        c = {**yaml.safe_load(EXEMPLE), **self.config(), **changements}
        ecrire_atomique(self.fichier, "# Claude dans les conversations (abonnement de l'utilisateur) : voir guilde/claude.py.\n"
                        + yaml.safe_dump(c, allow_unicode=True, sort_keys=False))

    def propose(self) -> bool:
        """L'abonnement existe dans cette installation (voir en tête de fichier)."""
        return bool(self.config().get("propose"))

    def actif(self) -> bool:
        c = self.config()
        return bool(c.get("propose") and c.get("actif"))

    # --- choix par conversation ---------------------------------------------------------

    def choix(self, fil: str) -> str | None:
        """Le choix fait pour cette conversation (None : rien de choisi, le défaut s'applique)."""
        return self.base.lire_etat(f"fil:{fil}:modele")

    def modele(self, fil: str) -> str:
        """local (le modèle local en service), claude, auto ou api:<fournisseur> (guilde/ia.py).
        Un choix devenu inutilisable (Claude désactivé, clé retirée) est gardé, mais le modèle local répond."""
        c = self.config()
        m = self.choix(fil) or (self.externes.defaut() if self.externes else "") or str(c.get("par_defaut") or "local")
        if m.startswith("api:"):
            return m if self.externes is not None and self.externes.pret(m[4:]) else "local"
        return m if self.actif() else "local"

    def choisir(self, fil: str, modele: str) -> None:
        if modele.startswith("api:"):
            if self.externes is None or not self.externes.pret(modele[4:]):
                raise ValueError("cette IA externe n'est pas configurée : ajoute d'abord sa clé")
        elif modele not in MODELES:
            raise ValueError("modèle : local, claude, auto ou api:<fournisseur>")
        elif modele != "local" and not self.actif():
            raise ValueError("Claude par l'abonnement est désactivé : active-le d'abord")
        self.base.ecrire_etat(f"fil:{fil}:modele", modele)

    def utilise(self, fil: str) -> bool:
        return self.modele(fil) == "claude" and self.actif()

    def disponible(self) -> bool:
        """Claude peut répondre maintenant : activé, connecté par l'abonnement, sous le plafond du jour."""
        c = self.config()
        return self.actif() and self.du_jour() < int(c.get("max_par_jour", 60)) and self.connexion()["abonnement"]

    def sans_local(self, fil: str) -> bool:
        """Cette conversation peut avancer même quand le modèle local est arrêté."""
        m = self.modele(fil)
        if self.secours is not None and self.secours.autorise(fil):
            return True
        if m.startswith("api:"):
            return self.externes.disponible(m[4:])
        return m in ("claude", "auto") and self.disponible()

    # --- plafond ------------------------------------------------------------------------

    def du_jour(self) -> int:
        c = self.base.lire_etat("claude:compteur") or {}
        return c.get("n", 0) if c.get("jour") == date.today().isoformat() else 0

    def _compter(self) -> None:
        self.base.ecrire_etat("claude:compteur", {"jour": date.today().isoformat(), "n": self.du_jour() + 1})

    def connexion(self, cache: float = 60.0, attendre: bool = True) -> dict:
        """{connecte, methode, abonnement} d'après « claude auth status » (relu au plus toutes les minutes).
        attendre : False rend tout de suite ce qu'on sait (verifie : False si rien encore) et relit en arrière-plan ;
        la commande prend parfois dix secondes, et une page n'a pas à l'attendre."""
        d, quand = getattr(self, "_connexion", (None, 0.0))
        if not attendre:
            if (d is None or time.monotonic() - quand > cache) and not getattr(self, "_relit", False):
                self._relit = True
                threading.Thread(target=self._relire_connexion, name="connexion-claude", daemon=True).start()
            return {**(d or {"connecte": False, "methode": "none", "abonnement": False}), "verifie": d is not None}
        if d is None or time.monotonic() - quand > cache:
            try:
                r = courir([*sans_cmd(claude_code(self.config().get("commande"))), "auth", "status"], env=env_abonnement(),
                                   capture_output=True, text=True, timeout=30)
                brut = json.loads(r.stdout)
            except (OSError, ValueError, subprocess.TimeoutExpired, json.JSONDecodeError):
                brut = {}
            methode = str(brut.get("authMethod") or "none")
            # Une connexion par clé API (Console) serait facturée : Guilde ne s'en sert jamais.
            d = {"connecte": bool(brut.get("loggedIn")), "methode": methode,
                 "abonnement": bool(brut.get("loggedIn")) and not any(m in methode.lower() for m in ("api", "key", "console"))}
            self._connexion = (d, time.monotonic())
        return d

    def _relire_connexion(self) -> None:
        try:
            self.connexion(cache=0)
        finally:
            self._relit = False

    def etat(self, attendre: bool = True) -> dict:
        c = self.config()
        return {"propose": self.propose(), "actif": self.actif(), "modele": c.get("modele", "sonnet"), "du_jour": self.du_jour(),
                "par_defaut": c.get("par_defaut") or "local",
                "max_par_jour": int(c.get("max_par_jour", 60)), **self.connexion(attendre=attendre)}

    # --- une réponse ----------------------------------------------------------------------

    def discuter(self, messages: list, outils: list | None = None, reglage: str = "courant", max_tokens=None,
                 sur_texte=None, annulation=None, slot=None) -> Reponse:
        """Même contrat que ClientLLM.discuter : un message assistant, avec ses éventuels appels d'outils."""
        c = self.config()
        if not self.actif():
            raise ErreurClaude("Claude est désactivé")
        if self.du_jour() >= int(c.get("max_par_jour", 60)):
            raise ErreurClaude(f"plafond du jour atteint ({c.get('max_par_jour', 60)} réponses)")
        cx = self.connexion()
        if not cx["connecte"]:
            raise ErreurClaude(PAS_CONNECTE)
        if not cx["abonnement"]:
            raise ErreurClaude(f"Claude Code est connecté par « {cx['methode']} », pas par ton abonnement : "
                               f"{PRODUIT} ne l'utilise qu'avec l'abonnement")
        systeme, conversation = transcrire(messages)
        debut = time.monotonic()
        self.travail.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="tour-", dir=self.travail) as dossier:
            # Dossier vide : aucun CLAUDE.md ni réglage de projet n'est lu ; aucune session gardée.
            f_sys = Path(dossier) / "systeme.md"
            f_sys.write_text(systeme + CONSIGNE + _outils(outils), encoding="utf-8")
            try:
                programme = sans_cmd(claude_code(c.get("commande")))
            except ValueError as e:
                raise ErreurClaude(str(e)) from e
            cmd = [*programme, "-p", "--output-format", "json", "--tools", "",
                   "--strict-mcp-config", "--disable-slash-commands", "--no-session-persistence",
                   "--system-prompt-file", str(f_sys), "--json-schema", json.dumps(SCHEMA),
                   "--model", str(c.get("modele", "sonnet"))]
            self._compter()
            try:
                p = self._lancer(cmd, cwd=dossier, env=env_abonnement(), stdin=subprocess.PIPE,
                                 stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            except FileNotFoundError as e:
                raise ErreurClaude("Claude Code est introuvable sur ce PC") from e
            sortie, erreur = self._attendre(p, conversation, int(c.get("delai_s", 300)), annulation)
        try:
            d = json.loads(sortie)
        except json.JSONDecodeError as e:
            raise ErreurClaude(f"réponse illisible de Claude Code : {(erreur or sortie).strip()[:300]}") from e
        if d.get("is_error") and "logged in" in str(d.get("result", "")).lower():
            self._connexion = (None, 0.0)
            raise ErreurClaude(PAS_CONNECTE)
        if d.get("is_error"):
            raise ErreurClaude(f"Claude Code : {str(d.get('result') or d.get('subtype') or 'erreur')[:300]}")
        r = d.get("structured_output")
        if not isinstance(r, dict):
            try:
                r = json.loads(d.get("result") or "")
            except (json.JSONDecodeError, TypeError):
                r = {"texte": str(d.get("result") or ""), "appels": []}
        message = message_structure(r, "cl")
        appels = message.get("tool_calls")
        if sur_texte and message["content"]:
            sur_texte(message["content"])
        u = d.get("usage") or {}
        timings = {"prompt_n": (u.get("input_tokens") or 0) + (u.get("cache_creation_input_tokens") or 0),
                   "cache_n": u.get("cache_read_input_tokens") or 0, "predicted_n": u.get("output_tokens") or 0,
                   "modele": "claude"}
        return Reponse(message, "tool_calls" if appels else "stop", timings, time.monotonic() - debut)

    @staticmethod
    def _attendre(p, entree: str, delai: int, annulation) -> tuple[str, str]:
        res = {}
        t = threading.Thread(target=lambda: res.update(zip(("sortie", "erreur"), p.communicate(entree))), daemon=True)
        t.start()
        fin = time.monotonic() + delai
        while t.is_alive():
            t.join(0.2)
            if annulation is not None and annulation.levee:
                p.kill()
                raise Annule()
            if time.monotonic() > fin:
                p.kill()
                raise ErreurClaude("Claude n'a pas répondu dans le délai")
        return res.get("sortie") or "", res.get("erreur") or ""
