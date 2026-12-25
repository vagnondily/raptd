# Raketa Flow 2.23.0 : « Nouveaux épisodes », les acteurs, et les défauts corrigés avant de publier

Travail du 25/12/2026. Deux idées choisies : la 1 (« Nouveaux épisodes ») et la 5 (« Clic sur un acteur »). Des relecteurs indépendants ont ensuite relu tout le code nouveau. Chaque défaut a été vérifié avant d'être corrigé, et chacun a maintenant son test automatique ou son essai dans Kodi 21.

## Ce qui est nouveau

- **Nouveaux épisodes** : une rangée sur l'accueil, juste après « Continuer à regarder », et une petite cloche sur l'affiche des séries concernées, partout.
  - Un épisode est annoncé le lendemain de sa date TMDB : le jour même, un clic ne trouverait souvent aucun lien.
  - La carte est le premier épisode que tu n'as pas vu, pas le dernier sorti. Un clic le lance.
  - Appui long → **Retirer de « Nouveaux épisodes »**.
- **Distribution** : la page d'un film ou d'une série montre les acteurs, avec leur photo et leur rôle. Un clic ouvre tous ses films et séries. Retour revient à l'acteur, puis à la page.

## Défauts trouvés et corrigés avant de publier

### Nouveaux épisodes

| Défaut | Correction |
|---|---|
| Un épisode repoussé d'un mois était annoncé « sorti » à sa première date | La fiche du jour passe avant la liste de la saison, lue la semaine d'avant |
| Un épisode sans date pouvait être annoncé | Sans date, il n'est pas annoncé |
| Animé dont TMDB regroupe, coupe ou renumérote les saisons : cloche bloquée, épisodes déjà vus annoncés, ou plus aucune annonce | Raketa Flow reconnaît les anciens numéros, et tout reprend dès qu'un épisode est vu sous les nouveaux |
| Nouvelle saison d'une série finie il y a plus de 6 mois : aucune annonce, ou annonce perdue au bout de 14 jours (vacances) | Annoncée si tu étais à jour, et la carte reste tant que tu n'as pas plus de 3 épisodes de retard. Une série abandonnée en route reste silencieuse |
| Retirer une carte faisait croire que ces épisodes étaient vus : plus tard, une carte sautait la fin de la saison | Un épisode retiré compte toujours comme pas vu |
| Retirer une série de « Continuer à regarder » la faisait revenir juste en dessous, avec l'épisode d'après | Tous les épisodes déjà sortis sont retirés. Le prochain sera annoncé |
| Box réglée quelques jours trop loin : épisodes annoncés avant leur sortie, et TMDB interrogé toutes les 10 minutes | La date de TMDB corrige celle de la box |
| Épisode quitté pendant le générique : il revenait comme « nouveau » | À 85 % de l'épisode, il compte comme vu |
| Un épisode déjà vu, relancé un moment, redevenait « à voir » | « Vu » est retenu |
| Après un démarrage, la cloche n'apparaissait qu'au changement de page | Elle est là dès la première rangée |
| « Retirer de « Mes séries en cours » » laissait la cloche sur l'affiche | La cloche part tout de suite |
| Une seule réponse bizarre de TMDB arrêtait toutes les séries et tout l'entretien au repos | Cette série attend, les autres continuent |
| Titre « Épisode 5 » sans image, alors que TMDB avait le vrai titre | Le titre et l'image du jour remplacent les anciens |
| Le menu de la carte n'avait pas « Choisir une source » | Il y est, comme pour les autres épisodes |

### Acteurs

| Défaut | Correction |
|---|---|
| Page vide pour un présentateur, un humoriste ou un réalisateur de séries | Leurs documentaires, émissions et séries réalisées y sont, après les rôles |
| Un rôle d'un seul épisode dans une série très connue passait devant ses films | Les rôles d'invité sont rangés après |
| TMDB lent à l'ouverture d'une page : plus jamais de distribution pour ce titre | Elle est redemandée à l'ouverture suivante |
| Un doigt pouvait toucher, sans le voir, un acteur du titre d'avant | La rangée ne répond qu'une fois à jour |
| Retour pendant le chargement, depuis un dossier, ramenait à l'accueil | Il ramène au dossier |
| Avec une musique ou une vidéo en fond, Retour depuis les films d'un acteur ne rouvrait pas la page | La page se rouvre |

### Défauts plus anciens, trouvés en route

| Défaut | Correction |
|---|---|
| Après une mise à jour automatique, l'accueil gardait les rangées de l'ancienne version, avec des titres comme « @shows » | L'accueil est refait dès que ses rangées ont changé. Si tu choisis une autre rubrique à ce moment-là, elle s'ouvre normalement |
| Retour pendant le chargement d'un dossier : on se retrouvait sur « Fichiers, Listes de lecture » de Kodi | On revient où l'on était, et la page d'un titre se rouvre |
| Dossier de liens ouvert depuis l'accueil : après la vidéo, Retour montrait aussi cette page de Kodi | Retour revient à l'accueil |
| TMDB muet : la page d'une série attendait plusieurs secondes pour chaque liste, donc 12 s et plus | On attend une seule fois ; le bouton « Continuer » se sert de ce qui est déjà sur la box |
| La petite fenêtre « Démarrage du gestionnaire… » de la TV clignotait à chaque démarrage de la TV | Elle ne s'affiche plus que si elle dure |

## Essais

**Dans Kodi 21 sur PC**, avec un faux serveur TMDB et un vStream simulé :

- rangée et cloche après un redémarrage ; clic sur la carte : le bon épisode part ; épisode fini : la carte disparaît et la suivante est choisie ;
- mise à jour automatique imitée (anciennes rangées en mémoire, puis apparence rechargée) : l'accueil reprend ses bonnes rangées ;
- page → acteur → film → autre acteur, puis Retour à chaque étape, depuis l'accueil et depuis un dossier ;
- serveur TMDB figé, puis coupé : message « Rien n'est arrivé pour l'instant · Réessayer », et distribution de retour à l'ouverture suivante ;
- mode tactile : toucher un acteur, puis le bouton Retour du rail ;
- mise à jour reçue pendant qu'on est dans un dossier, puis clic sur Films : Films s'ouvre et reste ;
- profil Enfants : aucune rangée de l'autre profil, listes filtrées ;
- dossier de liens ouvert depuis l'accueil et depuis un dossier : la vidéo part, et Retour ramène au bon endroit ;
- toutes les entrées du menu s'ouvrent sans erreur de Raketa Flow.

**Simulations** : 170 suites de séries tirées au hasard (épisodes hebdomadaires, soirées doubles, saisons entières, reports), jour par jour. La carte est toujours le premier épisode pas vu, jamais annoncé avant sa sortie, avec au plus 6 petites demandes par série et par jour.

**Tests automatiques** : 1104, tous passent.

## Ce qui n'a pas pu être vérifié

- Le vrai TMDB : la machine de test ne peut pas le joindre.
- Une vraie Mi Box, un téléphone et une TV LG.
- Un épisode vu sur une autre box ou marqué « vu » seulement dans Trakt n'est pas connu ici : sa carte peut rester jusqu'à 14 jours, sauf si tu la retires.
