# Réponses visuelles

Un agent peut dessiner dans sa réponse : graphique, schéma, frise ou quiz. Il l'écrit en texte simple, dans un bloc de son message, et
l'interface le dessine. Aucun outil à appeler : cela marche avec tous les modèles, même petits, et le message reste lisible partout.

| Bloc | Contenu |
|---|---|
| ` ```graphique ` | `type:` barres, empilées, courbe ou secteurs ; `titre:`, `unité:` ; puis un tableau, une colonne par série |
| ` ```schema ` | Une flèche par ligne : `Demande -> Vérifier : si besoin`. Un texte qui finit par « ? » devient une décision. `sens: droite` sur PC |
| ` ```frise ` | Une date par ligne : `1969 : premier pas sur la Lune` |
| ` ```quiz ` | `?` la question, `-` un choix, `+` le bon, `>` l'explication |

Les flèches et parts de Mermaid (`graph`, `flowchart`, `pie`, `timeline`) sont comprises aussi : beaucoup de modèles les écrivent d'eux-mêmes.

## Comment c'est fait

- `guilde/visuels.py` : le mode d'emploi donné aux agents dans leurs règles, et la version « en mots » pour la voix.
- `guilde/web/statique/visuels.js` : lit le bloc, place et dessine (SVG et HTML), sans bibliothèque.
- Bloc pas fini : « Dessine… ». Bloc illisible : montré tel quel, comme du code.
- Aperçus, avis, barre rapide et lecture à voix haute disent « Graphique : titre », jamais les réponses d'un quiz.
- Six couleurs au plus, dans un ordre fixe vérifié pour les daltoniens sur nos fonds. Chaque graphique a ses chiffres en tableau.
- Bonnes réponses oubliées par l'agent : le modèle les retrouve avant la publication (visuels.completer_quiz), ou à l'affichage pour un quiz déjà
  écrit. Un quiz incomplet ne se joue pas.
- Le score d'un quiz reste sur l'appareil (60 quiz au plus). « Me les faire expliquer » écrit la demande dans la saisie ; elle ne part pas seule.

## Sécurité

Le texte d'un agent, ou d'une page qu'il cite, est une donnée : tout est échappé avant d'être dessiné. Un bloc ne peut contenir ni HTML, ni lien,
ni code exécuté. Tailles bornées : 60 lignes, 6 séries, 30 cases, 20 questions.

L'idée de répondre par un dessin ou un quiz vient de [Roamies](https://github.com/KenKaiii/Roamies) (AGPL-3.0) ; aucun code repris.
