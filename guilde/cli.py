"""Interface terminal de Guilde (phases 1 et 2). L'interface web arrive en phase 3.

Le premier terminal ouvert fait tourner l'orchestrateur ; les suivants déposent leurs messages
dans la file d'attente et suivent les fils (mode « client »). Tout passe par la base SQLite.
"""

import argparse
import json
from pathlib import Path
import os
import sys
import threading
import time
import yaml

from .produit import PRODUIT
from . import actions, emplacement, systeme
from .app import initialiser, ouvrir, se_presenter
from .config import FICHIER_REGLAGES, Config, charger_reglages
from .equipe import STATUTS_OUVERTS
from .fiches import charger_agent, copier_agent, installer_modele, lister_agents
from .fichiers import maintenant
from .memoire import TYPES
from .orchestrateur import DejaLance, arret_global, regler_arret_global

TTY = sys.stdout is not None and sys.stdout.isatty()
_impression = threading.Lock()


def gris(t: str) -> str:
    return f"\033[2m{t}\033[0m" if TTY else t


def gras(t: str) -> str:
    return f"\033[1m{t}\033[0m" if TTY else t


def dire(*morceaux, fin="\n") -> None:
    with _impression:
        print(*morceaux, end=fin, flush=True)


def info(t: str) -> None:
    dire(gris(f"  · {t}"))


# --- événements de l'orchestrateur -------------------------------------------

MESSAGES_EVENEMENTS = {
    "pause": lambda i: "En pause : le modèle ne répond pas (carte graphique occupée, ou pas encore lancé). Je reprends dès qu'il répond.",
    "reprise": lambda i: "Le modèle local répond de nouveau, je reprends.",
    "reprise_file": lambda i: f"Reprise de {i['taches']} travail(s) interrompu(s) par un arrêt.",
    "froid": lambda i: (f"{i['agent']} se réveille : relecture de son contexte, environ une minute."
                        if i.get("apres_pause") else None),
    "reveil": lambda i: ("Le modèle local se réveille (il dormait pour rendre la carte graphique) : premier message plus "
                         "lent, jusqu'à une minute."),
    "compactage": lambda i: f"{i['agent']} range sa mémoire ({i['fil']}, en arrière-plan).",
    "compactage_fini": lambda i: (None if i.get("fait") else f"Compactage non fait : {i.get('raison')}"),
    "erreur": lambda i: f"Erreur ({i['type']}) : {i['erreur']}" + (" — abandon" if i.get("definitif") else " — nouvel essai"),
}


def afficher_evenement(type_: str, i: dict) -> None:
    f = MESSAGES_EVENEMENTS.get(type_)
    texte = f(i) if f else None
    if texte:
        dire("\n" + gris(f"  · {texte}"))


def nom_fil(g, fil_id: str) -> str:
    try:
        return g.fils.obtenir(fil_id).nom
    except KeyError:
        return fil_id


# --- conversation (privée ou salon) ------------------------------------------

class Affichage:
    """Affiche ce qui se passe dans un fil : réponses en direct, messages de Guilde, autres agents."""

    def __init__(self, g):
        self.g = g
        self.en_direct: set[str] = set()

    def __call__(self, type_: str, auteur: str, texte: str) -> None:
        nom = self.g.equipe.nom(auteur)
        if type_ == "debut":
            self.en_direct.add(auteur)
            dire("\n" + gras(f"{nom} > "), fin="")
        elif type_ == "texte":
            dire(texte, fin="")
        elif type_ == "reveil":
            dire("\n" + gris("  · Le modèle local se réveille : premier message plus lent, jusqu'à une minute."))
        elif type_ == "rien":
            if auteur in self.en_direct:
                self.en_direct.discard(auteur)
                dire(gris("(rien à ajouter)"))
        elif type_ == "publication" and auteur != "utilisateur":
            if auteur in self.en_direct:
                self.en_direct.discard(auteur)
                dire()
            else:
                self.message(auteur, texte)

    def message(self, auteur: str, texte: str) -> None:
        if auteur == "guilde":
            dire("\n" + gris(f"{PRODUIT} · " + texte.replace("\n", "\n        ")))
        elif auteur == "utilisateur":
            dire("\n" + gras("Toi > ") + texte)
        else:
            dire("\n" + gras(f"{self.g.equipe.nom(auteur)} > ") + texte)


def travail_en_cours(g, fil: str) -> bool:
    return bool(g.base.un("SELECT 1 FROM file WHERE fil=? AND type IN ('message','tour') "
                          "AND etat IN ('attente','en_cours')", (fil,)))


def discuter(g, fil_id: str, titre: str) -> int:
    fil = g.fils.obtenir(fil_id)
    affichage = Affichage(g)
    orch = g.orchestrateur(sur_evenement=afficher_evenement)
    client = False
    try:
        orch.demarrer()
        orch.ecouter(fil.id, affichage)
    except DejaLance:
        client = True
    dire(gris(f"{titre}. /aide pour les commandes, Ctrl+D pour quitter."))
    if client:
        info(f"{PRODUIT} tourne déjà ailleurs : je dépose tes messages et je suis le fil.")
    elif not g.llm.sante():
        info("Le modèle local ne répond pas : tes messages attendront qu'il soit lancé (Profil › Intelligence).")
    for r in reversed(g.base.tous("SELECT auteur, texte FROM journal WHERE fil=? AND type='message' "
                                  "ORDER BY id DESC LIMIT 6", (fil.id,))):
        affichage.message(r["auteur"], r["texte"])
    vu = g.base.un("SELECT MAX(id) AS m FROM journal WHERE fil=?", (fil.id,))["m"] or 0
    arret = threading.Event()

    def suivre():   # mode client : les messages arrivent par la base
        nonlocal vu
        while not arret.wait(0.5):
            for r in g.base.tous("SELECT id, auteur, texte FROM journal WHERE fil=? AND id>? AND type='message' "
                                 "ORDER BY id", (fil.id, vu)):
                vu = r["id"]
                if r["auteur"] != "utilisateur":
                    affichage.message(r["auteur"], r["texte"])
    if client:
        threading.Thread(target=suivre, daemon=True).start()
    try:
        while True:
            try:
                texte = input(gras("\nToi > ")).strip()
            except EOFError:
                dire()
                break
            if not texte:
                continue
            if texte.startswith("/"):
                if commande_interne(g, fil, texte):
                    break
                continue
            g.equipe.publier(fil.id, "utilisateur", texte)
            time.sleep(0.3)
            while travail_en_cours(g, fil.id):   # on attend les réponses de ce fil (Ctrl+C pour reprendre la main)
                time.sleep(0.3)
            time.sleep(0.6 if client else 0.1)
    except KeyboardInterrupt:
        dire()
        info("Interrompu. Le travail en cours reprendra au prochain lancement.")
    finally:
        arret.set()
        if not client:
            orch.arreter()
    return 0


