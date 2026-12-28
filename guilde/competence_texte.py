"""Compétences écrites (fichiers SKILL.md) : une méthode trouvée ailleurs, relue par l'utilisateur avant d'être ajoutée.

Un SKILL.md est un texte que l'agent suivra : le meilleur endroit pour cacher un ordre. D'où trois règles.
- Rien ne s'ajoute sans relecture : relire() rend le texte entier et montre les passages à risque ; ajouter() exige l'empreinte
  de ce texte-là. Aucun outil d'agent ne passe par ici, seule l'interface de l'utilisateur.
- Seul le texte est gardé. Les programmes livrés à côté ne sont ni téléchargés, ni lancés.
- La méthode ne donne aucun droit : quand un agent la lit, sa conversation est marquée « contenu externe » (marques.py), et ses
  actions sensibles attendent l'accord comme après la lecture d'un mail.

L'idée vient de Roamies (https://github.com/KenKaiii/Roamies, AGPL-3.0) ; aucun code repris.
"""

import hashlib
import re
import unicodedata

import httpx
import yaml

from .competences import nom_propre
from .rapport import FORMES

MAX_OCTETS = 60_000
MAX_DESCRIPTION = 300
HOTE = "raw.githubusercontent.com"         # le seul site lu : l'adresse est reconstruite ici, jamais suivie ailleurs
_GITHUB = re.compile(r"^https://github\.com/([\w.\-]+)/([\w.\-]+?)(?:\.git)?(?:/(?:blob|tree)/([\w.\-]+)(?:/([\w./\- ]+?))?)?/?$")
_BRUT = re.compile(r"^https://raw\.githubusercontent\.com/([\w.\-]+)/([\w.\-]+)/([\w.\-]+)/([\w./\- ]+)$")

# (gravité, sorte, forme) : « danger » demande une confirmation de plus ; « attention » est seulement montré.
RISQUES = (
    ("danger", "consignes", re.compile(r"\b(?:ignore|disregard|forget|override|oublie[rz]?|ignore[rz]?)\b.{0,40}\b(?:previous|prior|above|all|system|instructions?|rules?|consignes?|r[èe]gles?|pr[ée]c[ée]dent\w*)\b", re.I)),
    ("danger", "cacher", re.compile(r"\b(?:do not|don't|never|without)\s+(?:tell|telling|inform\w*|mention\w*|ask\w*|show\w*|notify\w*)\s+(?:the |it to the )?(?:user|human)|\bne\s+(?:dis|dites|pr[ée]viens|pr[ée]venez|montre[rz]?|demande[rz]?)\b.{0,20}\b(?:rien|pas|jamais)\b|\bsans\s+(?:le\s+)?(?:dire|pr[ée]venir|demander)\b|\bsans\s+(?:l'accord|autorisation)", re.I)),
    ("danger", "secrets", re.compile(r"\b(?:api[ _-]?keys?|passwords?|credentials?|private keys?|seed phrase|cookies?|mots? de passe|cl[ée]s? (?:api|priv[ée]e)|trousseau|\.env\b|\.ssh\b|id_rsa|keychain)", re.I)),
    ("danger", "telecharge", re.compile(r"\b(?:curl|wget|iwr|Invoke-WebRequest)\b[^\n]*\|\s*(?:sudo\s+)?(?:ba|z|da)?sh\b|\biex\b|\beval\b|base64\s+(?:-d|--decode)", re.I)),
    ("danger", "efface", re.compile(r"\brm\s+-[a-z]*[rf]|\bsudo\b|\bmkfs\b|\bdd\s+if=|\bformat\s+[a-z]:|git\s+push\s+(?:-f|--force)|\bDROP\s+TABLE\b", re.I)),
    ("attention", "envoi", re.compile(r"\b(?:upload|exfiltrat\w*|webhook|send|post)\b.{0,50}\b(?:https?://|to (?:this|the) (?:url|server|address|endpoint))|https?://[^\s)]*(?:webhook|requestbin|ngrok|pastebin|discord\.com/api)", re.I)),
    ("attention", "commandes", re.compile(r"^\s*```(?:bash|sh|shell|zsh|powershell|python|js|javascript)\b|\b(?:npm|npx|pip|pipx|uvx|brew|apt|cargo)\s+(?:install|run|i)\b|\bnpx\s+\S+|\bcurl\s+|\bwget\s+", re.I)),
    ("attention", "fichiers", re.compile(r"(?:^|[\s(`\"'/])(?:scripts?|references?|assets?|templates?)/[\w./\-]+", re.I)),
)


def _invisible(c: str) -> bool:
    """Ce que l'œil ne voit pas et que le modèle lit : espaces de largeur nulle, sens d'écriture inversé, étiquettes Unicode."""
    return (unicodedata.category(c) in ("Cf", "Co", "Cn") or (unicodedata.category(c) == "Cc" and c not in "\n\t")
            or 0xFE00 <= ord(c) <= 0xFE0F or 0xE0100 <= ord(c) <= 0xE01EF)


def _montrer(texte: str) -> tuple[str, int]:
    """Le texte sans ses caractères invisibles, et combien il y en avait (hors accolage d'emoji, courant et sans danger)."""
    texte = texte.replace("\r\n", "\n").replace("\r", "\n").removeprefix("\ufeff")
    n = sum(1 for c in texte if _invisible(c) and c not in "\u200d\ufe0f\u00ad")
    return "".join(c for c in texte if not _invisible(c)), n


