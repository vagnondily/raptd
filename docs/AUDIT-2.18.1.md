# Audit de Raketa Flow 2.18.0 → corrections de la 2.18.1

Audit fait le 16/12/2026 sur la version 2.18.0 (débit de la connexion sur l’écran de recherche) et sur les changements des 2.17.1 et 2.17.2 (écran noir après une mise à jour). Le code a été relu en quatre parties, chacune par un relecteur indépendant, puis chaque défaut a été vérifié (expérience ou lecture du code) avant correction :

- **Changements des 2.17.2 et 2.18.0** (mise à jour, écran noir, débit) ;
- **Lecture** (recherche des liens, torrents, épisode suivant, changement de source) ;
- **Service de fond et TV** (analyse des chaînes, guide, ouverture d’une chaîne, comptes premium) ;
- **Catalogues, partage entre box et apparence**.

Un défaut de plus a été trouvé pendant les essais dans Kodi : la mesure de l’envoi, corrigée dans cette même version, donnait un chiffre trop bas sur une connexion rapide.

Chaque défaut corrigé a son test automatique (`tests/test_audit_2181.py`, `tests/test_netspeed.py`, `tests/test_update_crash.py`, `tests/test_channel_check.py`). Après les corrections : **786 tests automatiques passent**, puis les essais dans Kodi 21 (voir la fin).

## Lecture

| # | Défaut | Ce qu’on voyait | Correction |
|---|---|---|---|
| L1 | « Même genre de lien que l’épisode précédent » passait avant la qualité minimale | un lien du même site, mais sous ta qualité minimale, était essayé avant un bon lien d’un autre site | la qualité minimale passe toujours d’abord, liens et torrents |
| L2 | Torrent partagé par une autre box : la marque « filmé en salle » ne voyageait pas | avec « Écarter les versions filmées en salle », un torrent CAM partagé pouvait se lancer | la box relit le nom du torrent et l’écarte |
| L3 | « Mauvaise source » oubliée sur plusieurs chemins | une source signalée revenait : lien retenu, lecture instantanée, suite préparée, changement de qualité, reprise après une coupure | la source signalée (ici ou sur une autre box) n’est plus jamais reprise |
| L4 | Qualité adaptative pendant un torrent | une connexion lente pendant un torrent coupait la vidéo pour un lien vStream | rien n’est changé pendant un torrent |
| L5 | « Changer de source » à la moitié d’un épisode | la préparation de l’épisode suivant prenait la jauge et annulait la recherche de sources | la jauge de « Changer de source » reste ; la suite se prépare sans jauge |
| L6 | Saison suivante sans épisode 1 (animé numéroté en continu : saison 2 = épisodes 26 à 37) | pas d’épisode suivant à la fin de la saison | le premier épisode de la saison suivante est pris |
| L7 | Retour pendant l’ouverture d’un titre téléchargé | la recherche en ligne partait derrière | Retour arrête tout |
| L8 | Torrent arrêté avant 60 s | pendant 15 min, une vidéo lancée depuis les menus d’Elementum prenait le titre de ce torrent (mauvaise reprise, mauvais épisode suivant) | la marque est effacée après 15 s de vraie lecture |

## TV

| # | Défaut | Ce qu’on voyait | Correction |
|---|---|---|---|
| T1 | Chaîne de Madagascar ou ★ en panne une seule fois | retirée de ta liste pendant 3 jours | retestée à chaque analyse |
| T2 | Pays des chaînes de tes listes pas gardé | une chaîne de `countries/mg.m3u` sans groupe « Madagascar » n’était pas reconnue comme du pays | le pays est gardé avec la chaîne |
| T3 | Liste injoignable ce jour-là | ses chaînes déjà vérifiées par GitHub étaient retestées | elles reprennent le résultat de GitHub |
| T4 | Liste coupée en route (connexion fermée avant la fin) | lue comme si elle était complète : la moitié des chaînes disparaissait | refusée, la liste précédente reste |
| T5 | Chaîne qui refuse une 2e connexion (403, 429) | Raketa Flow testait le flux pendant que Kodi le lisait, et arrêtait une chaîne qui marchait | laissée à Kodi ; 404 et 410 restent des pannes |
| T6 | Code HTTP perdu dans le test des chaînes (« Forbidden » au lieu de « 403 ») | un refus de la chaîne passait pour une panne du réseau | le code est gardé |
| T7 | Kodi quitté pendant l’analyse des chaînes | l’écran d’analyse tournait en boucle et Kodi pouvait dépasser ses 5 s d’arrêt | arrêt en 2 s au plus |
| T8 | Pauses de l’analyse (réseau coupé, mémoire pleine) | Annuler ou quitter Kodi attendait la fin de la pause | la pause s’arrête tout de suite |
| T9 | Guide du jour refait pendant une analyse | deux écritures du même fichier en même temps | le guide attend la fin de l’analyse |
| T10 | Instance « Raketa TV » éteinte à la main dans IPTV Simple | rallumée à chaque analyse, et la TV relancée | elle reste éteinte ; sa liste est quand même mise à jour |

## Service, mise à jour et écran noir