def commande_interne(g, fil, texte: str) -> bool:
    cmd = texte.split()[0]
    if cmd in ("/quitter", "/q"):
        return True
    if cmd == "/memoire":
        afficher_memoire(g, fil.membres[0] if fil.type == "prive" else None, False, g.fils.portee_ici(fil))
    elif cmd == "/fil":
        dire(g.fils.fil_rouge(fil).rendu())
    elif cmd == "/etat":
        afficher_etat(g)
    elif cmd == "/taches":
        afficher_taches(g, False)
    elif cmd == "/validations":
        afficher_validations(g)
    elif cmd == "/lecons":
        afficher_lecons(g)
    elif cmd == "/compacter" and fil.type == "prive":
        g.equipe.enfiler("compactage", fil.membres[0], fil.id)
        info("Compactage demandé (en arrière-plan).")
    else:
        dire("/memoire  ce que savent les agents ici\n/fil      le fil rouge de ce fil\n/taches   le tableau des tâches\n"
             "/validations  cartes en attente\n/etat     serveur et file d'attente\n/lecons   leçons à valider\n"
             "/compacter  forcer un compactage (conversation privée)\n/quitter"
             + ("\nDans un salon : @identifiant pour s'adresser à un agent, @tous pour tout le monde." if fil.type == "salon" else ""))
    return False


def cmd_parler(g, args) -> int:
    agent = charger_agent(g.cfg.donnees, args.agent)
    if g.equipe.etat_agent(agent.id) != "actif":
        info(f"{agent.nom} est {g.equipe.etat_agent(agent.id)} : tes messages attendront.")
    return discuter(g, f"prive:{agent.id}", f"Conversation avec {agent.nom}")


def cmd_salon(g, args) -> int:
    if args.action == "creer":
        membres = [m.strip() for m in (args.membres or "").split(",") if m.strip()]
        for m in membres:
            charger_agent(g.cfg.donnees, m)
        f = g.fils.creer_salon(args.nom, membres, args.animateur, args.projet)
        dire(f"Salon « {f.nom} » créé : {', '.join(f.membres)} (animateur : {f.animateur}).")
        return 0
    if args.action == "ajouter":
        f = g.fils.obtenir(f"salon:{args.nom}")
        for m in (args.membres or "").split(","):
            if m.strip():
                charger_agent(g.cfg.donnees, m.strip())
                g.fils.ajouter_membre(f, m.strip())
        dire(f"Membres : {', '.join(f.membres)}")
        return 0
    f = g.fils.obtenir(f"salon:{args.nom}")
    return discuter(g, f.id, f"Salon « {f.nom} » ({', '.join('@' + m for m in f.membres)})")


def cmd_salons(g, args) -> int:
    for f in g.fils.lister("salon"):
        dire(f"  {f.nom:<20} {', '.join(f.membres)}  (animateur {f.animateur}{', projet ' + f.projet if f.projet else ''})")
    return 0


def cmd_fils(g, args) -> int:
    for f in g.fils.lister():
        r = g.base.un("SELECT COUNT(*) AS n, MAX(cree_le) AS d FROM journal WHERE fil=? AND type='message'", (f.id,))
        dire(f"  {f.id:<28} {r['n']:>4} messages  {(r['d'] or '')[:16]}  {f.nom}")
    return 0


def cmd_lire(g, args) -> int:
    affichage = Affichage(g)
    g.fils.obtenir(args.fil)
    lignes = g.base.tous("SELECT auteur, texte, cree_le FROM journal WHERE fil=? AND type='message' "
                         "ORDER BY id DESC LIMIT ?", (args.fil, args.n))
    for r in reversed(lignes):
        dire(gris(r["cree_le"][11:16]), fin="")
        affichage.message(r["auteur"], r["texte"])
    return 0


def cmd_travailler(g, args) -> int:
    """Fait travailler les agents sans conversation ouverte (délégations, tâches en cours)."""
    orch = g.orchestrateur(sur_evenement=lambda t, i: (
        dire(gris(f"[{nom_fil(g, i['fil'])}] ") + gras(g.equipe.nom(i["auteur"])) + " : " + i["texte"][:300])
        if t == "publication" else afficher_evenement(t, i)))
    try:
        orch.demarrer()
    except DejaLance as e:
        dire(str(e))
        return 1
    info("Les agents travaillent. Ctrl+C pour arrêter (le travail reprendra au prochain lancement).")
    try:
        if args.jusqua_calme:
            time.sleep(1)
            orch.attendre_calme(types=("message", "tour", "compactage", "rechauffage"))
        else:
            while True:
                time.sleep(1)
    except KeyboardInterrupt:
        dire()
    finally:
        orch.arreter()
    return 0


# --- agents ------------------------------------------------------------------

def cmd_agents(g, args) -> int:
    for c in g.equipe.annuaire():
        role = f" [{c['role']}]" if c["role"] else ""
        dire(f"  {c['id']:<16} {c['nom']:<22} {c['etat']:<8} {c['specialite']}{role}")
    return 0


def cmd_agent(g, args) -> int:
    if args.action == "nouveau":
        if (g.cfg.donnees / "agents" / args.id / "fiche.md").exists():
            dire(f"L'agent {args.id} existe déjà.")
            return 1
        if args.copie:
            copier_agent(g.cfg.donnees, args.copie, args.id)
        else:
            installer_modele(g.cfg.donnees, args.modele or args.id, args.id)
        g.depot.enregistrer(f"utilisateur : nouvel agent {args.id}")
        dire(f"Agent {args.id} prêt : {g.cfg.donnees / 'agents' / args.id}")
        return 0
    etat = {"pause": "pause", "activer": "actif", "desactiver": "inactif"}[args.action]
    g.equipe.regler_etat(args.id, etat)
    dire(f"{args.id} : {etat}")
    return 0


def cmd_forgeron(g, args) -> int:
    f = g.outils.forgeron
    if args.action == "restaurer":
        if not args.version:
            dire("guilde forgeron AGENT restaurer --version 2")
            return 1
        r = f.restaurer(args.id, args.version)
        g.depot.enregistrer(f"utilisateur : {args.id} revient à la {r['restauree']}")
        dire(f"{args.id} : {r['restauree']} remise en service (devient la version {r['version']}).")
        return 0
    if args.action == "proposer":
        # La carte d'installation du brouillon (fiche, accès, liste d'outils), comme si le Forgeron l'avait demandée :
        # mêmes garde-fous (tests réussis au banc avec exactement cette liste), l'utilisateur décide dans « À décider ».
        from .fiches import charger_agent
        from .outils import ContexteTour
        fil = g.fils.obtenir("prive:forgeron")
        ctx = ContexteTour(agent=charger_agent(g.cfg.donnees, "forgeron"), tour=None, fil=fil,
                           portees=g.fils.portees(fil, "forgeron"))
        r = json.loads(g.outils.executer("forge_installer", json.dumps(
            {"agent": args.id, "resume": args.resume or "liste d'outils et fiche du brouillon"}, ensure_ascii=False), ctx))
        dire(f"Carte {r['en_attente_validation']} posée : à décider dans « À décider »." if "en_attente_validation" in r
             else f"Pas de carte : {r.get('erreur', r)}")
        return 0 if "en_attente_validation" in r else 1
    if args.action == "tester":
        r = f.tester(args.id, "en_service" if args.en_service else "brouillon")
        dire(f"{r['reussis']}/{r['total']} réussis")
        for c in r["cas"]:
            dire(f"  {'ok ' if c['reussi'] else 'NON'} {c['nom']} — {c['raison']}")
        return 0
    d = f.lire(args.id)
    dire(gras(f"Agent {args.id}") + f" — versions gardées : {', '.join(d['versions']) or 'aucune'}")
    for c, r in d["derniers_resultats"].items():
        dire(f"  Tests ({c.replace('_', ' ')}) : {r['score']} le {r['le'][:16]}")
        for e in r["echecs"]:
            dire(f"    NON {e['nom']} — {e['raison']}")
    if d.get("acces_proposes"):
        dire("Accès proposés : " + f.texte_acces(d["acces_proposes"]))
        if d["acces_proposes"].get("outils"):
            lo = f.liste_outils(args.id, d["acces_proposes"])
            dire(f"Liste d'outils proposée : {lo['nombre']} outils (socle {len(lo['socle'])}, gardés {len(lo['autres'])}, "
                 f"ajoutés {len(lo['ajoutes'])}, retirés {len(lo['retires'])})")
    if "brouillon" in d:
        dire(gras("\nAvant / après :"))
        dire(f.comparer(args.id)["difference"] or "(aucune différence)")
    else:
        dire("Pas de brouillon en cours.")
    return 0


