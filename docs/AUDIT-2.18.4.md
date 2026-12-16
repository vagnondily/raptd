# Audit de Raketa Flow 2.18.3 → corrections de la 2.18.4

Audit fait le 16/12/2026 sur la version 2.18.3 (bouton Bande-annonce de la page d’un titre, ligne du débit compacte) et sur le reste du code. Le code a été relu en quatre parties, chacune par un relecteur indépendant, puis chaque défaut a été vérifié (expérience ou lecture du code) avant correction :

- **TV, mode tactile et rangées Elementum** ;
- **Débit de la connexion et bande-annonce de la page** ;
- **Lecture** (liens retenus, torrents, qualité, reconnexion, épisode suivant) ;
- **Service de fond** (téléchargements, installation, mises à jour, partage entre box, comptes premium).

Chaque défaut corrigé a son test automatique (surtout `tests/test_audit_2184.py`, et `tests/test_trailer.py`, `tests/test_title_click.py`, `tests/test_netspeed.py`). Après les corrections : **839 tests automatiques passent**, puis les essais dans Kodi 21 (voir la fin).

## TV, mode tactile, rangées Elementum

| # | Défaut | Ce qu’on voyait | Correction |
|---|---|---|---|
| D1 | Guide TV du jour injoignable | le guide allégé (3 jours) était remplacé par l’adresse du gros guide complet, lent à lire sur une petite box, et l’analyse se croyait finie | l’ancien guide allégé reste ; Raketa Flow réessaie plus tard (ou attend la prochaine analyse si le guide ne contient aucune de tes chaînes) |
| D2 | Deux chaînes du même nom (« TVM ») | une chaîne sans pays, plus nette, prenait la place de TVM Madagascar | une chaîne dont le pays est connu n’est jamais remplacée par une chaîne sans pays |
| D3 | Liste de GitHub : serveur partagé par plusieurs pays | un homonyme étranger (TVM, RTA) passait pour une chaîne malgache parce que son serveur héberge aussi des chaînes malgaches | seul un serveur qui n’héberge que des chaînes de Madagascar compte |
| D4 | Barre de gauche du mode tactile utilisée avec une télécommande (box en mode tactile, souris) | impossible de passer d’un bouton à l’autre (Retour, Accueil, Rechercher, Menu) ni d’aller vers les affiches | ▲ ▼ passent d’un bouton à l’autre, ▶ va vers la grille ou la liste à droite |
| D5 | Rangées Elementum de « Mes listes » | Elementum n’était pas réveillé et ses rangées n’étaient pas rechargées quand il démarrait : rangées vides | l’adresse des rangées Elementum est reconnue |

## Débit de la connexion

| # | Défaut | Ce qu’on voyait | Correction |
|---|---|---|---|
| A1 | Première mesure complète (2 Mo reçus, puis un envoi) sans arrêt | un lien trouvé tout de suite démarrait pendant que la mesure prenait encore la connexion ; la mesure partait aussi sur des écrans qui ne montrent pas le débit | la mesure s’arrête quand l’écran de recherche se ferme ; elle n’est lancée qu’au début d’une recherche de liens ou de torrents |
| A5 | Heure de la mesure de l’envoi | les petites mesures en direct rafraîchissaient l’heure : l’envoi affiché pouvait dater de plusieurs heures | l’envoi a sa propre heure ; trop vieux, il est remesuré dès la première mesure en direct, et caché au bout d’une heure |
| A6 | Petite mesure en direct ratée | une bonne mesure était effacée et l’écran affichait « non mesuré » | la dernière bonne mesure reste affichée |
| A7 | Chiffre « du moment » de l’envoi | il comptait les octets mis en mémoire par la box, pas encore partis : il montait très haut puis retombait | pas de chiffre du moment pour l’envoi ; seul le résultat final est affiché |

## Bande-annonce de la page d’un titre

