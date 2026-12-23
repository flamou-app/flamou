"""La marque « contenu externe » : elle suit un mail, une page ou une pièce jointe partout où son texte va.

Un texte venu de l'extérieur peut contenir des ordres écrits par un inconnu. Tant qu'il est dans une conversation, les
commandes de l'agent attendent l'accord de l'utilisateur. Chaque message du contexte porte donc sa propre marque :
- BRUT : du contenu externe est entré ici (résultat d'un outil, pièce jointe, message d'un collègue qui en a lu) ;
- DERIVE : l'agent a écrit ce message d'après ce contenu (dans le tour qui l'a lu, ou en le recopiant plus tard) ;
- 0 : rien d'externe.
Une conversation est marquée si un message de son contexte actuel l'est. Le résumé d'un contexte qui contenait du
contenu brut est marqué ; au résumé suivant, si rien de neuf n'est entré et que le texte ne recopie plus rien de ce
contenu, la marque s'en va avec lui (reprend). Rien ici ne dépend de ce que le modèle dit avoir fait.

Limite connue : une instruction reformulée avec d'autres mots, encore présente après deux résumés, n'est plus reconnue.
"""

import hashlib
import json
import re
import unicodedata

BRUT, DERIVE = 2, 1
BALISE = "<donnees_externes"
_BLOC = re.compile(r"<donnees_externes[^>]*>\n?(.*?)\n?</donnees_externes>", re.S)
_SIGNE = re.compile(r"[/@\\=|$~&%+*#_.\d]")
SUITE = 5              # mots de suite en commun : c'est une recopie
MOT_LONG = 12          # adresse, chemin, commande : un seul en commun suffit
TEXTES_GARDES = 300    # contenus externes comparés, par fil (les plus récents)


def _textes(x) -> list[str]:
    """Tous les textes d'un objet JSON (les clés ne comptent pas)."""
    if isinstance(x, str):
        return [x]
    if isinstance(x, dict):
        return [t for v in x.values() for t in _textes(v)]
    if isinstance(x, list):
        return [t for v in x for t in _textes(v)]
    return []


def texte_clair(t: str) -> str:
    """Un résultat d'outil est du JSON : ses textes, sans l'échappement."""
    if t.lstrip()[:1] in ("{", "["):
        try:
            return "\n".join(_textes(json.loads(t)))
        except ValueError:
            pass
    return t


def extrait(t: str) -> str:
    """La partie venue de l'extérieur : les blocs <donnees_externes>, ou tout le texte s'il n'y en a pas."""
    t = texte_clair(t)
    blocs = _BLOC.findall(t)
    return "\n".join(texte_clair(b) for b in blocs) if blocs else t


def texte_message(m: dict) -> str:
    """Ce qu'un message de l'agent écrit : sa réponse et les arguments de ses appels d'outils."""
    return "\n".join([str(m.get("content") or "")]
                     + [texte_clair(a["function"].get("arguments") or "") for a in m.get("tool_calls") or []])


def empreintes(t: str) -> set:
    """Ce qui permet de reconnaître une recopie : suites de mots, et mots longs d'adresse ou de commande."""
    t = unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode().lower()
    mots = re.findall(r"\w+", t)
    out = {" ".join(mots[i:i + SUITE]) for i in range(len(mots) - SUITE + 1)}
    for brut in re.findall(rf"\S{{{MOT_LONG},}}", t):
        mot = brut.strip(".,;:!?()[]{}\"'`<>")
        if len(mot) >= MOT_LONG and _SIGNE.search(mot):
            out.add("=" + mot)
    return out


class Marques:
    """Les contenus externes entrés dans chaque fil, et ce qui les recopie."""

    def __init__(self, base):
        self.base = base
        self._vues: dict[str, tuple[int, int, set]] = {}

    def noter(self, agent: str, fil: str, texte: str) -> None:
        texte = extrait(texte)[:60_000].strip()
        if texte:
            h = hashlib.sha256(texte.encode()).hexdigest()
            self.base.noter_externe(agent, fil, h, texte)

    def _connues(self, fil: str) -> set:
        etat = self.base.un("SELECT COUNT(*) AS n, COALESCE(MAX(id), 0) AS m FROM contenus_externes WHERE fil=?", (fil,))
        vue = self._vues.get(fil)
        if vue is None or vue[:2] != (etat["n"], etat["m"]):
            connues = set()
            for r in self.base.tous("SELECT texte FROM contenus_externes WHERE fil=? ORDER BY id DESC LIMIT ?",
                                    (fil, TEXTES_GARDES)):
                connues |= empreintes(r["texte"])
            if len(self._vues) > 32:
                self._vues.clear()
            vue = self._vues[fil] = (etat["n"], etat["m"], connues)
        return vue[2]

    def reprend(self, fil: str, texte: str) -> bool:
        """Ce texte recopie-t-il un contenu externe entré dans ce fil ?"""
        connues = self._connues(fil)
        return bool(connues) and not connues.isdisjoint(empreintes(texte))

    def nettoyer(self, fil: str) -> None:
        """Plus rien d'externe dans ce fil, pour aucun agent : les textes gardés pour comparer partent aussi."""
        if not self.base.fil_externe(fil):
            self.base.x("DELETE FROM contenus_externes WHERE fil=?", (fil,))
