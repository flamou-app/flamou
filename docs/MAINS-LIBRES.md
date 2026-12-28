# Mains libres

Une conversation à la voix qui continue toute seule : tu parles, l'agent répond à voix haute, puis t'écoute à nouveau.

## S'en servir

1. Ouvre la conversation d'un agent et clique sur le bouton aux barres de son, à côté du micro.
2. Parle normalement. Après environ une seconde de silence, ta demande part.
3. Pour couper la parole à l'agent, parle : il se tait. « Stop » arrête aussi son travail en cours.
4. Pour finir : « au revoir », Échap ou « Terminer ». Le micro se ferme aussi après deux minutes sans rien dire.

Le panneau reste visible sur toutes les pages tant que le mode est ouvert. Avec un casque, appuie sur le bouton casque : l'agent t'entend mieux quand tu l'interromps. Le bouton micro coupe l'écoute sans fermer la conversation.

Il faut une dictée installée. Sans voix installée dans Flamou, c'est la voix de l'appareil qui lit. Le mode n'existe pas dans les salons, et il faut HTTPS sur un téléphone.

## Vie privée et sécurité

- Le micro s'ouvre au clic et se ferme avec le mode. Il n'y a pas de mot d'éveil, donc pas d'écoute permanente.
- La page mesure le volume sur place. Rien n'est envoyé tant que personne ne parle ; ensuite, la phrase va à la dictée de Flamou.
  Si tu as branché toi-même un service de transcription ou de voix ailleurs que sur ce PC, le son ou le texte va là où tu l'as branché.
- Aucun son n'est gardé. Le texte de tes demandes est dans la conversation, comme un message écrit.
- Le micro entend toute la pièce : quelqu'un d'autre, ou une vidéo, peut donner une demande. Elle a les mêmes droits qu'un message écrit, pas plus.
- Une action sensible attend toujours son bouton à l'écran. L'agent dit « J'ai besoin de ton accord » ; répondre « oui » à voix haute ne l'accorde pas.

## Comment ça marche

- `oreille.js` (calcul seul) : un niveau sonore toutes les 100 ms, un seuil qui suit le bruit de la pièce, 0,2 s de parole pour commencer, 1,1 s de silence pour finir.
  Pendant que Flamou parle, il faut parler un peu plus fort.
- L'anti-écho du navigateur est coupé quand la sortie est un casque (reconnu à son nom, ou choisi avec le bouton casque du panneau : Chromium sous Linux ne donne pas ce nom) : il n'a rien à enlever et abîmerait la voix. Il revient si on le débranche.
- `mains-libres.js` : chaque morceau de parole ouvre une dictée en direct (`DICTEE-DIRECT.md`), avec les 0,6 s d'avant pour ne pas perdre la première syllabe.
  Si tu reprends avant que le texte soit rendu, la suite s'ajoute à la même demande.
- Couper la parole met d'abord la voix en pause. Si le texte est vide, un bruit, ou la voix de Flamou reprise par le micro, la lecture continue ; sinon elle est abandonnée.
- La réponse est lue phrase par phrase pendant que l'agent l'écrit (`POST /api/voix/phrase`, 600 signes au plus) : pas besoin d'attendre la fin.
- `POST /api/voix/reveil` charge la dictée et la voix dès l'ouverture du mode.

L'idée de la conversation continue vient de [Roamies](https://github.com/KenKaiii/Roamies) (aucun code repris). Couper la parole est un ajout de Flamou.
