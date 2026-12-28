"""Client du modèle local servi par llama.cpp (llama-server). Ce qui est propre à un modèle vient de son profil
(profils.py), reconnu d'après le fichier en service.

Règles tirées des mesures :
- les réglages de génération du profil sont envoyés à chaque requête (les défauts du serveur diffèrent) ;
- jamais de tool_choice, jamais d'outils et de schéma JSON dans la même requête ;
- le cache ne sert que si le prompt commence exactement comme le précédent.
"""

import json
import socket
import threading
import time
from dataclasses import dataclass, field
from typing import Callable

import httpx

from . import profils

class ServeurIndisponible(Exception):
    """Le modèle local ne répond pas (arrêté, en chargement, carte prise par un autre logiciel…)."""


class Annule(Exception):
    """La requête a été coupée pour laisser passer un travail plus prioritaire."""


class ErreurModele(Exception):
    """Le serveur a répondu par une erreur (requête refusée, gabarit en erreur…)."""


@dataclass
class Reponse:
    message: dict
    finish_reason: str | None
    timings: dict = field(default_factory=dict)
    duree: float = 0.0

    @property
    def tool_calls(self) -> list:
        return self.message.get("tool_calls") or []


def compte(usage: dict) -> dict:
    """Les compteurs d'une API au format OpenAI, sous les noms de llama.cpp (le total annoncé comprend la part en cache)."""
    cache = (usage.get("prompt_tokens_details") or {}).get("cached_tokens") or 0
    return {"prompt_n": max(0, (usage.get("prompt_tokens") or 0) - cache), "cache_n": cache,
            "predicted_n": usage.get("completion_tokens") or 0}


class Annulation:
    """Drapeau partagé : quand il est levé, la requête en cours est coupée."""

    def __init__(self):
        self._evt = threading.Event()

    def lever(self):
        self._evt.set()

    def baisser(self):
        self._evt.clear()

    @property
    def levee(self) -> bool:
        return self._evt.is_set()


_PLACES: dict[str, tuple[int, float]] = {}


def bref(url: str) -> httpx.Timeout:
    """Sur ce PC, un serveur en marche accepte tout de suite ; Windows, lui, insiste deux secondes sur un port fermé."""
    return httpx.Timeout(3.0, connect=0.5 if httpx.URL(url).host in ("127.0.0.1", "localhost", "::1") else 3.0)


def places(url: str) -> int:
    """Nombre de places de travail (slots) du serveur ; /props ne réveille pas le modèle. Relu au plus toutes les 60 s."""
    url = url.rstrip("/")
    n, quand = _PLACES.get(url, (0, 0.0))
    if not n or time.monotonic() - quand > 60:
        try:
            n = int(httpx.get(f"{url}/props", timeout=bref(url)).json().get("total_slots") or 0)
        except (httpx.HTTPError, ValueError, AttributeError):
            n = 0
        _PLACES[url] = (n, time.monotonic())
    return n


def place_annexe(url: str) -> int | None:
    """La dernière place est réservée aux appels annexes (description d'images, moteur CAO de Forge, consolidation,
    import, Forgeron…) : ils ne prennent plus la place d'un agent, dont la mémoire de travail (cache) serait effacée.
    Les agents ont les autres (Moteur.slot). None si le serveur n'a qu'une place (ou ne répond pas)."""
    n = places(url)
    return n - 1 if n >= 2 else None


