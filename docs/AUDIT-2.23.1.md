# Raketa Flow 2.23.1 : ce qui a été corrigé

Demandes et défauts signalés les 25/12/2026 : menu d'une carte, partage entre box perdu après chaque mise à jour,
avance de 10 s et « Passer l'intro » qui bloquent la vidéo, bouton « Passer l'intro » qui clignote, sous-titres,
même fournisseur pour l'épisode suivant, écran de chargement.

## Avancer dans une vidéo

| Ce qu'on voyait | Cause | Correction |
|---|---|---|
| Avancer de 10 s ou passer l'intro : la vidéo reste figée, puis s'arrête | À chaque avance hors de sa mémoire, Kodi ouvre une deuxième connexion en gardant la première. Un hébergeur qui n'en accepte qu'une ne répond pas : Kodi attend 20 s, puis abandonne | Un relais dans la box (`relay.py`) lit la vidéo par **une seule** connexion et garde la suite d'avance. Avancer part de cette réserve |
| Kodi parfois figé 30 s au lancement d'une vidéo | La fenêtre qui retient la télécommande pouvait s'ouvrir pendant que Kodi attendait la vidéo : les deux attentes s'emboîtaient | Elle s'ouvre avant le lancement, ou une fois la vidéo ouverte |
| Clic sur un film, Retour, autre film : le premier partait sous le nom du second | vStream répond dans la liste de lecture commune de Kodi | Chaque demande porte une marque, et une réponse en retard est jetée |
| « Recommencer » pouvait repartir de l'ancienne position (41:00 par exemple). Pareil pour un titre jamais lancé avec ce profil, ou remis à « pas vu » | vStream garde aussi sa position, la même pour tous les profils, et la donne à Kodi, qui l'applique d'office | La position choisie dans Raketa Flow passe toujours avant : 0:00, ou l'endroit où le profil s'est arrêté |
| La question « Reprendre la lecture » de vStream par-dessus celle de Raketa Flow (« Depuis le début », ou reprise sur un nouvel hébergeur) | vStream garde aussi sa position et demande dès que la vidéo s'ouvre avant 3 min | Elle est cachée et fermée toute seule. Elle reste quand la vidéo est lancée depuis les menus de vStream |

Le relais ne sert que pour les fichiers vidéo : liens directs, et hébergeurs reconnus « une seule connexion ». Chaque
nouvel hébergeur est vérifié une fois, derrière l'écran de chargement ; la réponse est retenue deux semaines. La réserve
prend 1 Go au plus sur une petite box (3 Go sinon) et laisse toujours 900 Mo libres. Les
torrents, la TV et les flux en petits morceaux ne passent pas par lui.

## « Passer l'intro »

- Le bouton clignotait pour deux raisons : Raketa Flow le prenait pour une autre fenêtre et le rouvrait chaque seconde
  (depuis la 2.14.5), et Kodi fait « respirer » tout bouton choisi. Les deux sont réglées, la seconde pour tous les
  boutons de l'apparence.
- Les flèches avancent et reculent la vidéo pendant qu'il est affiché. Au doigt, un toucher à côté montre les commandes.
- Il est au-dessus de la barre de temps, qui en cachait le bas.

## Partage entre box

GitHub peut couper l'accès d'une appli au bout de 8 h si elle ne le renouvelle pas, et Raketa Flow ne le faisait pas.
C'est très probablement ce qui déliait les box : la coupure se remarquait au redémarrage, donc après une mise à jour.
L'accès est maintenant renouvelé tout seul, et le lien vit dans son propre fichier, à part des réglages. Corrigés
aussi : box pleine, horloge fausse au démarrage, gist supprimé à la main, page d'erreur de GitHub.

**À savoir** : une box dont l'accès est déjà coupé doit être reliée une dernière fois. Le code n'est pas redemandé si
elle le connaît encore.

## Sous-titres et épisode suivant

- Sous-titres : français, puis anglais, quelle que soit la langue des menus. Un réglage inverse l'ordre.
- Épisode suivant : le site de l'épisode d'avant est interrogé en premier et attendu 10 s au plus.

## Chargement

- Un atome : le logo Raketa au milieu, trois électrons en orbite, « Chargement… » dessous, au centre de l'écran.
- L'écran de recherche s'efface proprement quand la vidéo est prête : ses étapes revenaient au début un court instant.
- Le message interne de vStream (« Liste de lecture ») ne s'affiche plus au lancement.
- Dégradés du lecteur : plus de bande sombre au bord droit.
- Une affiche verticale montrée dans une carte large garde ses coins arrondis.

## Menu d'une carte

Demande : « le menu de la carte n'est pas bien arrangé et on se perd dessus ».

### Avant

