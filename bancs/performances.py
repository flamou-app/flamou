"""Banc de performances : ce que l'utilisateur attend, ce que le modèle lit, ce que ça coûte.

Tout se joue dans une Guilde jetable (dossier temporaire, trousseau en mémoire), avec le vrai code de l'app. Le serveur
est donné par --url, ou lancé ici sur un port à part avec --llama et --modele (il s'arrête à la fin). Jamais celui de
l'app en service (port 8091) : il est refusé, et s'il se réveille pendant la mesure (--ceder), le serveur du banc est
coupé aussitôt pour lui rendre la carte.

  python bancs/performances.py contexte --url http://127.0.0.1:18191
  python bancs/performances.py tout --llama ~/llama --modele m.gguf --etiquette apres            (options de l'app)
  python bancs/performances.py tout --llama ~/llama --modele m.gguf --etiquette avant -- -c 65536 -ngl 99
  python bancs/performances.py comparer avant.json apres.json

Parties : contexte (tokens lus par agent, et de quoi ils sont faits), attente (froid, chaud, changement d'agent, appel
annexe), equipe (un vrai travail à plusieurs), tout. Résultats : JSON dans --sortie.
"""

import argparse
import atexit
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

os.environ["GUILDE_TROUSSEAU"] = "memoire"
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import httpx  # noqa: E402

from guilde.app import initialiser, ouvrir  # noqa: E402
from guilde.config import Config  # noqa: E402
from guilde.contexte import regles  # noqa: E402

EQUIPE = ["majordome", "chef-de-projet", "redacteur", "relecteur", "forgeron"]
INTERDIT = 8091
NOTES = " ".join(f"Relevé {i} : la pièce {i * 7 % 41} a été contrôlée, cote {i * 13 % 97 + 3} mm, état {('bon', 'à revoir')[i % 2]}."
                 for i in range(60))
COURT = "\n\nRéponds seulement « reçu », sans outil."
DEMANDE = ("Prépare une fiche « Sortie d'équipe » d'une dizaine de lignes, dans le fichier sortie.md du dossier partagé : "
           "programme de la journée, puis un tableau du budget avec le total (car 1 240 €, repas 415 €, musée 186 €). "
           "@Chef, confie la rédaction au rédacteur, c'est important : elle doit être relue avant de me revenir.")


class Serveur:
    """llama-server du banc, à part ; coupé si le serveur à ménager se réveille."""

    def __init__(self, dossier: Path, modele: Path, port: int, options: list[str], ceder: str, journal: Path):
        if ceder and not self._dort(ceder):
            raise SystemExit(f"Le modèle de {ceder} travaille : rien lancé.")
        self.url, self.cede = f"http://127.0.0.1:{port}", False
        exe = dossier / ("llama-server.exe" if os.name == "nt" else "llama-server")
        env = {**os.environ, "LD_LIBRARY_PATH": str(dossier)}
        self.debut = time.monotonic()
        self.p = subprocess.Popen([str(exe), "-m", str(modele), "--host", "127.0.0.1", "--port", str(port), *options],
                                  cwd=dossier, env=env, stdout=journal.open("w"), stderr=subprocess.STDOUT)
        if ceder:
            threading.Thread(target=self._veiller, args=(ceder,), daemon=True).start()
        while self.p.poll() is None:
            try:
                if httpx.get(self.url + "/health", timeout=1).status_code == 200:
                    self.demarrage = round(time.monotonic() - self.debut, 1)
                    return
            except httpx.HTTPError:
                pass
            time.sleep(0.2)
        raise SystemExit("Le serveur n'a pas démarré" + (" (place rendue à l'autre modèle)" if self.cede else f" : voir {journal}"))

    @staticmethod
    def _dort(url: str) -> bool:
        try:
            return httpx.get(url.rstrip("/") + "/props", timeout=2).json().get("is_sleeping") is True
        except (httpx.HTTPError, ValueError):
            return True

    def _veiller(self, url: str):
        while self.p.poll() is None:
            if not self._dort(url):
                self.cede = True
                print("!! L'autre modèle se réveille : serveur du banc coupé, mesures à refaire.", flush=True)
                self.p.kill()
            time.sleep(0.4)

    def memoire(self) -> dict:
        """Mémoire du processus (Mio) : RAM propre (hors fichier du modèle, que Linux peut relâcher) et carte (amdgpu, xe…)."""
        r = {}
        try:
            for l in Path(f"/proc/{self.p.pid}/status").read_text().splitlines():
                if l.startswith(("RssAnon", "RssFile")):
                    r[l.split(":")[0]] = int(l.split()[1]) // 1024
            vus, carte = set(), 0
            for f in Path(f"/proc/{self.p.pid}/fdinfo").iterdir():
                t = f.read_text()
                client = re.search(r"drm-client-id:\s*(\d+)", t)
                if client and client[1] not in vus:
                    vus.add(client[1])
                    carte += int((re.search(r"drm-memory-vram:\s*(\d+)", t) or [0, 0])[1])
            r["carte"] = carte // 1024
        except (OSError, ValueError):
            pass
        return r

    def arreter(self):
        self.p.terminate()
        try:
            self.p.wait(8)
        except subprocess.TimeoutExpired:
            self.p.kill()


