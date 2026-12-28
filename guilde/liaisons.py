"""Les autres façons d'avoir un modèle sans passer par notre moteur : une IA déjà installée (Ollama, LM Studio), une adresse
compatible OpenAI (un autre PC, vLLM…), ou, sans aucune IA sur ce PC, celle d'un fournisseur par clé d'API.

Toutes ont le même contrat que ClientLLM : le reste de Guilde ne voit pas la différence. LLMChoisi désigne celle qui sert.

- Ollama passe par sa propre API (/api/chat), pas par son API compatible OpenAI : celle-ci ne permet pas de choisir le
  contexte, réduit à 4 000 tokens sur la plupart des PC, alors qu'un agent en lit 10 000 avant son premier mot.
- LM Studio : le contexte se règle chez lui, au chargement du modèle ; Guilde prévient s'il est trop petit.
"""

import json
import secrets
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Callable

import httpx

from . import profils
from .llm import Annule, ClientLLM, ErreurModele, Reponse

GENRES = {"ollama": ("Ollama", "http://127.0.0.1:11434"), "lmstudio": ("LM Studio", "http://127.0.0.1:1234"),
          "openai": ("Adresse compatible OpenAI", "")}
CONTEXTE = 32768             # demandé à Ollama, si le modèle le permet
CONTEXTE_MINIMUM = 16384     # en dessous, un agent n'a pas la place de lire sa mémoire et ses outils
PLACES = 4                   # conversations gardées à la fois : l'autre logiciel s'en occupe, Guilde n'attribue rien


class ErreurLiaison(ValueError):
    """L'IA demandée ne répond pas ou ne convient pas ; le texte s'adresse à l'utilisateur."""


class ClientCompatible(ClientLLM):
    """Un serveur au format OpenAI : LM Studio, vLLM, un llama.cpp d'un autre PC…"""

    genre = "openai"
    reserve_possible = False         # ce logiciel gère son cache lui-même

    def __init__(self, url: str, modele: str, contexte: int = 0, cle: str | None = None, outils: bool = True, vision: bool = False):
        super().__init__(url.rstrip("/").removesuffix("/v1"))
        self.modele, self.contexte, self.outils, self.voit_images = modele, contexte, outils, vision
        if cle:
            self._http.headers["Authorization"] = f"Bearer {cle}"

    @property
    def profil(self) -> profils.Profil:
        return profils.reconnaitre(self.modele)

    @property
    def voit(self) -> bool:
        return self.voit_images

    def sante(self) -> bool:
        try:
            return self._http.get(f"{self.url}/v1/models", timeout=3.0).status_code == 200
        except httpx.HTTPError:
            return False

    def endormi(self) -> bool:
        return False

    def nb_slots(self) -> int:
        return PLACES

    def slot_annexe(self) -> None:
        return None

    def compatible(self) -> bool:
        return not self.outils

    def _corps(self, messages, outils, reglage, max_tokens, schema=None) -> dict:
        corps = super()._corps(messages, outils, reglage, max_tokens, schema)
        corps["model"] = self.modele
        # Un serveur strict refuse les champs qu'il ne connaît pas.
        connus = {"lmstudio": ("cache_prompt", "chat_template_kwargs")}.get(
            self.genre, ("cache_prompt", "chat_template_kwargs", "top_k", "min_p", "repeat_penalty"))
        return {k: v for k, v in corps.items() if k not in connus}

    def discuter(self, messages, outils=None, reglage="courant", max_tokens=None, sur_texte=None, annulation=None, slot=None):
        return super().discuter([_propre(m) for m in messages], outils, reglage, max_tokens, sur_texte, annulation, None)

    def rechauffer(self, messages, outils, reglage, tranche, annulation=None, slot=None, deja=0) -> dict:
        return {"jetons": 0, "lus": 0, "repris": 0, "ms": 0.0, "complet": True}     # l'autre logiciel gère son cache

    def decrire(self, image: str, consigne: str, max_tokens: int = 200, delai: float = 150.0) -> str:
        corps = {"model": self.modele, "max_tokens": max_tokens, "temperature": 0.1, "messages": [{"role": "user", "content": [
            {"type": "text", "text": consigne}, {"type": "image_url", "image_url": {"url": image}}]}]}
        return (self._post("/v1/chat/completions", corps, delai)["choices"][0]["message"].get("content") or "").strip()


class ClientLMStudio(ClientCompatible):
    genre = "lmstudio"


