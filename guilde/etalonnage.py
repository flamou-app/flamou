"""Étalonnage éclair du moteur local : mesure réelle (tok/s, marge VRAM) et choix de -ncmoe.

N'arrête et ne modifie jamais un service système existant : quand un serveur répond déjà, une courte mesure en lecture
seule est envoyée ; sinon le réglage peut être sondé directement (ou simulé dans les tests).
"""

import math
import time
from typing import Callable

import httpx

from . import machine as pc

MARGE_VRAM_MIN_MIO = 500
COUCHES = 41                 # Qwen4 35B A3B : au-delà, tous les experts sont déjà sur le processeur
MIO = 1 << 20


def evenement(etat: str, avancement: float, ncmoe: int | None = None, tg: float | None = None,
              pp: float | None = None, vram_libre: int | None = None, resume_humain: str = "") -> dict:
    """Format d'événement SSE ia.etalonnage partagé avec l'interface."""
    return {
        "type": "ia.etalonnage",
        "etat": etat,
        "avancement": round(max(0.0, min(1.0, float(avancement))), 3),
        "ncmoe": int(ncmoe) if ncmoe is not None else None,
        "tg": round(float(tg), 2) if tg is not None else None,
        "pp": round(float(pp), 2) if pp is not None else None,
        "vram_libre": int(vram_libre) if vram_libre is not None else None,
        "resume_humain": resume_humain,
    }


def decrire_resultat(tg: float | None, vram_libre: int | None) -> str:
    """Phrase courte sans jargon pour l'écran principal."""
    mots = f"environ {round(tg * 0.75)} mots/s" if tg and tg > 0 else "vitesse vérifiée"
    if vram_libre is not None:
        return f"Tout est prêt : {mots} et {int(vram_libre)} Mio de marge vidéo."
    return f"Tout est prêt : {mots} sur ton PC."


def _vram_libre_mio(ia) -> int | None:
    m = pc.analyser(ia.dossier_modeles(), relire=True)
    carte = m.get("carte")
    if not carte or carte.get("vram_libre") is None:
        return None
    return int(carte["vram_libre"]) // MIO


def _sonde_serveur_actif(ia) -> Callable[[int | None, int], dict]:
    """Mesure rapide en lecture seule contre le serveur local déjà en marche."""
    url = ia.url_llm.rstrip("/")

    def mesurer(ncmoe: int | None, contexte: int) -> dict:
        with httpx.Client(timeout=httpx.Timeout(15.0, connect=2.0)) as client:
            if client.get(f"{url}/health").status_code != 200:
                raise RuntimeError("le moteur local ne répond pas encore")
            debut = time.monotonic()
            r = client.post(f"{url}/v1/chat/completions", json={
                "model": "local",
                "messages": [{"role": "user", "content": "Réponds uniquement par : Bonjour."}],
                "max_tokens": 24,
                "temperature": 0.0,
            })
            duree = max(0.05, time.monotonic() - debut)
            if r.status_code >= 400:
                raise RuntimeError(f"le moteur a répondu {r.status_code}")
            corps = r.json()
            timings = corps.get("timings") or {}
            tg = timings.get("predicted_per_second")
            pp = timings.get("prompt_per_second")
            if tg is None:
                tokens = int((corps.get("usage") or {}).get("completion_tokens") or 8)
                tg = tokens / duree
            return {"tg": float(tg), "pp": float(pp) if pp is not None else None, "vram_libre": _vram_libre_mio(ia)}

    return mesurer


def dernier_etat(ia) -> dict:
    """Dernier résultat d'étalonnage connu (ou état neutre)."""
    d = ia.base.lire_etat("moteur:dernier_etalonnage")
    if isinstance(d, dict):
        return d
    return {"ok": False, "etat": "aucun", "avancement": 0.0, "ncmoe": None, "tg": None, "pp": None,
            "vram_libre": None, "resume_humain": "Aucun étalonnage lancé pour l'instant."}


