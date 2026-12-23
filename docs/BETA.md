# Essayer la bêta de Flamou

Merci de ton aide. Compte une demi-heure, sans le téléchargement de l'IA. Tu n'as besoin d'aucune connaissance en informatique : si quelque
chose n'est pas clair, c'est un défaut de Flamou, et c'est justement ce qu'on cherche.

**Avant de commencer.** C'est une version d'essai : ne lui confie rien d'irremplaçable, et garde ton vrai travail ailleurs aussi. Pour un
premier essai avec le courrier, prends une boîte mail secondaire.

## 1. Installer

**Windows 10 ou 11** : double-clique sur `Flamou-installation.exe`. Windows affiche « Windows a protégé votre ordinateur », parce que
Flamou n'est pas signé. Clique « Informations complémentaires », puis « Exécuter quand même », puis « Installer ».
S'il n'y a aucun bouton pour continuer, **arrête-toi et dis-le-nous** : ne coupe aucune protection de ton PC pour Flamou.

**Linux** : double-clique `flamou.deb` (Ubuntu 24.04, Debian 13, Mint 22 et plus récents). Sinon `Flamou.AppImage` : clic droit ›
Propriétés › « Exécutable comme un programme », puis double-clique.

## 2. Quoi essayer

Dans cet ordre ; arrête-toi où tu veux. Pour chaque point, note ce qui t'a surpris.

1. **Le premier lancement** : ton nom, ton IA, ton premier agent. La carte graphique et la mémoire annoncées sont-elles les bonnes ?
2. **« Bonjour, qui es-tu ? »** Combien de temps avant la réponse ? Le PC reste-t-il utilisable pendant ce temps ?
3. **La mémoire** : « Retiens que je préfère les réponses courtes. » Ferme Flamou, rouvre-le, et demande ce qu'il sait de toi.
4. **Un vrai petit travail** : un texte à écrire, une sortie à organiser, une information à résumer.
5. **Une équipe** : crée un salon avec deux ou trois agents et donne-leur quelque chose à faire ensemble.
6. **Ton accord** : connecte une boîte mail (Profil › Connexions), fais préparer un mail **à ta propre adresse**. Une carte doit te
   demander ton accord avant l'envoi. Si un mail part sans carte, préviens-nous tout de suite, en privé.
7. **Fermer la fenêtre** : Flamou reste près de l'horloge. « Quitter » l'arrête vraiment.

Sur Windows, la liste complète, utile si tu as une carte graphique : [ESSAIS-WINDOWS.md](ESSAIS-WINDOWS.md#ce-quil-reste-à-essayer-sur-un-vrai-pc).

## 3. Signaler

Dans [Issues](../../../issues), « New issue ». Il faut un compte GitHub gratuit ; sinon, écris à la personne qui t'a invité. Dis :

- ce que tu as fait, ce que tu attendais, ce qui s'est passé ;
- ton système (Windows : touche Windows, `winver`, Entrée), ta carte graphique, ta mémoire, ton antivirus ;
- si possible une capture (Windows + Maj + S).

**Cette page est publique.** Regarde ta capture avant de l'envoyer : pas de mail, de nom, de mot de passe ni de clé. Une faille de
sécurité se signale en privé, par l'onglet **Security › Report a vulnerability**.

Dis aussi ce qui marche, et ce qui t'a ennuyé : c'est aussi utile qu'un bug.

## Désinstaller

| | Où |
|---|---|
| Windows | Paramètres › Applications › Applications installées › Flamou › Désinstaller |
| Linux, `.deb` | La logithèque. Pour effacer aussi tes données, fais-le **avant**, dans Flamou › Sauvegarde › Tout effacer |
| Linux, AppImage | Flamou › Profil › Désinstaller |

Tes conversations et les modèles d'IA téléchargés (plusieurs Go) **restent sur le PC** si tu ne demandes pas à les effacer : sous Windows et
avec l'AppImage, coche « Effacer aussi mes données ». Pense aussi à retirer l'extension Flamou de Chrome, et à supprimer chez ton
fournisseur les clés d'API ou mots de passe d'application créés pour l'essai.
