"""Données d'une ancienne version, écrites par son propre code (PYTHONPATH = cette version)."""
import os, sys, json, shutil
os.environ["GUILDE_TROUSSEAU"]="memoire"; os.environ["GUILDE_CONFIG_APPS"]="/nonexistent-guilde"
from pathlib import Path
v,d=Path(sys.argv[1]),Path(sys.argv[2]); sys.path.insert(0,str(v/"tests"))
import guilde; assert str(v.resolve()) in guilde.__file__, guilde.__file__
from conftest import FauxLLM, appel
from guilde.config import Config; from guilde.app import ouvrir, initialiser
shutil.rmtree(d, ignore_errors=True)
g=ouvrir(Config(donnees=d), llm=FauxLLM())
for m in ("majordome","chef-de-projet","specialiste-3d"): initialiser(g,m)
def vider():
    o=g.orchestrateur(); o.demarrer()
    import time
    for _ in range(200):
        if not g.base.un("SELECT 1 FROM file WHERE etat IN ('attente','en_cours') AND type IN ('message','tour')"): break
        time.sleep(.05)
    o.arreter()
for t in ("Retiens que j'aime le thé vert","Bonjour, où en est-on ?","Décide on garde le PETG"):
    g.equipe.publier("prive:majordome","utilisateur",t); vider()
try: f=g.fils.creer_salon("atelier",["chef","specialiste"]).id
except Exception as e: print("salon:",e); f=None
if f: g.equipe.publier(f,"utilisateur","Bonjour à tous"); vider()
n=g.equipe.creer_tache("Étagère","Dessine une étagère","specialiste","utilisateur","prive:specialiste")
g.souvenirs.ajouter("moi","fait","Il habite à Lyon","utilisateur")
g.base.evenement("moi","utilisateur","profil corrigé")
g.validations.demander("majordome","prive:majordome","supprimer_fichier",'{"chemin":"a.txt"}',"supprimer a.txt")
g.depot.enregistrer("essai"); g.fermer(); print("ok",guilde.__file__)