def jetable() -> Path:
    """Un dossier d'essai, effacé à la fin : une réserve pèse jusqu'à 3,5 Go, et /tmp est souvent en mémoire vive."""
    d = Path(tempfile.mkdtemp(prefix="guilde-perf-"))
    atexit.register(shutil.rmtree, d, ignore_errors=True)
    return d


def options_de_l_app(modele: Path, reserve: Path) -> list[str]:
    """Les options que l'app donnerait à ce modèle sur ce PC (GUILDE_MACHINE en simule un autre)."""
    g = ouvrir(Config(donnees=jetable() / "donnees", url_llm="http://127.0.0.1:9"))
    o = g.ia.arguments({"id": modele.parent.name, "nom": modele.stem, "fichier": str(modele),
                        "octets": sum(f.stat().st_size for f in modele.parent.glob("*.gguf") if modele.stem[:20] in f.name),
                        "vision": any(modele.parent.glob("mmproj*.gguf"))})
    g.fermer()
    o[o.index("--slot-save-path") + 1] = str(reserve)
    return o


RESERVE: Path | None = None           # dossier de réserve du serveur du banc, le même pour toutes les Guildes du passage


def neuve(url: str, agents=EQUIPE):
    d = jetable() / "donnees"
    g = ouvrir(Config(donnees=d, url_llm=url))
    for m in agents:
        initialiser(g, m)
    if getattr(g.moteur, "reserve", None) is not None and RESERVE is not None:
        g.moteur.reserve.dossier = RESERVE
    return g


def contexte(url: str) -> list[dict]:
    """Ce que chaque agent lit avant le premier mot d'une conversation neuve, en tokens du modèle servi."""
    g = neuve(url)
    llm = g.moteur.llm
    lignes = []
    for a in g.equipe.agents():
        ag, fil = g.moteur.agent(a), g.fils.obtenir(f"prive:{a}")
        msgs = g.moteur.requete(ag, fil)
        outils = g.moteur.definitions_du_tour(ag, fil, None)
        n = lambda m, o: llm.compter(llm.rendre(m, o, "courant"))
        total, sans = n(msgs, outils), n(msgs, None)
        lignes.append({"agent": a, "total": total, "outils": total - sans, "nb_outils": len(outils),
                       "regles": llm.compter(regles(**g.outils.pour_le_socle(a))), "fiche": llm.compter(ag.fiche)})
    g.fermer()
    return lignes


def _mesurer(g, depuis: int) -> dict:
    r = dict(g.base.un("SELECT COUNT(*) appels, COALESCE(SUM(prompt_n),0) lus, COALESCE(SUM(cache_n),0) repris, "
                       "COALESCE(SUM(prompt_ms),0)/1000 lecture_s, COALESCE(SUM(predicted_n),0) ecrits, "
                       "COALESCE(SUM(predicted_ms),0)/1000 ecriture_s FROM mesures WHERE id>?", (depuis,)))
    r["reserve_s"] = g.base.un("SELECT COALESCE(SUM(prompt_ms),0)/1000 s FROM mesures WHERE id>? AND type='reserve'", (depuis,))["s"]
    return {k: round(v, 2) for k, v in r.items()}


def _dernier(g) -> int:
    return g.base.un("SELECT COALESCE(MAX(id),0) m FROM mesures")["m"]


