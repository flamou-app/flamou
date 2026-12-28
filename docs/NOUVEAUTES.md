# Écrire une annonce

La page **Profil › Nouveautés** montre les nouveautés et les astuces. Les annonces sont livrées avec Flamou : elles arrivent
chez les utilisateurs avec la mise à jour, et rien n'est demandé à Internet.

1. Ouvre `guilde/annonces/annonces.yaml` et ajoute l'annonce **en haut** de la liste, en français et en anglais.
2. Recharge Flamou : l'annonce s'affiche tout de suite chez toi, comme chez les utilisateurs.
3. Publie la version. À l'ouverture suivante, chacun voit une carte, puis une pastille tant qu'il n'a pas ouvert la page.

| Champ | Contenu |
|---|---|
| `id` | Un nom unique, en minuscules avec des tirets. Ne le change plus après publication : l'annonce redeviendrait « non lue » |
| `date` | `2026-12-27` |
| `genre` | `nouveaute` ou `astuce` |
| `titre`, `texte` | `{fr: "…", en: "…"}` |
| `touches` | Facultatif : un raccourci à montrer, `Ctrl+Alt+F` |
| `lien`, `bouton` | Facultatif : une page de Flamou (`#/rappels`) ou un site (`https://…`), et le texte du bouton |

La carte n'apparaît qu'une fois par annonce ; plusieurs annonces partagent la même carte. Une installation neuve n'a ni carte ni
pastille. Lu sur un appareil, c'est lu partout. Une annonce mal écrite n'est pas affichée ; `pytest tests/test_nouveautes.py` dit
ce qu'il faut corriger.