def cmd_routines(g, args) -> int:
    r = g.routines
    if args.action == "lancer":
        r.declencher(args.nom)
        dire(f"Routine {args.nom} mise en file (elle tourne dès que {PRODUIT} est lancé).")
    elif args.action in ("pause", "reprendre"):
        r.regler(args.nom, actif=args.action == "reprendre")
        g.depot.enregistrer(f"utilisateur : routine {args.nom} {args.action}")
        dire(f"{args.nom} : {'reprise' if args.action == 'reprendre' else 'en pause'}")
    elif args.action == "retirer":
        r.enregistrer(args.nom, None)
        g.depot.enregistrer(f"utilisateur : routine {args.nom} retirée")
        dire(f"{args.nom} retirée.")
    else:
        for x in r.lister():
            etat = "" if x["actif"] else " (pause)"
            quand = x.get("quand") or f"sur {x.get('evenement')}"
            dire(f"  {x['nom']:<16} {x['genre']:<15} {x.get('agent') or ('salon ' + x['salon'] if x.get('salon') else 'guilde'):<12} {quand}{etat}"
                 + (f" · prochaine {x['prochaine'][:16].replace('T', ' ')}" if x.get("prochaine") else ""))
            for h in x["historique"][:3]:
                dire(f"      {h['debut'][:16].replace('T', ' ')}  {h['resultat']:<8} {h['texte'][:90].replace(chr(10), ' ')}")
        dire(f"\nRéglages : {r.fichier}")
    return 0


def cmd_compte(g, args) -> int:
    import getpass
    from .comptes import connecter
    c = g.outils.comptes
    if args.action == "google":
        if args.fichier:   # le JSON téléchargé depuis Google Cloud (client « Application de bureau »)
            d = json.loads(Path(args.fichier).expanduser().read_text())
            d = d.get("installed") or d.get("web") or {}
            cid, sec = d.get("client_id", ""), d.get("client_secret", "")
        else:
            dire("Identifiants du client OAuth « Application de bureau » (Google Cloud > API et services > Identifiants).")
            dire(f"Ils vont dans le trousseau système, jamais dans les fichiers de {PRODUIT}. Rien ne s'affiche à la saisie.")
            cid = getpass.getpass("ID client : ").strip()
            sec = getpass.getpass("Code secret du client : ").strip()
        if not cid.endswith(".apps.googleusercontent.com") or not sec:
            dire("L'ID client doit finir par .apps.googleusercontent.com.")
            return 1
        c.trousseau.mettre("google:client_id", cid)
        c.trousseau.mettre("google:client_secret", sec)
        dire("Rangé dans le trousseau. Ensuite : guilde compte connecter gmail"
             + (f"\nTu peux maintenant supprimer {args.fichier} (il contient le secret)." if args.fichier else ""))
    elif args.action == "connecter":
        nom = args.nom or "gmail"
        if nom not in c.config():
            c.ecrire_config({**c.config(), nom: {"type": "gmail", "adresse": "", "agents": [], "expire_jours": 7}})
        gm = c.gmail(nom)
        dire("Ton navigateur va s'ouvrir sur la page de Google : choisis ton compte et accepte.")
        connecter(gm)
        cfg = c.config()
        cfg[nom]["adresse"] = gm.adresse()
        cfg[nom]["connecte_le"] = maintenant()
        c.ecrire_config(cfg)
        g.depot.enregistrer(f"utilisateur : compte {nom} connecté")
        dire(f"Connecté : {cfg[nom]['adresse']}. Agents autorisés : {', '.join(cfg[nom].get('agents') or []) or 'aucun'}.")
        if cfg[nom].get("expire_jours"):
            dire(f"Mode test chez Google : la connexion dure {cfg[nom]['expire_jours']} jours, tu seras prévenu la veille.")
    elif args.action == "deconnecter":
        nom = args.nom or "gmail"
        c.trousseau.retirer(f"{nom}:refresh")
        dire(f"{nom} déconnecté (le jeton est retiré du trousseau). Pense aussi à retirer l'accès chez Google : "
             "myaccount.google.com/connections")
    else:
        for x in c.etat():
            dire(f"  {x['nom']:<10} {x['type']:<8} {x['adresse'] or '(adresse inconnue)':<32} "
                 f"{'connecté' if x['connecte'] else 'non connecté'} · agents : {', '.join(x['agents']) or 'aucun'}")
        dire(f"Secrets dans le trousseau : {', '.join(c.trousseau.lister()) or 'aucun'}")
    return 0


def cmd_navigateur(g, args) -> int:
    p = g.outils.navigateur
    if args.action == "appairer":
        jeton = p.nouveau_jeton()
        dire(f"Dans Chrome : icône de l'extension {PRODUIT} > colle ce code > Connecter.")
        dire(f"\n  {jeton}\n")
        dire("Il remplace le code précédent (l'ancienne connexion est refusée à la prochaine reconnexion).")
        g.base.auditer("utilisateur", "", "navigateur", "{}", "nouveau code d'appairage", None)
        return 0
    c = p.config()
    dire(f"Extension : dossier {Path(__file__).resolve().parent.parent / 'extension'} (chrome://extensions > "
         "Mode développeur > Charger l'extension non empaquetée)")
    for agent, r in (c.get("agents") or {}).items():
        dire(f"  {agent:<14} sites : {', '.join(r.get('sites') or []) or 'aucun'}")
    dire(f"  interdits : {', '.join(c.get('interdits') or []) or 'aucun'}")
    dire(f"  vision : {(c.get('vision') or {}).get('url') or 'pas branchée'}")
    dire(f"Réglages : {p.fichier}")
    return 0


def cmd_importer(g, args) -> int:
    imp = g.importation
    if args.fichier:
        r = imp.preparer(Path(args.fichier).expanduser())
        if r["travail"]:
            g.equipe.enfiler("importation", None, f"import:{r['import']}", charge={"import": r["import"], "origine": r["origine"]})
            dire(f"Export {r['origine']} : {r['messages']} messages de toi, {r['morceaux']} morceaux à lire par le modèle local "
                 f"en tâche de fond" + (f" ({r['ignores']} morceaux ignorés : limite atteinte)" if r["ignores"] else "") + ".")
            dire("Tu seras prévenu quand ce sera fini ; les faits arriveront dans « À décider ».")
        else:
            dire(f"{r['proposes']} fait(s) proposé(s) ; valide-les dans « À décider » ou ici : guilde importer --voir")
        return 0
    attente = imp.en_attente()
    if args.tout_valider or args.tout_refuser:
        n = imp.decider([x["id"] for x in attente], "validee" if args.tout_valider else "refusee")
        if args.tout_valider:
            g.depot.enregistrer(f"utilisateur : {n} souvenirs importés validés")
        dire(f"{n} proposition(s) {'validée(s)' if args.tout_valider else 'refusée(s)'}.")
        return 0
    for x in attente:
        dire(f"  {x['id']}  [{x['source']}] {x['texte']}")
    dire(f"{len(attente)} en attente. guilde importer --tout-valider | --tout-refuser (ou une par une dans « À décider »)")
    return 0


