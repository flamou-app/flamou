"""Outils communs aux tests rapides : un faux Qwen4 scriptable et une Guilde jetable."""

import os
os.environ["GUILDE_TROUSSEAU"] = "memoire"   # jamais le vrai trousseau dans les tests
os.environ["GUILDE_NOTIFICATIONS_PC"] = "non"   # ni de vraie notification sur le bureau
os.environ.pop("GUILDE_PORT", None)   # le port d un serveur d essai lancé dans ce terminal ne change pas les tests
import tempfile
os.environ["XDG_DATA_HOME"] = tempfile.mkdtemp(prefix="guilde-programme-")   # ni les vrais modèles, ni le vrai moteur
if os.name == "nt":
    os.environ["LOCALAPPDATA"] = tempfile.mkdtemp(prefix="guilde-programme-")  # pareil sous Windows
os.environ["GUILDE_CONFIG_APPS"] = tempfile.mkdtemp(prefix="guilde-apps-")   # ni le vrai ~/.config/guilde
os.environ["GUILDE_LIAISON_FORGE"] = os.path.join(tempfile.mkdtemp(prefix="forge-annonce-"), "liaison.json")  # ni le vrai ~/.config/forge

import copy
import json
from pathlib import Path
import secrets
import stat
import sys
import threading

import pytest

from guilde.app import initialiser, ouvrir
from guilde.config import Config
from guilde.llm import Annule, Reponse, ServeurIndisponible


WINDOWS = os.name == "nt"
# Jamais les vraies données : sans ce réglage, un programme lancé par un essai prendrait le dossier « donnees » du projet.
os.environ["GUILDE_DONNEES"] = os.path.join(tempfile.mkdtemp(prefix="guilde-essais-"), "donnees")
# Sous Windows, les commandes des agents ne partent que dans WSL 2 : ces essais-là lancent vraiment bash sur le PC.
AVEC_BASH = {
    "test_bac.py": ("test_sans_bubblewrap_rien_ne_part",),
    "test_environnement.py": ("test_une_commande_ne_voit_aucun_secret", "test_variables_choisies_pour_un_projet_et_pour_un_agent",
                              "test_git_ne_trouve_plus_les_identifiants_du_pc", "test_envoi_deguise_refuse_par_git",
                              "test_delai_depasse_arrete_aussi_les_programmes_lances"),
    "test_projets.py": ("test_commandes_libres_sauf_contenu_externe", "test_terminal_du_pc"),
}


def pytest_collection_modifyitems(items):
    for i in items if WINDOWS else ():
        if getattr(i, "originalname", i.name) in AVEC_BASH.get(i.path.name, ()):
            i.add_marker(pytest.mark.skip(reason="bash sur le PC, sans WSL"))


def chez(monkeypatch, dossier: Path) -> Path:
    """Un dossier personnel d'essai, sur les deux systèmes."""
    for v in ("HOME", "USERPROFILE", "LOCALAPPDATA"):
        monkeypatch.setenv(v, str(dossier))
    return dossier


def lien(la: Path, vers: Path) -> None:
    """Un lien vers un dossier. Windows réserve les vrais aux administrateurs : une jonction, comme le fait Guilde."""
    if WINDOWS:
        import _winapi
        _winapi.CreateJunction(str(vers), str(la))
    else:
        la.symlink_to(vers)


def faux_programme(chemin: Path, script: str) -> Path:
    """Un faux programme qui exécute un script d'essai (celui de tests/). Linux : un fichier à shebang ; Windows : un .cmd à côté
    (un .exe ne peut pas être un script). Rend le chemin à lancer, qui n'est donc pas toujours celui demandé."""
    chemin.parent.mkdir(parents=True, exist_ok=True)
    source = Path(__file__).with_name(script)
    if WINDOWS:
        chemin = chemin.with_suffix(".cmd")
        chemin.write_text(f'@"{sys.executable}" "{source}" %*\n', encoding="oem")
        return chemin
    chemin.write_text(f"#!{sys.executable}\n" + source.read_text(encoding="utf-8"), encoding="utf-8")
    chemin.chmod(chemin.stat().st_mode | stat.S_IXUSR)
    return chemin


def appel(nom: str, **args) -> dict:
    return {"id": "c" + secrets.token_hex(4), "type": "function",
            "function": {"name": nom, "arguments": json.dumps(args, ensure_ascii=False)}}


def dernier_texte(messages: list) -> str:
    return messages[-1].get("content") or ""