| # | Défaut | Ce qu’on voyait | Correction |
|---|---|---|---|
| S1 | Minuteur de signe de vie de l’apparence (2.17.2) | s’il démarrait au mauvais moment, il ne repartait jamais : faux « Écran noir réparé » et apparence rechargée pour rien | il s’arrête toujours au bout d’une seconde |
| S2 | Service relancé par une mise à jour pendant que Kodi installe l’apparence | l’écran noir n’était jamais réparé (le service avait oublié que l’apparence répondait) | le service s’en souvient d’une relance à l’autre |
| S3 | Apparence retirée par une installation ratée | le rechargement passait à l’apparence de Kodi, avec le message « Écran noir réparé » | Kodi relit d’abord ses extensions ; le message n’est montré que si l’apparence Raketa revient |
| S4 | Question « Raketa Flow est à jour » posée sans apparence | la question se perdait | elle attend que l’apparence réponde |
| S5 | Autre apparence que Raketa Flow | 20 s d’attente d’un signe qui ne viendrait jamais, à chaque mise à jour | pas d’attente |
| S6 | « Raketa Flow est à jour » : Retour | ouvrait les nouveautés, encore et encore | Retour ferme la question (OK est le bouton « Non ») |
| S7 | Mise à jour posée par Raketa Flow lui-même (quand Kodi n’y arrive pas) | « Tout est déjà appliqué », alors que le service tournait encore en ancienne version | « se terminera au prochain démarrage de Kodi » |
| S8 | Entretien des comptes premium sur un réseau lent | le service restait bloqué jusqu’à une minute (lecture suivie, épisode suivant, arrêt de Kodi) | l’entretien se fait dans son propre fil |

## Débit de la connexion (2.18.0)

| # | Défaut | Ce qu’on voyait | Correction |
|---|---|---|---|
| D1 | Envoi lent (ADSL, 4G) | jusqu’à 2 Mo envoyés, soit une demi-minute à 0,5 Mbit/s pendant la recherche | le gros envoi dure environ 1 s à la vitesse mesurée par le petit |
| D2 | Connexion coupée après une mesure | l’ancien chiffre restait affiché comme s’il était neuf | « non mesuré (serveur de test injoignable) » |
| D3 | Horloge de la box remise à l’heure pendant une mesure | débit faux | la mesure utilise une horloge qui ne saute jamais |
| D4 | Note longue (« Très faible · trop juste pour ta qualité minimale (720p) ») | elle débordait sur les colonnes ↓ et ↑ | colonnes décalées |
| D5 | Trouvé pendant les essais : envoi sur une connexion rapide | après D1, 14 Mbit/s mesurés au lieu d’environ 70 | le temps d’ouverture de la connexion n’est plus compté pour choisir la taille de l’envoi |

## Catalogues, téléchargements, comptes

| # | Défaut | Ce qu’on voyait | Correction |
|---|---|---|---|
| C1 | Série ouverte depuis une rangée TMDB ou Trakt | la page ne retrouvait pas les saisons déjà chargées par la rangée (animé sans saison 1 : mauvaise saison) | l’adresse des saisons de la rangée est reconnue |
| C2 | Défilement continu : une page qui ne répond pas | la suite de la liste s’arrêtait sans rien dire | « Page suivante » reste à la fin pour réessayer |
| C3 | Téléchargement sur un serveur qui ne sait pas reprendre, avec des coupures | à chaque coupure il repartait de zéro sans compter d’échec : le téléchargement pouvait tourner sans fin | ces essais comptent : après le nombre d’essais prévu, la source suivante est prise |
| C4 | Debrid-Link en panne | la panne passait pour une clé refusée | une panne du service est dite comme telle ; la clé reste |

## Limites connues

- **Mesure du débit pendant la recherche** : elle partage la connexion avec la recherche des liens (au plus 2 Mo reçus et quelques centaines de Ko envoyés). Sur une connexion très lente, la recherche peut prendre une ou deux secondes de plus. On peut couper la mesure dans Réglages → Lecture.
- **Apparence retirée par une installation ratée** : si l’apparence Raketa n’est plus sur la box, Kodi passe à la sienne (Estuary). Il faut alors remettre Raketa Flow dans Réglages → Interface → Apparence, ou refaire la mise à jour.

## Essais dans Kodi 21

Avec un vStream, des fiches et des chaînes de test (TMDB, Trakt et les vrais sites ne sont pas joignables depuis la machine de test) :

- toutes les entrées du menu de gauche s’ouvrent sans erreur Raketa Flow, la TV montre ses 179 chaînes ;
- les six tuiles « Explorer » ouvrent leur page ;
- recherche des liens d’un film : débit mesuré sur le vrai serveur de Cloudflare (168 Mbit/s reçus, 67 Mbit/s envoyés ; 14 Mbit/s envoyés avant la correction D5), recherche en 10,6 s, un lien mort écarté, le film démarre ;
- Retour pendant le film : arrêt et retour à l’Accueil ;
- page d’une série : 3 saisons, 6 épisodes, « Continuer S1 · É1 » et « Recommencer », puis Retour à l’Accueil.

Pas encore essayé sur une Mi Box ni sur un téléphone.
