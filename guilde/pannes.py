"""Une erreur technique, dite simplement : ce qui s'est passé et quoi faire. Le détail d'origine reste à un clic, pour qui en a besoin.

Les phrases sont en français ici ; leurs traductions sont sous « srv.panne_ » dans les catalogues (i18n.py).
"""

import json
import re

REESSAYER = "Réessaie : il reprendra là où il s'est arrêté."
_HOTE = re.compile(r"(?:https?://|for ')([\w-]+(?:\.[\w-]+)+)", re.I)
# Le premier motif reconnu gagne : du plus précis au plus général.
_CAUSES = [
    (r"exceed.{0,40}context|context (?:size|length|window)|n_ctx|too many tokens|maximum context",
     "Cette conversation est devenue trop longue pour le modèle.", "Réessaie. Si ça recommence, demande-lui la même chose en plus court."),
    (r"out of memory|\bOOM\b|cannot allocate|MemoryError|failed to allocate",
     "Le PC n'a plus assez de mémoire pour faire tourner le modèle.", "Ferme un jeu ou une application lourde, puis réessaie."),
    (r"no space left|Errno 28\b", "Le disque du PC est plein.", "Libère un peu de place, puis réessaie."),
    (r"\b429\b|rate.?limit|quota|insufficient.{0,20}(?:credit|balance|funds)",
     "Le service d'IA en ligne a atteint sa limite d'utilisation.", "Attends un peu, ou choisis une autre IA pour cette conversation."),
    (r"est surchargé en ce moment|overloaded",
     "Le service d'IA en ligne est surchargé en ce moment, ce n'est pas ton PC.",
     "Réessaie dans une minute, ou choisis un autre de ses modèles (les « flash » sont moins demandés) ou une autre IA."),
    (r"ErreurModele.{0,40}\b40[13]\b|invalid.{0,12}api.?key|unauthorized",
     "Le service d'IA en ligne a refusé la connexion.", "Vérifie ta clé dans Profil › Intelligence, puis réessaie."),
    (r"^ErreurModele|^ErreurClaude|^ErreurLiaison", "Le modèle a eu un problème en écrivant sa réponse.", REESSAYER),
    (r"^(?:Connect|Read|Write|Pool|Remote|Local|Proxy|Protocol)\w*(?:Error|Timeout)|CERTIFICATE_VERIFY|SSL:|Name or service not known|getaddrinfo",
     None, REESSAYER),
]
_ANCIEN = re.compile(r"^(.+?) n'a pas pu répondre \(erreur technique : (.*)\)\. Détails : Profil › Journal d'audit\.$", re.S)


def expliquer(erreur: str) -> tuple[str, str]:
    """(ce qui s'est passé, quoi faire), pour « NomDeLErreur: message technique »."""
    for motif, cause, conseil in _CAUSES:
        if re.search(motif, erreur, re.I):
            if cause is None:
                hote = _HOTE.search(erreur)
                cause = f"Le site {hote[1]} ne répond pas correctement." if hote else "La connexion à un site ou à un service a échoué."
            return cause, conseil
    return "Un problème inattendu l'a arrêté.", REESSAYER


def panne(message: dict, meta: dict) -> dict | None:
    """Ce que l'écran montre pour un message d'erreur du fil, ceux d'avant compris. None : ce n'en est pas un."""
    if message["auteur"] != "guilde":
        return None
    if p := meta.get("panne"):
        qui, detail, agent = p["qui"], p["detail"], p.get("agent")
    elif m := _ANCIEN.match(message["texte"]):
        qui, detail, agent = m[1], m[2], None
    else:
        return None
    cause, conseil = expliquer(detail)
    return {"qui": qui, "agent": agent, "erreur": cause, "note": conseil, "technique": detail}


def fermable(message: dict, meta: dict) -> bool:
    """Une erreur ou un avertissement se ferme ; une demande d'accord ou la parole d'un agent, jamais."""
    return message["auteur"] == "guilde" and (panne(message, meta) is not None or message["texte"].startswith(("ALERTE", "Attention : ")))


def fermer(base, fil: str, message_id: int) -> None:
    """Le message quitte la conversation affichée ; il reste dans la base."""
    r = base.un("SELECT auteur, texte, meta FROM journal WHERE id=? AND fil=? AND type='message'", (message_id, fil))
    if r is None:
        raise KeyError(f"message introuvable : {message_id}")
    if not fermable(r, json.loads(r["meta"] or "{}")):
        raise ValueError("ce message ne se ferme pas")
    base.x("UPDATE journal SET meta=json_set(meta, '$.ferme', json('true')) WHERE id=?", (message_id,))
