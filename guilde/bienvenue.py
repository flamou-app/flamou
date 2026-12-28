"""Parcours de premiers pas guidé « sans IA » avec l'avatar de feu Flamou.

Conçu pour tourner avant même qu'un modèle soit installé : dialogue court, tutoiement chaleureux, zéro jargon sur
l'écran principal, détails techniques rangés dans un bloc séparé, et persistance complète en base pour reprendre
exactement là où l'utilisateur s'était arrêté.
"""

from typing import Callable

from . import barre, catalogue, etalonnage, galerie, machine as pc, mise_a_jour, nouveautes, systeme
from .app import se_presenter
from .web.acces import assurer_jeton_overlay

ETAPES = ("toi", "ia", "voix", "controle", "barre", "demarrage", "raccourci", "mises_a_jour", "telephone", "etalonnage", "agent")
REQUISES = {"toi", "ia"}
CLE_ETAT = "bienvenue:etat"


def etapes_ici(g) -> tuple[str, ...]:
    """Les étapes posées sur ce PC. Une copie de développement ne se met pas à jour : la question n'y a pas de sens.
    Le raccourci sur le bureau : sous Linux seulement, l'installateur Windows le propose déjà."""
    maj = getattr(g, "mises_a_jour", None)
    paquet = maj is not None and maj.disponible
    absentes = set() if paquet else {"mises_a_jour"}
    if not (paquet and systeme.programme_de_bureau() and systeme.raccourci_sur_le_bureau() is not None):
        absentes.add("raccourci")
    if not systeme.programme_de_bureau():           # la barre rapide s'ouvre avec l'application de bureau
        absentes.add("barre")
    return tuple(e for e in ETAPES if e not in absentes)


def _defaut_etat() -> dict:
    return {"etapes": {e: "a_faire" for e in ETAPES}, "reponses": {}, "termine": False}


def _charger(g) -> dict:
    lu = g.base.lire_etat(CLE_ETAT)
    if not isinstance(lu, dict):
        return {**_defaut_etat(), "etapes": {e: "a_faire" for e in etapes_ici(g)}}
    etapes = {e: lu.get("etapes", {}).get(e, "a_faire") for e in etapes_ici(g)}
    reponses = lu.get("reponses") if isinstance(lu.get("reponses"), dict) else {}
    return {"etapes": etapes, "reponses": reponses, "termine": bool(lu.get("termine", False))}


def termine(g) -> bool:
    return _charger(g)["termine"]


def _sauver(g, d: dict) -> None:
    g.base.ecrire_etat(CLE_ETAT, d)


def _statut_ia(g) -> tuple[str, float]:
    """(ia_statut, ia_avancement) en direct pour la pilule de progression."""
    if g.ia is None:
        return "aucune", 0.0
    if g.base.lire_etat("moteur:etalonnage_en_cours", False):
        return "etalonnage", 0.5
    tels = list(g.ia.telechargements.values())
    en_cours = [t for t in tels if t.get("etat") == "en cours"]
    if en_cours:
        t = en_cours[0]
        total = t.get("total") or 0
        av = min(0.99, (t.get("fait") or 0) / total) if total else 0.0
        return "telechargement", round(float(av), 3)
    if any(t.get("etat") == "échec" for t in tels) or g.ia.moteur.etat == "panne":
        return "erreur", 0.0
    if g.ia.moteur.repond() or any(m.get("complet") for m in g.ia.locaux()) or g.ia.source() is not None:
        return "prete", 1.0
    return "aucune", 0.0


def _suivante(etapes: dict[str, str], apres: str | None = None) -> str | None:
    """Première étape encore à faire (après « apres » si précisé, sinon depuis le début)."""
    ordre = ETAPES[ETAPES.index(apres) + 1:] if apres in ETAPES else ETAPES
    for e in ordre:
        if etapes.get(e) in ("a_faire", "en_cours"):
            return e
    for e in ETAPES:
        if etapes.get(e) in ("a_faire", "en_cours"):
            return e
    return None