# --- tâches et validations -----------------------------------------------------

def afficher_taches(g, toutes: bool) -> None:
    cond = "" if toutes else f"WHERE statut IN ({','.join(repr(s) for s in STATUTS_OUVERTS)}, 'bloquee')"
    lignes = g.base.tous(f"SELECT * FROM taches {cond} ORDER BY id")
    if not lignes:
        dire("Aucune tâche." if toutes else "Aucune tâche ouverte (guilde taches --toutes pour l'historique).")
    for colonne in ("a_faire", "en_cours", "relecture", "bloquee", "terminee", "annulee"):
        ts = [t for t in lignes if t["statut"] == colonne]
        if ts:
            dire(gras(f"\n{colonne.replace('_', ' ').upper()}"))
            for t in ts:
                extra = f" — {t['raison_blocage']}" if t["raison_blocage"] and colonne == "bloquee" else ""
                dire(f"  T-{t['id']:<4} {t['titre'][:50]:<50} resp. {g.equipe.nom_qui(t['responsable']):<14} "
                     f"pour {g.equipe.nom_qui(t['demandeur'])}{' !' if t['importance'] == 'haute' else ''}{extra}")


def cmd_taches(g, args) -> int:
    afficher_taches(g, args.toutes)
    return 0


def cmd_tache(g, args) -> int:
    e = g.equipe
    if args.action == "creer":
        n = e.creer_tache(args.titre, args.demande or args.titre, args.pour, "utilisateur", f"prive:{args.pour}",
                          criteres=args.criteres or "", importance=args.importance)
        dire(f"T-{n} créée pour {args.pour}. Lance « guilde travailler » ou ouvre une conversation pour qu'elle avance.")
        return 0
    if args.action == "relancer":
        e.relancer(args.n, args.consigne or "")
        dire(f"T-{args.n} relancée.")
        return 0
    if args.action == "annuler":
        e.annuler(args.n)
        dire(f"T-{args.n} annulée.")
        return 0
    t = e.tache(args.n)
    if t is None:
        dire(f"T-{args.n} introuvable.")
        return 1
    dire(gras(f"T-{t['id']} « {t['titre']} » — {t['statut']}"))
    dire(f"Demandée par {e.nom_qui(t['demandeur'])}, responsable : {e.nom_qui(t['responsable'])}, "
         f"importance {t['importance']}, {t['passations']} passation(s), {t['tokens']}/{t['budget_tokens']} tokens, "
         f"échéance {t['echeance'][11:16]}")
    dire(f"Demande : {t['demande']}")
    if t["criteres"]:
        dire(f"Critères : {t['criteres']}")
    dire(gras("\nHistorique"))
    for h in e.historique(t["id"]):
        d = h["details"]
        if h["evenement"] == "passation":
            detail = e.texte_passation(d).replace("\n", "\n            ") + f"\n            → {e.nom_qui(d['vers'])}"
        else:
            detail = ", ".join(f"{k} : {v}" for k, v in d.items() if v) if d else ""
        dire(f"  {h['cree_le'][11:16]}  {h['evenement']:<19} {e.nom_qui(h['qui']):<12} {detail}")
    dire(gris(f"\nConversation de la tâche : guilde lire tache:{t['id']}"))
    return 0


def afficher_validations(g) -> None:
    attente = g.validations.en_attente()
    if not attente:
        dire("Aucune carte de validation en attente.")
    for v in attente:
        dire(f"  V-{v['id']}  {g.equipe.nom('agent:' + v['agent'])} veut {v['resume']}  ({nom_fil(g, v['fil'])})")
        dire(gris(f"        arguments : {v['arguments']}"))


def cmd_validations(g, args) -> int:
    afficher_validations(g)
    return 0


def cmd_valider(g, args) -> int:
    nouveaux = json.loads(args.args) if args.args else None
    r = g.decider(args.n, args.decision, nouveaux)
    dire(f"V-{args.n} : {r['etat']}" + (f" — {r['resultat']}" if r.get("resultat") else ""))
    return 0


def cmd_regles(g, args) -> int:
    if args.retirer:
        g.validations.retirer_regle(args.retirer)
        dire(f"Règle {args.retirer} retirée.")
        return 0
    for r in g.validations.regles():
        dire(f"  {r['id']}  {r['agent']} peut toujours : {r['outil']}  (depuis le {r['cree_le'][:10]})")
    return 0


def cmd_stop(g, args) -> int:
    regler_arret_global(g.base, True)
    dire("ARRÊT GLOBAL : plus aucun agent ne travaille (le travail en cours est coupé et gardé en file). "
         "Pour repartir : guilde reprendre")
    return 0


def cmd_reprendre(g, args) -> int:
    regler_arret_global(g.base, False)
    dire("Les agents peuvent reprendre le travail.")
    return 0


def cmd_audit(g, args) -> int:
    for a in reversed(g.base.tous("SELECT * FROM audit ORDER BY id DESC LIMIT ?", (args.n,))):
        v = f" (V-{a['validation']})" if a["validation"] else ""
        dire(f"  {a['cree_le'][5:16]}  {a['agent']:<12} {a['outil']:<20} {a['arguments'][:70]}{v}")
        dire(gris(f"        → {a['resultat'][:110]}"))
    return 0


# --- mémoire ---------------------------------------------------------------

def afficher_memoire(g, agent_id: str | None, perimes: bool, autre: str | None = None) -> None:
    portees = [("moi", "Profil de l'utilisateur (partagé)")]
    if agent_id:
        portees.append((f"agent:{agent_id}", f"Mémoire privée de {agent_id}"))
    if autre:
        portees.append((autre, f"Mémoire de {autre}"))
    for portee, titre in portees:
        liste = [s for s in g.souvenirs.lire(portee) if perimes or not s.perime]
        dire(gras(f"\n{titre} — {len(liste)} souvenir(s)"))
        for s in liste:
            etat = gris(f" [périmé le {s.perime_le[:10]}, {s.raison_peremption}]") if s.perime else ""
            origine = gris(" [contenu externe]") if "externe" in s.source else ""
            dire(f"  {s.id}  {s.valide_depuis[:10]}  {s.type:<10} {s.texte}{etat}{origine}")


def cmd_memoire(g, args) -> int:
    afficher_memoire(g, args.agent, args.perimes, args.portee)
    return 0


def cmd_retenir(g, args) -> int:
    s = actions.retenir(g, args.portee or (f"agent:{args.agent}" if args.prive else "moi"), args.type, args.texte)
    dire(f"Noté : {s.id}")
    return 0


def cmd_corriger(g, args) -> int:
    ancien, n = actions.corriger(g, args.id, args.texte)
    dire(f"Corrigé : {ancien.id} (périmé) -> {n.id}")
    return 0


def cmd_oublier(g, args) -> int:
    s = actions.oublier(g, args.id)
    dire(f"Oublié : {s.texte}")
    return 0


