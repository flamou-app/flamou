"""Une boîte mail de n'importe quel fournisseur, par IMAP (lire, chercher, ranger, brouillons) et SMTP (envoyer).

Mêmes gestes que Gmail (comptes.py), pour que les agents se servent des deux de la même façon. Deux différences : ces
boîtes ont des dossiers au lieu d'étiquettes, et on s'y connecte avec un mot de passe, souvent un « mot de passe
d'application » créé exprès chez le fournisseur. Il est dans le trousseau avec l'adresse des serveurs auxquels il est
destiné : si le fichier de réglages change de serveur, il ne suit pas.

Tout passe en liaison chiffrée et vérifiée ; seul un relais de ce PC (Proton Mail Bridge) peut avoir un certificat à lui.
Rien n'est jamais supprimé pour de bon : la corbeille du fournisseur, et un mail n'y part qu'avec l'accord de l'utilisateur.
"""

import base64
import email
import email.policy
import imaplib
import io
import mimetypes
import os
import zipfile
from pathlib import Path
import json
import re
import smtplib
import ssl
import threading
import time
from datetime import date, datetime, timedelta
from email.message import EmailMessage
from email.utils import formatdate, getaddresses, make_msgid

from .fichiers import FUSEAU
from .produit import PRODUIT

DELAI = 30.0
TEXTE_MAX = 6000
MAIL_MAX = 3_000_000       # octets lus d'un mail : le texte est au début, les grosses pièces jointes après
APERCU = 40_000
GARDEE = 120.0             # secondes pendant lesquelles une liaison reste ouverte
SSL, STARTTLS = "ssl", "starttls"

# Réglages des fournisseurs courants. Serveurs et façons de s'identifier vérifiés le 14 décembre 2026 en les interrogeant,
# pas à pas d'après leurs pages d'aide. « cle » : il faut un mot de passe créé exprès ; « habituel » : celui de la boîte.
FOURNISSEURS = {
    "gmail": {"nom": "Gmail", "domaines": ["gmail.com", "googlemail.com"], "imap": ("imap.gmail.com", 993, SSL),
              "smtp": ("smtp.gmail.com", 465, SSL), "mot_de_passe": "cle", "lien": "https://myaccount.google.com/apppasswords",
              "etapes": ["Active la validation en deux étapes de ton compte Google, si ce n'est pas fait.",
                         f"Ouvre la page des mots de passe d'application et crée-en un, nommé {PRODUIT}.",
                         "Copie les 16 lettres et colle-les ici."]},
    "outlook": {"nom": "Outlook, Hotmail, Live", "domaines": ["outlook.com", "outlook.fr", "hotmail.com", "hotmail.fr", "live.com",
                                                              "live.fr", "msn.com", "outlook.es", "hotmail.es", "hotmail.co.uk"],
                "impossible": "Microsoft n'accepte plus les mots de passe dans les autres logiciels, même ceux d'application : il "
                              f"faut une connexion par compte Microsoft, que {PRODUIT} n'a pas encore."},
    "icloud": {"nom": "iCloud", "domaines": ["icloud.com", "me.com", "mac.com"], "imap": ("imap.mail.me.com", 993, SSL),
               "smtp": ("smtp.mail.me.com", 587, STARTTLS), "mot_de_passe": "cle", "identifiant_court": True, "lien": "https://account.apple.com",
               "etapes": ["Ouvre ton compte Apple, rubrique « Connexion et sécurité ».",
                          f"Choisis « Mots de passe pour application » et crée-en un, nommé {PRODUIT}.",
                          "Copie-le et colle-le ici."]},
    "yahoo": {"nom": "Yahoo", "domaines": ["yahoo.com", "yahoo.fr", "yahoo.es", "yahoo.co.uk", "ymail.com", "rocketmail.com"],
              "imap": ("imap.mail.yahoo.com", 993, SSL), "smtp": ("smtp.mail.yahoo.com", 465, SSL), "mot_de_passe": "cle",
              "lien": "https://login.yahoo.com/account/security",
              "etapes": ["Ouvre la page « Sécurité » de ton compte Yahoo.",
                         f"Choisis « Créer un mot de passe d'application » et nomme-le {PRODUIT}.", "Copie-le et colle-le ici."]},
    "orange": {"nom": "Orange, Wanadoo", "domaines": ["orange.fr", "wanadoo.fr"], "imap": ("imap.orange.fr", 993, SSL),
               "smtp": ("smtp.orange.fr", 465, SSL), "mot_de_passe": "cle", "lien": "https://espace-client.orange.fr/",
               "etapes": ["Ouvre ton espace client Orange, rubrique « Connexion et sécurité ».",
                          "Crée le mot de passe pour les logiciels et applications de messagerie.",
                          "Si l'accès est refusé : dans le Mail Orange, Paramètres › Sécurité, autorise l'accès POP et IMAP."]},
    "free": {"nom": "Free", "domaines": ["free.fr", "aliceadsl.fr"], "imap": ("imap.free.fr", 993, SSL),
             "smtp": ("smtp.free.fr", 465, SSL), "mot_de_passe": "habituel", "lien": "https://assistance.free.fr/articles/609",
             "etapes": ["Écris le mot de passe de ta boîte mail Free."]},
    "sfr": {"nom": "SFR", "domaines": ["sfr.fr", "neuf.fr", "cegetel.net", "club-internet.fr", "numericable.fr", "9online.fr"],
            "imap": ("imap.sfr.fr", 993, SSL), "smtp": ("smtp.sfr.fr", 465, SSL), "mot_de_passe": "habituel", "lien": "",
            "etapes": ["Écris le mot de passe de ta boîte mail SFR."]},
    "bouygues": {"nom": "Bouygues Telecom", "domaines": ["bbox.fr"], "imap": ("imap.bbox.fr", 993, SSL),
                 "smtp": ("smtp.bbox.fr", 465, SSL), "mot_de_passe": "habituel", "lien": "",
                 "etapes": ["Écris le mot de passe de ta boîte mail Bbox."]},
    "laposte": {"nom": "La Poste", "domaines": ["laposte.net"], "imap": ("imap.laposte.net", 993, SSL),
                "smtp": ("smtp.laposte.net", 465, SSL), "mot_de_passe": "habituel", "lien": "",
                "etapes": ["Écris le mot de passe de ta boîte mail laposte.net."]},
    "gmx": {"nom": "GMX", "domaines": ["gmx.com", "gmx.fr", "gmx.net", "gmx.de", "gmx.at", "gmx.ch", "gmx.es"],
            "imap": ("imap.gmx.com", 993, SSL), "smtp": ("mail.gmx.com", 465, SSL), "mot_de_passe": "habituel", "lien": "",
            "etapes": ["Dans les réglages de GMX, autorise l'accès POP3 et IMAP.", "Écris le mot de passe de ta boîte GMX."]},
    "fastmail": {"nom": "Fastmail", "domaines": ["fastmail.com", "fastmail.fm"], "imap": ("imap.fastmail.com", 993, SSL),
                 "smtp": ("smtp.fastmail.com", 465, SSL), "mot_de_passe": "cle", "lien": "https://app.fastmail.com/settings/security/apps",
                 "etapes": [f"Crée un mot de passe d'application nommé {PRODUIT}, avec l'accès au courrier.", "Copie-le et colle-le ici."]},
    "mailo": {"nom": "Mailo", "domaines": ["mailo.com", "mailo.eu", "net-c.com", "netc.fr", "netcourrier.com"],
              "imap": ("imap.mailo.com", 993, SSL), "smtp": ("mail.mailo.com", 465, SSL), "mot_de_passe": "habituel", "lien": "",
              "etapes": ["Écris le mot de passe de ta boîte Mailo."]},
    "proton": {"nom": "Proton Mail", "domaines": ["proton.me", "protonmail.com", "pm.me"], "imap": ("127.0.0.1", 1143, STARTTLS),
               "smtp": ("127.0.0.1", 1025, STARTTLS), "mot_de_passe": "cle", "lien": "https://proton.me/mail/bridge",
               "etapes": ["Installe Proton Mail Bridge sur ce PC et laisse-le ouvert (il demande un abonnement Proton payant).",
                          "Dans Bridge, ouvre les réglages de ta boîte.", "Copie le mot de passe que Bridge affiche et colle-le ici."]},
    "ovh": {"nom": "OVHcloud", "domaines": [], "imap": ("ssl0.ovh.net", 993, SSL), "smtp": ("ssl0.ovh.net", 465, SSL),
            "mot_de_passe": "habituel", "lien": "", "etapes": ["Écris le mot de passe de cette boîte mail."]},
    "ionos": {"nom": "Ionos", "domaines": [], "imap": ("imap.ionos.fr", 993, SSL), "smtp": ("smtp.ionos.fr", 465, SSL),
              "mot_de_passe": "habituel", "lien": "", "etapes": ["Écris le mot de passe de cette boîte mail."]},
    "infomaniak": {"nom": "Infomaniak", "domaines": ["ik.me", "etik.com"], "imap": ("mail.infomaniak.com", 993, SSL),
                   "smtp": ("mail.infomaniak.com", 465, SSL), "mot_de_passe": "habituel", "lien": "",
                   "etapes": ["Écris le mot de passe de cette boîte mail."]},
    "gandi": {"nom": "Gandi", "domaines": [], "imap": ("mail.gandi.net", 993, SSL), "smtp": ("mail.gandi.net", 465, SSL),
              "mot_de_passe": "habituel", "lien": "", "etapes": ["Écris le mot de passe de cette boîte mail."]},
}


