"""Import de mémoire : ce que ChatGPT, Claude ou Grok savent de l'utilisateur, proposé fait par fait à sa validation.

Sources :
- un texte (.txt, .md) : par exemple la réponse de ChatGPT à « liste tout ce que tu sais de moi » ;
  chaque ligne ou puce devient une proposition, sans passer par le modèle ;
- un export de conversations (.zip, ou son fichier .json) de ChatGPT, de Claude ou de Grok (accounts.x.ai :
  prod-grok-backend.json ; ou l'archive X : data/grok-chat-item.js) : seuls les
  messages de l'utilisateur sont lus ; le modèle local en tire les faits durables, morceau par morceau, en tâche de fond
  (file d'attente, reprise au même morceau après une coupure).

Rien n'entre en mémoire sans l'accord de l'utilisateur : les propositions attendent dans
donnees/a-valider/import.jsonl ; une fois validées, elles deviennent des souvenirs « moi ».
"""

import json
import re
import secrets
import unicodedata
import zipfile
from pathlib import Path

from .fichiers import ecrire_atomique, maintenant, verrou

TAILLE_MORCEAU = 6000
MAX_MORCEAUX = 60

CONSIGNE = """\
Voici des messages écrits par l'utilisateur à un autre assistant IA. Relève les informations DURABLES sur l'utilisateur
lui-même : qui il est, son métier, ses projets au long cours, son matériel, ses goûts et préférences, sa
façon de travailler, ses proches s'il en parle. Ignore les questions ponctuelles, les tâches du moment et
tout ce qui concerne d'autres sujets que l'utilisateur. Une phrase courte, autonome et en français par fait, à la
troisième personne (« l'utilisateur … »). Au plus 12 faits ; aucun si rien n'est durable.
Réponds en JSON : {"faits": [{"texte": "...", "type": "fait" | "preference"}]}"""

SCHEMA = {"type": "object", "properties": {"faits": {"type": "array", "items": {
    "type": "object", "properties": {"texte": {"type": "string"}, "type": {"type": "string", "enum": ["fait", "preference"]}},
    "required": ["texte", "type"]}}}, "required": ["faits"]}


def _cle(texte: str) -> str:
    t = unicodedata.normalize("NFKD", texte.lower()).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", " ", t).strip()


def lire_source(chemin: Path) -> tuple[str, list[str]]:
    """(origine, éléments) : des faits tout prêts (texte) ou des messages de l'utilisateur (conversations)."""
    if chemin.suffix.lower() == ".zip":
        with zipfile.ZipFile(chemin) as z:
            noms = z.namelist()
            nom = (next((n for n in noms if n.endswith("conversations.json")), None)
                   or next((n for n in noms if n.endswith(".json") and "grok" in n.lower()), None)
                   or next((n for n in noms if n.endswith("grok-chat-item.js")), None))
            if nom is None:
                raise ValueError("pas de conversations dans ce zip (export ChatGPT, Claude ou Grok attendu)")
            return _conversations(_json(z.read(nom).decode("utf-8", errors="replace")))
    texte = chemin.read_text(encoding="utf-8", errors="replace")
    if chemin.suffix.lower() in (".json", ".js"):
        return _conversations(_json(texte))
    lignes = [re.sub(r"^\s*(?:[-*•·]|\d+[.)])\s*", "", l).strip() for l in texte.splitlines()]
    return "texte", [l for l in lignes if len(l) >= 8 and not l.endswith(":")]


def _json(texte: str):
    """Un .json, ou le .js de l'archive X (« window.YTD.grok_chat_item.part0 = [...] »)."""
    texte = texte.lstrip("\ufeff").strip()
    if texte.startswith("window."):
        texte = texte.partition("=")[2]
    return json.loads(texte)


def _texte(x) -> str:
    if isinstance(x, str):
        return x
    if isinstance(x, list):
        return " ".join(_texte(y) for y in x)
    if isinstance(x, dict):
        return _texte(x.get("text") or x.get("message") or "")
    return ""


def _grok(d) -> list[str] | None:
    """Messages de l'utilisateur dans un export Grok (format non documenté par xAI : lu avec souplesse)."""
    if isinstance(d, dict) and isinstance(d.get("conversations"), list):       # accounts.x.ai
        messages = []
        for c in d["conversations"]:
            for r in (c.get("responses") or []) if isinstance(c, dict) else []:
                r = r.get("response", r) if isinstance(r, dict) else {}
                if str(r.get("sender", "")).lower() in ("human", "user"):
                    messages.append(_texte(r.get("message") or r.get("text")))
        return messages
    if isinstance(d, list) and d and isinstance(d[0], dict) and "grokChatItem" in d[0]:   # archive X
        return [_texte(x["grokChatItem"].get("message")) for x in d
                if str((x.get("grokChatItem") or {}).get("sender", "")).lower() in ("user", "human")]
    return None


def _conversations(d) -> tuple[str, list[str]]:
    grok = _grok(d)
    if grok is not None:
        return "grok", [re.sub(r"\s+", " ", m).strip() for m in grok if len(m.strip()) >= 20]
    if not isinstance(d, list):
        raise ValueError("format de conversations inconnu")
    messages = []
    if d and isinstance(d[0], dict) and "mapping" in d[0]:               # ChatGPT
        for c in d:
            noeuds = sorted((n for n in (c.get("mapping") or {}).values() if n.get("message")),
                            key=lambda n: n["message"].get("create_time") or 0)
            for n in noeuds:
                m = n["message"]
                if (m.get("author") or {}).get("role") == "user":
                    parts = (m.get("content") or {}).get("parts") or []
                    messages.append(" ".join(p for p in parts if isinstance(p, str)))
        origine = "chatgpt"
    elif d and isinstance(d[0], dict) and "chat_messages" in d[0]:       # Claude
        for c in d:
            for m in c.get("chat_messages") or []:
                if m.get("sender") == "human":
                    messages.append(m.get("text") or " ".join(x.get("text", "") for x in m.get("content") or []))
        origine = "claude"
    else:
        raise ValueError("format de conversations inconnu (ni ChatGPT, ni Claude, ni Grok)")
    return origine, [re.sub(r"\s+", " ", m).strip() for m in messages if len(m.strip()) >= 20]