def etat(g) -> dict:
    """GET /api/bienvenue/etat"""
    d = _charger(g)
    ia_statut, ia_avancement = _statut_ia(g)
    courante = None if d["termine"] else _suivante(d["etapes"])
    return {
        "etapes": [{"id": e, "etat": d["etapes"][e], "requis": e in REQUISES} for e in d["etapes"]],
        "courante": courante,
        "plateforme": pc.plateforme(),
        "ia_statut": ia_statut,
        "ia_avancement": ia_avancement,
        "termine": d["termine"],
    }


def _choix_ia(conseil: dict) -> list[dict]:
    out = []
    strategie = conseil.get("strategie")
    if strategie == "multi_modeles_legers":
        out.append({
            "id": "multi_modeles_legers",
            "libelle": "Duo léger sur ce PC (recommandé pour petit PC)",
            "detail": "Un petit modèle rapide pour discuter, avec vision et voix chargées seulement au besoin.",
            "conseille": True,
            "badge": "Recommandé",
        })
    for c in conseil.get("choix") or []:
        if c["id"] == catalogue.CLE:
            out.append({
                "id": "cle",
                "libelle": "Utiliser une clé d'API externe",
                "detail": "Rien à télécharger, rapide sur n'importe quel PC.",
                "conseille": bool(c.get("conseille")) and strategie != "multi_modeles_legers",
                "badge": "Recommandé" if (c.get("conseille") and strategie != "multi_modeles_legers") else "Externe",
            })
        else:
            est_cons = bool(c.get("conseille")) and strategie != "multi_modeles_legers"
            badge = "Recommandé" if est_cons else (c.get("place") or "Local")
            out.append({
                "id": c["id"],
                "libelle": f"{c['nom']} ({c.get('taille', '')})".strip(),
                "detail": c.get("pour", ""),
                "conseille": est_cons,
                "badge": badge,
            })
    out.append({
        "id": "reseau",
        "libelle": "Relier une IA déjà installée (Ollama, LM Studio, autre PC)",
        "detail": "Zéro téléchargement : on se branche sur ton serveur existant.",
        "conseille": False,
        "badge": "Réseau",
    })
    return out