class ErreurCourrier(ValueError):
    """Dite telle quelle à l'utilisateur ou à l'agent : jamais de texte venu du serveur dedans."""


class Refusee(ErreurCourrier):
    """Le fournisseur refuse le mot de passe."""


def adresse_valable(adresse: str) -> str:
    adresse = (adresse or "").strip()
    if not re.fullmatch(r"[^\s@<>\"',;:\\()\[\]\x00-\x1f]{1,64}@[a-z0-9-]+(\.[a-z0-9-]+)+", adresse, re.I):
        raise ErreurCourrier("cette adresse mail n'est pas valable")
    return adresse


def fournisseur(adresse: str) -> dict:
    """Ce qu'on sait de cette adresse : le fournisseur reconnu, ou des serveurs probables à vérifier."""
    domaine = adresse_valable(adresse).rsplit("@", 1)[1].lower()
    for cle, f in FOURNISSEURS.items():
        if domaine in f["domaines"]:
            return {"cle": cle, "connu": True, **_public(f)}
    return {"cle": "", "connu": False, "nom": domaine, "imap": {"serveur": f"imap.{domaine}", "port": 993, "securite": SSL},
            "smtp": {"serveur": f"smtp.{domaine}", "port": 465, "securite": SSL}, "mot_de_passe": "habituel", "lien": "",
            "etapes": [f"Cherche « IMAP » dans l'aide de {domaine} pour vérifier les deux serveurs.",
                       "Écris le mot de passe de cette boîte mail."]}


def _public(f: dict) -> dict:
    d = {k: v for k, v in f.items() if k not in ("domaines", "imap", "smtp")}
    for q in ("imap", "smtp"):
        if q in f:
            d[q] = dict(zip(("serveur", "port", "securite"), f[q]))
    return d


def hebergeurs() -> list[dict]:
    """Ceux qu'on ne reconnaît pas à l'adresse (nom de domaine à soi) : à choisir dans une liste."""
    return [{"cle": k, **_public(f)} for k, f in FOURNISSEURS.items() if not f["domaines"] or k in ("infomaniak", "gmail")]


def verifier_serveur(s: dict, quoi: str) -> dict:
    hote = str((s or {}).get("serveur") or "").strip().lower()
    if not re.fullmatch(r"[a-z0-9]([a-z0-9.-]{0,250}[a-z0-9])?", hote) or ".." in hote:
        raise ErreurCourrier(f"serveur {quoi} : écris un nom comme imap.exemple.com")
    try:
        port = int(s.get("port"))
    except (TypeError, ValueError):
        port = 0
    if not 0 < port < 65536:
        raise ErreurCourrier(f"serveur {quoi} : numéro de port non valable")
    securite = s.get("securite")
    if securite not in (SSL, STARTTLS):
        raise ErreurCourrier(f"serveur {quoi} : la liaison doit être protégée (SSL ou STARTTLS)")
    return {"serveur": hote, "port": port, "securite": securite}