class ClientOllama(ClientCompatible):
    genre = "ollama"

    def __init__(self, *a, reflexion: bool = False, **k):
        super().__init__(*a, **k)
        self.reflexion = reflexion

    def sante(self) -> bool:
        try:
            return self._http.get(f"{self.url}/api/tags", timeout=3.0).status_code == 200
        except httpx.HTTPError:
            return False

    def _corps(self, messages, outils, reglage, max_tokens, schema=None) -> dict:
        profil = self.profil
        r = profil.reglages[reglage]
        options = {k: r[k] for k in ("temperature", "top_p", "top_k", "min_p", "presence_penalty", "repeat_penalty") if k in r}
        corps = {"model": self.modele, "messages": [self._message(m) for m in messages], "keep_alive": "15m",
                 "options": {**options, "num_ctx": self.contexte or CONTEXTE, "num_predict": max_tokens or profil.max_tokens[reglage]}}
        if self.reflexion:
            corps["think"] = reglage == "planification"
        if outils:
            corps["tools"] = outils
        if schema:
            corps["format"] = schema
        return corps

    @staticmethod
    def _message(m: dict) -> dict:
        contenu, images = m.get("content") or "", []
        if isinstance(contenu, list):
            images = [x["image_url"]["url"].split(",", 1)[-1] for x in contenu if x.get("type") == "image_url"]
            contenu = "\n".join(x["text"] for x in contenu if x.get("type") == "text")
        out = {"role": m["role"], "content": contenu}
        if images:
            out["images"] = images
        if m.get("tool_calls"):
            out["tool_calls"] = [{"function": {"name": a["function"]["name"], "arguments": _objet(a["function"].get("arguments"))}}
                                 for a in m["tool_calls"]]
        if m["role"] == "tool" and m.get("name"):
            out["tool_name"] = m["name"]
        return out

    def discuter(self, messages, outils=None, reglage="courant", max_tokens=None, sur_texte=None, annulation=None, slot=None):
        if self.compatible():
            return self._discuter_transcrit(messages, outils, reglage, max_tokens, sur_texte, annulation, None)
        return self._parler(self._corps(_nommes(messages), outils, reglage, max_tokens), sur_texte, annulation)

    def _parler(self, corps: dict, sur_texte=None, annulation=None) -> Reponse:
        debut = time.monotonic()
        contenu, pensee, appels, fin, timings = [], [], [], None, {}
        for ligne in self._flux("/api/chat", {**corps, "stream": True}, annulation):
            if not ligne.strip():
                continue
            d = json.loads(ligne)
            if d.get("error"):
                raise ErreurModele(f"Ollama : {d['error']}")
            m = d.get("message") or {}
            if m.get("content"):
                contenu.append(m["content"])
                if sur_texte:
                    sur_texte(m["content"])
            if m.get("thinking"):
                pensee.append(m["thinking"])
            for a in m.get("tool_calls") or []:
                f = a.get("function") or {}
                appels.append({"id": a.get("id") or "oll-" + secrets.token_hex(6), "type": "function", "function": {
                    "name": f.get("name", ""), "arguments": json.dumps(_objet(f.get("arguments")), ensure_ascii=False)}})
            if d.get("done"):
                fin = {"length": "length"}.get(d.get("done_reason"), "stop")
                timings = {"prompt_n": d.get("prompt_eval_count") or 0, "cache_n": 0, "predicted_n": d.get("eval_count") or 0,
                           "prompt_ms": (d.get("prompt_eval_duration") or 0) / 1e6, "predicted_ms": (d.get("eval_duration") or 0) / 1e6}
        if annulation is not None and annulation.levee and fin is None:
            raise Annule()
        message = {"role": "assistant", "content": "".join(contenu)}
        if pensee:
            message["reasoning_content"] = "".join(pensee)
        if appels:
            message["tool_calls"] = appels
        return Reponse(message, "tool_calls" if appels else fin, timings, time.monotonic() - debut)

    def _post(self, chemin: str, corps: dict, delai: float | None = None) -> dict:
        """Les appels d'un bloc (sortie structurée, images) parlent le format OpenAI ; ici, celui d'Ollama."""
        if chemin != "/v1/chat/completions":
            return super()._post(chemin, corps, delai)
        rep = self._parler(corps)
        return {"choices": [{"message": rep.message, "finish_reason": rep.finish_reason}], "timings": rep.timings}

    def decrire(self, image: str, consigne: str, max_tokens: int = 200, delai: float = 150.0) -> str:
        corps = self._corps([{"role": "user", "content": [{"type": "text", "text": consigne},
                                                           {"type": "image_url", "image_url": {"url": image}}]}], None, "courant", max_tokens)
        return self._parler(corps).message["content"].strip()