def attente(url: str) -> list[dict]:
    """Attente avant le premier mot (lecture du prompt) dans les situations de tous les jours. La fiche de chaque agent
    porte une marque propre au passage : rien n'est repris d'un passage précédent, le « froid » est vraiment froid."""
    g = neuve(url)
    marque = f"\n<!-- {time.time_ns()} -->\n"
    for f in (g.cfg.donnees / "agents").glob("*/fiche.md"):
        t = f.read_text(encoding="utf-8")
        f.write_text(t.rstrip() + marque, encoding="utf-8")
    lignes = []

    def jouer(etape: str, fil: str, agent: str, texte: str):
        d = _dernier(g)
        g.fils.obtenir(fil)
        g.base.x("INSERT INTO journal(fil, auteur, texte, type, cree_le) VALUES(?,?,?,'message',datetime('now'))",
                 (fil, "utilisateur", texte))
        g.moteur.tour(agent, fil)
        m = _mesurer(g, d)
        lignes.append({"etape": etape, **m})
        print(f"  {etape:<34} lus {m['lus']:>6} repris {m['repris']:>6} attente {m['lecture_s']:>6.2f} s "
              f"(dont réserve {m['reserve_s']:.2f} s)", flush=True)

    jouer("1er message (froid)", "prive:majordome", "majordome", NOTES + COURT)
    jouer("suite (chaud)", "prive:majordome", "majordome", "Et maintenant ?" + COURT)
    s = g.fils.creer_salon("essai", ["majordome", "chef", "redacteur"], "chef")
    jouer("même agent, autre conversation", s.id, "majordome", "Bonjour." + COURT)
    for a in ("chef", "redacteur", "relecteur", "forgeron"):
        jouer(f"autre agent ({a})", f"prive:{a}", a, NOTES + COURT)
    jouer("retour après 5 conversations", "prive:majordome", "majordome", "Je reviens." + COURT)
    g.moteur.llm.json([{"role": "user", "content": "Donne un titre court à : " + NOTES[:600]}],
                      {"type": "object", "properties": {"titre": {"type": "string"}}, "required": ["titre"]}, "extraction"
                      if "extraction" in g.moteur.llm.profil.reglages else "courant", 60)
    jouer("après un appel annexe", "prive:majordome", "majordome", "Toujours là ?" + COURT)
    for a in ("chef", "redacteur"):
        jouer(f"retour ({a})", f"prive:{a}", a, "Et toi ?" + COURT)
    g.fermer()
    return lignes


def equipe(url: str, delai: float) -> dict:
    """Un vrai travail à plusieurs, du message de l'utilisateur au compte rendu : mention, délégation, écriture, relecture."""
    g = neuve(url, ["majordome", "chef-de-projet", "redacteur", "relecteur"])
    s = g.fils.creer_salon("atelier", ["chef", "redacteur", "relecteur"], "chef")
    o = g.orchestrateur()
    o.demarrer()
    t0 = time.monotonic()
    g.equipe.publier(s.id, "utilisateur", DEMANDE)
    time.sleep(1)
    calme = o.attendre_calme(delai, types=("message", "tour", "compactage"))
    duree = time.monotonic() - t0
    fichiers = {str(p.relative_to(g.cfg.donnees)): p.read_text(encoding="utf-8", errors="replace")
                for p in g.cfg.donnees.rglob("sortie*.md")}
    r = {"duree_s": round(duree, 1), "fini": bool(calme), **_mesurer(g, 0),
         "tours": g.base.un("SELECT COUNT(*) n FROM tours")["n"],
         "taches": [dict(t) for t in g.base.tous("SELECT id, titre, responsable, demandeur, statut, importance FROM taches")],
         "historique": [dict(h) for t in g.base.tous("SELECT id FROM taches") for h in g.equipe.historique(t["id"])],
         "appels": [dict(x) for x in g.base.tous("SELECT agent, fil, type, prompt_n, cache_n, predicted_n, duree FROM mesures ORDER BY id")],
         "total_juste": any(re.search(r"1[  \u202f.]?841", t) for t in fichiers.values()), "fichiers": fichiers,
         "journal": [dict(x) for x in g.base.tous("SELECT fil, auteur, texte FROM journal WHERE type='message' ORDER BY id")]}
    o.arreter()
    g.fermer()
    print(f"  équipe : {r['duree_s']} s, {r['tours']} tours, {r['appels']and len(r['appels'])} appels, "
          f"{r['lus']} lus, {r['repris']} repris, {r['ecrits']} écrits, total juste : {r['total_juste']}, "
          f"tâches : {[t['statut'] for t in r['taches']]}")
    return r


def vitesse(url: str) -> dict:
    """Lecture et écriture brutes du modèle, sur ~4 000 tokens jamais vus."""
    texte = f"{time.time_ns()} " + NOTES + NOTES[::-1]
    t = httpx.post(url + "/completion", json={"prompt": texte, "n_predict": 128, "ignore_eos": True, "cache_prompt": False,
                                              "temperature": 0}, timeout=600).json()["timings"]
    return {"tokens": t["prompt_n"], "lecture_tok_s": round(t["prompt_per_second"], 1),
            "ecriture_tok_s": round(t["predicted_per_second"], 1)}