def etalonner(ia, emettre: Callable[[dict], None] = lambda evt: None,
              sonde: Callable[[int | None, int], dict] | None = None,
              cible_contexte: int | None = None, ident: str | None = None) -> dict:
    """Mesure les performances réelles et cale -ncmoe pour garder >= 500 Mio de VRAM libre."""
    conseil = ia.conseil()
    plan = conseil.get("plan_lancement") or {}
    modele_id = ident or (ia.voulu() or {}).get("id") or plan.get("modele_id") or "local"
    contexte = int(cible_contexte or plan.get("contexte") or 32768)
    ncmoe_depart = plan.get("ncmoe")
    if sonde is None:
        # Le moteur tourne : on mesure ses vrais réglages, jamais ceux d'un plan qui n'a pas été essayé.
        reel = {n: ia.moteur.option(n) for n in ("-ncmoe", "-c", "-ub")}
        ncmoe_depart = int(reel["-ncmoe"]) if reel["-ncmoe"] else None
        contexte = int(cible_contexte or reel["-c"] or contexte)
    candidats = [ncmoe_depart + i for i in range(4)] if ncmoe_depart is not None else [None]
    mesure = sonde if sonde is not None else _sonde_serveur_actif(ia)

    ia.base.ecrire_etat("moteur:etalonnage_en_cours", True)
    try:
        emettre(evenement("mesure", 0.1, ncmoe=candidats[0],
                          resume_humain="Je mesure la vitesse de ton PC…"))
        retenu: dict | None = None
        for idx, ncmoe in enumerate(candidats):
            av = 0.2 + 0.65 * (idx + 1) / len(candidats)
            emettre(evenement("mesure", av, ncmoe=ncmoe,
                              resume_humain="Je vérifie la marge mémoire de ta carte…"))
            res = mesure(ncmoe, contexte)
            tg = res.get("tg")
            pp = res.get("pp")
            vram_libre = res.get("vram_libre")
            retenu = {"ncmoe": ncmoe, "tg": tg, "pp": pp, "vram_libre": vram_libre}
            if vram_libre is None or int(vram_libre) >= MARGE_VRAM_MIN_MIO:
                break
            # Sans sonde externe, on n'essaie pas de relancer le serveur : le réglage corrigé servira au prochain démarrage.
            if sonde is None:
                if ncmoe is not None:
                    couche = max(200, (ia.voulu() or {}).get("octets", 0) // MIO // COUCHES)
                    retenu["ncmoe"] = min(COUCHES, ncmoe + math.ceil((MARGE_VRAM_MIN_MIO - int(vram_libre)) / couche))
                break
        if retenu is None:
            raise RuntimeError("aucune mesure obtenue")
        phrase = decrire_resultat(retenu["tg"], retenu["vram_libre"])
        calibrage = {
            "ncmoe": retenu["ncmoe"],
            **({"lot": int(reel["-ub"])} if sonde is None and reel["-ub"] else {}),
            "contexte": contexte,
            "ctk": plan.get("ctk") or "q8_0",
            "ctv": plan.get("ctv") or "q4_0",
            "vision": plan.get("vision") or "gpu",
            "veille_s": plan.get("veille_s") or 900,
            "tg": round(float(retenu["tg"]), 2) if retenu["tg"] is not None else None,
            "pp": round(float(retenu["pp"]), 2) if retenu["pp"] is not None else None,
            "vram_libre": int(retenu["vram_libre"]) if retenu["vram_libre"] is not None else None,
            "mesure_le": time.strftime("%Y-%m-%dT%H:%M:%S"),
        }
        ia.enregistrer_calibrage(modele_id, calibrage)
        evt = evenement("ok", 1.0, ncmoe=calibrage["ncmoe"], tg=calibrage["tg"], pp=calibrage["pp"],
                        vram_libre=calibrage["vram_libre"], resume_humain=phrase)
        resultat = {"ok": True, "ident": modele_id, "contexte": contexte, **evt}
        ia.base.ecrire_etat("moteur:dernier_etalonnage", resultat)
        emettre(evt)
        return resultat
    except Exception as e:  # noqa: BLE001 — l'étalonnage ne doit jamais casser le parcours
        phrase = "Impossible de mesurer le moteur pour l'instant ; tes réglages conseillés restent actifs."
        evt = evenement("erreur", 1.0, ncmoe=ncmoe_depart, resume_humain=phrase)
        resultat = {"ok": False, "ident": modele_id, "contexte": contexte, "erreur": str(e), **evt}
        ia.base.ecrire_etat("moteur:dernier_etalonnage", resultat)
        emettre(evt)
        return resultat
    finally:
        ia.base.ecrire_etat("moteur:etalonnage_en_cours", False)
