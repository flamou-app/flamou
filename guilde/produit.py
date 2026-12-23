"""Le nom montré à l'utilisateur et aux agents. Le changer ici le change partout (interface comprise) ; l'extension Chrome
a le sien dans extension/manifest.json, un test vérifie qu'ils sont d'accord.

Ce qui ne suit pas, exprès (le renommer casserait les installations en service) : le paquet, la commande et le service
(guilde), les variables GUILDE_…, l'en-tête X-Guilde, les dossiers, les branches guilde/…, la signature « (Guilde) » des PR, et le repère « [Guilde] » en tête des messages de la plateforme : les conversations enregistrées le contiennent.
"""

PRODUIT = "Flamou"

# La licence (texte complet : LICENSE) et les titulaires des droits, repris par les paquets.
LICENCE = "AGPL-3.0-only"
AUTEURS = "les auteurs de Flamou"

# L'adresse du code source, montrée dans Profil › Code source et licence à toute personne qui se sert de Flamou, même par le
# réseau : l'AGPL le demande (article 13). Vide tant que rien n'est en ligne : Profil le dit. Si tu modifies Flamou et que
# d'autres s'en servent, mets ici l'adresse de TON code.
CODE_SOURCE = "https://github.com/flamou-app/flamou"