def comparer(avant: Path, apres: Path) -> str:
    a, b = (json.loads(Path(p).read_text(encoding="utf-8")) for p in (avant, apres))
    l = ["| Mesure | Avant | Après |", "|---|---|---|"]
    for k, nom in (("lecture_tok_s", "Lecture (tok/s)"), ("ecriture_tok_s", "Écriture (tok/s)")):
        if k in a.get("vitesse", {}) and k in b.get("vitesse", {}):
            l.append(f"| {nom} | {a['vitesse'][k]} | {b['vitesse'][k]} |")
    for x in a.get("contexte", []):
        if y := next((y for y in b.get("contexte", []) if y["agent"] == x["agent"]), None):
            l.append(f"| Contexte de {x['agent']} (tokens, dont outils) | {x['total']} ({x['outils']}) | {y['total']} ({y['outils']}) |")
    for x in a.get("attente", []):
        if y := next((y for y in b.get("attente", []) if y["etape"] == x["etape"]), None):
            l.append(f"| {x['etape']} : attente (tokens lus) | {x['lecture_s']} s ({x['lus']}) | {y['lecture_s']} s ({y['lus']}) |")
    if a.get("equipe") and b.get("equipe"):
        for k, nom in (("duree_s", "Travail d'équipe : durée (s)"), ("tours", "Tours"), ("lus", "Tokens lus"),
                       ("ecrits", "Tokens écrits"), ("total_juste", "Résultat juste")):
            l.append(f"| {nom} | {a['equipe'][k]} | {b['equipe'][k]} |")
    for k in sorted(set(a.get("memoire", {})) & set(b.get("memoire", {}))):
        l.append(f"| Mémoire {k} (Mio) | {a['memoire'][k]} | {b['memoire'][k]} |")
    return "\n".join(l)


def main():
    args, options = sys.argv[1:], []
    if "--" in args:
        args, options = args[:args.index("--")], args[args.index("--") + 1:]
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("partie", choices=["contexte", "attente", "vitesse", "equipe", "tout", "comparer"])
    p.add_argument("fichiers", nargs="*")
    p.add_argument("--url")
    p.add_argument("--llama", type=Path)
    p.add_argument("--modele", type=Path)
    p.add_argument("--port", type=int, default=18191)
    p.add_argument("--ceder", default="http://127.0.0.1:8091", help="serveur à ménager : s'il se réveille, le banc s'arrête")
    p.add_argument("--etiquette", default="mesure")
    p.add_argument("--sortie", type=Path, default=Path(tempfile.gettempdir()) / "guilde-perf")
    p.add_argument("--delai", type=float, default=1200)
    a = p.parse_args(args)
    if a.partie == "comparer":
        print(comparer(*a.fichiers))
        return
    a.sortie.mkdir(parents=True, exist_ok=True)
    serveur = None
    if a.llama and a.modele:
        global RESERVE
        if not options:
            RESERVE = jetable() / "reserve"
            RESERVE.mkdir()
            os.environ.setdefault("GGML_OP_OFFLOAD_MIN_BATCH", "128")      # comme systeme.demarrer_service
            options = options_de_l_app(a.modele.expanduser(), RESERVE)
        serveur = Serveur(a.llama.expanduser(), a.modele.expanduser(), a.port, options, a.ceder,
                          a.sortie / f"{a.etiquette}.log")
        a.url = serveur.url
    if not a.url or httpx.URL(a.url).port == INTERDIT:
        raise SystemExit("Donne --url (jamais le serveur de l'app, port 8091), ou --llama et --modele.")
    r = {"etiquette": a.etiquette, "options": options, "modele": str(a.modele or "")}
    try:
        if serveur:
            r["demarrage_s"] = serveur.demarrage
        if a.partie in ("vitesse", "tout"):
            r["vitesse"] = vitesse(a.url)
            print("  vitesse", r["vitesse"], flush=True)
        if a.partie in ("contexte", "tout"):
            r["contexte"] = contexte(a.url)
            for l in r["contexte"]:
                print("  contexte", l, flush=True)
        if a.partie in ("attente", "tout"):
            r["attente"] = attente(a.url)
        if a.partie in ("equipe", "tout"):
            r["equipe"] = equipe(a.url, a.delai)
        if serveur:
            r["memoire"] = serveur.memoire()
            print("  mémoire", r["memoire"])
    finally:
        if serveur:
            serveur.arreter()
        (a.sortie / f"{a.etiquette}.json").write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding="utf-8")
    print(a.sortie / f"{a.etiquette}.json")


if __name__ == "__main__":
    main()
