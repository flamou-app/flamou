# Solidité : secours, rapport de panne, compétences relues

## Modèle de secours

Profil › Intelligence › « Si l'IA de ce PC tombe en panne ». Sans choix, tes messages attendent le retour du modèle.

- **Un autre modèle de ce PC** : un bouton le lance. Avec « sans me demander », il démarre seul, mais uniquement si le moteur de Flamou est en panne : un modèle que tu as arrêté reste arrêté.
- **Une IA en ligne** (clé d'API ou abonnement Claude) : un bouton la propose dans chaque conversation. Ton accord vaut pour cette conversation, et tombe dès que l'IA du PC répond de nouveau.
- **« Sans me demander » avec une IA en ligne** : accepté une fois pour toutes, après confirmation. Une conversation où tu as choisi l'IA de ce PC demande quand même.

Le plafond par jour et le budget s'appliquent. Un message dans la conversation dit qui a pris le relais. Le mode « Auto », qui passe à Claude, garde son fonctionnement.

Une IA en ligne débordée ou injoignable a droit à un second essai après deux secondes, jamais après une limite d'usage.

## Rapport de panne

Profil › Rapport de panne. Il est écrit à la demande, s'affiche en entier et peut être corrigé avant d'être copié. Flamou ne l'envoie nulle part.

Il contient la version, le PC, l'état de l'IA, les travaux ratés, les dernières erreurs du programme et la fin du journal du modèle. Il ne lit ni les conversations, ni la mémoire, ni le trousseau. Sont retirés : clés, jetons, mots de passe, adresses mail et IP, paramètres des liens, numéros de téléphone, de carte, de compte et de sécurité sociale, dossier personnel, nom du compte, du PC et de l'utilisateur.

Limite : un message d'erreur peut citer un bout de texte que ces règles ne reconnaissent pas. Relis avant de partager.

## Compétences écrites (SKILL.md)

Profil › Compétences › « Ajouter depuis un fichier ou un lien ». Colle le texte, choisis un fichier, ou donne un lien GitHub vers un dépôt, un dossier ou un SKILL.md.

1. Flamou montre le texte entier et signale les passages à regarder : ignorer des règles, agir sans prévenir, clés et mots de passe, commandes, téléchargements, commentaires cachés, caractères invisibles (retirés).
2. Tu choisis son nom et tu l'ajoutes. Un passage dangereux demande une case de plus.
3. Un agent la suit quand tu écris `/nom ta demande`, ou quand elle sert à son travail.

Seul le texte est gardé : les programmes livrés avec ne sont ni téléchargés, ni lancés. Quand un agent lit une compétence écrite, sa conversation est marquée comme contenant du contenu externe : ses actions sensibles attendent ton accord, même celles que tu as mises en « toujours autoriser ».

Limite : le contrôle reconnaît des formes connues, pas toutes les ruses. La relecture reste la vraie protection.

## Dans le code

`guilde/secours.py`, `guilde/rapport.py`, `guilde/competence_texte.py`, `guilde/web/statique/solidite.js`. Routes : `POST /api/ia/secours`, `POST /api/fils/{fil}/secours`, `GET /api/rapport`, `POST /api/competence-ecrite/relire` et `/ajouter`.

Les idées viennent de [Roamies](https://github.com/KenKaiii/Roamies) ; une partie des formes de clés du rapport en est adaptée (AGPL-3.0).