def propre(mot_de_passe: str, f: dict | None = None) -> str:
    """Google et Apple montrent leurs mots de passe d'application par groupes de quatre : les espaces ne comptent pas."""
    m = (mot_de_passe or "").strip("\r\n\t ")
    return re.sub(r"\s", "", m) if re.fullmatch(r"\w{4}(\s\w{4}){3}", m) else m


def _contexte(hote: str) -> ssl.SSLContext:
    c = ssl.create_default_context()
    if hote in ("127.0.0.1", "localhost"):           # relais de ce PC : son certificat est fait par lui-même
        c.check_hostname, c.verify_mode = False, ssl.CERT_NONE
    return c


# --- noms de dossiers (UTF-7 modifié, RFC 3501) -------------------------------------------------------

def _coder(nom: str) -> str:
    def bloc(m):
        return "&" + base64.b64encode(m.group().encode("utf-16-be")).decode().rstrip("=").replace("/", ",") + "-"
    return re.sub(r"[^\x20-\x7e]+", bloc, nom.replace("&", "&-"))


def _decoder(nom: str) -> str:
    def bloc(m):
        if not m.group(1):
            return "&"
        b = m.group(1).replace(",", "/")
        try:
            return base64.b64decode(b + "=" * (-len(b) % 4)).decode("utf-16-be")
        except ValueError:
            return m.group()
    return re.sub(r"&([A-Za-z0-9+,]*)-", bloc, nom)


def _cite(t: str) -> str:
    return '"' + re.sub(r"[\r\n\x00]", " ", t).replace("\\", "\\\\").replace('"', '\\"') + '"'


_ROLES = {"corbeille": ("\\trash", ("trash", "corbeille", "deleted", "deleted items", "deleted messages", "elements supprimes",
                                    "messages supprimes", "bin", "papelera")),
          "brouillons": ("\\drafts", ("drafts", "draft", "brouillons", "brouillon", "borradores")),
          "envoyes": ("\\sent", ("sent", "sent items", "sent messages", "envoyes", "messages envoyes", "elements envoyes", "outbox",
                                 "objets envoyes", "enviados")),
          "indesirables": ("\\junk", ("junk", "spam", "junk e-mail", "indesirables", "courrier indesirable", "quarantaine", "bulk",
                                      "bulk mail", "pourriel")),
          "archives": ("\\archive", ("archive", "archives", "archivo"))}
_CREES = {"corbeille": "Trash", "brouillons": "Drafts", "envoyes": "Sent", "archives": "Archives"}


def _simple(t: str) -> str:
    import unicodedata
    return unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode().lower().strip()


# --- recherche ----------------------------------------------------------------------------------------

_MOIS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
AIDE_RECHERCHE = ("recherche comprise ici : des mots, from:, to:, subject:, is:unread, is:read, is:starred, has:attachment, "
                  "newer_than:7d, older_than:1m, after:2026/01/31, before:2026/01/31, in:inbox|sent|drafts|trash|spam|archive|"
                  "anywhere ou in:NomDuDossier, et un « - » devant pour exclure")


def _jour(d: date) -> str:
    return f"{d.day}-{_MOIS[d.month - 1]}-{d.year}"


def traduire(requete: str, aujourdhui: date | None = None) -> tuple[str, list]:
    """Une recherche façon Gmail → (dossier demandé, critères IMAP). Un critère : mots et textes ("", t) à citer."""
    aujourdhui = aujourdhui or datetime.now(FUSEAU).date()
    dossier, criteres = "inbox", []
    for moins, cle, v1, v2 in re.findall(r'(-?)(?:([A-Za-z_]+):)?(?:"([^"]*)"|([^\s"]+))', (requete or "")[:1000]):
        cle, v = cle.lower(), re.sub(r"[\x00-\x1f]", " ", v1 or v2).strip()
        if not v:
            continue
        if not cle and not v1 and v.startswith("-") and len(v) > 1:
            moins, v = "-", v[1:]
        bas, c = v.lower(), None
        if cle in ("in", "label") and not moins:
            dossier = v
            continue
        if cle == "is" and bas in ("unread", "read", "starred"):
            c = [{"unread": "UNSEEN", "read": "SEEN", "starred": "FLAGGED"}[bas]]
        elif cle == "has" and bas == "attachment":
            c = ["HEADER", "Content-Type", ("", "multipart/mixed")]
        elif cle in ("from", "to", "subject", "cc"):
            c = [cle.upper(), ("", v)]
        elif cle in ("newer_than", "older_than") and (m := re.fullmatch(r"(\d{1,4})([dwmy])", bas)):
            jours = int(m.group(1)) * {"d": 1, "w": 7, "m": 30, "y": 365}[m.group(2)]
            c = ["SINCE" if cle == "newer_than" else "BEFORE", _jour(max(date(1970, 1, 2), aujourdhui - timedelta(days=min(jours, 20000))))]
        elif cle in ("after", "before", "newer", "older"):
            try:
                j = date(*map(int, re.split(r"[/-]", bas)))
            except (ValueError, TypeError):
                raise ErreurCourrier(AIDE_RECHERCHE) from None
            c = ["SINCE" if cle in ("after", "newer") else "BEFORE", _jour(j)]
        elif cle in ("http", "https"):
            c = ["TEXT", ("", f"{cle}:{v}")]
        elif not cle:
            if v in ("OR", "AND", "(", ")", "{", "}"):
                raise ErreurCourrier(AIDE_RECHERCHE + ". Pas de OR ni de parenthèses : fais deux recherches")
            c = ["TEXT", ("", v)]
        if c is None:
            raise ErreurCourrier(f"« {cle}: » n'existe pas dans cette boîte ; {AIDE_RECHERCHE}")
        criteres += (["NOT"] if moins else []) + c
    return dossier, criteres or ["ALL"]


