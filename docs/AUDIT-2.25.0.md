# Raketa Flow 2.25.0 : corriger tous les bugs restants

La 2.24.3 avait trois limites connues : elles sont levées. Une nouvelle chasse complète a suivi (lancement, lecture,
recherche des liens, TV, catalogues, téléchargements, textes du skin), puis plusieurs relectures indépendantes des
corrections elles-mêmes. Chaque défaut a été vérifié sur le vrai code avant d'être corrigé.

## Les trois limites de la 2.24.3

| Ce qui se passait | Maintenant |
|---|---|
| **Retour pendant l'ouverture d'un lien** : Kodi figé 5 à 20 s | vStream et l'hébergeur sont interrogés à côté de Kodi, qui reçoit une adresse déjà vérifiée. Retour répond tout de suite |
| **Avancer plus loin que la fin** : image fixe 20 s et plus | La vidéo finit tout de suite, l'écran de fin s'affiche |
| **Site qui écrit seulement « Vaiana »**, sans sous-titre ni année : jamais lancé | Essayé en tout dernier, après les torrents ; un message dit ce que le site a écrit, et ce lien n'est jamais partagé |

## Kodi figé quand un serveur ne répond plus

Kodi réessaie jusqu'à trois fois 20 s avant d'accepter d'arrêter une vidéo, et tout l'écran attend.

| Situation | Avant | Maintenant (Kodi 21 sur PC) |
|---|---|---|
| Retour pendant une vidéo dont l'hébergeur ne répond plus | jusqu'à 60 s | 1 s |
| Touche **Stop** de la télécommande, même cas | 18 à 20 s | 1 s |
| Chaîne TV muette quittée, puis une autre choisie | 30 à 35 s, et la nouvelle chaîne perdue | la nouvelle joue au bout de 3,5 s |
| Chaîne dont l'adresse ne dit pas le type | écran figé 20 s à l'ouverture | s'ouvre à côté de l'écran, Retour marche |

## Recherche des liens : le bon titre, ou rien

| Ce qui se passait | Correction |
|---|---|
| Une suite ou une série dérivée lancée à la place (« Joker : Folie à deux » pour « Joker », « The Walking Dead » pour « Fear the Walking Dead », « Hunger Games » pour « L'Embrasement ») | Refusée ; TMDB est interrogé dès le début de la recherche pour trancher |
| Deux films du même nom (« Le Roi lion » 1994 et 2019, « Dune » 1984 et 2021) : l'autre partait sans un mot | Celui dont le site donne la bonne année d'abord ; sinon un message dit que rien ne le confirme |
| « Beetlejuice Beetlejuice » lançait « Beetlejuice », et l'inverse | Deux films différents |
| Certains sites n'écrivent pas l'année, et vStream recopie celle du résultat d'avant : bon film refusé, ou mauvais accepté | Une année recopiée ne compte plus |
| « S.W.A.T. », « 9-1-1 », « Marvel's Daredevil », « Gladiator II », « Sonic 2, le film », Star Wars : rien trouvé quand le site l'écrit autrement | Demandés aussi sous leur autre écriture |
| Torrents : un lot « S01-S05 », un épisode double ou « 2nd Season - 05 » refusés ; « Season 2 Episode 5 » pris pour l'épisode 9 | Lus correctement |
| Lien retenu ou partagé : compte premium de la box pas utilisé | Utilisé (Premiumize, TorBox, Debrid-Link) |

Sur une table de 465 titres écrits de 764 façons, la nouvelle recherche trouve plus de titres que la 2.24.3, et n'en lance
aucun de faux que la 2.24.3 ne lançait pas.

## Lecture

| Ce qui se passait | Correction |
|---|---|
| Petit clip « fichier supprimé » à la place du titre : noté « vu », épisode suivant lancé | Ni « vu » ni enchaîné, ta position est gardée, une autre source est essayée |
| Vidéo plus courte que l'endroit à reprendre (première moitié d'un film) : finie aussitôt, à chaque clic | Une autre source d'abord ; sinon elle repart du début, et un message le dit |
| Retour dans les 90 dernières secondes : l'épisode suivant partait quand même | Retour arrête vraiment |
| La suite en préparation coupait une chaîne ouverte entre-temps | Elle ne coupe plus rien |
| « Changer de source » sur une image figée perdait la position | Gardée |
| Titre de la file « À suivre » sans lien : la file bloquée | Le suivant part, celui-ci est réessayé un jour après |
| Relance après une coupure par-dessus le titre qu'on vient de cliquer | Le clic passe devant |
| L'écran de fin s'ouvrait par-dessus un autre titre | Il se ferme quand une vidéo démarre |

## TV

- Une liste que tu ajoutes garde toujours ses chaînes, même renommée, ou si GitHub la lit aussi.
- Tri, pays en premier, qualité et doublons : pris en compte sans refaire toute l'analyse.
- Guide des programmes : plus de fichier abîmé quand le guide du jour et l'analyse tournent en même temps.
- Une liste dont toutes les chaînes sont mortes n'est plus relue toutes les heures.
- Environ 25 chaînes payantes françaises retirées de la liste publique.

## Catalogues, téléchargements, apparence

- **Box pleine** : lancer un titre, reprendre, « Continuer à regarder » et « Tout lire » marchent ; « Plus de place sur la box »
  est dit une fois, ou quand l'action demandée n'a rien pu noter.
- **Profil Enfants** : un dessin animé pour adultes (« South Park », « Big Mouth ») n'y apparaît plus ; plateformes et listes
  Trakt ne montrent que des titres pour enfants.
- **Téléchargements** : la place est regardée pendant tout le téléchargement ; jamais de film muet quand le son est dans un
  fichier à part ; une page web n'est plus enregistrée comme un film.
- **Textes** : boutons des questions, titres longs (ils défilent), aides des réglages, logos des chaînes, grand « 1 » du Top 10.
- Une liste Trakt faite seulement de saisons ou d'épisodes n'est plus vide du côté des séries.
- Accueil sans vStream : ▲ depuis la première rangée revient au bouton de l'assistant.

## À savoir

Raketa Flow n'utilise plus le lecteur de vStream : les rangées « Lectures en cours » et « Vus » **de vStream** ne se
remplissent donc plus avec ce que tu lances dans Raketa Flow. Celles de Raketa Flow et les marques Trakt marchent comme avant.

## Essais

- **Tests automatiques** : 1941, tous passent, plus la vérification du code en Python 3.11 (celui de Kodi sur Android).
- **Dans Kodi 21 sur PC**, avec un vStream, un TMDB, un Trakt et des serveurs simulés (lents, muets, coupés) : lancement,
  reprise, clip à la place du titre, Retour et Stop avec un serveur muet, chaîne muette puis autre chaîne, épisode suivant,
  téléchargement puis lecture hors connexion,
  toutes les rubriques du menu.
- **Pas essayé** : une vraie Mi Box, un téléphone, une TV LG, le vrai Trakt et les vrais sites.