class ClientLLM:
    reserve_possible = True          # un vrai llama-server : ses places se rangent dans des fichiers (reserve.py)

    def __init__(self, url: str, attendu: Callable[[], str] | None = None, delai: float = 600.0):
        """attendu : le nom du modèle choisi dans les réglages, tant que le serveur n'a pas dit lequel il sert."""
        self.url = url.rstrip("/")
        self._attendu = attendu or (lambda: "")
        self._lu: tuple[dict | None, float] = (None, 0.0)
        self._http = httpx.Client(timeout=httpx.Timeout(delai, connect=5.0))

    def fermer(self):
        self._http.close()

    # --- petites requêtes ---------------------------------------------------

    def sante(self) -> bool:
        try:
            r = self._http.get(f"{self.url}/health", timeout=bref(self.url))
            return r.status_code == 200 and r.json().get("status") == "ok"
        except (httpx.HTTPError, ValueError):
            return False

    def _post(self, chemin: str, corps: dict, delai: float | None = None) -> dict:
        try:
            r = self._http.post(f"{self.url}{chemin}", json=corps, **({"timeout": delai} if delai else {}))
        except httpx.TransportError as e:
            raise ServeurIndisponible(str(e)) from e
        if r.status_code == 503:
            raise ServeurIndisponible(r.text[:200])
        if r.status_code >= 400:
            raise ErreurModele(f"HTTP {r.status_code} sur {chemin} : {r.text[:300]}")
        return r.json()

    def compter(self, texte: str) -> int:
        return len(self._post("/tokenize", {"content": texte})["tokens"])

    def rendre(self, messages: list, outils: list | None, reglage: str) -> str:
        """Prompt exact tel que le modèle le verra (gabarit appliqué)."""
        corps = {"messages": messages, **self._gabarit(reglage)}
        if outils:
            corps["tools"] = outils
        return self._post("/apply-template", corps)["prompt"]

    # --- génération ---------------------------------------------------------

    def _corps(self, messages, outils, reglage, max_tokens, schema=None) -> dict:
        profil = self.profil
        if reglage not in profil.reglages:
            raise ValueError(f"réglage inconnu : {reglage}")
        if outils and schema:
            raise ValueError("outils et schéma JSON ne peuvent pas aller dans la même requête")
        corps = {"model": profil.alias, "messages": messages, "cache_prompt": True,
                 "max_tokens": max_tokens or profil.max_tokens[reglage], **profil.reglages[reglage]}
        if outils:
            corps["tools"] = outils
        if schema:
            corps["response_format"] = {"type": "json_schema",
                                        "json_schema": {"name": "reponse", "schema": schema}}
        return corps

    def endormi(self) -> bool:
        """llama-server s'endort après 15 min sans travail (modèle déchargé, carte rendue, cache perdu).
        /props ne le réveille pas, contrairement à /tokenize, /apply-template ou /slots."""
        try:
            return bool(self._http.get(f"{self.url}/props", timeout=bref(self.url)).json().get("is_sleeping"))
        except (httpx.HTTPError, ValueError):
            return False

    def nb_slots(self) -> int:
        try:
            return int(self._http.get(f"{self.url}/props", timeout=5.0).json().get("total_slots") or 4)
        except (httpx.HTTPError, ValueError):
            return 4

    def slot_annexe(self) -> int | None:
        return place_annexe(self.url)

    def _props(self) -> dict:
        """Le modèle en service et ce que sait faire son gabarit (relu au plus toutes les 30 s : il peut changer).
        Serveur muet : on garde ce qu'on savait, et on redemande à la requête suivante."""
        lu, quand = self._lu
        if lu is None or time.monotonic() - quand > 30:
            try:
                lu = dict(self._http.get(f"{self.url}/props", timeout=bref(self.url)).json())
                self._lu = (lu, time.monotonic())
            except (httpx.HTTPError, ValueError, TypeError):
                lu = lu or {}
        return lu

    # --- places rangées dans des fichiers (reserve.py) ------------------------

    def identite(self) -> str:
        """Le modèle et la version du moteur : un état rangé ne vaut que pour eux."""
        p = self._props()
        return f"{p.get('model_path') or self._attendu()}|{p.get('build_info') or ''}"

    def contexte_du_serveur(self) -> int:
        """Contexte du serveur, partagé entre toutes ses places (0 : inconnu)."""
        return int((self._props().get("default_generation_settings") or {}).get("n_ctx") or 0)

    def garder(self, slot: int, nom: str) -> None:
        self._post(f"/slots/{slot}?action=save", {"filename": nom})

    def reprendre(self, slot: int, nom: str) -> None:
        self._post(f"/slots/{slot}?action=restore", {"filename": nom})

    def vider(self, slot: int) -> None:
        self._post(f"/slots/{slot}?action=erase", {})

    def jetons_du_socle(self, messages: list, outils: list | None, reglage: str) -> list[int]:
        """Ce que toutes les conversations de cet agent ont en commun : la consigne système et les outils, tels que le
        modèle les voit. On compare deux conversations qui ne diffèrent que par leur premier mot."""
        tete = messages[:1] if messages and messages[0].get("role") == "system" else []
        a, b = (self._post("/tokenize", {"content": self.rendre([*tete, {"role": "user", "content": mot}], outils, reglage)})["tokens"]
                for mot in ("a", "7"))
        return a[:next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), 0)]

    def lire(self, jetons: list[int], slot: int | None, annulation: Annulation | None = None) -> dict:
        """Fait lire ces tokens au modèle sans rien générer ; coupé tout de suite si l'annulation est levée (ce qui est
        déjà lu reste dans la place)."""
        corps = {"prompt": jetons, "n_predict": 0, "cache_prompt": True, "stream": True}
        if slot is not None:
            corps["id_slot"] = slot
        timings = {}
        for ligne in self._flux("/completion", corps, annulation):
            if ligne.startswith("data: ") and ligne != "data: [DONE]":
                timings = json.loads(ligne[6:]).get("timings") or timings
        if annulation is not None and annulation.levee:
            raise Annule()
        return timings

    def oublier(self) -> None:
        """Un autre modèle vient d'être mis en service : tout est à relire."""
        self._lu = (None, 0.0)
        _PLACES.pop(self.url, None)

    @property
    def profil(self) -> profils.Profil:
        return profils.reconnaitre(self._props().get("model_path") or self._attendu())

    def _gabarit(self, reglage: str) -> dict:
        kw = self.profil.reglages[reglage].get("chat_template_kwargs")
        return {"chat_template_kwargs": kw} if kw else {}

    def compatible(self) -> bool:
        """Le modèle en service ne connaît pas les outils (Gemma 3…) : son gabarit refuse les messages d'outils et
        exige souvent que les rôles alternent. Guilde lui retranscrit alors la conversation (voir _discuter_transcrit)."""
        return (self._props().get("chat_template_caps") or {}).get("supports_tools") is False

    def discuter(self, messages: list, outils: list | None = None, reglage: str = "courant",
                 max_tokens: int | None = None, sur_texte: Callable[[str], None] | None = None,
                 annulation: Annulation | None = None, slot: int | None = None) -> Reponse:
        """Génère en streaming et reconstruit le message exactement comme le serveur l'a produit."""
        if self.compatible():
            return self._discuter_transcrit(messages, outils, reglage, max_tokens, sur_texte, annulation, slot)
        corps = self._corps(messages, outils, reglage, max_tokens)
        slot = self.slot_annexe() if slot is None else slot
        if slot is not None:
            corps["id_slot"] = slot
        corps["stream"] = True
        corps["stream_options"] = {"include_usage": True}
        debut = time.monotonic()
        contenu, pensee, appels = [], [], {}
        finish, timings = None, {}
        for ligne in self._flux("/v1/chat/completions", corps, annulation):
            if not ligne.startswith("data: ") or ligne == "data: [DONE]":
                continue
            d = json.loads(ligne[6:])
            timings = d.get("timings") or timings
            if not timings and (u := d.get("usage")):       # serveurs qui ne mesurent pas les durées
                timings = compte(u)
            for choix in d.get("choices") or []:
                delta = choix.get("delta") or {}
                if delta.get("content"):
                    contenu.append(delta["content"])
                    if sur_texte:
                        sur_texte(delta["content"])
                if delta.get("reasoning_content"):
                    pensee.append(delta["reasoning_content"])
                for tc in delta.get("tool_calls") or []:
                    a = appels.setdefault(tc.get("index", 0), {"id": "", "type": "function", "function": {"name": "", "arguments": ""}})
                    if tc.get("id"):
                        a["id"] = tc["id"]
                    f = tc.get("function") or {}
                    if f.get("name"):
                        a["function"]["name"] += f["name"]
                    if f.get("arguments"):
                        a["function"]["arguments"] += f["arguments"]
                if choix.get("finish_reason"):
                    finish = choix["finish_reason"]
        if annulation is not None and annulation.levee and finish is None:
            raise Annule()
        message = {"role": "assistant", "content": "".join(contenu)}
        if pensee:
            message["reasoning_content"] = "".join(pensee)
        if appels:
            message["tool_calls"] = [appels[i] for i in sorted(appels)]
        return Reponse(message, finish, timings, time.monotonic() - debut)

    def _flux(self, chemin: str, corps: dict, annulation: Annulation | None):
        """Les lignes de la réponse à mesure qu'elles arrivent ; coupée dès que l'annulation est levée."""
        fini, prises = threading.Event(), []

        def noter(evenement: str, infos: dict) -> None:
            if evenement == "connection.connect_tcp.complete":
                prises.append(infos["return_value"].get_extra_info("socket"))

        def veille() -> None:
            # Coupe même pendant une longue lecture du prompt : le serveur ne répond alors rien, pas même ses en-têtes, et
            # s'arrête dès que la connexion tombe. « shutdown » et non « close » : fermer une prise depuis un autre fil ne
            # réveille pas celui qui lit, qui attendrait la fin du délai (dix minutes) en bloquant toute l'équipe.
            while not fini.wait(0.1):
                if annulation.levee and prises:
                    try:
                        prises[0].shutdown(socket.SHUT_RDWR)
                    except OSError:
                        pass             # déjà fermée
                    return

        if annulation is not None and annulation.levee:
            raise Annule()
        try:
            # Une connexion pour cette lecture seule : la couper ne touche aucune autre requête.
            with httpx.Client(timeout=self._http.timeout) as http:
                if annulation is not None:
                    threading.Thread(target=veille, daemon=True, name="coupure").start()
                with http.stream("POST", f"{self.url}{chemin}", json=corps, extensions={"trace": noter}) as r:
                    if r.status_code == 503:
                        raise ServeurIndisponible(r.read().decode()[:200])
                    if r.status_code >= 400:
                        raise ErreurModele(f"HTTP {r.status_code} : {r.read().decode()[:300]}")
                    for ligne in r.iter_lines():
                        if annulation is not None and annulation.levee:
                            raise Annule()
                        yield ligne
        except (httpx.TransportError, httpx.StreamError) as e:
            if annulation is not None and annulation.levee:
                raise Annule() from e
            raise ServeurIndisponible(str(e)) from e
        finally:
            fini.set()

    def _discuter_transcrit(self, messages, outils, reglage, max_tokens, sur_texte, annulation, slot) -> Reponse:
        """Pour un modèle sans outils : la même conversation (fiche, mémoire, historique, résultats d'outils)
        retranscrite en un seul message, et une réponse structurée {texte, appels} — comme pour Claude.
        C'est toujours Guilde qui exécute les outils demandés, avec les mêmes garde-fous."""
        from .claude import CONSIGNE, SCHEMA, _outils, message_structure, transcrire
        if annulation is not None and annulation.levee:
            raise Annule()
        systeme, conversation = transcrire(messages, structure=bool(outils))
        msgs = [{"role": "system", "content": systeme + (CONSIGNE + _outils(outils) if outils else "")},
                {"role": "user", "content": conversation}]
        corps = self._corps(msgs, None, reglage, max_tokens, schema=SCHEMA if outils else None)
        corps.pop("chat_template_kwargs", None)          # réglages propres à un gabarit qui connaît les outils
        slot = self.slot_annexe() if slot is None else slot
        if slot is not None:
            corps["id_slot"] = slot
        debut = time.monotonic()
        d = self._post("/v1/chat/completions", corps)
        if annulation is not None and annulation.levee:
            raise Annule()
        choix = d["choices"][0]
        brut = choix["message"].get("content") or ""
        if outils:
            try:
                message = message_structure(json.loads(brut), "loc")
            except (json.JSONDecodeError, AttributeError):
                message = {"role": "assistant", "content": brut}
        else:
            message = {"role": "assistant", "content": brut}
        if sur_texte and message["content"]:
            sur_texte(message["content"])
        fin = "tool_calls" if message.get("tool_calls") else choix.get("finish_reason")
        return Reponse(message, fin, d.get("timings", {}), time.monotonic() - debut)

    @property
    def voit(self) -> bool:
        return bool((self._props().get("modalities") or {}).get("vision"))

    def decrire(self, image: str, consigne: str, max_tokens: int = 200, delai: float = 150.0) -> str:
        """Une image (data-URL) décrite par le modèle en service, sur la place des appels annexes."""
        corps = {"model": self.profil.alias, "max_tokens": max_tokens, "temperature": 0.1, "messages": [{"role": "user", "content": [
            {"type": "text", "text": consigne}, {"type": "image_url", "image_url": {"url": image}}]}]}
        if kw := self.profil.sans_reflexion:
            corps["chat_template_kwargs"] = kw
        if (annexe := self.slot_annexe()) is not None:
            corps["id_slot"] = annexe
        d = self._post("/v1/chat/completions", corps, delai)
        return (d["choices"][0]["message"].get("content") or "").strip()

    def decrire_texte(self, consigne: str, max_tokens: int = 4, delai: float = 60.0) -> str:
        """Une question courte au modèle en service, sur la place des appels annexes (avis du bureau)."""
        corps = {"model": self.profil.alias, "max_tokens": max_tokens, "temperature": 0.0,
                 "messages": [{"role": "user", "content": consigne}]}
        if kw := self.profil.sans_reflexion:
            corps["chat_template_kwargs"] = kw
        if (annexe := self.slot_annexe()) is not None:
            corps["id_slot"] = annexe
        d = self._post("/v1/chat/completions", corps, delai)
        return (d["choices"][0]["message"].get("content") or "").strip()

    def json(self, messages: list, schema: dict, reglage: str = "courant",
             max_tokens: int | None = None) -> tuple[dict, Reponse]:
        """Sortie structurée par json_schema (sans outils dans la même requête)."""
        debut = time.monotonic()
        corps = self._corps(messages, None, reglage, max_tokens, schema=schema)
        if (annexe := self.slot_annexe()) is not None:
            corps["id_slot"] = annexe            # sortie structurée : toujours un appel annexe (consolidation, import…)
        d = self._post("/v1/chat/completions", corps)
        choix = d["choices"][0]
        rep = Reponse(choix["message"], choix.get("finish_reason"), d.get("timings", {}),
                      time.monotonic() - debut)
        try:
            return json.loads(rep.message.get("content") or ""), rep
        except json.JSONDecodeError as e:
            raise ErreurModele(f"JSON invalide : {e}") from e

    def rechauffer(self, messages: list, outils: list | None, reglage: str, tranche: int,
                   annulation: Annulation | None = None, slot: int | None = None, deja: int = 0) -> dict:
        """Fait lire le contexte au serveur à l'avance, par morceaux, sans rien générer.

        Chaque morceau prolonge le précédent (le cache tient). Un travail plus prioritaire
        coupe la lecture tout de suite ; ce qui est lu reste dans la place.
        Le prompt est coupé juste avant l'ouverture de la réponse de l'assistant :
        la prochaine vraie requête commencera exactement par ces jetons.
        deja : tokens que la place contient déjà (repris de la réserve) ; la lecture repart de là. Une tranche plus courte
        ferait reculer la place, et ce modèle en partie récurrent relirait alors tout depuis le début (mesuré le 27
        décembre : un état de 10 084 tokens repris, puis relu en entier, 39 s).
        """
        if self.compatible():       # conversation retranscrite à chaque fois : rien à lire d'avance
            return {"jetons": 0, "lus": 0, "repris": 0, "ms": 0.0, "complet": True}
        prompt = self.rendre(messages, outils, reglage)
        ouverture = self.profil.ouverture
        coupe = prompt.rfind(ouverture) if ouverture else 0
        if coupe > 0:
            prompt = prompt[:coupe]
        jetons = self._post("/tokenize", {"content": prompt})["tokens"]
        bilan = {"jetons": len(jetons), "lus": 0, "repris": 0, "ms": 0.0, "complet": False}
        fin = min(max(deja, 0), len(jetons))
        while fin < len(jetons):
            if annulation is not None and annulation.levee:
                raise Annule()
            fin = min(len(jetons), fin + tranche)
            t = self.lire(jetons[:fin], slot, annulation)
            bilan["lus"] += t.get("prompt_n", 0)
            bilan["repris"] = max(bilan["repris"], t.get("cache_n", 0))
            bilan["ms"] += t.get("prompt_ms", 0.0)
        bilan["complet"] = True
        return bilan