class ClientCle:
    """Sans IA sur ce PC : le travail de fond (résumés, rangement de la mémoire) passe aussi par l'IA à clé choisie."""

    url = ""
    reserve_possible = False

    def __init__(self, ia, fournisseur: str):
        self.ia, self.fournisseur = ia, fournisseur
        self.voit = False

    @property
    def profil(self) -> profils.Profil:
        return profils.GENERIQUE

    def sante(self) -> bool:
        return self.ia.disponible(self.fournisseur)

    def endormi(self) -> bool:
        return False

    def nb_slots(self) -> int:
        return PLACES

    def oublier(self) -> None:
        pass

    def discuter(self, messages, outils=None, reglage="courant", max_tokens=None, sur_texte=None, annulation=None, slot=None) -> Reponse:
        from .ia import ErreurIA
        try:
            return self.ia.discuter(self.fournisseur, messages, outils, reglage, max_tokens, sur_texte, annulation)
        except ErreurIA as e:
            raise ErreurModele(str(e)) from e       # trois essais au plus, jamais une boucle : chaque appel se paie

    def json(self, messages: list, schema: dict, reglage: str = "courant", max_tokens: int | None = None) -> tuple[dict, Reponse]:
        consigne = ("Réponds seulement par un objet JSON conforme à ce schéma, sans texte autour ni bloc de code :\n"
                    + json.dumps(schema, ensure_ascii=False))
        rep = self.discuter([*messages, {"role": "user", "content": consigne}], None, reglage, max_tokens)
        texte = rep.message.get("content") or ""
        try:
            return json.loads(texte[texte.index("{"):texte.rindex("}") + 1]), rep
        except ValueError as e:
            raise ErreurModele(f"JSON invalide : {e}") from e

    def rechauffer(self, messages, outils, reglage, tranche, annulation=None, slot=None, deja=0) -> dict:
        return {"jetons": 0, "lus": 0, "repris": 0, "ms": 0.0, "complet": True}

    def fermer(self) -> None:
        pass


class LLMChoisi:
    """Le modèle qui sert en ce moment : celui de notre moteur (ou du script de l'utilisateur), ou un autre choisi à sa place."""

    def __init__(self, local: ClientLLM, autre: Callable[[], object | None] = lambda: None):
        self._local, self._autre = local, autre

    def __getattr__(self, nom: str):
        if nom.startswith("__"):
            raise AttributeError(nom)
        return getattr(self._autre() or self._local, nom)

    def fermer(self) -> None:
        self._local.fermer()


def _objet(arguments) -> dict:
    if isinstance(arguments, dict):
        return arguments
    try:
        d = json.loads(arguments or "{}")
        return d if isinstance(d, dict) else {}
    except json.JSONDecodeError:
        return {}


def _propre(m: dict) -> dict:
    return {k: v for k, v in m.items() if k in ("role", "content", "tool_calls", "tool_call_id")}


def _nommes(messages: list) -> list:
    """Chaque résultat d'outil porte le nom de son outil : Ollama le demande, notre format ne garde que l'identifiant."""
    noms, out = {}, []
    for m in messages:
        for a in m.get("tool_calls") or []:
            noms[a.get("id")] = a["function"]["name"]
        out.append({**m, "name": noms.get(m.get("tool_call_id"), "")} if m["role"] == "tool" else m)
    return out


# --- ce qui est déjà là --------------------------------------------------------------------

def _modele(ident: str, nom: str = "", outils: bool = True, contexte: int = 0, vision: bool = False, **plus) -> dict:
    d = {"id": ident, "nom": nom or ident, "outils": outils, "contexte": contexte, "vision": vision, **plus}
    if not outils:
        d["avis"] = "Ce modèle n'a pas appris à se servir d'outils : les agents y seront peu fiables."
    elif contexte and contexte < CONTEXTE_MINIMUM:
        d["avis"] = f"Contexte trop petit ({contexte} tokens) : les agents oublieront vite. Il en faut au moins {CONTEXTE_MINIMUM}."
    return d


def modeles_ollama(url: str) -> list[dict]:
    with httpx.Client(base_url=url, timeout=5) as h:
        r = h.get("/api/tags")
        r.raise_for_status()
        out = []
        for m in r.json().get("models") or []:
            nom = m.get("model") or m.get("name") or ""
            try:
                d = h.post("/api/show", json={"model": nom}).json()
            except (httpx.HTTPError, ValueError):
                d = {}
            cap = d.get("capabilities") or []
            if cap and "completion" not in cap:
                continue                         # embeddings…
            longueur = next((int(v) for k, v in (d.get("model_info") or {}).items() if k.endswith(".context_length")), 0)
            out.append(_modele(nom, outils="tools" in cap if cap else True, contexte=min(CONTEXTE, longueur) if longueur else CONTEXTE,
                               vision="vision" in cap, reflexion="thinking" in cap, octets=m.get("size") or 0,
                               distant=bool(m.get("remote_host") or str(nom).endswith("-cloud"))))
        return out


