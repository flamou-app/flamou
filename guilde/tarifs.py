"""Ce que coûte une réponse d'une IA par clé d'API : une estimation, pour tenir un budget. La facture du fournisseur fait foi.

Prix publics en dollars par million de tokens (entrée, entrée déjà en cache, sortie), relevés le 13 décembre 2026 sur les
pages des fournisseurs : docs.claude.com (About Claude › Pricing), developers.openai.com (Pricing), ai.google.dev (Gemini API
pricing), docs.x.ai (Models), docs.mistral.ai (fiche de chaque modèle). Quand un prix doit monter bientôt ou dépend du cas,
c'est le plus haut qui est écrit : mieux vaut surestimer. Les prix des très longs textes (plus de 200 000 tokens) ne
servent pas : un agent n'en lit jamais autant.

Un modèle absent d'ici n'a pas de prix : l'utilisateur peut donner le sien, sinon seul le plafond de réponses le limite.
"""

import re

RELEVE = "13 décembre 2026"

# Dans l'ordre : le premier motif trouvé dans le nom du modèle gagne.
PRIX = {
    "claude": [
        (r"(fable|mythos)-5-2", 8, 0.20, 40), (r"(fable|mythos)-5", 10, 1, 50), (r"opus-5-5", 4, 0.20, 20),
        (r"opus-(5|4-[5-8])(?!\d)", 5, 0.50, 25), (r"opus-4", 15, 1.50, 75), (r"sonnet-5", 2, 0.20, 10), (r"sonnet-4", 3, 0.30, 15),
        (r"haiku-5-5", 0.50, 0.05, 2.50), (r"haiku-4-5", 1, 0.10, 5)],
    "chatgpt": [
        (r"gpt-6\.[23]-astra", 8, 0.40, 40), (r"gpt-6-astra", 10, 1, 50), (r"gpt-6\.[12]-sol", 2, 0.10, 10), (r"gpt-6-sol", 2, 0.20, 10),
        (r"gpt-6\.1-terra", 1, 0.05, 5), (r"gpt-6-luna", 0.10, 0.01, 0.50), (r"gpt-5\.6-sol", 5, 0.50, 30), (r"gpt-5\.6-terra", 2, 0.20, 12),
        (r"gpt-5\.6-luna", 0.20, 0.02, 1.20), (r"gpt-5\.[45]-pro", 30, 30, 180), (r"gpt-5\.5(?!-)", 5, 0.50, 30), (r"gpt-5\.4-mini", 0.75, 0.075, 4.50),
        (r"gpt-5\.4-nano", 0.20, 0.02, 1.25), (r"gpt-5\.4(?!-)", 2.50, 0.25, 15), (r"gpt-5\.2-pro", 21, 21, 168), (r"gpt-5\.2", 1.75, 0.175, 14),
        (r"gpt-5\.1", 1.25, 0.125, 10), (r"gpt-4\.1-mini", 0.40, 0.10, 1.60), (r"gpt-4\.1(?!-)", 2, 0.50, 8), (r"gpt-4o-mini", 0.15, 0.075, 0.60),
        (r"gpt-4o", 2.50, 1.25, 10)],
    "gemini": [
        (r"gemini-4-(carbon|argon)", 4, 0.20, 20), (r"gemini-4-neon", 3, 0.15, 15), (r"gemini-4-hydrogen", 1.50, 0.075, 7.50),
        (r"gemini-3\.[68]-flash(?!-)", 1.50, 0.15, 7.50), (r"gemini-3\.5-flash-lite", 0.30, 0.03, 2.50), (r"gemini-3\.1-flash-lite", 0.25, 0.025, 1.50),
        (r"gemini-3\.1-pro", 2, 0.20, 12), (r"gemini-3-flash", 0.50, 0.05, 3), (r"gemini-2\.5-flash-lite", 0.10, 0.01, 0.40)],
    "grok": [(r"grok-4\.[5-7]", 2, 0.50, 6), (r"grok-4\.(3|20)", 1.25, 0.20, 2.50)],
    "mistral": [
        (r"mistral-large", 0.70, 0.07, 2.10), (r"mistral-small-(latest|2603)", 0.15, 0.15, 0.60), (r"ministral-14b", 0.20, 0.20, 0.20),
        (r"ministral-8b", 0.15, 0.15, 0.15), (r"ministral-3b", 0.10, 0.10, 0.10)],
}

# Le modèle choisi d'office quand une clé arrive : bon pour des agents, sans être le plus cher.
CONSEILLES = {"claude": r"sonnet-5-5|sonnet", "chatgpt": r"gpt-6\.2-sol|-sol", "gemini": r"gemini-3\.8-flash$|-flash$",
              "grok": r"^grok-4\.7$|^grok-4", "mistral": r"mistral-large-latest|mistral-large"}


def prix(fournisseur: str, modele: str) -> tuple[float, float, float] | None:
    return next(((e, c, s) for motif, e, c, s in PRIX.get(fournisseur, []) if re.search(motif, modele)), None)


def conseille(fournisseur: str, modeles: list[str]) -> str:
    for motif in CONSEILLES.get(fournisseur, "").split("|"):
        if motif and (bons := [m for m in modeles if re.search(motif, m)]):
            return min(bons, key=len)               # l'alias court plutôt que la version datée
    return modeles[-1] if modeles else ""


def cout(prix_: tuple[float, float, float], compteurs: dict) -> float:
    """En dollars, d'après les compteurs d'une réponse (prompt_n : lus, hors cache ; cache_n ; predicted_n)."""
    e, c, s = prix_
    return ((compteurs.get("prompt_n") or 0) * e + (compteurs.get("cache_n") or 0) * c + (compteurs.get("predicted_n") or 0) * s) / 1e6


def dollars(x: float) -> str:
    return f"{x:.2f} $".replace(".", ",") if x >= 0.01 or not x else "moins de 0,01 $"