L'appui long mélangeait nos entrées et celles que Kodi ajoute toujours : une douzaine de lignes sans ordre,
plusieurs en double (« Lire », « Marquer comme vu », « Ajouter aux favoris »…), et le « Lire » de Kodi lançait le
titre sans passer par Raketa Flow.

### Maintenant

- Un tiroir à droite, avec le titre et l'épisode en haut, une icône par ligne et trois groupes : regarder, garder,
  ranger. Seules nos entrées s'affichent, et seulement celles qui servent pour cette carte.
- Une autre apparence que Raketa Flow garde le menu de Kodi, sans ligne en trop.
- Les chaînes de la TV de Kodi, les dossiers et les réglages gardent leur menu, avec le titre en haut.

### Défauts trouvés à la relecture, tous corrigés

| Défaut | Correction |
|---|---|
| « Marquer comme vu » sur l'épisode en cours pouvait laisser la série sur cet épisode, si un épisode plus loin avait été ouvert il y a longtemps | Seul l'épisode où en est vraiment la série compte |
| Un vieil épisode laissé en route revenait dans « Continuer » à la place de celui marqué vu ou retiré | La rangée suit le dernier épisode lancé de chaque série |
| Relancer un moment un épisode déjà vu faisait disparaître de « Continuer » l'épisode en cours, plus loin | Il reste, s'il suit un épisode vu |
| Le même film noté avec une autre année restait dans « Continuer », ou restait « vu » | Les deux notes changent ensemble |
| « Retirer de cette rangée » effaçait aussi l'endroit où l'on s'était arrêté | La carte est seulement cachée |
| Un titre remis à « pas vu » pouvait redevenir l'épisode en cours | Seuls comptent les épisodes vraiment lancés |
| Marquer un titre depuis l'accueil ne changeait pas sa page déjà ouverte avant | La page relit ses listes |
| « Lire » ou « Choisir une source » sur une affiche d'une page : la page restait devant l'écran de chargement | La page se ferme quand le chargement commence |
| « Mettre en pause » lu avant la fin d'un téléchargement le rendait illisible | Un choix qui n'a plus de sens rouvre le menu du moment ; la liste ouverte se relit quand l'état change (jamais pendant que Kodi attend une réponse) |
| Chaîne trouvée par la recherche : menu de Kodi, et « Ajouter aux favoris » qui retirait | Même menu que sur l'accueil |
| Animé : « Saisons et épisodes » ouvrait la page sans savoir que c'est un animé | L'information suit |
| Pointeur posé dans une zone vide du menu : la télécommande ne répondait plus | Tout l'écran répond ; un clic à côté ferme |
| Menu de Kodi (chaînes) rouvert sur la dernière ligne utilisée | Il s'ouvre toujours sur la première |
| « Ne plus suivre le profil … » coupé | Texte plus court et ligne plus large |
| Tuiles « Installer : … » avec le menu de Kodi | Une seule entrée : installer |
| Réglage « Lancer la lecture dès le clic » : menus de l'accueil pas à jour | Les rangées se relisent |

## Essais

- **Tests automatiques** : 1273, tous passent, plus la vérification du code en Python 3.11 (celui de Kodi sur Android).
- **Dans Kodi 21 sur PC**, avec un vStream, un GitHub et des hébergeurs simulés :
  - avance de 10 s, saut à 15 min et reprise sur un hébergeur normal, un hébergeur à une seule connexion et un hébergeur
    qui ne répond plus ;
  - « Recommencer » et reprise à 2:00 alors que vStream garde une autre position (confirmé avec le vrai vStream 4.3.4) ;
  - clic, Retour, autre film : c'est le bon film qui part ;
  - épisode 2 trouvé sur le même site que l'épisode 1 ;
  - bouton « Passer l'intro » filmé : fixe, au-dessus de la barre, flèches et OK bons ;
  - accès GitHub qui expire : renouvelé ; mise à jour de l'extension : la box reste reliée ;
  - relais arrêté pendant un film, comme lors d'une mise à jour : la vidéo repart (37 essais sur 37, avec la bibliothèque
    réseau de Kodi) ;
  - chargement filmé au démarrage, pendant la recherche, sur la vidéo et pendant une coupure ;
  - menu d'une carte : télécommande, souris (comme la Magic Remote), mode tactile à la souris, profil Enfants, français
    et anglais, apparence d'origine de Kodi, chaque entrée lancée pour de vrai.
- **Trois relectures indépendantes** du code, chaque défaut vérifié avant d'être corrigé.
- **Pas essayé** : une vraie Mi Box, un téléphone, une TV LG, les vrais hébergeurs.

## Limites

- Retour pendant que vStream ouvre un lien : Kodi peut faire une pause de 5 s, 20 s si le serveur ne répond pas.
- Si la connexion se coupe pile pendant le renouvellement de l'accès GitHub, la box devra être reliée de nouveau.
