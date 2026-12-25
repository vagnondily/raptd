# Raketa Flow 2.24.0 : ce qui a été corrigé

Demandes : mettre les listes Trakt par plateforme en avant, analyser tout et corriger les bugs (la TV aussi), chercher des
chaînes de Madagascar. Trois relectures indépendantes du code, chaque défaut vérifié avant d'être corrigé, puis essayé dans
Kodi 21 quand c'était possible.

## Mes listes et plateformes

| Ce qu'on voyait | Cause | Correction |
|---|---|---|
| Listes Trakt d'une plateforme impossibles à atteindre | Elles étaient en 12e rangée de la page | « Mes listes » s'ouvre sur les plateformes ; dans Netflix, Prime Video…, « Trakt · Séries » et « Trakt · Films » sont les deux premières rangées, puis toutes les listes Trakt à ce nom |
| Plateformes loin sur l'accueil | Rangée trop basse | Quatrième rangée de l'accueil, et une pastille en mode tactile |
| Retour depuis une plateforme renvoyait à l'accueil | La page d'avant n'était pas gardée | Retour remonte page par page |
| Page vide quand Trakt ne répond pas | Rien à la place | Le catalogue TMDB de la plateforme prend le relais |
| Liste de plus de 20 titres coupée sans rien dire | Une seule page Trakt lue | Toutes les pages, et une tuile « Voir plus… » pour les listes très longues |

## TV

| Ce qu'on voyait | Cause | Correction |
|---|---|---|
| Page TV vide | Kodi rouvre le dernier groupe utilisé, même s'il n'a plus de chaîne | Passage tout seul à « Toutes les chaînes » |
| Chaînes qui ne s'ouvraient jamais | L'identité demandée par le serveur était coupée au premier espace | Écrite en entier |
| Options d'une chaîne perdues, noms avec guillemets coupés | Lecture incomplète des listes M3U | Lues et réécrites correctement |
| Kodi t'arrachait de la page où tu étais pour ouvrir la TV | La TV finissait de charger après ton départ | Raketa Flow abandonne si tu es ailleurs |
| Bouton Guide sans effet pendant une chaîne | Kodi refuse d'ouvrir une page derrière les boutons du lecteur | Les boutons se ferment d'abord |
| Chaîne ouverte par-dessus un film : position du film perdue | Le film n'était pas considéré comme arrêté | Position enregistrée |

## Madagascar

- Directs officiels ajoutés, lus sur YouTube : **Viva Madagascar, MBS TV, Real TV Madagascar, RTV Yahoshuah**. Quand la chaîne
  n'est pas en direct, un message le dit.
- **TVM** : une adresse candidate est testée chaque nuit par GitHub et n'apparaît que si elle marche.
- Aucun autre flux gratuit et officiel n'a été trouvé. **Novelas TV, Novegasy, GSTV** et le reste du bouquet Canal+ demandent un
  abonnement : ils ne sont pas ajoutés.

## Recherche des liens

| Ce qu'on voyait | Cause | Correction |
|---|---|---|
| Mauvaise saison lancée | vStream dit « saison 1 » quand le site n'en donne pas | La saison demandée est gardée ; le numéro est relu dans l'adresse |
| Animés à numéro d'épisode continu introuvables | Numéro absolu non reconnu | Reconnu, et les sites d'animés passent en premier |
| Film avec une année dans son titre (Blade Runner 2049) écarté | L'année du titre prise pour la date de sortie | Les deux sont distinguées |
| Lien d'un autre titre du même nom gardé en mémoire | Mémoire rangée par nom | Rangée par identifiant TMDB |
| Titre introuvable à cause d'une apostrophe, d'un chiffre romain ou d'un sous-titre | Comparaison trop stricte | Assouplie, puis nouvel essai avec le titre court |

## Lecture

| Ce qu'on voyait | Cause | Correction |
|---|---|---|
| +10 s appuyé 3 fois avançait de 60 s | Kodi agrandit ses pas : 10, 30, 60 s | 3 appuis = 30 s |
| Sauter tout à la fin rouvrait l'épisode à la même place | Pris pour une coupure du lien | Vraie fin de l'épisode |
| Fin d'une série : cliquer sur une suggestion ouvrait un dossier « Saison 1 » | Ancien chemin | La page du titre s'ouvre, comme partout ailleurs |
| Compte à rebours « À suivre » qui continue en pause | Pause non prise en compte | Il attend |
| Source choisie à la main qui ne démarre pas : rien | Échec sans message | La raison s'affiche et la liste revient |
| Bon lien oublié quand Internet est coupé | Échec du réseau pris pour un lien mort | Le lien est gardé |
| Épisodes spéciaux lancés en saison 1 | Saison 0 perdue | Saison gardée |

## Catalogues et pages

| Ce qu'on voyait | Cause | Correction |
|---|---|---|
| Page d'un titre avec les saisons du titre d'avant | Anciennes listes affichées pendant le chargement | Cachées tant que les bonnes ne sont pas là |
| Recherche avec &, #, + ou % coupée | Texte mal transmis | Envoyé en entier |
| Rangée vide après un retour d'Internet | Réponse vide gardée | Relue |
| « Plus… » au bout d'une rangée ne faisait rien d'utile | Tuile de Kodi | Une page entière qui défile s'ouvre |

## Téléchargements, comptes premium, réglages, démarrage

- Clé USB pas encore prête : le téléchargement attend. Fichier de plus de 4 Go sur une clé FAT32 : un message l'explique.
- Real-Debrid, AllDebrid, Debrid-Link : le vrai hébergeur est reconnu pour choisir ; un abonnement fini est signalé une fois
  et n'est plus utilisé.
- Boutons des réglages qui ne faisaient rien (chaînes, extensions, sous-titres, profils) : la fenêtre se ferme et l'action part.
- Après une mise à jour, fermer « Nouveautés » ramène à l'accueil ; la question ne revient plus.
- « Qui regarde ? » reste après une mise à jour ; l'assistant attend que l'écran soit libre ; la première installation n'est
  plus annoncée comme une mise à jour.
- TV LG : un téléchargement lent d'Elementum n'est plus pris pour une panne.

## Essais

- **Tests automatiques** : 1426, tous passent, plus la vérification du code en Python 3.11 (celui de Kodi sur Android).
- **Dans Kodi 21 sur PC**, avec un vStream, un TMDB, un Trakt, un YouTube et des hébergeurs simulés : toutes les entrées du
  menu ; Mes listes → plateforme → Retour à la télécommande, au doigt et dans le profil Enfants ; Trakt en panne ; trois pages
  de titre de suite ; épisode suivant ; changement de source ; +10 s ; fin de série et suggestion ; TV (groupe vide, chaîne
  de Madagascar, chaîne hors antenne, Guide, zapping, chaîne morte) ; boutons des réglages ; mise à jour automatique de la
  2.23.1 à la 2.24.0, sans écran noir.
- **Pas essayé** : une vraie Mi Box, un téléphone, une TV LG, le vrai Trakt et le vrai YouTube (injoignables depuis la machine
  de test).

## Limites

- Les directs YouTube de Madagascar dépendent des chaînes : elles ne diffusent pas tout le temps.
- Sauter plus loin que la fin d'une vidéo : l'image peut rester fixe environ 20 s avant l'écran de fin.
- Retour pendant que vStream ouvre un lien : Kodi peut faire une pause de 5 s, 20 s si le serveur ne répond pas.