def question(g, etape: str) -> dict:
    """GET /api/bienvenue/question/{etape}"""
    if etape not in ETAPES:
        raise KeyError(f"étape inconnue : {etape}")
    d = _charger(g)
    rep = d["reponses"]

    if etape == "toi":
        u = g.reglages.utilisateur()
        return {
            "etape": "toi",
            "type_saisie": "texte",
            "humeur_feu": "accueille",
            "replique_feu": "Salut ! Moi c'est Flamou. Comment tu veux que ton équipe t'appelle ?",
            "passable": False,
            "defaut": {"nom": u["nom"], "adresse": u["adresse"], "pronoms": u["pronoms"]},
            "choix": [],
            "details_techniques": None,
        }

    if etape == "ia":
        m = g.ia.machine() if g.ia else pc.analyser(g.cfg.donnees)
        c = g.ia.conseil() if g.ia else catalogue.conseiller(m)
        humeur = "attention" if c.get("strategie") == "externe_ou_reseau" else "reflechit"
        choix = _choix_ia(c)
        defaut = rep.get("ia") or next((x["id"] for x in choix if x["conseille"]), choix[0]["id"])
        return {
            "etape": "ia",
            "type_saisie": "choix",
            "humeur_feu": humeur,
            "replique_feu": c.get("verdict_simple") or c.get("phrase") or "Choisissons l'IA qui convient le mieux à ton PC.",
            "passable": False,
            "defaut": defaut,
            "choix": choix,
            "details_techniques": {
                "machine": m,
                "strategie": c.get("strategie"),
                "plan_lancement": c.get("plan_lancement"),
                "modeles_specialises": c.get("modeles_specialises"),
            },
        }

    if etape == "voix":
        m = g.ia.machine() if g.ia else pc.analyser(g.cfg.donnees)
        c = g.ia.conseil() if g.ia else catalogue.conseiller(m)
        petit = c.get("strategie") in ("multi_modeles_legers", "externe_ou_reseau")
        choix = [
            {"id": "whisper_tiny", "libelle": "Dictée légère (à la demande)",
             "detail": "Très peu de mémoire utilisée, idéale pour garder le PC fluide.",
             "conseille": petit, "badge": "Recommandé" if petit else "Léger"},
            {"id": "whisper_small", "libelle": "Dictée précise sur ton PC",
             "detail": "Bonne compréhension du français, 100 % locale.",
             "conseille": not petit, "badge": "Recommandé" if not petit else "Précis"},
            {"id": "desactive", "libelle": "Pas maintenant",
             "detail": "Tu pourras l'activer plus tard dans les réglages.",
             "conseille": False, "badge": "Optionnel"},
        ]
        return {
            "etape": "voix",
            "type_saisie": "choix",
            "humeur_feu": "ecoute",
            "replique_feu": "Tu veux pouvoir me parler au micro ? Je peux activer la dictée locale sur ton PC.",
            "passable": True,
            "defaut": rep.get("voix") or ("whisper_tiny" if petit else "whisper_small"),
            "choix": choix,
            "details_techniques": {"disponibles": g.outils.annexes.disponibles() if getattr(g, "outils", None) else {}},
        }

    if etape == "controle":
        choix = [
            {"id": "prudent", "libelle": "Me demander avant chaque action",
             "detail": "Tes agents préparent tout, mais attendent ton feu vert avant d'agir.",
             "conseille": False, "badge": "Prudent"},
            {"id": "equilibre", "libelle": "Libres dans leur dossier, validation ailleurs",
             "detail": "Plus rapide pour les tâches courantes, toujours bloqué hors du dossier.",
             "conseille": True, "badge": "Recommandé"},
            {"id": "autonome", "libelle": "Autonomes sur le PC, accord pour les actions sensibles",
             "detail": "Peuvent lancer du code et des commandes seuls, mais demandent toujours confirmation pour les actions sensibles (argent, suppressions, envois externes).",
             "conseille": False, "badge": "Avancé"},
        ]
        return {
            "etape": "controle",
            "type_saisie": "choix",
            "humeur_feu": "ecoute",
            "replique_feu": "Jusqu'où tu veux laisser tes agents t'aider sur l'ordinateur ? Tu gardes toujours la main.",
            "passable": True,
            "defaut": rep.get("controle") or "equilibre",
            "choix": choix,
            "details_techniques": {"autonomie_actuelle": g.reglages.autonomie_par_defaut()},
        }

    if etape == "barre":
        choisie = g.reglages.raccourci_choisi("barre_rapide")
        r = g.reglages.barre_rapide()
        touches = r["touches"] if choisie else barre.au_depart()
        return {
            "etape": "barre",
            "type_saisie": "choix",
            "humeur_feu": "ecoute",
            "replique_feu": "Appelle-moi depuis n'importe quelle application : une petite barre s'ouvre, tu écris ou tu dictes, et je réponds sur place.",
            "passable": False,
            "defaut": "oui" if r["actif"] else "non",
            "touches": barre.lisible(touches, g.reglages.langue()).split("+"),
            "choix": [
                {"id": "oui", "libelle": "Garder le raccourci activé",
                 "detail": "Rien n'écoute en dehors de ces touches." if systeme.WINDOWS else "Ton bureau peut te demander d'accepter le raccourci : clique sur « Ajouter ».",
                 "conseille": True, "badge": "Recommandé"},
                {"id": "non", "libelle": "Non merci",
                 "detail": "Tu peux changer d'avis dans Profil › Préférences › Barre rapide.", "conseille": False, "badge": "Optionnel"},
            ],
            "details_techniques": None,
        }

    if etape == "demarrage":
        actif = systeme.demarre_avec_le_pc()
        choix = [
            {"id": "oui", "libelle": "Oui, Flamou démarre avec le PC",
             "detail": "Flamou démarre discrètement à l'allumage.",
             "conseille": True, "badge": "Recommandé"},
            {"id": "non", "libelle": "Non, je l'ouvrirai moi-même",
             "detail": "Rien ne se lance au démarrage de la session.",
             "conseille": False, "badge": "Optionnel"},
        ]
        return {
            "etape": "demarrage",
            "type_saisie": "choix",
            "humeur_feu": "accueille",
            "replique_feu": "Tu veux que Flamou s'ouvre tout seul quand tu allumes ton PC ?",
            "passable": True,
            "defaut": rep.get("demarrage") or ("oui" if actif else "oui"),
            "choix": choix,
            "details_techniques": {"plateforme": pc.plateforme(), "demarre_actuellement": actif},
        }

    if etape == "raccourci":
        return {
            "etape": "raccourci",
            "type_saisie": "choix",
            "humeur_feu": "accueille",
            "replique_feu": "Je pose une icône sur ton bureau ? Tu me trouveras de toute façon en tapant Flamou dans la recherche.",
            "passable": True,
            "defaut": rep.get("raccourci") or "oui",
            "choix": [
                {"id": "oui", "libelle": "Oui, poser l'icône sur le bureau",
                 "detail": "Un double-clic ouvre Flamou.", "conseille": True, "badge": "Recommandé"},
                {"id": "non", "libelle": "Non, mon bureau reste comme il est",
                 "detail": "Tu peux changer d'avis dans Profil, partie Application.", "conseille": False, "badge": "Optionnel"},
            ],
            "details_techniques": None,
        }

    if etape == "mises_a_jour":
        accepte = g.base.lire_etat(mise_a_jour.CLE, {}).get("accepte")
        return {
            "etape": "mises_a_jour",
            "type_saisie": "choix",
            "humeur_feu": "ecoute",
            "replique_feu": "Je regarde de temps en temps s'il y a une nouvelle version de Flamou ? Je n'ai encore contacté personne.",
            "passable": True,
            "defaut": "non" if accepte is False else "oui",
            "choix": [
                {"id": "oui", "libelle": "Oui, me prévenir des nouvelles versions",
                 "detail": "À l'ouverture, puis au plus une fois par jour, Flamou demande à GitHub s'il y a du nouveau. Rien sur toi n'est envoyé, et rien ne s'installe sans ton clic.",
                 "conseille": True, "badge": "Recommandé"},
                {"id": "non", "libelle": "Non, je vérifierai moi-même",
                 "detail": "Flamou ne contacte pas GitHub tout seul. Le bouton est dans Profil, partie Application.",
                 "conseille": False, "badge": "Optionnel"},
            ],
            "details_techniques": None,
        }

    if etape == "telephone":
        choix = [
            {"id": "plus_tard", "libelle": "Plus tard",
             "detail": "Tu pourras connecter ton téléphone quand tu veux.",
             "conseille": True, "badge": "Optionnel"},
            {"id": "preparer", "libelle": "Préparer l'appairage téléphone",
             "detail": "Active l'accès mobile pour piloter ton équipe à distance.",
             "conseille": False, "badge": "Mobile"},
        ]
        return {
            "etape": "telephone",
            "type_saisie": "choix",
            "humeur_feu": "accueille",
            "replique_feu": "Tu pourras aussi piloter ton équipe depuis ton téléphone. Tu veux le préparer maintenant ?",
            "passable": True,
            "defaut": rep.get("telephone") or "plus_tard",
            "choix": choix,
            "details_techniques": None,
        }

    if etape == "etalonnage":
        dernier = etalonnage.dernier_etat(g.ia) if g.ia else {}
        ia_choix = rep.get("ia")
        externe = ia_choix in ("cle", "reseau")
        choix = [
            {"id": "lancer", "libelle": "Vérifier la vitesse maintenant",
             "detail": "Un test éclair de quelques secondes pour régler au mieux ta carte.",
             "conseille": not externe, "badge": "Recommandé" if not externe else "Optionnel"},
            {"id": "passer", "libelle": "Passer pour l'instant",
             "detail": "Les réglages conseillés sont déjà appliqués.",
             "conseille": externe, "badge": "Optionnel"},
        ]
        return {
            "etape": "etalonnage",
            "type_saisie": "action",
            "humeur_feu": "reflechit",
            "replique_feu": "Je peux vérifier en quelques secondes la meilleure vitesse pour ton PC.",
            "passable": True,
            "defaut": "passer" if externe else "lancer",
            "choix": choix,
            "details_techniques": dernier,
        }

    # etape == "agent"
    return {
        "etape": "agent",
        "type_saisie": "action",
        "humeur_feu": "content",
        "replique_feu": "Je suis le Forgeron. C'est moi qui fabrique tes agents. De quoi as-tu besoin ?",
        "passable": True,
        "defaut": rep.get("agent") or "forgeron",
        "choix": [
            {"id": "forgeron", "libelle": "Demander au Forgeron",
             "detail": "Il te pose quelques questions, fabrique l'agent, l'essaie, puis te le montre.",
             "conseille": True, "badge": "Recommandé"},
            {"id": "galerie", "libelle": "Prendre un agent déjà forgé",
             "detail": "Des agents tout prêts, à ajouter en un clic.",
             "conseille": False, "badge": "Optionnel"},
            {"id": "plus_tard", "libelle": "Découvrir le campement d'abord",
             "detail": "Flamou et le Forgeron t'y attendent.",
             "conseille": False, "badge": "Optionnel"},
        ],
        "details_techniques": None,
    }