def morceaux(messages: list[str]) -> list[str]:
    out, cur = [], ""
    for m in messages:
        m = m[:2000]
        if cur and len(cur) + len(m) > TAILLE_MORCEAU:
            out.append(cur)
            cur = ""
        cur += ("\n- " if cur else "- ") + m
    if cur:
        out.append(cur)
    return out


class Importation:
    def __init__(self, donnees: Path, souvenirs, base):
        self.donnees = donnees
        self.dossier = donnees / "imports"
        self.fichier = donnees / "a-valider" / "import.jsonl"
        self.souvenirs = souvenirs
        self.base = base
        self._verrou = donnees / ".ecriture.lock"

    # --- propositions ---------------------------------------------------------------

    def lire(self) -> list[dict]:
        if not self.fichier.exists():
            return []
        return [json.loads(l) for l in self.fichier.read_text(encoding="utf-8").splitlines() if l.strip()]

    def en_attente(self) -> list[dict]:
        return [x for x in self.lire() if x["etat"] == "en_attente"]

    def _connus(self, liste: list[dict]) -> set[str]:
        return ({_cle(s.texte) for s in self.souvenirs.lire("moi")}
                | {_cle(x["texte"]) for x in liste if x["etat"] in ("en_attente", "validee")})

    def proposer(self, faits: list[dict], source: str) -> int:
        with verrou(self._verrou):
            liste = self.lire()
            connus = self._connus(liste)
            n = 0
            for f in faits:
                texte = str(f.get("texte", "")).strip()
                if len(texte) < 8 or _cle(texte) in connus:
                    continue
                connus.add(_cle(texte))
                liste.append({"id": "i" + secrets.token_hex(3), "texte": texte[:400],
                              "type": f.get("type") if f.get("type") in ("fait", "preference") else "fait",
                              "source": source, "etat": "en_attente", "cree_le": maintenant()})
                n += 1
            ecrire_atomique(self.fichier, "".join(json.dumps(x, ensure_ascii=False, sort_keys=True) + "\n" for x in liste))
            return n

    def decider(self, ids: list[str], etat: str, textes: dict | None = None) -> int:
        """Valide (→ souvenir « moi ») ou refuse des propositions ; textes : corrections de l'utilisateur."""
        if etat not in ("validee", "refusee"):
            raise ValueError("décision : validee ou refusee")
        with verrou(self._verrou):
            liste = self.lire()
            choisis = [x for x in liste if x["id"] in ids and x["etat"] == "en_attente"]
            for x in choisis:
                if textes and textes.get(x["id"]):
                    x["texte"] = str(textes[x["id"]]).strip()
                x["etat"], x["decidee_le"] = etat, maintenant()
            ecrire_atomique(self.fichier, "".join(json.dumps(x, ensure_ascii=False, sort_keys=True) + "\n" for x in liste))
        for x in choisis:
            if etat == "validee":
                self.souvenirs.ajouter("moi", x["type"], x["texte"], f"import:{x['source']}", origine=x["id"])
        return len(choisis)

    # --- import d'un fichier ------------------------------------------------------------

    def preparer(self, chemin: Path) -> dict:
        """Lit le fichier. Un texte est proposé tout de suite ; des conversations deviennent un travail de fond."""
        origine, elements = lire_source(chemin)
        if origine == "texte":
            return {"origine": origine, "proposes": self.proposer([{"texte": e} for e in elements], "texte"), "travail": False}
        parts = morceaux(elements)
        if not parts:
            raise ValueError("aucun message de l'utilisateur trouvé dans ce fichier")
        ident = secrets.token_hex(4)
        self.dossier.mkdir(parents=True, exist_ok=True)
        ecrire_atomique(self.dossier / f"{ident}.json", json.dumps(
            {"origine": origine, "morceaux": parts[:MAX_MORCEAUX], "total": len(parts)}, ensure_ascii=False))
        return {"origine": origine, "import": ident, "messages": len(elements), "morceaux": min(len(parts), MAX_MORCEAUX),
                "ignores": max(0, len(parts) - MAX_MORCEAUX), "travail": True}

    def avancer(self, ident: str, llm, annulation=None) -> dict:
        """Travail de fond (orchestrateur) : traite les morceaux restants ; reprend au bon endroit."""
        f = self.dossier / f"{ident}.json"
        d = json.loads(f.read_text(encoding="utf-8"))
        cle = f"import:{ident}:fait"
        fait = self.base.lire_etat(cle, 0)
        proposes = 0
        for i in range(fait, len(d["morceaux"])):
            if annulation is not None and annulation.levee:
                from .llm import Annule
                raise Annule()
            r, _ = llm.json([{"role": "system", "content": CONSIGNE}, {"role": "user", "content": d["morceaux"][i]}],
                            SCHEMA, max_tokens=900)
            proposes += self.proposer(r.get("faits") or [], d["origine"])
            self.base.ecrire_etat(cle, i + 1)
        return {"import": ident, "morceaux": len(d["morceaux"]), "proposes": proposes}