def modeles_lmstudio(url: str, cle: str | None = None) -> list[dict]:
    r = httpx.get(f"{url}/api/v1/models", timeout=5, headers=_entetes(cle))
    if r.status_code in (401, 403):
        raise ErreurLiaison("LM Studio demande une clé : donne-la ici, ou coupe cette protection dans LM Studio")
    if r.status_code == 404:
        return modeles_openai(url, cle)          # version plus ancienne, sans cette API
    r.raise_for_status()
    out = []
    for m in r.json().get("models") or []:
        if m.get("type") != "llm":
            continue
        cap, charges = m.get("capabilities") or {}, m.get("loaded_instances") or []
        ctx = int(((charges[0].get("config") or {}).get("context_length") if charges else 0) or 0)
        out.append(_modele(m.get("key", ""), m.get("display_name") or "", outils=bool(cap.get("trained_for_tool_use", True)),
                           contexte=ctx, vision=bool(cap.get("vision")), octets=m.get("size_bytes") or 0, charge=bool(charges),
                           contexte_max=m.get("max_context_length") or 0))
    return sorted(out, key=lambda m: not m["charge"])


def charger_lmstudio(url: str, modele: str, maximum: int, cle: str | None = None) -> int:
    """Charge le modèle dans LM Studio avec assez de contexte pour un agent (sinon il le fait avec le sien, souvent petit)."""
    voulu = min(CONTEXTE, maximum)
    try:
        r = httpx.post(f"{url}/api/v1/models/load", json={"model": modele, "context_length": voulu, "echo_load_config": True},
                       headers=_entetes(cle), timeout=600)
        r.raise_for_status()
        return int((r.json().get("load_config") or {}).get("context_length") or voulu)
    except (httpx.HTTPError, ValueError, TypeError, AttributeError) as e:
        raise ErreurLiaison("LM Studio n'a pas réussi à charger ce modèle : charge-le dans LM Studio, puis réessaie") from e


def modeles_openai(url: str, cle: str | None = None) -> list[dict]:
    r = httpx.get(f"{url.rstrip('/').removesuffix('/v1')}/v1/models", timeout=5, headers=_entetes(cle))
    if r.status_code in (401, 403):
        raise ErreurLiaison("cette adresse demande une clé")
    r.raise_for_status()
    # vLLM et llama.cpp disent la longueur du contexte dans la liste.
    return [_modele(m["id"], contexte=int(m.get("max_model_len") or (m.get("meta") or {}).get("n_ctx") or 0))
            for m in r.json().get("data") or [] if m.get("id")]


def _entetes(cle: str | None) -> dict:
    return {"Authorization": f"Bearer {cle}"} if cle else {}


def modeles(genre: str, url: str, cle: str | None = None) -> list[dict]:
    """Les modèles d'une IA déjà installée ; ErreurLiaison si elle ne répond pas."""
    if genre not in GENRES:
        raise ErreurLiaison(f"genre inconnu : {genre}")
    nom = GENRES[genre][0]
    try:
        return modeles_ollama(url) if genre == "ollama" else (modeles_lmstudio if genre == "lmstudio" else modeles_openai)(url, cle)
    except ErreurLiaison:
        raise
    except (httpx.HTTPError, httpx.InvalidURL, ValueError, TypeError, AttributeError, KeyError) as e:
        raise ErreurLiaison(f"{nom if genre != 'openai' else 'cette adresse'} ne répond pas. Vérifie qu'elle est allumée, et l'adresse.") from e


def detecter() -> list[dict]:
    """Ollama et LM Studio, s'ils tournent déjà sur ce PC (leurs adresses habituelles, rien d'autre)."""
    def voir(genre: str) -> dict | None:
        nom, url = GENRES[genre]
        try:
            return {"genre": genre, "nom": nom, "url": url, "modeles": modeles(genre, url)}
        except ErreurLiaison:
            return None
    with ThreadPoolExecutor(2) as p:
        return [x for x in p.map(voir, ("ollama", "lmstudio")) if x]


def ouvrir(source: dict, cle: str | None) -> ClientCompatible:
    genre, commun = source["genre"], {"contexte": int(source.get("contexte") or 0), "cle": cle,
                                      "outils": source.get("outils", True), "vision": source.get("vision", False)}
    if genre == "ollama":
        return ClientOllama(source["url"], source["modele"], reflexion=source.get("reflexion", False), **commun)
    return (ClientLMStudio if genre == "lmstudio" else ClientCompatible)(source["url"], source["modele"], **commun)