def repondre(g, etape: str, corps: dict, emettre: Callable[[dict], None] = lambda evt: None) -> dict:
    """POST /api/bienvenue/question/{etape} — applique réellement le réglage et autorise le retour arrière."""
    if etape not in etapes_ici(g):
        raise KeyError(f"étape inconnue : {etape}")
    d = _charger(g)

    if corps.get("passer") is True:
        if etape in REQUISES:
            raise ValueError("cette étape est nécessaire pour démarrer")
        d["etapes"][etape] = "passe"
        _sauver(g, d)
        return {
            "ok": True, "etape": etape, "etat": "passe",
            "replique_suite": "Pas de souci, on garde ça pour plus tard !",
            "humeur_feu": "accueille",
            "suivante": _suivante(d["etapes"], apres=etape),
        }

    choix = corps.get("choix")
    humeur = "content"
    replique = "C'est noté !"

    if etape == "toi":
        if isinstance(choix, dict):
            nom = str(choix.get("nom") or corps.get("nom") or "")
            adresse = str(choix.get("adresse") or corps.get("adresse") or "tu")
            pronoms = str(choix.get("pronoms") or corps.get("pronoms") or "")
        else:
            nom = str(choix or corps.get("nom") or "")
            adresse = str(corps.get("adresse") or "tu")
            pronoms = str(corps.get("pronoms") or "")
        u = se_presenter(g, nom, adresse, pronoms)
        d["reponses"]["toi"] = u
        replique = f"Enchanté {u['nom']} ! On regarde ce qui tourne le mieux sur ton PC."

    elif etape == "ia":
        id_choix = str(choix or "").strip()
        if not id_choix:
            raise ValueError("choisis une option d'IA")
        d["reponses"]["ia"] = id_choix
        g.base.ecrire_etat("bienvenue:ia_choix", id_choix)
        if id_choix in ("cle", "reseau"):
            d["etapes"]["etalonnage"] = "passe"
            replique = "Parfait, on branchera ton IA externe ou réseau sans rien télécharger."
        else:
            modele_id = catalogue.PETIT.id if id_choix == "multi_modeles_legers" else id_choix
            if g.ia is not None and bool(corps.get("lancer_telechargement")) and modele_id in catalogue.PAR_ID:
                presents = {catalogue.PAR_DOSSIER[m["id"]].id for m in g.ia.locaux() if m["complet"] and m["id"] in catalogue.PAR_DOSSIER}
                if modele_id not in presents:
                    try:
                        g.ia.installer_conseil(modele_id, quand_meme=bool(corps.get("quand_meme")))
                    except ValueError as e:
                        humeur = "attention"
                        replique = f"Choix enregistré, mais le téléchargement attend : {e}"
            if humeur == "content":
                replique = ("Super, le duo léger garde ton PC fluide ! On continue pendant que ça se prépare."
                            if id_choix == "multi_modeles_legers"
                            else "Super choix ! On règle les derniers détails pendant que ton IA se prépare.")

    elif etape == "voix":
        val = str(choix or "desactive")
        d["reponses"]["voix"] = val
        g.base.ecrire_etat("bienvenue:voix", {"actif": val != "desactive", "modele": val})
        replique = ("Dictée activée, tu pourras me parler au micro !" if val != "desactive"
                    else "D'accord, on reste au clavier pour l'instant.")

    elif etape == "controle":
        val = str(choix or "equilibre")
        if val not in ("prudent", "equilibre", "autonome"):
            raise ValueError("niveau de contrôle inconnu")
        d["reponses"]["controle"] = val
        assurer_jeton_overlay(g.cfg.donnees)
        g.reglages.regler_autonomie(None, val)
        g.base.ecrire_etat("bienvenue:controle", {"mode": val, "overlay_pret": True})
        if val == "equilibre":
            replique = "C'est réglé : libres dans leur dossier, validation partout ailleurs."
        elif val == "autonome":
            replique = "C'est réglé : autonomes sur le PC, avec confirmation pour chaque action sensible."
        else:
            replique = "C'est réglé : tes agents te demanderont toujours ton feu vert."

    elif etape == "barre":
        if choix not in ("oui", "non"):
            raise ValueError("réponse attendue : oui ou non")
        d["reponses"]["barre"] = choix
        touches = None if g.reglages.raccourci_choisi("barre_rapide") else barre.au_depart()
        g.reglages.regler_barre_rapide(choix == "oui", touches)
        replique = "C'est prêt : essaie le raccourci quand tu veux." if choix == "oui" else "D'accord, pas de raccourci."

    elif etape == "demarrage":
        val = str(choix or "non")
        activer = val in ("oui", "true", "1")
        d["reponses"]["demarrage"] = "oui" if activer else "non"
        g.base.ecrire_etat("bienvenue:demarrage", activer)
        prog = systeme.a_ouvrir_avec_le_pc()
        try:
            systeme.regler_demarrage(prog if activer and prog else None)
        except OSError:
            pass
        replique = ("Flamou s'ouvrira avec ton PC !" if activer
                    else "D'accord, tu l'ouvriras quand tu voudras.")

    elif etape == "raccourci":
        if choix not in ("oui", "non"):
            raise ValueError("réponse attendue : oui ou non")
        d["reponses"]["raccourci"] = choix
        replique = "C'est fait, l'icône est sur ton bureau." if choix == "oui" else "D'accord, je ne touche pas à ton bureau."
        try:
            systeme.regler_raccourci(systeme.a_ouvrir_avec_le_pc() if choix == "oui" else None)
        except OSError:
            replique = "Je n'ai pas pu écrire sur ton bureau. Tu me trouveras en tapant Flamou dans la recherche."

    elif etape == "mises_a_jour":
        if choix not in ("oui", "non"):
            raise ValueError("réponse attendue : oui ou non")
        d["reponses"]["mises_a_jour"] = choix
        g.mises_a_jour.accepter(choix == "oui")
        replique = ("Entendu, je te préviendrai quand il y aura du nouveau." if choix == "oui"
                    else "D'accord, je ne contacte personne.")

    elif etape == "telephone":
        val = str(choix or "plus_tard")
        preparer = val == "preparer"
        d["reponses"]["telephone"] = val
        g.base.ecrire_etat("bienvenue:telephone", {"preparer": preparer})
        replique = ("L'appairage téléphone est prêt dès que tu voudras scanner le code !" if preparer
                    else "On garde le téléphone pour plus tard.")

    elif etape == "etalonnage":
        val = str(choix or "passer")
        d["reponses"]["etalonnage"] = val
        if val == "lancer" and g.ia is not None and bool(corps.get("executer")):
            res = etalonnage.etalonner(g.ia, emettre=emettre)
            replique = res.get("resume_humain") or "Étalonnage terminé !"
            humeur = "content" if res.get("ok") else "attention"
        else:
            replique = "Les réglages conseillés pour ton PC sont en place."

    elif etape == "agent":
        val = str(choix or "forgeron")
        if val not in ("forgeron", "galerie", "plus_tard"):
            raise ValueError("choix inconnu")
        d["reponses"]["agent"] = val
        replique = ("Direction la forge : le Forgeron t'attend !" if val != "plus_tard"
                    else "Bienvenue au campement, bonne découverte !")

    d["etapes"][etape] = "fait"
    _sauver(g, d)
    return {
        "ok": True,
        "etape": etape,
        "etat": "fait",
        "replique_suite": replique,
        "humeur_feu": humeur,
        "suivante": _suivante(d["etapes"], apres=etape),
    }