def cmd_fil_rouge(g, args) -> int:
    cible = args.cible if ":" in args.cible else f"prive:{args.cible}"
    dire(g.fils.fil_rouge(g.fils.obtenir(cible)).rendu())
    return 0


def afficher_lecons(g) -> None:
    attente = g.lecons.en_attente()
    if not attente:
        dire("Aucune leçon à valider.")
    for l in attente:
        dire(f"  {l['id']}  ({l['agent']}, {l['cree_le'][:10]})  {l['texte']}")


def cmd_lecons(g, args) -> int:
    if not args.action:
        afficher_lecons(g)
        return 0
    s = actions.decider_lecon(g, args.id, args.action == "valider")
    dire(f"Validée : {s['id']} ({s['texte']})" if s else "Refusée.")
    return 0


def cmd_historique(g, args) -> int:
    for h, d, m in g.depot.historique(args.n):
        dire(f"  {h}  {d}  {m}")
    return 0


def cmd_annuler(g, args) -> int:
    c = g.depot.annuler(args.commit)
    g.souvenirs.reindexer()
    dire(f"Changement {args.commit} annulé (nouveau commit {c}).")
    return 0


# --- travaux et état ---------------------------------------------------------

def cmd_consolider(g, args) -> int:
    if args.sans_modele:
        from .consolidation import consolider
        dire(str(consolider(g.moteur, avec_modele=False)))
        return 0
    orch = g.orchestrateur(sur_evenement=afficher_evenement)
    try:
        orch.demarrer()
    except DejaLance as e:
        dire(f"{e} Ferme-le d'abord, ou attends la consolidation automatique (phase 6).")
        return 1
    try:
        t = orch.soumettre("consolidation")
        info("Consolidation en cours (doublons, profil, résumé de la journée)…")
        r = orch.attendre(t)
        dire(str(json.loads(r["resultat"] or "{}")))
        orch.attendre_calme(types=("rechauffage",))   # le socle a changé : on réchauffe avant de rendre la main
    finally:
        orch.arreter()
    return 0


def cmd_banc(g, args) -> int:
    """Banc d'agent sur plusieurs tours, contre un Forge d'essai isolé (feuille de route 3.1). Lancé par l'utilisateur."""
    from .banc import SCENARIOS, Banc, ErreurBanc, ForgeEssai, depot_forge, charger_scenarios, enregistrer
    try:
        scenarios = charger_scenarios(Path(args.fichier) if args.fichier else SCENARIOS,
                                      [x for x in (args.scenarios or "").split(",") if x])
    except ErreurBanc as e:
        dire(str(e))
        return 1
    fiches = {}
    for f in args.fiche or []:
        agent, _, chemin = f.partition("=")
        if not chemin or not Path(chemin).expanduser().exists():
            dire(f"--fiche AGENT=CHEMIN (fichier introuvable : {chemin or f})")
            return 1
        fiches[agent] = Path(chemin).expanduser()
    acces = {}
    for f in args.acces or []:
        agent, _, chemin = f.partition("=")
        if not chemin or not Path(chemin).expanduser().exists():
            dire(f"--acces AGENT=CHEMIN (fichier introuvable : {chemin or f})")
            return 1
        try:
            acces[agent] = g.outils.forgeron.verifier_acces(
                yaml.safe_load(Path(chemin).expanduser().read_text(encoding="utf-8")) or {}, agent,
                (g.cfg.donnees / "agents" / agent / "fiche.md").read_text(encoding="utf-8")
                if agent not in fiches else fiches[agent].read_text(encoding="utf-8"))
        except (ValueError, OSError, yaml.YAMLError) as e:
            dire(f"--acces {agent} : {e}")
            return 1
    if args.liste:
        for s in scenarios:
            dire(f"{s['id']:<20} {s.get('titre', '')} ({s['agent']}, {len(s['messages'])} message(s))")
        return 0
    if not g.llm.sante():
        dire(f"Le modèle local ne répond pas ({g.cfg.url_llm}) : rien n'est lancé.")
        return 1
    dire(gras(f"Banc d'agent : {len(scenarios)} scénario(s) sur {g.cfg.url_llm}") + " — plusieurs minutes chacun. "
         f"Pendant ce temps, les agents de {PRODUIT} répondent plus lentement (même modèle).")
    forge = None if args.sans_forge else ForgeEssai(depot=depot_forge(g.cfg.donnees))
    try:
        if forge is not None and "NoNewPrivs:\t1" in Path("/proc/self/status").read_text():
            dire("Attention : ce terminal interdit les programmes en snap (lancé depuis une application qui le "
                 "bride ?) : le tranchage d'OrcaSlicer y échouera. Lance le banc depuis un terminal ordinaire.")
    except OSError:
        pass
    try:
        if forge is not None:
            info(f"Forge d'essai : {forge.dossier} (port {forge.port})…")
            forge.lancer()
        banc = Banc(g.llm, g.cfg.donnees / "agents", forge.serveur() if forge else None, fiches,
                    delai=args.delai, sur_progres=dire, acces=acces or None)
        r = banc.jouer(scenarios, args.etiquette or "")
    except ErreurBanc as e:
        dire(str(e))
        return 1
    finally:
        if forge is not None:
            forge.arreter()
    f = enregistrer(r)
    dire(gras(f"\n{r['reussis']}/{r['total']} scénarios réussis") + f" en {r['duree_s'] / 60:.1f} min. Rapport : {f}")
    return 0 if r["reussis"] == r["total"] else 2


def afficher_etat(g) -> None:
    etat_local = ("NE RÉPOND PAS" if not g.llm.sante()
                 else "endormi (carte graphique rendue ; se réveille au prochain message)" if g.llm.endormi() else "répond")
    dire(f"Modèle local ({g.cfg.url_llm}) : {etat_local}")
    if arret_global(g.base):
        dire(gras("ARRÊT GLOBAL actif (guilde reprendre pour repartir)"))
    for t in g.base.tous("SELECT * FROM file WHERE etat IN ('attente','en_cours') ORDER BY priorite, id"):
        dire(f"  travail {t['id']} {t['type']} {t['agent'] or ''} {t['fil'] or ''} : {t['etat']} "
             f"(priorité {t['priorite']}, essai {t['essais']})")
    n = len(g.validations.en_attente())
    if n:
        dire(gras(f"{n} carte(s) de validation en attente : guilde validations"))
    bloquees = g.base.un("SELECT COUNT(*) AS n FROM taches WHERE statut='bloquee'")["n"]
    if bloquees:
        dire(gras(f"{bloquees} tâche(s) bloquée(s) : guilde taches"))
    for a in lister_agents(g.cfg.donnees):
        dire(f"Agent {a} : {g.equipe.etat_agent(a)}, ~{g.moteur.tokens(a, f'prive:{a}') or '?'} tokens "
             f"dans sa conversation privée")


def cmd_etat(g, args) -> int:
    afficher_etat(g)
    return 0


def cmd_journal(g, args) -> int:
    for m in reversed(g.base.tous("SELECT * FROM mesures ORDER BY id DESC LIMIT ?", (args.n,))):
        lus, repris = m["prompt_n"] or 0, m["cache_n"] or 0
        debit = f"{1000 * m['predicted_n'] / m['predicted_ms']:.1f} tok/s" if m["predicted_ms"] else "-"
        dire(f"  {m['cree_le'][5:16]}  {m['agent']:<12} {(m['fil'] or ''):<18} {m['type']:<11} lus {lus:>6}  "
             f"repris {repris:>6}  lecture {(m['prompt_ms'] or 0) / 1000:5.1f} s  "
             f"génération {m['predicted_n'] or 0:>4} ({debit})  total {m['duree'] or 0:5.1f} s")
    return 0


