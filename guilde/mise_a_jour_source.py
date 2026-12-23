"""D'où viennent les mises à jour, et qui a le droit de les signer. Rien ici ne se change par un réglage, une variable ou un fichier.

Les deux clés publiques suffisent chacune : la principale signe chaque version ; celle de secours ne sert que si la principale est
perdue ou volée (publication/MISE-EN-LIGNE.md). Les clés privées ne sont ni ici, ni sur GitHub.

Un paquet d'essai (construction/essai_mise_a_jour.py) remplace ce fichier entier. construire.py refuse alors de lui donner le nom d'un vrai paquet.
"""

ESSAI = False
SCHEMA = "https"
# La liste des versions : elle contient aussi les préversions, que l'adresse « latest » de GitHub ignore. Les brouillons n'y sont pas.
LISTE = "https://api.github.com/repos/flamou-app/flamou/releases?per_page=30"
FICHIERS = "https://github.com/flamou-app/flamou/releases/download"      # /<étiquette>/<nom du fichier>
PAGE = "https://github.com/flamou-app/flamou/releases"                   # montrée à la personne quand il faut le faire à la main
HOTES = ("api.github.com", "github.com", "release-assets.githubusercontent.com", "objects.githubusercontent.com")

CLES = (
    "afiBK0DJzo7SgkTMcHpBmzwYMD88YuJ1lEcjTWfRAhU=",
    "nK3/7qDhoaf97TUgv8IbEJuobQJyvy8N/iiKSqDa53k=",
)
