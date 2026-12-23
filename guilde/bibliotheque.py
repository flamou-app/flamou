"""Bibliothèque d'un agent : photos, vidéos, fichiers et liens échangés avec lui, au fil des conversations.

Périmètre : tous les messages de sa conversation privée (prive:<agent>, dans les deux sens) et, ailleurs (salons,
tâches, discussions entre agents), les messages qu'il a écrits lui-même. Rien n'est marqué comme lu.

Identifiants stables, à garder pour les favoris :
- pièce jointe : piece:<message_id>:<pid> ;
- lien : lien:<message_id>:<10 premiers caractères hexadécimaux du sha1 de l'URL>.
"""

import hashlib
import json
import mimetypes
import re

from .fichiers import maintenant

CATEGORIES = ("media", "lien", "fichier")
LIMITE_MAX = 500
# Un lien Markdown [texte](url), ou une adresse brute ; la ponctuation qui suit une adresse brute n'en fait pas partie.
MARKDOWN = re.compile(r"\[([^\]\n]{1,200})\]\((https?://[^\s)]+)\)")
BRUT = re.compile(r"https?://[^\s<>\"'\]\[(){}]+", re.IGNORECASE)
FIN = ".,;:!?)]}>\"'"


def _verifier_agent(g, agent: str) -> None:
    if agent not in g.equipe.agents():
        raise KeyError(f"agent inconnu : {agent}")


def _court(url: str) -> str:
    t = re.sub(r"^https?://(www\.)?", "", url, flags=re.IGNORECASE).rstrip("/")
    return t if len(t) <= 60 else t[:59] + "…"


def liens(texte: str) -> list[tuple[str, str]]:
    """Les liens d'un texte, (url, nom) dans l'ordre, chacun une seule fois."""
    vus, out = set(), []
    for m in MARKDOWN.finditer(texte):
        url = m.group(2).rstrip(FIN)
        if url not in vus:
            vus.add(url)
            out.append((url, m.group(1).strip() or _court(url)))
    reste = MARKDOWN.sub(" ", texte)
    for m in BRUT.finditer(reste):
        url = m.group(0).rstrip(FIN)
        if len(url) > len("https://") and url not in vus:
            vus.add(url)
            out.append((url, _court(url)))
    return out


def _vrai(v) -> bool:
    return v is True or str(v).strip().lower() in ("1", "true", "oui", "vrai")


def _favoris(g, agent: str) -> set[str]:
    return {r["element_id"] for r in g.base.tous("SELECT element_id FROM bibliotheque_favoris WHERE agent=?", (agent,))}


def _elements(g, agent: str) -> list[dict]:
    lignes = g.base.tous("SELECT id, fil, auteur, texte, meta, cree_le FROM journal WHERE type='message' "
                         "AND (fil=? OR auteur=?) ORDER BY cree_le DESC, id DESC", (f"prive:{agent}", f"agent:{agent}"))
    out = []
    for r in lignes:
        commun = {"cree_le": r["cree_le"], "fil": r["fil"], "message_id": r["id"], "auteur": r["auteur"]}
        try:
            meta = json.loads(r["meta"] or "{}")
        except ValueError:
            meta = {}
        for p in (meta.get("pieces") or []) if isinstance(meta, dict) else []:
            if not isinstance(p, dict) or not p.get("id"):
                continue
            nom = str(p.get("nom") or "fichier")
            mime = mimetypes.guess_type(nom)[0] or ""
            out.append({"id": f"piece:{r['id']}:{p['id']}",
                        "categorie": "media" if mime.startswith(("image/", "video/")) else "fichier",
                        "nom": nom, "url": f"/api/pieces/{p['id']}", "mime": mime,
                        "taille": int(p.get("taille") or 0), **commun})
        for url, nom in liens(r["texte"] or ""):
            out.append({"id": f"lien:{r['id']}:{hashlib.sha1(url.encode()).hexdigest()[:10]}", "categorie": "lien",
                        "nom": nom, "url": url, "mime": "", "taille": 0, **commun})
    return out


def lister(g, agent: str, categorie: str | None = None, favoris=None, q: str | None = None,
           limite: int | None = None) -> dict:
    _verifier_agent(g, agent)
    categorie = (categorie or "").strip().lower()
    if categorie in ("", "tout"):
        categorie = ""
    elif categorie not in CATEGORIES:
        raise ValueError(f"catégorie inconnue : {categorie} (media, lien, fichier ou tout)")
    if limite is not None and not 1 <= int(limite) <= LIMITE_MAX:
        raise ValueError(f"limite : entre 1 et {LIMITE_MAX}")
    fav = _favoris(g, agent)
    q = (q or "").strip().lower()
    elements = []
    for e in _elements(g, agent):
        e["favori"] = e["id"] in fav
        if categorie and e["categorie"] != categorie or _vrai(favoris) and not e["favori"]:
            continue
        if q and not any(q in e[k].lower() for k in ("nom", "url", "mime")):
            continue
        elements.append(e)
    return {"agent": agent, "total": len(elements), "elements": elements[:limite] if limite else elements}


def definir_favori(g, agent: str, corps) -> dict:
    _verifier_agent(g, agent)
    if not isinstance(corps, dict):
        raise ValueError("attendu : un objet {element_id, favori}")
    eid, favori = corps.get("element_id"), corps.get("favori")
    if not isinstance(eid, str) or not eid.strip() or len(eid) > 200:
        raise ValueError("element_id : une chaîne non vide")
    if not isinstance(favori, bool):
        raise ValueError("favori : vrai ou faux")
    eid = eid.strip()
    if favori:
        g.base.x("INSERT OR IGNORE INTO bibliotheque_favoris(agent, element_id, cree_le) VALUES(?,?,?)",
                 (agent, eid, maintenant()))
    else:
        g.base.x("DELETE FROM bibliotheque_favoris WHERE agent=? AND element_id=?", (agent, eid))
    return {"ok": True, "element_id": eid, "favori": favori}