def _ascii(t: str) -> str:
    """Le plus long morceau sans accent : « réunion » → « union ». Trouve un peu trop, jamais trop peu."""
    return max(re.findall(r"[\x20-\x7e]+", t) or [""], key=len).strip()


# --- lecture d'un mail ----------------------------------------------------------------------------------

def _entete(m, nom: str) -> str:
    try:
        return re.sub(r"\s+", " ", str(m.get(nom) or "")).strip()[:1000]
    except Exception:  # noqa: BLE001 — en-tête malformé : un mail piégé ne fait pas tout échouer
        return ""


def _texte_partie(p) -> str:
    octets = p.get_payload(decode=True) or b""
    if not isinstance(octets, bytes):
        return ""
    for codage in (p.get_content_charset() or "utf-8", "utf-8", "latin-1"):
        try:
            return octets.decode(codage)
        except (LookupError, UnicodeDecodeError, ValueError):
            continue
    return ""


def lire_message(octets: bytes) -> dict:
    """En-têtes, texte et noms des pièces jointes d'un mail, sans faire confiance à sa forme."""
    from .comptes import _texte_html
    m = email.message_from_bytes(octets, policy=email.policy.compat32)
    entetes = email.message_from_bytes(octets.split(b"\r\n\r\n", 1)[0] + b"\r\n\r\n", policy=email.policy.default)
    texte, html_, pieces = [], [], []
    for i, p in enumerate(m.walk()):
        if i > 200:
            break
        if p.is_multipart():
            continue
        try:
            nom = p.get_filename()
            if nom or p.get_content_disposition() == "attachment":
                pieces.append(str(email.header.make_header(email.header.decode_header(nom or "sans nom")))[:200])
            elif p.get_content_type() == "text/plain":
                texte.append(_texte_partie(p))
            elif p.get_content_type() == "text/html":
                html_.append(_texte_html(_texte_partie(p)[:400_000]))
        except Exception:  # noqa: BLE001 — une partie malformée est sautée
            continue
    return {"de": _entete(entetes, "From"), "a": _entete(entetes, "To"), "objet": _entete(entetes, "Subject"),
            "date": _entete(entetes, "Date"), "corps": ("\n".join(texte) or "\n".join(html_)).strip(), "pieces": pieces[:50],
            "_message_id": _entete(entetes, "Message-ID"), "_references": _entete(entetes, "References")}


TAILLE_MAX_PIECES_JOINTES = 20 * 1024 * 1024
_IGNORER_ZIP = frozenset({".git", "node_modules", "__pycache__", ".venv"})


def _zipper_dossier(dossier: Path, taille_max: int) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as z:
        for courant, sous_dossiers, fichiers in os.walk(dossier, followlinks=False):
            sous_dossiers[:] = sorted(d for d in sous_dossiers if d not in _IGNORER_ZIP)
            p_c = Path(courant)
            for f in sorted(fichiers):
                cible = p_c / f
                try:
                    resolu = cible.resolve()
                except OSError:
                    continue
                if not (resolu == dossier or resolu.is_relative_to(dossier)):
                    continue
                rel = cible.relative_to(dossier)
                z.write(resolu, arcname=str(Path(dossier.name) / rel))
                if buf.tell() > taille_max:
                    raise ErreurCourrier(f"pièces jointes trop lourdes (max {TAILLE_MAX_PIECES_JOINTES // (1024 * 1024)} Mo)")
    donnees = buf.getvalue()
    if len(donnees) > taille_max:
        raise ErreurCourrier(f"pièces jointes trop lourdes (max {TAILLE_MAX_PIECES_JOINTES // (1024 * 1024)} Mo)")
    return donnees


def preparer_pieces_jointes(pieces: list | tuple | None) -> list[dict]:
    """Prépare des pièces jointes (Path ou tuple (nom, octets, mime)) : un dossier est zippé automatiquement."""
    if not pieces:
        return []
    out: list[dict] = []
    total = 0
    for item in pieces:
        if isinstance(item, dict) and "nom" in item and "octets" in item:
            octets = bytes(item["octets"])
            total += len(octets)
            if total > TAILLE_MAX_PIECES_JOINTES:
                raise ErreurCourrier(f"pièces jointes trop lourdes (max {TAILLE_MAX_PIECES_JOINTES // (1024 * 1024)} Mo)")
            out.append(item)
            continue
        if isinstance(item, tuple) and len(item) == 3:
            nom, octets, mime = item
            octets = bytes(octets)
            total += len(octets)
            if total > TAILLE_MAX_PIECES_JOINTES:
                raise ErreurCourrier(f"pièces jointes trop lourdes (max {TAILLE_MAX_PIECES_JOINTES // (1024 * 1024)} Mo)")
            out.append({"nom": str(nom), "octets": octets, "mime": str(mime or "application/octet-stream"), "dossier": False})
            continue
        p = Path(item).resolve()
        if not p.exists():
            raise ErreurCourrier(f"pièce jointe introuvable : {item}")
        restant = TAILLE_MAX_PIECES_JOINTES - total
        if p.is_dir():
            octets = _zipper_dossier(p, restant)
            total += len(octets)
            out.append({"nom": f"{p.name}.zip", "octets": octets, "mime": "application/zip", "dossier": True})
        else:
            taille = p.stat().st_size
            if taille > restant:
                raise ErreurCourrier(f"pièces jointes trop lourdes (max {TAILLE_MAX_PIECES_JOINTES // (1024 * 1024)} Mo)")
            octets = p.read_bytes()
            total += len(octets)
            mime, _ = mimetypes.guess_type(p.name)
            out.append({"nom": p.name, "octets": octets, "mime": mime or "application/octet-stream", "dossier": False})
    return out


def attacher_pieces(m: EmailMessage, pieces: list | tuple | None) -> list[str]:
    """Ajoute les pièces jointes préparées à un EmailMessage et renvoie la liste de leurs noms."""
    preparees = preparer_pieces_jointes(pieces)
    for pj in preparees:
        mime = pj.get("mime") or "application/octet-stream"
        maintype, subtype = mime.split("/", 1) if "/" in mime else ("application", "octet-stream")
        m.add_attachment(pj["octets"], maintype=maintype, subtype=subtype, filename=pj["nom"])
    return [pj["nom"] for pj in preparees]


