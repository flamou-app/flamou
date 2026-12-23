"""Processus lancé par le test long puis tué net (kill -9) en pleine génération.

Usage : python tour_a_couper.py "<message de l'utilisateur>"  (données et réglages par variables GUILDE_*)
"""

import sys

from guilde.app import ouvrir

g = ouvrir()
orch = g.orchestrateur()
orch.demarrer()
t = orch.soumettre("message", "majordome", {"texte": sys.argv[1]})
print(f"TACHE {t}", flush=True)
orch.attendre(t)
