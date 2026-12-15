# Audit de Raketa Flow 2.17.0 → corrections de la 2.17.1

Audit fait le 15/12/2026 sur la version 2.17.0 (page d’un titre) et sur les changements de la 2.16.x. Le code a été relu en trois parties, chacune par un relecteur indépendant, puis chaque défaut a été vérifié (expérience ou lecture du code) avant correction :

- **TV et service de fond** (chaîne qui ne s’ouvre pas, chaînes mortes, arrêt de Kodi) ;
- **Lecture** (Elementum, recherche en fond, sous-titres) ;
- **Page d’un titre** (boutons, colonnes saisons et épisodes, listes).

Un défaut de plus a été trouvé pendant les essais dans Kodi : **Retour** depuis une rubrique de la rangée « Explorer » ou depuis la recherche.

Chaque défaut corrigé a son test automatique (`tests/test_audit_2171.py`, `tests/test_tv_repair.py`, `tests/test_channel_check.py`). Après les corrections : **721 tests automatiques passent**, puis les essais dans Kodi 21 (voir la fin).

## Page d’un titre

| # | Défaut | Ce qu’on voyait | Correction |
|---|---|---|---|
| P1 | Les boutons de la page précédente restaient une seconde à l’écran | un OK trop rapide sur une nouvelle page lançait le titre ouvert juste avant | les boutons ne répondent qu’une fois ceux de la bonne page chargés |
| P2 | Un film commencé sous une autre année (2019 dans une rangée, 2020 sur la page) | « Continuer » repartait du début | la reprise suit l’entrée réellement commencée |
| P3 | Série ouverte depuis « Mes listes » ou la file « À suivre » | colonnes vides, ou saisons de la série ouverte avant | les saisons sont retrouvées d’après TMDB pour toute série |
| P4 | La file « À suivre » ouvrait une page au lieu de l’épisode retenu | un clic de plus | l’épisode se lance directement |
| P5 | Adresse d’une page lue comme une rangée | page qui s’ouvrait toute seule depuis une rangée | la rangée reste vide |
| P6 | Colonnes placées pendant leur chargement | sélection sur le mauvais épisode | placées une fois les colonnes chargées |
| P7 | Animé sans saison 1, ou épisodes numérotés 62 à 77 | page ouverte sur la mauvaise saison ou le mauvais épisode | la vraie place est prise quand la box a déjà ces listes |
| P8 | Après avoir parcouru les colonnes, le minuteur les recalait | sélection qui sautait | plus de recalage une fois la page parcourue |

## Navigation

| # | Défaut | Ce qu’on voyait | Correction |
|---|---|---|---|
| N1 | Retour depuis une rubrique « Explorer » (Pour toi, Docs…) ou la recherche | la sélection du menu allait sur une autre entrée, et Retour sur le menu ne ramenait pas à l’Accueil | la sélection va sur l’entrée de la rubrique affichée ; un second Retour ramène à l’Accueil |

## TV

| # | Défaut | Ce qu’on voyait | Correction |
|---|---|---|---|
| T1 | Trois chaînes mortes de suite (même de Madagascar) | toute la TV relancée pour rien | seule une chaîne dont le flux répond compte comme « TV abîmée » |
| T2 | Forfait épuisé ou portail Wi-Fi (page de l’opérateur à la place des vidéos) | chaque chaîne essayée disparaissait de la TV | Internet est vérifié avant de retirer une chaîne |
| T3 | Chaîne arrêtée par la box | l’échec de la chaîne suivante, dans les 15 s, était ignoré | chaque arrêt ne couvre que sa chaîne |
| T4 | Chaîne ★ ou de Madagascar lente à répondre | arrêtée trop tôt | Kodi garde ses 30 s pour elle |
| T5 | Deux chaînes au même nom simplifié (France 24 en 720p et 1080p, TVM de Madagascar et de Malte) | la mauvaise adresse pouvait être testée et retirée | sans le nom exact, rien n’est deviné |
| T6 | Chaîne notée morte pendant une analyse | perdue à la fin de l’analyse | le fichier des chaînes mortes est partagé proprement |
| T7 | Chaîne morte sur cette box mais bonne chez GitHub | gardée quand même, sans essayer une autre adresse | écartée, pour qu’une autre adresse de la chaîne soit prise |
| T8 | « liste GitHub vérifiée à 06:38 » sans le jour | heure trompeuse le lendemain | le jour s’affiche s’il ne s’agit pas d’aujourd’hui |

## Lecture et arrêt de Kodi

| # | Défaut | Ce qu’on voyait | Correction |
|---|---|---|---|
| L1 | Épisode suivant par Elementum sans torrent qui démarre | rien ne se lançait | une recherche vStream suit, sans reposer « Reprendre ? » ; Retour pendant le chargement arrête tout |
| L2 | Recherche en fond finie pendant une vidéo ou une chaîne | Elementum pouvait se lancer par-dessus | le titre passe en tête de la file « À suivre » |
| L3 | Torrent choisi après « toutes les sources ont échoué » | Retour pendant son chargement le faisait oublier | Retour garde le torrent |
| L4 | Recherche de sous-titres sans fenêtre (2.16.6) | le vrai a4kSubtitles a besoin du module « requests », que Raketa Flow ne déclarait pas : la fenêtre « Searching… » pouvait revenir par-dessus la vidéo | Raketa Flow déclare ce module |
| L5 | Mode bibliothèque d’Elementum (téléphone Android) | réglages d’Elementum réécrits pendant un torrent | écrits une fois la vidéo finie |
| L6 | « Kodi fermé pendant qu’il ne servait pas » | un arrêt pendant qu’on naviguait, relancé le lendemain, n’était pas signalé | Raketa Flow note depuis combien de temps la télécommande n’a pas servi |

Reporté, jugé rare : deux écritures du rapport de la TV au même instant peuvent garder la plus ancienne ; la liste est reprise à l’analyse suivante.

## Limite connue

Sur le profil Enfants, certaines entrées du menu sont cachées ; la sélection du menu après Retour peut alors être décalée d’une ligne pour les entrées placées après TV en direct. C’est la même limite que la sélection du menu au démarrage.

## Essais dans Kodi 21

Avec un vStream, des fiches et des chaînes de test (TMDB, Trakt et les vrais sites ne sont pas joignables depuis la machine de test) :

- Retour depuis « Pour toi » : sélection sur Accueil, puis un second Retour ramène à l’Accueil ; même chose depuis Films et depuis les résultats de recherche (sélection sur Rechercher) ;
- page d’un film en cours : pendant la première seconde, les boutons de la page précédente sont encore là (cas P1), puis Continuer et Recommencer ;
- page d’une série : Continuer S1 · É1, Recommencer, saisons et 6 épisodes ; Continuer lance l’épisode à 0:32, sans question ;
- TV : 169 chaînes, une chaîne lancée puis arrêtée par Retour, retour à la liste.

Pas encore essayé sur une Mi Box ni sur un téléphone.