RELANCER = -1        # le serveur repart dans un programme neuf : rien de l'ancien ne tourne pendant une restauration


def sur_donnees_fermees(args) -> int:
    """Commandes qui travaillent sur les données sans les ouvrir : elles marchent même quand Guilde ne démarre plus."""
    from . import sauvegarde
    donnees = Config.depuis_env().donnees
    if args.cmd == "sauvegarder":
        f = sauvegarde.sauvegarder(donnees, Path(args.fichier).expanduser().resolve() if args.fichier else None)
        dire(f"Sauvegarde faite : {f}")
        info("Elle ne contient pas les mots de passe (trousseau du système).")
    elif args.cmd == "deplacer":
        r = emplacement.deplacer(donnees, Path(args.dossier) if args.dossier else None)
        dire(f"Données déplacées dans {r['donnees']}")
        if r["ancienne"]:
            info(f"Autre disque : l'original est gardé dans {r['ancienne']}. Efface-le quand tout va bien.")
        if emplacement.changer_reglage(FICHIER_REGLAGES, donnees.resolve(), r["donnees"]):
            info(f"Réglage du service mis à jour : {FICHIER_REGLAGES}")
        elif r["donnees"] != emplacement.standard():
            info(f"Pour que {PRODUIT} les retrouve : GUILDE_DONNEES={r['donnees']}")
    elif args.cmd == "sauvegardes":
        liste = sauvegarde.lister(donnees)
        for x in liste:
            dire(f"{x['cree_le'][:16].replace('T', ' ')}  {x['taille'] / 1e6:6.1f} Mo  {x['raison']:<20}  "
                 f"{donnees / sauvegarde.DOSSIER / x['fichier']}")
        if not liste:
            dire("Aucune sauvegarde.")
    else:
        f = Path(args.fichier).expanduser()
        r = sauvegarde.restaurer(f if f.exists() else sauvegarde.trouver(donnees, args.fichier), donnees)
        dire(f"Données du {str(r['restauree'])[:16].replace('T', ' ')} remises dans {donnees}.")
        if r["avant"]:
            info(f"Celles qu'elles remplacent sont gardées : {donnees / sauvegarde.DOSSIER / r['avant']}")
    return 0


def cmd_desinstaller(args) -> int:
    """Appelée par le désinstallateur de chaque système ; sans effet sur une installation faite à la main."""
    from . import desinstallation
    charger_reglages()
    try:
        r = desinstallation.desinstaller(args.tout)
    except (ValueError, OSError) as e:
        dire(str(e))
        return 1
    for d in r["gardees"]:
        dire(f"Données gardées : {d}")
    return 0


def cmd_mcp(g, args) -> int:
    """Serveur MCP sur l'entrée et la sortie standard (mcp_serveur.py) : rien d'autre que le protocole sur la sortie."""
    from .mcp_serveur import servir
    sortie, sys.stdout = sys.stdout, sys.stderr
    sys.stdin.reconfigure(encoding="utf-8")
    sortie.reconfigure(encoding="utf-8", newline="\n")      # Windows : pas de \r ajouté aux messages
    try:
        servir(g, args.agent, sys.stdin, sortie)
    finally:
        sys.stdout = sortie
    return 0


def cmd_serveur(g, args) -> int:
    """Le serveur Guilde : l'orchestrateur et l'interface web (PC et téléphone), en un seul processus."""
    from .web import reglages_reseau, servir
    from .web.acces import Acces
    r = reglages_reseau()
    orch = g.orchestrateur(sur_evenement=afficher_evenement)
    try:
        orch.demarrer()
    except DejaLance:
        info("Une conversation du terminal fait déjà travailler les agents : l'interface fonctionnera, "
             "sans le texte en direct. Pour tout avoir, ferme-la et relance le serveur.")
        orch = None
    dire(f"{PRODUIT} : http://127.0.0.1:{r['port']}" + (f"  et  {r['url']}" if r["url"] != f"http://127.0.0.1:{r['port']}" else ""))
    if not Acces(g.base).appareils():
        r["premier"] = True               # une fois prêt, le navigateur du PC s'ouvre sur le premier écran
        afficher_code(g, "PC", r)
    else:
        info("Nouvel appareil : guilde appairer (ou depuis l'interface, menu Profil › Appareils).")
    relance = False
    try:
        relance = servir(g, orch, r)
    except KeyboardInterrupt:
        pass
    finally:
        if orch:
            orch.arreter()
    return RELANCER if relance else 0


def afficher_code(g, nom: str, r: dict) -> None:
    import segno
    from .web.acces import Acces
    code = Acces(g.base).creer_code(nom)
    local = f"http://127.0.0.1:{r['port']}/appairer#{code}"
    dire(gras(f"Appairer un appareil « {nom} » (code valable 10 minutes, une seule fois) :"))
    dire(f"  sur ce PC : {local}")
    if r["url"] != f"http://127.0.0.1:{r['port']}":
        distant = f"{r['url']}/appairer#{code}"
        dire(f"  téléphone : {distant}  (ou scanne ce QR code)")
        segno.make(distant, error="m").terminal(compact=True)


def cmd_appairer(g, args) -> int:
    from .web import reglages_reseau
    afficher_code(g, args.nom, reglages_reseau())
    return 0


def cmd_appareils(g, args) -> int:
    from .web.acces import Acces
    a = Acces(g.base)
    if args.retirer:
        a.revoquer(args.retirer)
        dire(f"Appareil {args.retirer} retiré : il devra être appairé de nouveau.")
        return 0
    for x in a.appareils():
        dire(f"  {x['id']}  {x['nom']:<20} appairé le {x['cree_le'][:10]}, vu le {(x['vu_le'] or '-')[:16]}")
    return 0


def cmd_moi(g, args) -> int:
    """Nom, tu ou vous, pronoms : avec des options, ou en répondant aux questions."""
    u = g.reglages.utilisateur()
    if args.nom or args.adresse or args.pronoms is not None:
        u = se_presenter(g, args.nom or u["nom"], args.adresse or u["adresse"],
                         u["pronoms"] if args.pronoms is None else args.pronoms)
    elif sys.stdin.isatty():
        u = demander_qui(g, u)
    dire(f"{u['nom'] or 'Nom pas encore donné'} ; les agents disent « {u['adresse']} » ; pronoms : {u['pronoms'] or 'non précisés'}")
    return 0


def demander_qui(g, u: dict) -> dict:
    nom = ""
    while not nom:
        nom = input(f"Ton nom, ou un surnom{f' [{u['nom']}]' if u['nom'] else ''} : ").strip() or u["nom"]
    rep = input(f"Les agents te disent tu ou vous ? [{u["adresse"]}] : ").strip().lower() or u["adresse"]
    adresse = "vous" if rep.startswith("v") else "tu"
    return se_presenter(g, nom, adresse, input("Tes pronoms, si tu veux les donner (elle, il, iel…) : ").strip() or u["pronoms"])