def resume(g) -> dict:
    """GET /api/bienvenue/resume — récapitulatif humain + technique de la configuration."""
    d = _charger(g)
    m = g.ia.machine() if g.ia else pc.analyser(g.cfg.donnees)
    c = g.ia.conseil() if g.ia else catalogue.conseiller(m)
    ia_statut, ia_avancement = _statut_ia(g)
    u = g.reglages.utilisateur()
    voix = g.base.lire_etat("bienvenue:voix") or {"actif": False, "modele": "desactive"}
    controle = g.base.lire_etat("bienvenue:controle") or {"mode": g.reglages.autonomie_par_defaut(), "overlay_pret": True}
    demarrage = g.base.lire_etat("bienvenue:demarrage")
    if demarrage is None:
        demarrage = systeme.demarre_avec_le_pc()
    telephone = g.base.lire_etat("bienvenue:telephone") or {"preparer": False}
    ia_choix = d["reponses"].get("ia") or c.get("conseille")
    nom = u["nom"] or "Toi"
    phrase = f"{nom}, ton espace est prêt sur {m.get('systeme', 'ton PC')} avec la stratégie {c.get('strategie')}."
    return {
        "termine": d["termine"],
        "plateforme": pc.plateforme(),
        "utilisateur": u,
        "materiel": m,
        "ia": {
            "choix_nom": catalogue.PAR_ID[ia_choix].nom if ia_choix in catalogue.PAR_ID else "",
            "choix": ia_choix,
            "statut": ia_statut,
            "avancement": ia_avancement,
            "strategie": c.get("strategie"),
            "plan_lancement": c.get("plan_lancement"),
            "modeles_specialises": c.get("modeles_specialises"),
            "etalonnage": etalonnage.dernier_etat(g.ia) if g.ia else None,
        },
        "voix": voix,
        "controle": controle,
        "demarrage": bool(demarrage),
        "barre": g.reglages.barre_rapide()["actif"] if "barre" in d["etapes"] else None,
        "mises_a_jour": g.base.lire_etat(mise_a_jour.CLE, {}).get("accepte") is True if "mises_a_jour" in d["etapes"] else None,
        "telephone": telephone,
        "resume_humain": phrase,
    }


def terminer(g) -> dict:
    """POST /api/bienvenue/terminer — marque le parcours comme terminé (idempotent) et réunit l'équipe de base.

    Refait plus tard, le parcours ne ramène pas un agent que l'utilisateur a retiré, sauf s'il n'en reste aucun."""
    d = _charger(g)
    if not d["termine"] or not g.equipe.agents():
        galerie.equipe_de_base(g)
    if not d["termine"]:
        nouveautes.installation_neuve(g)
    d["termine"] = True
    _sauver(g, d)
    return {"ok": True, "termine": True}
