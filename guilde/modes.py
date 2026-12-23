"""Le modèle local en service, partagé par toute l'équipe : ce qu'il est, et comment en changer sans rien casser.

Un modèle lancé par un script de l'utilisateur (script_principal, dans ia.yaml) peut avoir deux modes :
- normal : vision (projecteur d'image sur la carte) ;
- grand  : contexte de plus de 100 000 tokens, sans vision (les images passent par le petit modèle de secours).
Cette bascule passe toujours par le script, jamais par systemctl seul : il arrête l'autre service et attend la fin du
processus avant de démarrer.

Changer de mode ou de modèle coupe le modèle et vide son cache : jamais pendant qu'un agent écrit, et l'orchestrateur ne
lance rien tant que ça dure. Le mode se lit dans GET /props (ne réveille pas le modèle).
"""

import subprocess
import threading
import time
from pathlib import Path
from typing import Callable

import httpx

from . import systeme
from .llm import bref

MODES = ("normal", "grand")


class ModeLocal:
    def __init__(self, cfg, base, script: Path | Callable[[], Path | None] | None = None, lancer: Callable = systeme.courir):
        self.cfg = cfg
        self.base = base
        self._script = script              # chemin, ou fonction qui le lit dans les réglages (ia.yaml)
        self._lancer = lancer
        self.source: Callable[[], object | None] = lambda: None    # une autre IA sert à la place de notre moteur (ia.py)
        self._props: tuple[dict | None, float] = (None, 0.0)
        self._verrou = threading.Lock()
        self.bascule: str | None = None      # mode visé pendant une bascule
        self.dernier: dict | None = None     # résultat de la dernière bascule (affiché par l'interface)
        self.sur_fin: Callable[[bool, str, str], None] | None = None

    @property
    def script(self) -> Path | None:
        return self._script() if callable(self._script) else self._script

    @script.setter
    def script(self, chemin: Path | None) -> None:
        self._script = chemin

    def etat(self, cache: float = 10.0) -> dict:
        """{mode: normal|grand|inconnu, n_ctx, vision, bascule} ; /props relu au plus toutes les 10 s."""
        if (autre := self.source()) is not None:
            n = getattr(autre, "contexte", 0) or None
            self.cfg.grand_contexte, self.cfg.contexte_local = False, n
            return {"mode": "autre", "n_ctx": n, "vision": autre.voit, "bascule": self.bascule, "fichier": None, "dernier": self.dernier}
        props, quand = self._props
        if self.bascule is None and (props is None or time.monotonic() - quand > cache):
            try:
                r = httpx.get(f"{self.cfg.url_llm}/props", timeout=bref(self.cfg.url_llm))
                props = r.json() if r.status_code == 200 else {}
            except (httpx.HTTPError, ValueError):
                props = {}
            self._props = (props, time.monotonic())
        props = props or {}
        n_ctx = (props.get("default_generation_settings") or {}).get("n_ctx") or props.get("n_ctx")
        mode = "inconnu" if not n_ctx else "grand" if n_ctx > 100_000 else "normal"
        if mode != "inconnu":
            self.cfg.grand_contexte, self.cfg.contexte_local = mode == "grand", int(n_ctx)
        return {"mode": mode, "n_ctx": n_ctx, "vision": bool((props.get("modalities") or {}).get("vision")),
                "bascule": self.bascule, "fichier": props.get("model_path"), "dernier": self.dernier}

    def basculer(self, mode: str, orch=None, qui: str = "utilisateur", action: Callable | None = None) -> None:
        """Lance la bascule en arrière-plan (~7 s, plus le chargement). Refusée si un agent écrit.
        action : une autre bascule à faire avec les mêmes garde-fous (changer de modèle local, voir guilde/ia.py),
        qui rend (réussi, message) ; mode vaut alors « modele:<id> »."""
        if action is None and mode not in MODES:
            raise ValueError(f"mode inconnu : {mode} (normal ou grand)")
        if action is None and (self.script is None or not self.script.exists()):
            raise ValueError(f"script de bascule introuvable : {self.script or 'aucun réglé (script_principal dans ia.yaml)'}")
        if not self._verrou.acquire(blocking=False):
            raise ValueError("le modèle local est déjà en train de changer")
        self.bascule = mode          # dès maintenant, l'orchestrateur ne lance plus rien
        fin = time.monotonic() + 3
        def occupe() -> bool:
            # Seule la voie locale compte : la voie externe (IA externe) ne touche pas la carte graphique.
            if orch is not None and (orch._en_cours_loc is not None or orch._appoint.en_cours is not None):
                return True
            return any(orch is None or not orch.externe(r) for r in self.base.tous("SELECT * FROM file WHERE etat='en_cours'"))
        while occupe():
            if time.monotonic() > fin:
                self.bascule = None
                self._verrou.release()
                raise ValueError("un agent est en train d'écrire : réessaie quand il a fini")
            time.sleep(0.2)
        threading.Thread(target=self._executer, args=(mode, orch, qui, action), name="bascule-modele", daemon=True).start()

    def _executer(self, mode: str, orch, qui: str, action: Callable | None = None) -> None:
        ok, message = False, ""
        try:
            if action is not None:
                ok, message = action()
            else:
                r = self._lancer([str(self.script), mode], capture_output=True, text=True, timeout=240)
                ok = r.returncode == 0
                message = (r.stdout if ok else r.stderr or r.stdout or "").strip()[-300:]
        except (OSError, ValueError, subprocess.TimeoutExpired) as e:
            message = str(e)
        finally:
            self._props = (None, 0.0)
            if orch is not None:          # le modèle a redémarré : plus aucune conversation n'est chaude
                orch.chauds.clear()
                orch.moteur.oublier_slots()
                if oublier := getattr(orch.llm, "oublier", None):
                    oublier()
            self.bascule = None
            self._verrou.release()
        self.dernier = {"mode": mode, "ok": ok, "message": message}
        self.base.auditer(qui, "", "modele_local" if action else "mode_local", "{}", f"{mode} : {'fait' if ok else 'échec'} {message}"[:500])
        if orch is not None:
            orch.relance.set()
        if self.sur_fin:
            self.sur_fin(ok, mode, message)