def cmd_pack(g, args) -> int:
    from . import packs
    if not args.nom:
        for nom, p in packs.lister().items():
            dire(f"{nom} : {p['description']}")
        return 0
    r = packs.installer(g, args.nom)
    dire(f"Agents ajoutés : {', '.join(r['agents']) or 'aucun (déjà là)'}")
    if r["applications"]:
        dire(f"Applications branchées : {', '.join(r['applications'])}")
    if r["absentes"]:
        info(f"Pas installé sur ce PC, donc pas branché : {', '.join(r['absentes'])}. Relance cette commande après l'avoir installé.")
    return 0


def cmd_init(g, args) -> int:
    if not g.reglages.utilisateur()["nom"] and sys.stdin.isatty():
        demander_qui(g, g.reglages.utilisateur())
    initialiser(g, args.modele)
    dire(f"Données prêtes dans {g.cfg.donnees} ; agent « {args.modele} » installé.")
    dire("Pour discuter : guilde parler")
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="guilde", description=f"{PRODUIT} : tes agents IA locaux.")
    p.add_argument("--donnees", help="dossier de données (sinon GUILDE_DONNEES, sinon le dossier standard du système)")
    sp = p.add_subparsers(dest="cmd", required=True)
    sp.add_parser("serveur", help=f"lancer {PRODUIT} : agents + interface web (PC et téléphone)")
    s = sp.add_parser("appairer", help="code d'appairage pour un nouvel appareil (téléphone, navigateur)")
    s.add_argument("--nom", default="téléphone")
    s = sp.add_parser("mcp", help="serveur MCP (stdio) : les outils du bureau pour Claude Code ou un autre client")
    s.add_argument("--agent", default="majordome", help="au nom de quel agent (ses permissions, son mode du bureau)")
    s = sp.add_parser("appareils", help="appareils appairés")
    s.add_argument("--retirer", type=int, help="retirer l'accès d'un appareil")
    s = sp.add_parser("init", help="prépare les données et installe Majordome")
    s.add_argument("--modele", default="majordome")
    s = sp.add_parser("moi", help="ton nom, tu ou vous, tes pronoms : comment les agents s'adressent à toi")
    s.add_argument("--nom")
    s.add_argument("--adresse", choices=["tu", "vous"])
    s.add_argument("--pronoms")
    s = sp.add_parser("pack", help="ajoute un pack facultatif (sans nom : les liste)")
    s.add_argument("nom", nargs="?")
    s = sp.add_parser("deplacer", help=f"déplace les données dans un autre dossier ({PRODUIT} arrêtée)")
    s.add_argument("dossier", nargs="?", help="nouveau dossier (sinon : le dossier standard du système)")
    s = sp.add_parser("sauvegarder", help="sauvegarde complète (conversations, mémoire, agents, réglages)")
    s.add_argument("fichier", nargs="?", help="où l'écrire (sinon : dossier sauvegardes des données)")
    sp.add_parser("sauvegardes", help="sauvegardes gardées sur ce PC")
    s = sp.add_parser("restaurer", help=f"remet les données d'une sauvegarde ({PRODUIT} arrêtée)")
    s.add_argument("fichier", help="chemin du .zip, ou son nom dans « guilde sauvegardes »")
    s = sp.add_parser("parler", help="conversation privée avec un agent")
    s.add_argument("agent", nargs="?", default="majordome")
    s = sp.add_parser("salon", help="discuter dans un salon (guilde salon NOM), ou en créer un (guilde salon creer NOM)")
    s.add_argument("quoi", help="nom du salon, ou creer / ajouter")
    s.add_argument("nom", nargs="?")
    s.add_argument("--membres", help="identifiants séparés par des virgules")
    s.add_argument("--animateur")
    s.add_argument("--projet", help="mémoire et dossier partagés avec les autres salons du même projet")
    sp.add_parser("salons", help="liste des salons")
    sp.add_parser("fils", help="toutes les conversations (privées, salons, entre agents, tâches)")
    s = sp.add_parser("lire", help="relire un fil (ex. dm:chef~specialiste, tache:3, salon:atelier)")
    s.add_argument("fil")
    s.add_argument("-n", type=int, default=40)
    s = sp.add_parser("travailler", help="laisser les agents avancer leurs tâches sans conversation ouverte")
    s.add_argument("--jusqua-calme", action="store_true", help="s'arrêter quand il n'y a plus rien à faire")
    sp.add_parser("agents", help="annuaire des agents")
    s = sp.add_parser("agent", help="créer, mettre en pause, activer, désactiver un agent")
    s.add_argument("action", choices=["nouveau", "pause", "activer", "desactiver"])
    s.add_argument("id")
    s.add_argument("--modele", help="modèle d'agent (majordome, chef-de-projet, developpeur…)")
    s.add_argument("--copie", help="dupliquer un agent existant")
    s = sp.add_parser("forgeron", help="avant/après, tests et versions d'un agent (guilde forgeron AGENT)")
    s.add_argument("id")
    s.add_argument("action", nargs="?", choices=["voir", "tester", "proposer", "restaurer"], default="voir")
    s.add_argument("--resume", help="proposer : ce qui change et pourquoi (montré sur la carte)")
    s.add_argument("--version", help="restaurer : numéro de version (ex. 2)")
    s.add_argument("--en-service", action="store_true", help="tester : la fiche en service plutôt que le brouillon")
    s = sp.add_parser("compte", help="comptes : liste, google (identifiants), connecter, deconnecter")
    s.add_argument("action", nargs="?", choices=["liste", "google", "connecter", "deconnecter"], default="liste")
    s.add_argument("nom", nargs="?")
    s.add_argument("--fichier", help="google : le fichier client_secret_….json téléchargé depuis Google Cloud")
    s = sp.add_parser("navigateur", help="navigateur de l'utilisateur (extension Chrome) : etat, appairer")
    s.add_argument("action", nargs="?", choices=["etat", "appairer"], default="etat")
    s = sp.add_parser("importer", help="importer ce que ChatGPT ou Claude savent de toi (export .zip/.json, ou texte)")
    s.add_argument("fichier", nargs="?")
    s.add_argument("--tout-valider", action="store_true")
    s.add_argument("--tout-refuser", action="store_true")
    s = sp.add_parser("routines", help="routines : liste, lancer, pause, reprendre, retirer")
    s.add_argument("action", nargs="?", choices=["liste", "lancer", "pause", "reprendre", "retirer"], default="liste")
    s.add_argument("nom", nargs="?")
    s = sp.add_parser("taches", help="tableau des tâches")
    s.add_argument("--toutes", action="store_true")
    s = sp.add_parser("tache", help="voir (guilde tache N), créer, relancer ou annuler une tâche")
    s.add_argument("quoi", help="numéro de tâche, ou creer / relancer / annuler")
    s.add_argument("n", nargs="?", help="numéro de tâche, ou titre pour creer")
    s.add_argument("--pour", help="agent responsable (creer)")
    s.add_argument("--demande")
    s.add_argument("--criteres")
    s.add_argument("--importance", default="normale", choices=["normale", "haute"])
    s.add_argument("--consigne", help="consigne en relançant")
    sp.add_parser("validations", help="cartes de validation en attente")
    s = sp.add_parser("valider", help="décider une carte de validation")
    s.add_argument("n", type=int)
    s.add_argument("decision", choices=["confirmer", "modifier", "refuser", "toujours"])
    s.add_argument("--args", help="modifier : nouveaux arguments en JSON")
    s = sp.add_parser("regles", help="règles « toujours autoriser »")
    s.add_argument("--retirer", type=int)
    sp.add_parser("stop", help="ARRÊT GLOBAL de tous les agents")
    sp.add_parser("reprendre", help="lever l'arrêt global")
    s = sp.add_parser("audit", help="journal d'audit des actions des agents")
    s.add_argument("-n", type=int, default=30)
    s = sp.add_parser("memoire", help="ce que sait un agent")
    s.add_argument("agent", nargs="?", default="majordome")
    s.add_argument("--perimes", action="store_true", help="montrer aussi les souvenirs périmés")
    s.add_argument("--portee", help="autre mémoire : salon:<nom> ou projet:<nom>")
    s = sp.add_parser("retenir", help="noter un souvenir soi-même")
    s.add_argument("texte")
    s.add_argument("--type", default="fait", choices=TYPES[:3])
    s.add_argument("--prive", action="store_true", help="dans la mémoire privée de l'agent, pas le profil « Moi »")
    s.add_argument("--agent", default="majordome")
    s.add_argument("--portee", help="salon:<nom> ou projet:<nom>")
    s = sp.add_parser("corriger", help="corriger un souvenir (l'ancien reste, périmé)")
    s.add_argument("id")
    s.add_argument("texte")
    s = sp.add_parser("oublier", help="effacer un souvenir")
    s.add_argument("id")
    s = sp.add_parser("fil-rouge", help="fil rouge d'un agent ou d'un fil (salon:x, tache:3)")
    s.add_argument("cible", nargs="?", default="majordome")
    s = sp.add_parser("lecons", help="leçons à valider")
    s.add_argument("action", nargs="?", choices=["valider", "refuser"])
    s.add_argument("id", nargs="?")
    s = sp.add_parser("consolider", help="consolidation « sommeil » (doublons, profil, journal)")
    s.add_argument("--sans-modele", action="store_true", help="seulement profil et leçons, sans le modèle")
    s = sp.add_parser("historique-memoire", help="derniers changements de la mémoire")
    s.add_argument("-n", type=int, default=20)
    s = sp.add_parser("annuler-memoire", help="annuler un changement de la mémoire")
    s.add_argument("commit")
    s = sp.add_parser("banc", help="banc d'agent : scénarios complets contre un Forge d'essai (long, sur le modèle local)")
    s.add_argument("--scenarios", help="identifiants séparés par des virgules (défaut : tous)")
    s.add_argument("--fichier", help="autre fichier de scénarios (défaut : bancs/scenarios.yaml)")
    s.add_argument("--fiche", action="append", help="essayer une autre fiche : AGENT=CHEMIN (répétable)")
    s.add_argument("--acces", action="append", help="essayer une autre liste d'outils (proposition du Forgeron, "
                   "ex. donnees/forgeron/modeleur/acces.yaml) : AGENT=CHEMIN (répétable)")
    s.add_argument("--etiquette", help="nom court du passage (dans le nom du rapport)")
    s.add_argument("--delai", type=float, default=1800, help="secondes au plus par message (défaut 1800)")
    s.add_argument("--sans-forge", action="store_true", help="sans Forge d'essai")
    s.add_argument("--liste", action="store_true", help="seulement lister les scénarios")
    q = sp.add_parser("application", help="lancée par la fenêtre de l'application de bureau")
    q.add_argument("--navigateur", action="store_true", help="sans fenêtre : dans le navigateur du PC")
    q.add_argument("--discret", action="store_true", help="avec --navigateur : sans ouvrir de page au démarrage")
    q.add_argument("--quitter", action="store_true", help="arrête l'application en marche (avant de remplacer le programme)")
    q = sp.add_parser("desinstaller", help="lancée par le désinstallateur")
    q.add_argument("--tout", action="store_true", help="effacer aussi les données créées par cette installation")
    sp.add_parser("etat", help="serveur, file d'attente, alertes")
    s = sp.add_parser("journal", help="durées et cache des dernières requêtes")
    s.add_argument("-n", type=int, default=20)
    args = p.parse_args(argv)
    if args.cmd == "routines" and args.action != "liste" and not args.nom:
        p.error("donne le nom de la routine")
    if args.cmd == "lecons" and args.action and not args.id:
        p.error("donne l'identifiant de la leçon")
    if args.cmd == "salon":
        if args.quoi in ("creer", "ajouter"):
            if not args.nom:
                p.error(f"salon {args.quoi} NOM --membres a,b")
            args.action = args.quoi
        else:
            args.action, args.nom = None, args.quoi
    if args.cmd == "tache":
        if args.quoi in ("creer", "relancer", "annuler"):
            args.action = args.quoi
        else:
            args.action, args.n = None, args.quoi
        if args.action == "creer":
            if not args.pour or not args.n:
                p.error("tache creer \"titre\" --pour AGENT [--demande …]")
            args.titre = args.n
        elif args.n is None:
            p.error("donne le numéro de la tâche")
        else:
            args.n = int(str(args.n).removeprefix("T-"))

    if args.cmd == "application":
        from . import application
        return application.quitter() if args.quitter else application.lancer(args.navigateur, args.discret)
    if args.cmd == "desinstaller":
        return cmd_desinstaller(args)
    if args.donnees:
        os.environ["GUILDE_DONNEES"] = args.donnees
    else:
        charger_reglages()
    try:
        if args.cmd in ("sauvegarder", "sauvegardes", "restaurer", "deplacer"):
            return sur_donnees_fermees(args)
        g = ouvrir()
    except (KeyError, ValueError, RuntimeError) as e:
        dire(str(e.args[0]) if e.args else str(e))
        return 1
    code = 1
    try:
        if args.cmd not in ("init", "moi", "pack", "serveur", "appairer") and not lister_agents(g.cfg.donnees):
            dire("Aucun agent installé : lance d'abord « guilde init ».")
            return 1
        code = {
            "init": cmd_init, "moi": cmd_moi, "pack": cmd_pack, "parler": cmd_parler, "salon": cmd_salon, "salons": cmd_salons, "fils": cmd_fils,
            "lire": cmd_lire, "travailler": cmd_travailler, "agents": cmd_agents, "agent": cmd_agent,
            "forgeron": cmd_forgeron, "routines": cmd_routines, "compte": cmd_compte, "navigateur": cmd_navigateur, "importer": cmd_importer,
            "taches": cmd_taches, "tache": cmd_tache, "validations": cmd_validations, "valider": cmd_valider,
            "regles": cmd_regles, "stop": cmd_stop, "reprendre": cmd_reprendre, "audit": cmd_audit,
            "memoire": cmd_memoire, "retenir": cmd_retenir, "corriger": cmd_corriger, "oublier": cmd_oublier,
            "fil-rouge": cmd_fil_rouge, "lecons": cmd_lecons, "consolider": cmd_consolider,
            "historique-memoire": cmd_historique, "annuler-memoire": cmd_annuler, "etat": cmd_etat,
            "journal": cmd_journal, "banc": cmd_banc, "serveur": cmd_serveur, "mcp": cmd_mcp, "appairer": cmd_appairer, "appareils": cmd_appareils,
        }[args.cmd](g, args)
    except (KeyError, ValueError) as e:
        dire(str(e.args[0]) if e.args else str(e))
        return 1
    finally:
        g.fermer()
    if code == RELANCER:
        return systeme.se_relancer(["-m", "guilde", *(argv if argv is not None else sys.argv[1:])])
    return code


if __name__ == "__main__":
    sys.exit(main())
