"""Le code d'une page tel qu'il s'affiche en français : chaque appel t("cle", "Texte") y est remplacé par son texte.

Les tests d'interface cherchent des morceaux de page exacts (« aria-label="Fermer" »). Ils gardent ces morceaux, quelle que soit la
façon dont le texte est traduit. Les appels avec des variables ({ n: … }) ne sont pas touchés.
"""

import json
import re

_APPEL = r'(?:t|trad)\("[a-z0-9_.]+", ("(?:[^"\\]|\\.)*")\)'


def en_francais(js: str) -> str:
    texte = lambda m: json.loads(m[1])
    js = re.sub(r"\$\{(?:esc\(" + _APPEL + r"\)|" + _APPEL + r")\}", lambda m: json.loads(m[1] or m[2]), js)   # dans un gabarit
    js = re.sub(r"' \+ esc\(" + _APPEL + r"\) \+ '", texte, js)                                              # entre deux morceaux '…'
    js = re.sub(r'" \+ esc\(' + _APPEL + r'\) \+ "', texte, js)
    return re.sub(_APPEL, lambda m: m[1], js)                                                                 # seul : "Texte"
