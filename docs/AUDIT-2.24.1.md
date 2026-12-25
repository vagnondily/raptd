# Raketa Flow 2.24.1 : relecture de la 2.24.0

Juste après la 2.24.0, cinq relectures indépendantes de tout ce qui avait changé (listes, lecture, recherche des liens, TV,
démarrage et téléchargements). Chaque défaut a été reproduit avec le vrai code avant d'être corrigé, et a son test dans
`tests/test_review_2241.py`.

## Lecture

| Ce qui se passait | Correction |
|---|---|
| Lien coupé dans les 15 derniers % : pris pour la fin, titre « vu », épisode suivant lancé | Coupure : la vidéo repart au même endroit |
| −10 s puis +10 s : le bouton restait bloqué sur place | Chaque appui part du dernier endroit demandé |
| « Suivant » avec un lien retenu trop lent : le même lien essayé deux fois (30 à 45 s perdues) | Une seule fois, puis la recherche |
| Épisode spécial court : « Est-ce la bonne vidéo ? » | Pas de question pour la saison 0 |

## Recherche des liens

| Ce qui se passait | Correction |
|---|---|
| « The Walking Dead : Daryl Dixon » pouvait lancer « The Walking Dead », « Avatar : De feu et de cendres » le premier « Avatar » | Un titre sans son sous-titre n'est gardé que si l'année ou l'identifiant TMDB le confirme |
| Animés : une version sous-titrée arrêtait la recherche avant les sites qui ont la version française | Les sites de séries sont aussi demandés, et celui de l'épisode précédent |
| « Star Wars : Episode VI - Le Retour du Jedi » refusé pour « Le Retour du Jedi » | Accepté ; « Rocky » et « Rocky II » restent deux films |
| Torrents « Titre S3 - 38 » ou « Saison 2 - 13 épisodes » refusés | Numéro continu et taille d'un pack reconnus |
| Compte premium réglé seulement dans vStream : liens 1fichier et Uptobox écartés | Gardés |

## Pages des plateformes (listes Trakt)

- Trakt lent : la page affiche tout de suite les listes déjà connues, le service les relit ensuite. Première ouverture :
  8 s au plus, demandes faites en même temps (15 à 18 s avant).
- Une recherche Trakt ratée ne réduit plus le choix à une liste pendant un jour.
- Internet revenu : les listes sont redemandées tout de suite (5 minutes d'attente avant).
- Trakt en panne : une seule liste essayée par rangée au lieu de trois.
- Deux appuis sur la même liste : Retour ramène bien à la plateforme.
- Mémoire de la box pleine : la page s'affiche quand même.
- Comptes Trakt suivis avec beaucoup de listes : une demande par compte au lieu d'une par liste ; arrêt si une vidéo démarre.

## TV, page d'un titre, téléchargements

- Une chaîne de Madagascar trouvée aussi ailleurs n'apparaît qu'une fois ; si l'autre adresse marche, elle passe devant un
  direct qui n'émet qu'à certaines heures.
- Listes personnelles : les options d'une chaîne sans adresse ne passent plus à la suivante.
- Page d'une série venue d'une autre extension : « Fermer » ouvrait « Choisir une image » de Kodi.
- Téléchargement pendant une coupure d'Internet : les liens déjà trouvés sont gardés.

## Essais

- **Tests automatiques** : 1470, tous passent, plus la vérification du code en Python 3.11 (celui de Kodi sur Android).
- **Dans Kodi 21 sur PC**, avec des services simulés : page d'une plateforme ouverte pour la première fois, deux appuis
  sur la même liste puis Retour, −10 s et +10 s mélangés pendant une vraie lecture, épisode suivant. Les autres corrections
  ont leur test automatique, sans essai à l'écran.
- **Pas essayé** : une vraie Mi Box, un téléphone, une TV LG, le vrai Trakt et le vrai YouTube.

Le reste (nouveautés, limites) est dans `docs/AUDIT-2.24.0.md`.
