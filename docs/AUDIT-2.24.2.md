# Raketa Flow 2.24.2 : relecture de la 2.24.1

Deux relectures indépendantes de ce que la 2.24.1 avait changé, avec le vrai code et la version d'avant côte à côte. Elles ont
trouvé des défauts apparus avec la 2.24.1, tous corrigés ici. Tests : `tests/test_review_2241.py`.

## Recherche des liens

| Ce que la 2.24.1 avait cassé | Correction |
|---|---|
| « Rogue One : A Star Wars Story », « Furiosa : Une saga Mad Max », « Dune : Première partie » introuvables quand le site n'écrit que « Rogue One », « Furiosa » ou « Dune » | La recherche du titre court est revenue ; l'année évite toujours de prendre le premier « Avatar » pour le troisième |
| Séries écrites sans leur sous-titre (« La Reine Charlotte », « Monstre », « Fargo ») refusées quand le site ne donne pas l'année | Un sous-titre qui ne désigne pas une autre œuvre peut manquer |
| Animé : « aucun lien » quand les sites d'animés sont lents, sans demander les sites de séries | Ils sont toujours demandés tant qu'il n'y a rien à lancer |
| Animé qui n'existe qu'en sous-titré : attente plus que doublée à chaque épisode | Recherche de la version française limitée à une vingtaine de secondes au premier épisode, aucune attente en plus aux suivants |
| Version française trouvée mais page jamais ouverte quand il y avait déjà 12 liens sous-titrés | Page ouverte |
| « La Mission » pouvait lancer « Rambo II : La Mission » | Refusé |
| Lien retenu trop lent : un torrent d'une autre box partait à la place de la recherche | La recherche normale |

## Lecture, listes et TV

| Ce que la 2.24.1 avait cassé | Correction |
|---|---|
| Épisode dont l'hébergeur annonce une durée beaucoup trop longue : jamais « vu », pas d'épisode suivant | La durée connue de l'épisode sert de nouveau |
| Trois listes Trakt supprimées à la suite bloquaient la mise à jour des autres | Une liste supprimée compte comme une réponse ; seul un Trakt muet arrête la mise à jour |
| Rangée de plateforme vide si sa première liste n'existe plus | Les deux listes suivantes sont essayées |
| Choix des listes d'une plateforme figé si un compte Trakt disparaît | Les nouvelles listes passent devant, les anciennes partent au bout d'une semaine |
| Liste renommée sur Trakt : ancien nom affiché | Nom et nombre de titres mis à jour |
| Une chaîne pouvait apparaître deux fois quand son direct officiel venait en premier | Une seule fois |

## Vérifications

- 1489 tests automatiques (1493 pour la 2.24.3). Les scripts des deux relecteurs, rejoués sur la version corrigée, donnent partout un résultat
  au moins aussi bon que la 2.24.0.
- Kodi 21 sur PC, avec des services simulés : « Mes listes », page d'une plateforme puis Retour, lecture d'un épisode, question
  « épisode suivant » et passage au suivant, sans erreur dans le journal. Les autres corrections ont leur test automatique, sans
  essai à l'écran.
- Rien de cela n'a été essayé sur une vraie box, un téléphone ou une TV LG, ni avec le vrai Trakt.

## 2.24.3 : dernière relecture

La relecture de la 2.24.2 a trouvé deux corrections incomplètes, terminées dans la 2.24.3 :

- **Durée annoncée fausse** : l'épisode devait finir à 5 % près de la durée connue. Maintenant, s'il s'arrête deux fois au même
  endroit, vers cette durée, c'est sa vraie fin : il est « vu » et l'épisode suivant est proposé. La première fois, il repart
  encore une fois, car ce peut être une vraie coupure.
- **Rangée de plateforme vide sur une box occupée** : l'attente d'une place de vStream ne compte plus comme une panne de Trakt.

**Limite gardée exprès** : si un site n'écrit que « Vaiana » pour « Vaiana : La Légende du bout du monde » et ne donne pas
l'année, ce résultat est refusé. Sans cela, le premier « Avatar » pouvait être lancé à la place du troisième. Dès que le site
donne l'année, le film est trouvé.