| # | Défaut | Ce qu’on voyait | Correction |
|---|---|---|---|
| A2 | Bande-annonce lancée pendant qu’une vidéo continue derrière (« Retour garde la lecture ») | la vidéo était remplacée sans être arrêtée : sa position n’était pas gardée | la vidéo est d’abord arrêtée normalement (position gardée), puis la bande-annonce part |
| A3 | Suivi de la bande-annonce | YouTube lent à préparer la vidéo : Raketa Flow abandonnait, puis la bande-annonce partait quand même derrière la page revenue ; Retour avec « Retour garde la lecture » la laissait jouer derrière la page ; une vraie vidéo lancée à sa place était prise pour la bande-annonce | l’attente de YouTube ne compte pas (60 s au plus) ; une bande-annonce qui part trop tard est arrêtée ; Retour l’arrête ; une autre vidéo n’est plus suivie comme une bande-annonce |
| A4 | Son rendu à la main pendant la bande-annonce | la barre « Volume » de Kodi ne s’affichait plus jamais ensuite | le son n’est rendu que s’il est encore coupé, et la marque qui cache la barre s’efface d’elle-même au bout de 5 s |

## Lecture

| # | Défaut | Ce qu’on voyait | Correction |
|---|---|---|---|
| B1 | Retour pendant la mise en mémoire d’un torrent, après une recherche passée en arrière-plan | Retour n’était pas vu : le torrent retenu était oublié sur toutes tes box, puis un autre titre de « À suivre » partait | Retour est reconnu sur ce chemin aussi |
| B2 | Torrents sous ta qualité minimale | épisode précédent lu en torrent, suite trouvée seulement en 480p en torrent : le 480p partait alors que vStream avait la suite en 1080p | vStream est cherché quand aucun torrent n’atteint ta qualité minimale, et le meilleur des deux part |
| B3 | Baisser la qualité quand la connexion ralentit | avec 4 sources plus légères ou plus, la source qui jouait n’était jamais réessayée : la vidéo s’arrêtait et on revenait à l’Accueil | la source qui jouait reste toujours dans les essais |
| B4 | Reconnexion pendant un torrent | Elementum sert ses torrents sur la box elle-même : « réseau revenu » tout de suite sans Internet, 3 essais ratés, puis plus rien ; et le torrent était relancé comme un lien (30 s au lieu de quelques minutes) | le serveur local d’Elementum ne compte plus comme Internet ; un torrent est relancé comme un torrent ; Retour arrête l’attente du réseau |
| B5 | Torrents déjà essayés | après un échec, les mêmes torrents étaient réessayés par le repli suivant | ils sont retirés de la liste |
| B6 | « Mauvaise source » sur un fichier téléchargé | il repartait à chaque lancement | il n’est plus lu |
| B7 | Lien retenu qui ne respecte plus tes réglages (qualité maximale baissée sur la Mi Box 2, versions filmées en salle refusées, langue) | « Continuer » relançait quand même le lien 4K ou CAM retenu | le lien retenu, la lecture instantanée et le torrent retenu passent par tes réglages actuels |
| B8 | Torrents d’animés numérotés « Titre - 07 » | pris pour l’épisode 5 (puis retenus et partagés avec tes autres box) | le numéro est lu ; un torrent d’un autre épisode est écarté |
| B9 | Liste de la saison illisible | la suite devenait l’épisode 1 de la saison suivante : la fin de la saison était sautée | pas d’épisode suivant deviné |

## Service de fond