def script_majordome(messages: list, outils) -> dict:
    """Réponses types : outils mémoire sur demande, sinon une réponse au style de Majordome."""
    m = messages[-1]
    texte = dernier_texte(messages)
    if m["role"] == "user" and "[Guilde] Compactage" in texte:
        return {"role": "assistant", "content": "",
                "tool_calls": [appel("ecrire_compactage", resume="L'utilisateur et Majordome ont discuté de ses projets.")]}
    if m["role"] == "user":
        message = texte.split("</contexte_du_tour>")[-1].strip()
        if message.lower().startswith("retiens que"):
            return {"role": "assistant", "content": "",
                    "tool_calls": [appel("noter_souvenir", texte=message[12:], type="preference", portee="moi")]}
        if message.lower().startswith("décide"):
            return {"role": "assistant", "content": "",
                    "tool_calls": [appel("maj_fil_rouge", ajouter_decisions=[message[7:]])]}
        return {"role": "assistant", "content": f"Bien reçu, l'utilisateur.\nProchaine étape : aucune. [{len(messages)}]"}
    return {"role": "assistant", "content": "C'est noté, l'utilisateur.\nProchaine étape : aucune."}


class FauxLLM:
    def __init__(self, repondre=script_majordome, tokens_par_requete: int | None = None):
        self.repondre = repondre
        self.requetes: list[list] = []
        self.en_ligne = True
        self.dort = False
        self.json_reponses: list[dict] = []
        self.rechauffages: list[list] = []
        self.slots: list = []
        self.tokens_par_requete = tokens_par_requete
        self.bloquer = threading.Event()   # tient une requête de fond ouverte (test d'annulation)

    def sante(self) -> bool:
        return self.en_ligne

    def endormi(self) -> bool:
        return self.dort

    def discuter(self, messages, outils=None, reglage="courant", max_tokens=None, sur_texte=None, annulation=None,
                 slot=None):
        self.slots.append(slot)
        if not self.en_ligne:
            raise ServeurIndisponible("faux serveur éteint")
        self.requetes.append(copy.deepcopy(messages))
        while self.bloquer.is_set():
            if annulation is not None and annulation.levee:
                raise Annule()
            threading.Event().wait(0.01)
        msg = self.repondre(messages, outils)
        if sur_texte and msg.get("content"):
            sur_texte(msg["content"])
        n = self.tokens_par_requete or len(json.dumps(messages, ensure_ascii=False)) // 3
        timings = {"prompt_n": 10, "cache_n": n - 10, "prompt_ms": 5.0, "predicted_n": 20, "predicted_ms": 900.0}
        return Reponse(msg, "tool_calls" if msg.get("tool_calls") else "stop", timings, 0.01)

    def json(self, messages, schema, reglage="courant", max_tokens=None):
        self.requetes.append(copy.deepcopy(messages))
        d = self.json_reponses.pop(0) if self.json_reponses else {"fusions": [], "contradictions": []}
        return d, Reponse({"role": "assistant", "content": json.dumps(d)}, "stop", {}, 0.01)

    def rechauffer(self, messages, outils, reglage, tranche, annulation=None, slot=None):
        self.rechauffages.append(copy.deepcopy(messages))
        return {"jetons": 1000, "lus": 1000, "repris": 0, "ms": 10.0, "complet": True}

    def fermer(self):
        pass


@pytest.fixture
def faux():
    return FauxLLM()


@pytest.fixture
def cfg(tmp_path):
    return Config(donnees=tmp_path / "donnees", url_llm="http://127.0.0.1:9")    # jamais le vrai Qwen4


@pytest.fixture
def g(cfg, faux):
    # Une installation déjà réglée : Majordome a la boîte Gmail et le navigateur (une neuve n'ouvre rien à personne).
    cfg.donnees.mkdir(parents=True, exist_ok=True)
    (cfg.donnees / "comptes.yaml").write_text("# Comptes de l'utilisateur\ngmail:\n  type: gmail\n  adresse: ''\n  agents: [majordome]\n  expire_jours: 7\n")
    (cfg.donnees / "navigateur.yaml").write_text("agents:\n  majordome:\n    sites: ['*']\ninterdits: []\n")
    guilde = ouvrir(cfg, llm=faux)
    initialiser(guilde)
    yield guilde
    guilde.fermer()


def rouvrir(cfg, faux):
    """Comme un redémarrage du PC : tout est relu depuis le disque."""
    return ouvrir(cfg, llm=faux)


def espionner_commandes(monkeypatch, sortie: str = "fait") -> list[str]:
    """Les commandes vraiment parties, dans le bac à sable ou dehors ; aucune ne s'exécute pour de bon."""
    from guilde import bac, projets
    faites = []

    def faux(commande, *a, **k):
        faites.append(commande)
        return {"code": 0, "sortie": sortie, "tronque": False}
    if not bac.bac_a_sable():                # PC sans bubblewrap : ces tests ne parlent que des accords
        monkeypatch.setattr(projets.Projets, "_a_enfermer", lambda *a: False)
        monkeypatch.setattr(bac, "etat", lambda relire=False: {"pret": True, "couches": False, "raison": ""})
    monkeypatch.setattr(projets, "executer_sur_le_pc", faux)
    monkeypatch.setattr(projets, "executer_enferme", lambda c, *a, **k: {**faux(c), "internet": projets.va_sur_internet(c),
                                                                         "hors_bac": []})
    return faites
