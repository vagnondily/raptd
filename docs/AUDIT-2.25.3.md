# Raketa Flow 2.25.3 : analyse approfondie de la 2.25.2

Cette fois, le code n'a pas été relu fichier par fichier. Six relecteurs ont fait tourner le vrai code dans des **situations
entières** : deux actions à la fois, chaque bouton, chaque écran, tous les titres d'un catalogue, la TV pendant plusieurs
semaines, une box qui vieillit. Trois autres ont essayé de contredire chaque défaut avant toute correction, et les corrections
ont été relues à leur tour. En même temps, un programme a cliqué au hasard dans Kodi 21.

## Lecture

| Ce qui se passait | Maintenant |
|---|---|
| **Retour pile au moment où l'image arrive : tout Kodi pouvait rester figé plus d'une minute** | Kodi répond tout de suite |
| **Le lien lâche, l'écran dit « Reprise à… », et Retour ne faisait rien** : la vidéo repartait quand même | Retour arrête tout de suite |
| **La vidéo rame, Raketa Flow passe à un lien plus léger, et tu quittes à ce moment-là** : elle repartait toute seule, du début, et ta position était perdue | Rien ne repart, la position est gardée |
| **Un film ou une chaîne lancé par-dessus une chaîne** : son bon lien était parfois coupé une demi-seconde après, et tout était recherché de nouveau | La chaîne quittée n'arrête plus la vidéo suivante |
| Touche **Stop** pendant un changement de source : le nouveau lien partait quand même | Annulé aussi |
| **Un titre lancé pendant qu'un autre s'ouvrait encore** pouvait attendre jusqu'à 28 s | Il part tout de suite |
| Petit clip « fichier supprimé » de 10 à 30 s : si personne ne répondait à la question, l'épisode était noté vu et le suivant partait | Ni vu, ni suivant |
| **Menu d'une chaîne TV** : Kodi pouvait se fermer d'un coup | Le menu ne touche plus à ce qui faisait fermer Kodi |
| Film cherché en arrière-plan, puis changement de profil : il partait chez l'autre, profil Enfants compris | La recherche s'arrête avec le changement de profil |
| Vidéo laissée en fond pendant un changement de profil : notée dans le mauvais « Continuer à regarder » | Notée chez celui qui l'a lancée, même si le lien coupe et repart |
| **Retour pendant la recherche** : une fenêtre d'attente vide pouvait revenir sur l'accueil, et le film partait avec du retard | Elle ne revient plus |
| Vidéo finie pendant que la liste « Taille / Couleur / Fond des sous-titres » était ouverte : un réglage changeait tout seul | Rien ne change |

## Trouver le bon titre

| Ce qui se passait | Maintenant |
|---|---|
| **Deux séries du même nom** (Charmed 1998 et 2018) : l'ancienne partait à la place de la nouvelle | L'année du site est comparée ; un site qui ne la donne pas passe après les autres |
| **Torrents** : une série dérivée (NCIS Los Angeles pour NCIS, Shippuden pour Naruto) partait quand elle seule était en français | Écartée |
| Torrent d'une série dérivée que rien ne confirme (« Dexter New Blood » pour « Dexter ») | Essayé en dernier, avec un message ; ni retenu, ni envoyé aux autres box s'il est vite quitté |
| Film absent des sites, un autre avec **un mot différent** (La Guerre des mondes / des boutons) partait sans un mot | Essayé en dernier, avec un message |
| Torrents « Multi-Subs » ou « Dual Audio » pris pour du français | Seulement si le français est écrit |
| Épisodes au-delà de 999 (One Piece) : un épisode voisin pouvait passer | Le numéro est lu en entier |
| Animés dont le titre finit par un nombre (Kaiju No. 8, Mob Psycho 100) : jamais trouvés sur un site | Trouvés |
| Animé ouvert depuis la recherche, une plateforme ou les suggestions : sites d'animés essayés en dernier, pas de « Passer l'intro » automatique | Reconnu partout |
| Recherche | Lue directement, sans attendre vStream (il prend la suite si TMDB ne répond pas) |

## TV

- **La liste vérifiée par GitHub ne testait plus la fin de ses sources** : environ 770 chaînes qui marchaient la veille
  disparaissaient. Tout est de nouveau testé chaque nuit.
- Si GitHub ne publie rien pendant une semaine, les box ne perdent plus les trois quarts de leurs chaînes.
- Une liste à toi qui répond une page web au lieu des chaînes, ou une très longue liste : ses chaînes ne disparaissent plus.
- Kodi fermé pendant l'analyse : elle reprend au lieu de publier une liste à moitié testée.
- Guide TV : plus de programmes mélangés entre deux pays, heures justes, chaînes retrouvées même si leur nom de guide est en
  majuscules.
- Tes **chaînes principales** sont en haut de la page TV.
- « Royaume-Uni » n'apparaît plus deux fois. Une étoile (ou une chaîne masquée) reste sur la même chaîne : la nuit où « TVM »
  de Madagascar manque dans la liste, l'étoile ne va plus à la TVM du Mozambique.
- Les films d'un abonnement IPTV ne sont plus mêlés aux chaînes. Une radio et une chaîne du même nom sont gardées toutes les deux.
- Liste Raketa Flow désactivée : ses chaînes partent vraiment.

## Écrans et télécommande

- **Accueil** : quand une rangée apparaissait ou disparaissait (« À suivre », Téléchargements…), la carte choisie sortait de
  l'écran, ou la télécommande restait dans la rangée disparue. Bas pouvait aussi aller dans une rangée cachée.