| # | Défaut | Ce qu’on voyait | Correction |
|---|---|---|---|
| C1 | Arrêt de Kodi (ou mise à jour) pendant un travail long | recherche d’un téléchargement, reconnexion, partage et comptes premium continuaient : Kodi coupait le service au bout de 5 s ; un téléchargement HLS en pause attendait la fin d’un gros morceau | tout s’arrête avec Kodi ; la pause d’un téléchargement agit au milieu d’un morceau |
| C2 | Première installation | ses tâches de fond ne voyaient pas Kodi s’arrêter : l’installation continuait pendant l’arrêt | elles le voient |
| C3 | Bande-annonce ou vidéo précédente qui chargeait mal | l’échec de la vidéo suivante était pris pour une coupure : « Connexion perdue » et 3 relances du même titre | une nouvelle vidéo repart de zéro, et la bande-annonce ne compte pas |
| C4 | Erreur pendant le remplacement de l’extension lors d’une mise à jour | le dossier de l’extension pouvait rester absent | la nouvelle version est préparée à côté ; en cas d’erreur, l’ancienne est remise |
| C5 | État de la session écrit par deux tâches en même temps | un « Kodi figé » effacé pouvait revenir, et un arrêt calme passait pour un arrêt brusque | écriture l’une après l’autre, dans un fichier temporaire |
| C6 | « Délier cette box » pendant une synchronisation | les liens et la liste des box de l’ancien partage étaient réécrits, puis envoyés dans le nouveau partage | la synchronisation en cours voit le changement et s’arrête sans rien écrire |
| C7 | Liste des hébergeurs premium réécrite sur place | lue à moitié, elle était vide : chaque compte était redemandé (12 s chacun) au lancement d’une vidéo | écrite dans un fichier temporaire puis mise en place d’un coup |
| C8 | Une erreur dans une tâche du service (par exemple « can’t start new thread » sur une box à court de mémoire) | le service s’arrêtait pour le reste de la session (plus de suivi de lecture, de reprise, de mise à jour) | chaque tâche est protégée ; le service continue |

## Pas corrigé (jugé rare ou sans effet visible)

- **Page d’un titre** : chaque ouverture fait une petite demande de plus à Raketa Flow pour savoir s’il y a une bande-annonce. Sans effet visible, laissé tel quel.
- **Suivant appuyé deux fois très vite** : deux préparations de l’épisode suivant peuvent partir ; la seconde s’arrête d’elle-même.
- **Recherche de torrents abandonnée** : la recherche d’Elementum peut continuer jusqu’à 150 s en arrière-plan après l’abandon, sans rien lancer.
- **Suggestions après un film** : la fenêtre « Et maintenant ? » s’ouvre depuis le service ; sans problème vu dans Kodi.

## Limites connues

- **Mesure de l’envoi sur une connexion très rapide** (plus de 50 Mbit/s en envoi) : le chiffre varie beaucoup d’une mesure à l’autre (7,6 Mbit/s mesurés dans Kodi de test, alors qu’un envoi avec curl donnait 20 à 55 Mbit/s sur le même serveur). Sur une connexion de maison plus lente, la durée de l’envoi compte plus que la réponse du serveur, et le chiffre est plus juste. La réception, elle, est stable.
- **Remise de l’ancienne extension après une mise à jour ratée (C4)** : essayée par les tests automatiques, pas sur une vraie box.

## Essais dans Kodi 21

Avec un vStream, des fiches et des chaînes de test (TMDB, Trakt et les vrais sites ne sont pas joignables depuis la machine de test) :

- toutes les entrées du menu de gauche s’ouvrent sans erreur Raketa Flow, la TV montre ses 177 chaînes ;
- mode tactile avec les flèches : Accueil ▼ Rechercher ▼ Menu ▲ Rechercher ▲ Accueil, puis ▶ va sur la première affiche de la grille et ◀ revient à Accueil ;
- page d’un film avec bande-annonce : ▶ depuis Lecture va sur **Bande-annonce** ; elle passe en plein écran et joue plus de 15 s sans être coupée ; Retour ramène sur la page du film, sélection sur Lecture ;
- page d’un film sans bande-annonce : pas de bouton ;
- recherche des liens d’un film : la ligne du débit s’affiche (« Excellente · assez pour la 4K · ↓ 163 Mbit/s · ↑ 7,6 Mbit/s »), la bande-annonce passe pendant la recherche, un lien mort est écarté, puis le film démarre.

Pas encore essayé sur une Mi Box ni sur un téléphone.
