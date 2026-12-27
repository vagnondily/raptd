# Raketa Flow 2.25.4 : analyse approfondie de la 2.25.3

Cette fois, l'analyse est partie de ce que **personne n'avait jamais essayé** : environ 5 700 lignes (un quart du code)
qu'aucun test n'exécutait. Elles ont été lancées une à une, avec de fausses pannes : fichier que la box refuse d'ouvrir,
mémoire pleine, box éteinte au mauvais moment, dépôt lent, GitHub qui hoquette. Chaque défaut a été vérifié par quelqu'un
d'autre avant correction, et les corrections ont été relues deux fois. En même temps, toutes les fenêtres de Kodi 21 ont été
ouvertes, et un programme a appuyé au hasard sur la télécommande.

## Fichiers de la box

| Ce qui se passait | Maintenant |
|---|---|
| **La box refuse un instant d'ouvrir un fichier (stockage qui cale, trop de fichiers ouverts), et tu ajoutes un titre, une ★ ou un profil à ce moment-là : toute la liste était remplacée par ce seul ajout** (téléchargements, « Mes listes », chaînes favorites, profils, choix de la TV) | Rien ne s'efface : l'ajout est refusé avec un message, et la liste reste entière |
| Deux ajouts en même temps : l'un des deux se perdait | Les deux sont gardés |
| **Box pleine** : le début de la liste TV ou une mise à jour à moitié copiée gardait la dernière place libre | Effacé tout de suite ; les restes de plus d'un jour partent au démarrage |
| Téléchargement avec une box pleine : pris pour supprimé, ou message répété | Il attend, c'est dit une fois, et il repart quand la place revient |
| Fichier abîmé pour de bon : chaque ajout échouait, sans fin | Il est mis de côté au bout de 10 minutes, et un nouveau est créé |

## Installation et extensions

- **Installation coupée** (box éteinte, Kodi fermé pendant les téléchargements) : il manquait la plupart des modules et
  l'assistant ne revenait jamais. Elle **reprend au démarrage suivant**, sans reposer les questions.
- Une étape ratée s'affichait « Tout est prêt », sans « Réessayer ».
- Installation finie en arrière-plan : la langue et l'accueil se rechargeaient **par-dessus le film** commencé entre-temps.
  Raketa Flow attend la fin du film.
- L'apparence et la langue étaient changées dans le mauvais ordre : Kodi remettait l'ancienne apparence tout seul.
- Tuile « Installer : … » : l'extension n'était pas reliée à Raketa Flow, une extension désactivée n'apparaissait nulle part,
  et Elementum répondait « dépôt indisponible » quand son dépôt mettait du temps.
- « Annuler » dans la fenêtre d'une mise à jour annule vraiment.
- Box pleine, ou TMDb Helper / Burst éteint à la main : les réglages suivants sont posés quand même.

## Lecture

- **Mauvaise source** et **Changer de source** : quand aucun torrent ne partait, l'accueil revenait sans un mot, alors que des
  liens étaient dans la même liste (et l'inverse). L'autre sorte est essayée, et si rien ne part, c'est dit.
- **Un torrent mort était relancé deux ou trois fois** pour le même clic (40 s à 5 min d'attente à chaque fois), et les autres
  n'étaient jamais essayés. Chacun est essayé une seule fois.
- **Petite box : Elementum était endormi juste après chaque torrent de plus de 20 minutes**, et l'épisode suivant attendait son
  réveil. Les 20 minutes comptent maintenant depuis la fin de la vidéo.
- **Films lancés depuis les menus d'Elementum** : ils n'étaient pas suivis (ni reprise, ni « Continuer à regarder »).
- Retour à la dernière seconde d'une recherche de torrents, ou un autre titre lancé : plus de fenêtre « Aucune source pour… »
  par-dessus.
- Une baisse de qualité automatique ne coupe plus le titre que tu viens de lancer.
- Hébergeur à une seule connexion qui répond une page d'erreur : mieux reconnu, donc avancer y marche mieux.
- Clé USB retirée pendant une vidéo : le cache d'avance était vidé deux fois, et des morceaux étaient téléchargés deux fois.
- **Retour en arrière pendant le compte à rebours** de la fin : l'épisode suivant partait quand même.
- Une série mise dans « À suivre » ouvrait une page vide au lieu de son épisode.
- Changer la vitesse d'une vidéo en pause ne faisait rien.
- **Calage du son** : pendant l'essai, l'ancienne valeur revenait toutes les 10 secondes.
- Fin d'un film de saga : un film qui ne sort que plus tard n'est plus proposé.

## TV

- **Guide TV** : une chaîne sans identifiant (« TF1 HD ») n'avait aucun programme. Le nom exact passe d'abord, un nom proche
  ensuite, et deux vraies chaînes (« Sport1 » et « Sport1+ ») ne sont plus mélangées.
- Listes illisibles : la raison est dite dans « Voir le dernier rapport », au lieu de rien.
- Une liste déjà dans une case, mais éteinte, est rallumée quand tu la choisis.
- Un pays choisi dont aucune chaîne ne marche aujourd'hui reste choisi.
- Recherche : une chaîne trouvée hors de la page TV s'ouvre avec les en-têtes que son serveur demande ; ni chaîne morte, ni
  chaîne masquée dans les résultats.
- Pays en anglais quand Kodi est en anglais.
- Réseau lent pendant une recherche : c'est dit, au lieu de « Aucun résultat ».

## Fenêtres et réglages

- **Neuf fenêtres de Kodi** (choix dans une liste, réglages d'une extension, gestion des chaînes…) : la flèche vers les boutons
  allait sur le dernier bouton utilisé, souvent « Annuler », et le clic perdait tes choix. Elle va toujours sur le premier.
- Page d'une extension et signets de la vidéo : parfois aucun bouton n'était choisi, et les flèches ne faisaient rien.
- Fenêtre des réglages ouverte : un bouton lisait l'ancienne valeur (« Premiumize — non connecté » juste après la connexion).
- Partage entre box : une panne passagère de GitHub pendant que tu tapes le code n'annule plus la liaison.
- « Mes listes » : une liste supprimée ne revient plus vide, et la rangée « Gérer mes listes » se met à jour.

## Essais

- Tests automatiques : 2 502, dont 175 nouveaux.
- Kodi 21 sur PC, avec des sites, des torrents et des chaînes simulés : toutes les fenêtres de réglages, le lecteur, la page TV,
  la page d'une extension, une source signalée mauvaise quand toutes les autres sont mortes, trois titres de suite depuis les
  menus d'Elementum, chaînes et films en alternance, et plusieurs minutes de touches au hasard.

## Ce qui n'a pas pu être essayé

- Rien sur une vraie Mi Box, un téléphone ou la TV LG, ni avec les vrais sites, le vrai Elementum et le vrai Trakt.
- Un film lancé depuis les menus d'Elementum ne peut pas être relancé tout seul si son torrent s'arrête : Raketa Flow n'a pas
  son adresse. Sa position est gardée.
- Si un seul site a une série et n'écrit pas son année, l'autre série du même nom peut encore partir.