- **Messages en haut à droite** : les longs s'affichent en entier.
- **Menu d'une chaîne** : il s'ouvre sur « Changer de chaîne », et reste le bon quand on change la langue de Kodi.
- Boutons de la musique et de la radio : tous accessibles aux flèches (un seul l'était).
- « Rangées pour pointeur » dans les réglages : accessible aux flèches.
- Elementum qui met du temps à démarrer : un message le dit.
- Touche Info sur un simple dossier : « Fermer » au lieu d'un « Lecture » qui ne faisait rien.
- Textes coupés : code de partage, installation, « Passer le récap ».

## Une box qui vieillit

- **Box rallumée sans internet** après une coupure de courant (elle se croit des mois en arrière) :
  - les épisodes téléchargés se lisent (« Sort le… » les bloquait) ;
  - ce que tu regardes se range au bon endroit dans « Continuer à regarder » ;
  - l'accueil n'est plus vidé : ces coupures passaient pour des plantages de Kodi à la suite.
- **Box pleine** : les dossiers et les rangées s'ouvrent quand même.
- L'historique n'est plus réécrit en entier à chaque minute de vidéo, et la rangée Téléchargements le lit une seule fois.

## Relecture des corrections

Neuf relecteurs, en plusieurs tours, ont repris toutes les corrections avant la publication. Rien de ce qui suit n'a été publié :

- une seule lecture ratée de l'historique (box à court de fichiers ouverts) pouvait l'effacer : elle est maintenant refaite, et
  l'historique n'est jamais réécrit sans avoir été lu ;
- Naruto, Dragon Ball ou Bleach en version française passaient après la version sous-titrée ;
- une liste de chaînes françaises ajoutée à un très long abonnement n'était jamais testée, et « Tout retester sur cette box »
  affichait des chaînes jamais testées ;
- un lien mort pendant un changement de qualité montrait l'accueil quelques secondes, et Retour n'y faisait rien ;
- l'écran d'installation du premier lancement restait vide si la liste des modules tardait à arriver ;
- pour un épisode cherché en torrent, un lot français (« Intégrale Saisons 1-5 FRENCH »), un épisode double, One Piece après
  l'épisode 999 ou la série « 1923 » passaient après la version anglaise. Remesuré sur 14 000 noms de torrents ;
- si le stockage de la box abîmait l'historique pour de bon, plus rien n'était noté. Refusé plusieurs fois pendant 10 minutes,
  il est mis de côté et un nouveau commence ;
- la barre de l'analyse TV était fermée deux fois. Kodi libère sa mémoire dès la première : y toucher ensuite pouvait le faire
  planter plus tard. Toutes nos barres de fond sont maintenant protégées contre ça.

## Kodi figé plus d'une minute : la cause

Les clics au hasard ont fini par figer Kodi 69 secondes. Kodi ne fait tourner qu'un script à la fois, toutes extensions
confondues. Remplir une carte d'une rangée, ou fermer une de nos fenêtres, attend l'écran ou le cœur de Kodi **sans rendre la
main aux autres scripts**. Si Kodi ferme une vidéo à cet instant, il attend lui-même la fin des données, envoyées par un autre
script de Raketa Flow, qui n'a plus la main.

Mesuré dans Kodi 21, pendant qu'il ferme une vidéo dont le serveur se tait :

| | Avant | Maintenant |
|---|---|---|
| Remplir une carte | tous les scripts arrêtés 64 s | 0,1 s |
| Fermer une de nos fenêtres | 3,8 s | 0,1 s |
| Fenêtre fermée puis oubliée avant la fin de son fondu | 23,8 s | 0,1 s |
| Lire la liste de lecture de Kodi (pendant que vStream cherche un lien) | 25 s | aucun arrêt |
| Avancer ou reculer (sur un serveur lent, à chaque saut) | 0,5 s | 0,1 s |

Tous les appels de l'extension à Kodi ont été relus un par un dans le code de Kodi. Les autres du même genre sont corrigés
aussi : le relais qui sert la vidéo n'attend plus jamais l'écran, et installer IPTV Simple ne bloque plus le reste.

vStream remplit ses propres dossiers de la même façon, et ce code-là n'est pas le nôtre : ouvrir un dossier vStream au moment
précis où une vidéo se ferme peut encore donner un court blocage.

## Ce qui reste

- Quand un site est le seul à avoir une série et n'écrit pas son année, l'autre série du même nom peut encore partir.
- La recherche et les fiches TMDB, Trakt et les vrais sites ne sont pas joignables depuis la machine de test.

## Essais

- **Tests automatiques** : 2327, tous passent, plus la vérification du code en Python 3.11 (celui de Kodi sur Android).
- **Catalogue simulé** de 936 recherches avec les vrais modules de vStream : 23 mauvais premiers choix avant, aucun maintenant.
- **Dans Kodi 21 sur PC**, avec des serveurs simulés : lien coupé puis Retour, baisse de qualité avec Stop et Retour, rangées
  qui apparaissent et disparaissent, menu d'une chaîne, recherche, messages, pavé numérique, reprise, avances, changement de
  langue, « Passer l'intro », épisode suivant, épisode lancé par-dessus une chaîne, analyse des chaînes, écran d'installation, et
  plus de mille touches au hasard : la réponse la plus lente a pris 0,5 s.
- **Pas encore** sur une vraie box, un téléphone ni une TV LG, ni avec les vrais sites.
