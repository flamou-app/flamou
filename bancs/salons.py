"""Banc salons / relecture : Guilde jetable dans /tmp, Qwen4 local."""
import json, os, re, shutil, sys, tempfile, time
from pathlib import Path
os.environ["GUILDE_TROUSSEAU"] = "memoire"
from guilde.app import ouvrir
from guilde.equipe import politesse_seulement
from guilde.config import Config
from guilde.fiches import installer_modele
from guilde.orchestrateur import Orchestrateur

def neuve(nom, agents):
    d = Path(tempfile.mkdtemp(prefix=f"{nom}-", dir="/tmp/flamou-salons")) / "donnees"
    for a in agents:
        installer_modele(d, {"chef": "chef-de-projet"}.get(a, a))
    (d / "moi").mkdir(parents=True, exist_ok=True)
    g = ouvrir(Config(donnees=d))
    o = Orchestrateur(g.moteur)
    if nom != "relecture":
        o.demarrer()
    return d, g, o

def mesures(g):
    r = g.base.un("SELECT COUNT(*) n, COALESCE(SUM(prompt_n+cache_n),0) lus, COALESCE(SUM(predicted_n),0) gen FROM mesures")
    return dict(r)

def journal(g, fil):
    return [dict(x) for x in g.base.tous("SELECT id, auteur, texte FROM journal WHERE fil=? AND type='message' ORDER BY id", (fil,))]

politesse_seule = politesse_seulement

def salon(rep, membres, animateur, texte, etiquette):
    d, g, o = neuve("salon", membres)
    s = g.fils.creer_salon("equipe", membres, animateur)
    t0 = time.time()
    g.equipe.publier(s.id, "utilisateur", texte)
    time.sleep(1)
    o.attendre_calme(900)
    dt = time.time() - t0
    msgs = journal(g, s.id)
    ag = [m for m in msgs if m["auteur"].startswith("agent:")]
    m = mesures(g)
    tours = g.base.un("SELECT COUNT(*) n FROM file WHERE type='tour'")["n"]
    res = {"politesses": sum(politesse_seule(x["texte"]) for x in ag), "scenario": etiquette, "repetition": rep, "messages_agents": len(ag), "tours": tours, "secondes": round(dt, 1),
           "tokens_lus": m["lus"], "tokens_generes": m["gen"], "appels_modele": m["n"],
           "messages": [(x["auteur"], x["texte"]) for x in msgs]}
    o.arreter()
    return res

def relecture(rep, faux):
    agents = ["redacteur", "relecteur", "chef"]
    d, g, o = neuve("relecture", agents)
    partage = d / "agents" / "chef" / "partage"
    partage.mkdir(parents=True, exist_ok=True)
    total = 1240 + 860 + 415
    ecrit = total + (150 if faux else 0)
    (partage / "budget.md").write_text(
        f"# Budget de la sortie d'équipe\n\n| Poste | Montant |\n|---|---|\n| Transport | 1 240 € |\n"
        f"| Hébergement | 860 € |\n| Repas | 415 € |\n| **Total** | **{ecrit} €** |\n", encoding="utf-8")
    t0 = time.time()
    n = g.equipe.creer_tache("Budget de la sortie", "Vérifie le fichier budget.md du dossier partagé et rends-le.",
                             "redacteur", "chef", "prive:chef",
                             criteres="Le total du tableau est égal à la somme des postes.", importance="haute")
    # le rédacteur ne refait pas le calcul : on simule sa passation, avec le fichier tel quel
    # l'orchestrateur ne tourne pas encore : le rédacteur n'a rien fait, sa passation livre le fichier tel quel
    g.equipe.passation(n, "redacteur", "J'ai relu budget.md, les montants sont reportés.", ["budget.md"],
                       "budget.md dans le dossier partagé", "", "demandeur")
    o.demarrer()
    time.sleep(1)
    o.attendre_calme(900)
    dt = time.time() - t0
    hist = g.equipe.historique(n)
    verdicts = [h["details"] for h in hist if h["evenement"] == "relecture"]
    t = g.equipe.tache(n)
    m = mesures(g)
    contenu = (partage / "budget.md").read_text(encoding="utf-8")
    res = {"scenario": "relecture-" + ("erreur" if faux else "juste"), "repetition": rep, "statut": t["statut"],
           "verdicts": verdicts, "secondes": round(dt, 1), "tokens_lus": m["lus"], "tokens_generes": m["gen"],
           "fichier_corrige": f"{total} €" in contenu and faux,
           "journal": [(x["auteur"], x["texte"][:250]) for x in journal(g, f"tache:{n}")]}
    o.arreter()
    return res

if __name__ == "__main__":
    quoi, reps, sortie = sys.argv[1], int(sys.argv[2]), sys.argv[3]
    out = []
    for i in range(reps):
        if quoi == "salon":
            r = salon(i + 1, ["chef", "redacteur", "chercheur"], "chef",
                      "On prépare une sortie d'équipe samedi prochain. Proposez une idée d'activité pour 8 personnes, "
                      "avec un budget indicatif.", "salon-3-agents")
        elif quoi == "salon2":
            r = salon(i + 1, ["redacteur", "chercheur"], "redacteur",
                      "@chercheur combien font 15 % de 240 ? Réponds juste le nombre.", "salon-question-simple")
        elif quoi == "politesse":
            r = salon(i + 1, ["redacteur", "chercheur", "chef"], "chef",
                      "@redacteur merci pour ta proposition de sortie, elle est parfaite. @chercheur merci aussi pour les "
                      "tarifs.", "salon-remerciement")
        elif quoi == "salon3":
            r = salon(i + 1, ["redacteur", "chercheur", "chef"], "chef",
                      "@tous merci, la sortie est annulée. Pas besoin de répondre.", "salon-tous-sans-reponse")
        else:
            r = relecture(i + 1, quoi == "erreur")
        out.append(r)
        print(json.dumps({k: v for k, v in r.items() if k not in ("messages", "journal")}, ensure_ascii=False), flush=True)
    Path(sortie).write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