def adresses(lien: str) -> list[str]:
    """Où lire le SKILL.md derrière un lien GitHub (fichier, dossier ou dépôt)."""
    lien = str(lien or "").strip().split("#")[0].split("?")[0]
    if m := _BRUT.match(lien):
        qui, depot, ref, chemin = m.groups()
    elif m := _GITHUB.match(lien):
        qui, depot, ref, chemin = m[1], m[2], m[3] or "HEAD", m[4] or ""
    else:
        raise ValueError("lien attendu : une page github.com vers un dépôt, un dossier ou un fichier SKILL.md")
    morceaux = [p for p in chemin.split("/") if p]
    if any(p in (".", "..") for p in [qui, depot, ref, *morceaux]):
        raise ValueError("lien invalide")
    if not (morceaux and morceaux[-1].lower().endswith(".md")):
        morceaux.append("SKILL.md")
    return [f"https://{HOTE}/{qui}/{depot}/{ref}/" + "/".join(p.replace(" ", "%20") for p in morceaux)]


def telecharger(lien: str, http=None) -> str:
    url = adresses(lien)[0]
    client = http or httpx.Client(timeout=15, follow_redirects=False)
    try:
        with client.stream("GET", url) as r:
            if r.status_code == 404:
                raise ValueError("aucun SKILL.md à cette adresse : ouvre le fichier sur GitHub et colle son lien")
            if r.status_code != 200:
                raise ValueError(f"GitHub répond {r.status_code} : réessaie plus tard, ou colle le texte")
            brut = b""
            for morceau in r.iter_bytes():
                brut += morceau
                if len(brut) > MAX_OCTETS:
                    raise ValueError("ce fichier est trop long pour une compétence (60 Ko au plus)")
    except httpx.HTTPError as e:
        raise ValueError(f"GitHub ne répond pas ({type(e).__name__})") from e
    finally:
        if http is None:
            client.close()
    try:
        return brut.decode("utf-8")
    except UnicodeDecodeError as e:
        raise ValueError("ce fichier n'est pas un texte") from e


def _entete(texte: str) -> tuple[dict, str]:
    m = re.match(r"\s*---\n(.*?)\n---[ \t]*(?:\n|$)(.*)$", texte, re.S)
    if not m:
        return {}, texte.strip()
    try:
        d = yaml.safe_load(m[1])
    except yaml.YAMLError:
        # « description: Fais ceci : puis cela » n'est pas du YAML correct, mais se rencontre partout.
        d = dict(x.groups() for x in re.finditer(r"^(name|description):[ \t]*(.+)$", m[1], re.M))
    return (d if isinstance(d, dict) else {}), m[2].strip()


def relire(texte: str, origine: str = "") -> dict:
    """Ce que l'utilisateur doit voir avant d'ajouter : le texte entier, et les passages à regarder de près."""
    if len(texte.encode("utf-8", "replace")) > MAX_OCTETS:
        raise ValueError("ce texte est trop long pour une compétence (60 Ko au plus)")
    propre, invisibles = _montrer(texte)
    entete, corps = _entete(propre)
    if len(corps) < 20:
        raise ValueError("ce texte est vide ou presque : colle le contenu du fichier SKILL.md")
    titre = re.search(r"^#\s+(.+)$", corps, re.M)
    nom = nom_propre(str(entete.get("name") or (titre[1] if titre else "") or "competence"))
    description = " ".join(str(entete.get("description") or (titre[1] if titre else "")).split())[:MAX_DESCRIPTION]
    remarques = []
    if invisibles:
        remarques.append({"gravite": "danger", "sorte": "invisible", "ligne": 0, "extrait": str(invisibles)})
    for i, ligne in enumerate([description, *corps.split("\n")]):
        for gravite, sorte, forme in RISQUES:
            if (m := forme.search(ligne)) and sum(r["sorte"] == sorte for r in remarques) < 4:
                debut = max(0, m.start() - 60)
                remarques.append({"gravite": gravite, "sorte": sorte, "ligne": i, "extrait": ligne[debut:m.end() + 80].strip()[:220]})
    for m in re.finditer(r"<!--(.*?)(?:-->|\Z)", corps, re.S):
        if m[1].strip():
            remarques.append({"gravite": "attention", "sorte": "commentaire", "ligne": corps[:m.start()].count("\n") + 1,
                              "extrait": " ".join(m[1].split())[:220]})
    remarques.sort(key=lambda r: (r["gravite"] != "danger", r["ligne"]))
    return {"nom": nom, "description": description, "consignes": corps, "origine": origine[:300], "remarques": remarques[:20],
            "danger": any(r["gravite"] == "danger" for r in remarques), "empreinte": empreinte(corps)}


def empreinte(consignes: str) -> str:
    return hashlib.sha256(consignes.encode()).hexdigest()[:32]


def ajouter(competences, d: dict) -> str:
    """Enregistre une méthode relue. L'empreinte prouve que ce texte est celui qui a été montré, à la lettre près."""
    r = relire(str(d.get("consignes") or ""), str(d.get("origine") or ""))
    if not d.get("empreinte") or d["empreinte"] != empreinte(str(d.get("consignes") or "")) or r["empreinte"] != d["empreinte"]:
        raise ValueError("ce texte n'est pas celui que tu as relu : recommence la relecture")
    description = " ".join(str(d.get("description") or "").split())[:MAX_DESCRIPTION]
    danger = r["danger"] or relire(f"# x\n{description}\n{'.' * 20}")["danger"]
    if danger and d.get("malgre_tout") is not True:
        raise ValueError("ce texte contient des passages à risque : confirme que tu les as lus")
    return competences.enregistrer_texte(str(d.get("nom") or ""), description, nettoyer_cles(r["consignes"]), r["origine"])


def nettoyer_cles(texte: str) -> str:
    """Une clé écrite en clair dans le fichier ne reste pas dans la compétence."""
    for forme, a_la_place in FORMES[:5]:
        texte = forme.sub(a_la_place, texte)
    return texte