def composer(de: str, a: str, objet: str, texte: str, orig: dict | None = None,
             pieces_jointes: list | tuple | None = None) -> EmailMessage:
    adresses = getaddresses([a or ""])
    if not adresses or not all(re.fullmatch(r"[^\s@<>]+@[^\s@<>]+\.[^\s@<>]+", adr) for _, adr in adresses):
        raise ErreurCourrier("destinataire non valable")
    m = EmailMessage()
    try:
        m["From"], m["To"], m["Subject"] = de, a, objet
        m["Date"], m["Message-ID"] = formatdate(localtime=True), make_msgid(domain=de.rsplit("@", 1)[1])
        if orig and orig.get("_message_id"):
            m["In-Reply-To"] = orig["_message_id"]
            m["References"] = (orig["_references"] + " " + orig["_message_id"]).strip()
    except ValueError:                                    # retour à la ligne dans un en-tête : un destinataire caché
        raise ErreurCourrier("destinataire ou objet non valable") from None
    m.set_content(texte)
    if pieces_jointes:
        attacher_pieces(m, pieces_jointes)
    return m


class BoiteMail:
    """Une boîte, avec les mêmes méthodes que Gmail. Une liaison à la fois, gardée ouverte un court moment."""

    def __init__(self, nom: str, reglages: dict, trousseau):
        self.nom, self.trousseau = nom, trousseau
        self.adresse_mail = str(reglages.get("adresse") or "")
        self.imap = verifier_serveur(reglages.get("imap") or {}, "de réception")
        self.smtp = verifier_serveur(reglages.get("smtp") or {}, "d'envoi")
        self.identifiant = str(reglages.get("identifiant") or self.adresse_mail)
        self.refusee = False
        self._cx: imaplib.IMAP4 | None = None
        self._vu = 0.0
        self._dossiers: list[tuple[set, str, str]] | None = None
        self._verrou = threading.RLock()

    # --- liaison ----------------------------------------------------------------------------------

    def _mot_de_passe(self) -> str:
        try:
            d = json.loads(self.trousseau.lire(f"{self.nom}:motdepasse") or "{}")
        except ValueError:
            d = {}
        if not d.get("motdepasse"):
            raise Refusee(f"la boîte {self.nom} n'est pas connectée : l'utilisateur peut le faire dans la page Connexions")
        if d.get("imap") != self.imap["serveur"] or d.get("smtp") != self.smtp["serveur"]:
            raise Refusee(f"les serveurs de la boîte {self.nom} ont changé : l'utilisateur doit la reconnecter, page Connexions")
        return d["motdepasse"]

    @staticmethod
    def ranger_mot_de_passe(trousseau, nom: str, imap: dict, smtp: dict, mot_de_passe: str) -> None:
        trousseau.mettre(f"{nom}:motdepasse", json.dumps({"imap": imap["serveur"], "smtp": smtp["serveur"], "motdepasse": mot_de_passe}))

    def _refus(self) -> Refusee:
        self.refusee = True
        return Refusee(f"le fournisseur refuse la connexion de {self.adresse_mail} : mot de passe faux, changé, ou accès des autres "
                       "logiciels non autorisé. L'utilisateur peut le corriger dans la page Connexions")

    def _ouvrir(self) -> imaplib.IMAP4:
        s, mdp = self.imap, self._mot_de_passe()
        ctx = _contexte(s["serveur"])
        try:
            if s["securite"] == SSL:
                c = imaplib.IMAP4_SSL(s["serveur"], s["port"], ssl_context=ctx, timeout=DELAI)
            else:
                c = imaplib.IMAP4(s["serveur"], s["port"], timeout=DELAI)
                c.starttls(ctx)                       # le mot de passe ne part qu'après
        except ssl.SSLCertVerificationError as e:
            raise ErreurCourrier(f"le serveur {s['serveur']} ne prouve pas son identité : connexion refusée") from e
        except (OSError, imaplib.IMAP4.error) as e:
            raise ErreurCourrier(f"le serveur {s['serveur']} ne répond pas : vérifie son nom et ta connexion") from e
        try:
            if "AUTH=PLAIN" in c.capabilities:
                c.authenticate("PLAIN", lambda _: f"\0{self.identifiant}\0{mdp}".encode())
            else:
                c.login(_cite(self.identifiant), mdp)
            _, caps = c.capability()                   # beaucoup n'annoncent leurs vraies capacités qu'ensuite
            c.capabilities = tuple(b" ".join(x for x in caps if x).decode("ascii", "ignore").upper().split())
        except (imaplib.IMAP4.abort, OSError) as e:
            raise ErreurCourrier(f"le serveur {s['serveur']} a coupé la connexion : réessaie plus tard") from e
        except (imaplib.IMAP4.error, UnicodeError) as e:
            self._fermer(c)
            raise self._refus() from e
        self.refusee = False
        return c

    @staticmethod
    def _fermer(c) -> None:
        try:
            c.logout()
        except (OSError, imaplib.IMAP4.error):
            pass

    def fermer(self) -> None:
        with self._verrou:
            if self._cx is not None:
                self._fermer(self._cx)
            self._cx = self._dossiers = None

    def _avec(self, quoi, lecture: bool = True):
        """quoi(liaison). Une liaison gardée a pu être coupée entre-temps : une lecture est refaite une fois, une écriture
        seulement si la liaison était déjà morte avant de commencer."""
        with self._verrou:
            for essai in (1, 2):
                neuve = self._cx is None
                if not neuve and time.monotonic() - self._vu > (GARDEE if lecture else 5):
                    try:
                        self._cx.noop()
                    except (OSError, imaplib.IMAP4.error):
                        self.fermer()
                        neuve = True
                if self._cx is None:
                    self._cx = self._ouvrir()
                try:
                    res = quoi(self._cx)
                    self._vu = time.monotonic()
                    return res
                except (imaplib.IMAP4.abort, OSError) as e:
                    self.fermer()
                    if neuve or essai == 2 or not lecture:
                        raise ErreurCourrier("la liaison avec la boîte mail s'est coupée : vérifie ce qui a été fait, puis réessaie"
                                             if not lecture else "la liaison avec la boîte mail s'est coupée : réessaie") from e
                except imaplib.IMAP4.error as e:
                    self.fermer()
                    raise ErreurCourrier("la boîte mail a refusé cette demande") from e

    # --- dossiers -----------------------------------------------------------------------------------

    def _lister(self, c) -> list[tuple[set, str, str]]:
        if self._dossiers is None:
            _, lignes = c.list()
            out = []
            for l in lignes or []:
                brut = b" ".join(l) if isinstance(l, tuple) else l
                m = re.match(rb'\(([^)]*)\) (?:"(?:\\.|[^"])*"|NIL) (.+)$', brut or b"", re.S)
                if not m:
                    continue
                nom = m.group(2).strip()
                if isinstance(l, tuple):
                    nom = l[1]
                elif nom.startswith(b'"'):
                    nom = re.sub(rb"\\(.)", rb"\1", nom[1:-1])
                drapeaux = set(m.group(1).decode("ascii", "ignore").lower().split())
                if "\\noselect" not in drapeaux and "\\nonexistent" not in drapeaux:
                    brut_nom = nom.decode("utf-8", "replace")
                    out.append((drapeaux, brut_nom, _decoder(brut_nom)))
            self._dossiers = out
        return self._dossiers

    def _role(self, c, role: str, creer: bool = False) -> str | None:
        """Le dossier qui joue ce rôle, d'après ce qu'annonce le serveur, sinon d'après son nom."""
        drapeau, noms = _ROLES[role]
        dossiers = self._lister(c)
        for d, brut, _ in dossiers:
            if drapeau in d:
                return brut
        for _, brut, clair in dossiers:
            if _simple(re.split(r"[/.]", clair)[-1]) in noms:
                return brut
        if not creer:
            return None
        prefixe = "INBOX." if any(b.startswith("INBOX.") for _, b, _ in dossiers) else ""
        return self._creer(c, prefixe + _CREES[role])

    def _creer(self, c, brut: str) -> str:
        if c.create(_cite(brut))[0] != "OK":
            raise ErreurCourrier(f"impossible de créer le dossier « {_decoder(brut)} »")
        self._dossiers = None
        return brut

    def _trouver(self, c, nom: str) -> str | None:
        bas = _simple(nom)
        if bas == "inbox" or bas in ("boite de reception", "reception"):
            return "INBOX"
        roles = {"sent": "envoyes", "drafts": "brouillons", "trash": "corbeille", "spam": "indesirables", "junk": "indesirables",
                 "archive": "archives"}
        if bas in roles:
            return self._role(c, roles[bas])
        dossiers = self._lister(c)
        for egal in (lambda x: x == nom, lambda x: _simple(x) == bas, lambda x: _simple(re.split(r"[/.]", x)[-1]) == bas):
            for _, brut, clair in dossiers:
                if egal(clair):
                    return brut
        return None

    def _choisir(self, c, brut: str, ecrire: bool = False) -> str:
        """Ouvre un dossier ; rend son numéro de série (il change si le serveur renumérote les mails)."""
        typ, _ = c.select(_cite(brut), readonly=not ecrire)
        if typ != "OK":
            raise ErreurCourrier(f"dossier introuvable : {_decoder(brut)}")
        _, v = c.response("UIDVALIDITY")
        return (v[0] or b"0").decode() if v and v[0] else "0"

    def _ouvrir_mail(self, c, id_: str, ecrire: bool = False) -> tuple[str, str]:
        m = re.fullmatch(r"(\d{1,12})\.(\d{1,12})\.(.{1,300})", str(id_), re.S)
        if not m:
            raise ErreurCourrier("identifiant de mail inconnu : reprends celui donné par mail_chercher")
        if self._choisir(c, m.group(3), ecrire) != m.group(2):
            raise ErreurCourrier("cette boîte a été renumérotée : refais la recherche")
        if ecrire and not any(x for x in c.uid("FETCH", m.group(1), "(UID)")[1] or []):
            raise ErreurCourrier("ce mail n'est plus là : il a été déplacé ou supprimé")
        return m.group(1), m.group(3)

    # --- lecture --------------------------------------------------------------------------------------

    def tester(self) -> dict:
        """Se connecte aux deux serveurs, sans rien lire ni envoyer."""
        dossiers = self._avec(lambda c: len(self._lister(c)))
        self._smtp().quit()
        return {"ok": True, "dossiers": dossiers}

    def adresse(self) -> str:
        return self.adresse_mail

    def chercher(self, requete: str = "in:inbox", max_: int = 10) -> list[dict]:
        ou, criteres = traduire(requete)
        max_ = max(1, min(int(max_), 25))

        def faire(c):
            if _simple(ou) in ("anywhere", "all"):
                evites = {self._role(c, "corbeille"), self._role(c, "indesirables")}
                dossiers = ["INBOX"] + [b for _, b, _ in self._lister(c) if b.upper() != "INBOX" and b not in evites][:15]
            else:
                brut = self._trouver(c, ou)
                if brut is None:
                    raise ErreurCourrier(f"dossier introuvable : {ou} (dossiers : {', '.join(n for _, _, n in self._lister(c))[:400]})")
                dossiers = [brut]
            out = []
            for brut in dossiers:
                serie = self._choisir(c, brut)
                uids = self._uids(c, criteres)[-max_:]
                if uids:
                    out += self._resumes(c, brut, serie, uids)
            out.sort(key=lambda x: x.pop("_quand"), reverse=True)
            return out[:max_]
        return self._avec(faire)

    @staticmethod
    def _uids(c, criteres: list) -> list[str]:
        def args(coder):
            out = []
            for x in criteres:
                if isinstance(x, tuple):
                    t = coder(x[1])
                    out.append(_cite(t).encode() if t else b'""')
                else:
                    out.append(x)
            return out
        accents = any(isinstance(x, tuple) and not x[1].isascii() for x in criteres)
        if accents:
            try:
                typ, d = c.uid("SEARCH", "CHARSET", "UTF-8", *args(str))
                if typ == "OK":
                    return _numeros(d)
            except imaplib.IMAP4.abort:
                raise
            except imaplib.IMAP4.error:
                pass                              # serveur qui ne comprend pas les accents : sans eux
        typ, d = c.uid("SEARCH", *args(_ascii))
        if typ != "OK":
            raise ErreurCourrier("la boîte mail n'a pas compris cette recherche ; " + AIDE_RECHERCHE)
        return _numeros(d)

    def _resumes(self, c, brut: str, serie: str, uids: list[str]) -> list[dict]:
        _, d = c.uid("FETCH", ",".join(uids), f"(UID FLAGS INTERNALDATE BODY.PEEK[]<0.{APERCU}>)")
        out = []
        for x in d or []:
            if not isinstance(x, tuple) or not (u := re.search(rb"\bUID (\d+)", x[0])):
                continue
            m = lire_message(x[1])
            quand = imaplib.Internaldate2tuple(x[0])
            out.append({"id": f"{u.group(1).decode()}.{serie}.{brut}", "de": m["de"], "a": m["a"], "objet": m["objet"],
                        "date": m["date"], "extrait": re.sub(r"\s+", " ", m["corps"])[:200],
                        "etiquettes": self._etiquettes(x[0], brut), "_quand": time.mktime(quand) if quand else 0.0})
        return out

    @staticmethod
    def _etiquettes(ligne: bytes, brut: str) -> list[str]:
        f = re.search(rb"FLAGS \(([^)]*)\)", ligne)
        drapeaux = f.group(1).lower() if f else b""
        return [_decoder(brut)] + ([] if b"\\seen" in drapeaux else ["UNREAD"]) + (["STARRED"] if b"\\flagged" in drapeaux else [])

    def lire(self, id_: str) -> dict:
        def faire(c):
            uid, brut = self._ouvrir_mail(c, id_)
            _, d = c.uid("FETCH", uid, f"(UID FLAGS BODY.PEEK[]<0.{MAIL_MAX}>)")
            x = next((x for x in d or [] if isinstance(x, tuple)), None)
            if x is None:
                raise ErreurCourrier("ce mail n'est plus là : il a été déplacé ou supprimé")
            m = lire_message(x[1])
            corps, pieces = m.pop("corps"), m.pop("pieces")
            return {"id": id_, **m, "etiquettes": self._etiquettes(x[0], brut), **({"pieces_jointes": pieces} if pieces else {}),
                    "texte": corps[:TEXTE_MAX] + ("\n[… tronqué]" if len(corps) > TEXTE_MAX else "")}
        return self._avec(faire)

    # --- rangement (réversible) -------------------------------------------------------------------------

    def etiqueter(self, id_: str, ajouter: list[str] = (), retirer: list[str] = ()) -> dict:
        """Lu, non lu, suivi ; « retirer INBOX » archive ; une autre étiquette est un dossier, où le mail est rangé."""
        marques = {"UNREAD": ("\\Seen", False), "STARRED": ("\\Flagged", True)}
        plus = [x for x in ajouter if x.upper() not in marques and x.upper() != "INBOX"]
        vers_inbox = any(x.upper() == "INBOX" for x in ajouter)
        if len(plus) + vers_inbox > 1:
            raise ErreurCourrier("cette boîte a des dossiers, pas des étiquettes : un seul dossier par mail")
        inconnues = [x for x in retirer if x.upper() not in marques and x.upper() != "INBOX"]

        def faire(c):
            uid, brut = self._ouvrir_mail(c, id_, ecrire=True)
            for noms, oui in ((ajouter, True), (retirer, False)):
                for n in noms:
                    if (m := marques.get(n.upper())) is not None:
                        c.uid("STORE", uid, ("+" if oui == m[1] else "-") + "FLAGS.SILENT", f"({m[0]})")
            cible = None
            if vers_inbox:
                cible = "INBOX"
            elif plus:
                cible = self._trouver(c, plus[0])
                if cible is not None and cible in (self._role(c, "corbeille"), self._role(c, "indesirables")):
                    raise ErreurCourrier("mettre à la corbeille se fait avec mail_corbeille, qui demande l'accord de l'utilisateur")
                if cible is None:
                    if _simple(plus[0]) in _ROLES["corbeille"][1] + _ROLES["indesirables"][1]:
                        raise ErreurCourrier("ce nom de dossier est réservé")
                    prefixe = "INBOX." if any(b.startswith("INBOX.") for _, b, _ in self._lister(c)) else ""
                    cible = self._creer(c, prefixe + _coder(re.sub(r"[\x00-\x1f\"\\*%]", " ", plus[0]).strip()[:80] or "Classement"))
            elif any(x.upper() == "INBOX" for x in retirer):
                cible = self._role(c, "archives", creer=True)
            out = {"ok": True, "id": id_, "ajoutees": list(ajouter), "retirees": [x for x in retirer if x not in inconnues]}
            if cible is not None and cible != brut:
                out["id"] = self._deplacer(c, uid, cible) or "changé : refais une recherche pour le retrouver"
                out["info"] = f"rangé dans le dossier « {_decoder(cible)} »"
            return out
        return self._avec(faire, lecture=False)

    def _deplacer(self, c, uid: str, cible: str) -> str | None:
        """Déplace sans jamais rien perdre : sans MOVE, copie d'abord, et n'efface l'original que seul."""
        if "MOVE" in c.capabilities:
            typ, _ = c.uid("MOVE", uid, _cite(cible))
            if typ != "OK":
                raise ErreurCourrier("la boîte mail a refusé de déplacer ce mail")
        else:
            typ, _ = c.uid("COPY", uid, _cite(cible))
            if typ != "OK":
                raise ErreurCourrier("la boîte mail a refusé de déplacer ce mail")
            c.uid("STORE", uid, "+FLAGS.SILENT", "(\\Deleted)")
            if "UIDPLUS" in c.capabilities:
                c.uid("EXPUNGE", uid)
            elif _numeros(c.uid("SEARCH", "DELETED")[1]) == [uid]:       # sinon on effacerait aussi ceux des autres logiciels
                c.expunge()
        _, v = c.response("COPYUID")
        m = re.search(rb"(\d+) \S+ (\d+)", v[-1]) if v and v[-1] else None
        return f"{m.group(2).decode()}.{m.group(1).decode()}.{cible}" if m else None

    def corbeille(self, id_: str) -> dict:
        def faire(c):
            uid, brut = self._ouvrir_mail(c, id_, ecrire=True)
            cible = self._role(c, "corbeille", creer=True)
            if brut == cible:
                raise ErreurCourrier("ce mail est déjà dans la corbeille")
            self._deplacer(c, uid, cible)
            return {"ok": True, "info": f"mis à la corbeille (dossier « {_decoder(cible)} », récupérable jusqu'à ce que le "
                                        "fournisseur la vide)"}
        return self._avec(faire, lecture=False)

    # --- écriture --------------------------------------------------------------------------------------

    def _mail(self, a, objet, texte, repondre_a, pieces_jointes=None) -> EmailMessage:
        return composer(self.adresse_mail, a, objet, texte, self.lire(repondre_a) if repondre_a else None,
                        pieces_jointes=pieces_jointes)

    def _deposer(self, c, role: str, m: EmailMessage, drapeaux: str) -> None:
        typ, _ = c.append(_cite(self._role(c, role, creer=True)), drapeaux, imaplib.Time2Internaldate(time.time()),
                          m.as_bytes(policy=email.policy.SMTP))
        if typ != "OK":
            raise ErreurCourrier("la boîte mail a refusé d'enregistrer ce mail")

    def brouillon(self, a: str, objet: str, texte: str, repondre_a: str | None = None,
                  pieces_jointes: list | tuple | None = None) -> dict:
        preparees = preparer_pieces_jointes(pieces_jointes)
        m = self._mail(a, objet, texte, repondre_a, preparees)
        self._avec(lambda c: self._deposer(c, "brouillons", m, "(\\Draft \\Seen)"), lecture=False)
        out = {"ok": True, "info": "brouillon enregistré dans la boîte mail, pas envoyé"}
        if preparees:
            out["pieces_jointes"] = [p["nom"] for p in preparees]
        return out

    def _smtp(self) -> smtplib.SMTP:
        s, mdp = self.smtp, self._mot_de_passe()
        ctx = _contexte(s["serveur"])
        ici = "[127.0.0.1]"                           # sinon le nom de ce PC part dans chaque mail
        try:
            if s["securite"] == SSL:
                c = smtplib.SMTP_SSL(s["serveur"], s["port"], local_hostname=ici, timeout=DELAI, context=ctx)
            else:
                c = smtplib.SMTP(s["serveur"], s["port"], local_hostname=ici, timeout=DELAI)
                c.starttls(context=ctx)
            c.ehlo()
        except ssl.SSLCertVerificationError as e:
            raise ErreurCourrier(f"le serveur {s['serveur']} ne prouve pas son identité : connexion refusée") from e
        except (OSError, smtplib.SMTPException) as e:
            raise ErreurCourrier(f"le serveur d'envoi {s['serveur']} ne répond pas : vérifie son nom et ta connexion") from e
        try:
            if "PLAIN" in c.esmtp_features.get("auth", "").upper().split():
                code, rep = c.docmd("AUTH", "PLAIN " + base64.b64encode(f"\0{self._identifiant_smtp()}\0{mdp}".encode()).decode())
                if code != 235:
                    raise smtplib.SMTPAuthenticationError(code, rep)
            else:
                c.login(self._identifiant_smtp(), mdp)
        except (smtplib.SMTPException, OSError, UnicodeError) as e:
            c.close()
            if isinstance(e, (smtplib.SMTPAuthenticationError, smtplib.SMTPNotSupportedError, UnicodeError)):
                raise self._refus() from e
            raise ErreurCourrier(f"le serveur d'envoi {s['serveur']} a coupé la connexion : réessaie plus tard") from e
        return c

    def _identifiant_smtp(self) -> str:
        return self.identifiant if "@" in self.identifiant else self.adresse_mail

    def envoyer(self, a: str, objet: str, texte: str, repondre_a: str | None = None,
                pieces_jointes: list | tuple | None = None) -> dict:
        preparees = preparer_pieces_jointes(pieces_jointes)
        m = self._mail(a, objet, texte, repondre_a, preparees)
        c = self._smtp()
        try:
            refuses = c.send_message(m)
        except (smtplib.SMTPRecipientsRefused, smtplib.SMTPSenderRefused, smtplib.SMTPDataError) as e:
            raise ErreurCourrier("le serveur d'envoi a refusé ce mail : rien n'est parti (destinataire ou contenu refusé)") from e
        except (smtplib.SMTPException, OSError) as e:
            raise ErreurCourrier("la liaison s'est coupée pendant l'envoi : le mail est peut-être parti. Vérifie les messages envoyés "
                                 "avant de recommencer") from e
        finally:
            try:
                c.quit()
            except (smtplib.SMTPException, OSError):
                pass
        out = {"ok": True, "a": a, "objet": objet}
        if preparees:
            out["pieces_jointes"] = [p["nom"] for p in preparees]
        if refuses:
            out["refuses"] = sorted(refuses)
        try:
            self._avec(lambda cx: self._garder_envoye(cx, m), lecture=False)
        except ErreurCourrier:
            out["info"] = "envoyé ; la copie dans « Messages envoyés » n'a pas pu être rangée"
        return out

    def _garder_envoye(self, c, m: EmailMessage) -> None:
        """Certains fournisseurs rangent eux-mêmes une copie du mail envoyé, d'autres non : jamais deux copies."""
        envoyes = self._role(c, "envoyes", creer=True)
        self._choisir(c, envoyes)
        typ, d = c.uid("SEARCH", "HEADER", "Message-ID", _cite(m["Message-ID"]))
        if typ != "OK" or not _numeros(d):
            self._deposer(c, "envoyes", m, "(\\Seen)")


def _numeros(d) -> list[str]:
    return b" ".join(x for x in d or [] if isinstance(x, bytes)).decode("ascii", "ignore").split()
