"""Le second avis pour le téléphone : celui du bureau (bureau_garde.py), plus ce qui est propre à Android.

Bloqué : écrire dans un champ mot de passe (c'est l'utilisateur qui le tape). Carte : tout ce que le bureau confirme
déjà (envoyer, payer, supprimer, publier…), plus installer, désinstaller, autoriser une permission, réinitialiser, et
toute action dans un écran système d'Android (installation d'une application, permissions, sécurité de HyperOS).
"""
import re

from .bureau_garde import BACKS_OUT, BLOQUER, CONFIRMER, PERMIS, avis as avis_bureau

# Écrans où Android demande une permission ou installe une application (AOSP, Google, surcouche MIUI / HyperOS).
SYSTEME = frozenset({"com.android.packageinstaller", "com.google.android.packageinstaller",
                     "com.android.permissioncontroller", "com.google.android.permissioncontroller",
                     "com.miui.securitycenter", "com.lbe.security.miui", "com.miui.packageinstaller"})
ANDROID = re.compile(r"\b(install\w*|d[ée]sinstall\w*|autoris\w*|allow\w*|accorder|accordez|grant\w*|permissions?|"
                     r"r[ée]initialis\w*|reset|factory|abonne\w*|subscribe\w*|acheter|achat|commander|envoyer|"
                     r"supprimer|publier|payer|paiement)\b", re.I)
SANS_RISQUE = ("retour", "accueil", "recents", "attendre", "reveiller", "glisser")
MDP = "champ mot de passe : c'est l'utilisateur qui le tape lui-même sur le téléphone (saisie de l'utilisateur requise)"


def avis(action: str, role: str, nom: str, *, texte: str = "", paquet: str = "", contexte: str = "") -> tuple[str, str]:
    """(permis | confirmer | bloquer, pourquoi) pour une action sur le téléphone. role : « password text » pour un
    champ mot de passe, « entry » pour un champ, « push button » pour ce qui s'appuie ; paquet : l'application à
    l'écran (pour ouvrir : celle qu'on ouvre) ; contexte : le titre et le message d'une boîte de dialogue ouverte."""
    if action in SANS_RISQUE:
        return PERMIS, ""
    if role == "password text":
        if action == "ecrire":
            return BLOQUER, MDP
        role = "entry"
    if paquet in SYSTEME or (action == "ouvrir" and "install" in paquet.lower()):
        return CONFIRMER, "écran système d'Android (permission, installation, sécurité) : l'utilisateur décide"
    if action == "ouvrir" or (action == "appuyer" and role == "entry"):
        return PERMIS, ""                       # toucher un champ (même mot de passe, pour que l'utilisateur tape)
    if action == "appuyer" and ANDROID.search(nom):
        return CONFIRMER, f"« {nom[:60]} »"
    if action == "appuyer" and ANDROID.search(contexte) and not BACKS_OUT.match(nom.strip()):
        return CONFIRMER, f"« {nom[:40]} » dans « {contexte[:80]} »"
    return avis_bureau(action, role, nom, texte=texte, contexte=contexte)
