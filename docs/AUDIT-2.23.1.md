# Menu d'une carte (2.23.1) : relecture et corrections

Demande : « le menu de la carte n'est pas bien arrangé et on se perd dessus ».

## Avant

L'appui long mélangeait nos entrées et celles que Kodi ajoute toujours : une douzaine de lignes sans ordre,
plusieurs en double (« Lire », « Marquer comme vu », « Ajouter aux favoris »…), et le « Lire » de Kodi lançait le
titre sans passer par Raketa Flow.

## Maintenant

- Un tiroir à droite, avec le titre et l'épisode en haut, une icône par ligne et trois groupes : regarder, garder,
  ranger. Seules nos entrées s'affichent, et seulement celles qui servent pour cette carte.
- Une autre apparence que Raketa Flow garde le menu de Kodi, sans ligne en trop.
- Les chaînes de la TV de Kodi, les dossiers et les réglages gardent leur menu, avec le titre en haut.

## Défauts trouvés à la relecture, tous corrigés

| Défaut | Correction |
|---|---|
| « Marquer comme vu » sur l'épisode en cours pouvait laisser la série sur cet épisode, si un épisode plus loin avait été ouvert il y a longtemps | Seul l'épisode où en est vraiment la série compte |
| Un vieil épisode laissé en route revenait dans « Continuer » à la place de celui marqué vu ou retiré | La rangée suit le dernier épisode lancé de chaque série |
| Relancer un moment un épisode déjà vu faisait disparaître de « Continuer » l'épisode en cours, plus loin | Il reste, s'il suit un épisode vu |
| Le même film noté avec une autre année restait dans « Continuer », ou restait « vu » | Les deux notes changent ensemble |
| « Retirer de cette rangée » effaçait aussi l'endroit où l'on s'était arrêté | La carte est seulement cachée |
| Un titre remis à « pas vu » pouvait redevenir l'épisode en cours | Seuls comptent les épisodes vraiment lancés |
| Marquer un titre depuis l'accueil ne changeait pas sa page déjà ouverte avant | La page relit ses listes |
| « Lire » ou « Choisir une source » sur une affiche d'une page : la page restait devant l'écran de chargement | La page se ferme quand le chargement commence |
| « Mettre en pause » lu avant la fin d'un téléchargement le rendait illisible | Un choix qui n'a plus de sens rouvre le menu du moment ; la liste ouverte se relit quand l'état change (jamais pendant que Kodi attend une réponse) |
| Chaîne trouvée par la recherche : menu de Kodi, et « Ajouter aux favoris » qui retirait | Même menu que sur l'accueil |
| Animé : « Saisons et épisodes » ouvrait la page sans savoir que c'est un animé | L'information suit |
| Pointeur posé dans une zone vide du menu : la télécommande ne répondait plus | Tout l'écran répond ; un clic à côté ferme |
| Menu de Kodi (chaînes) rouvert sur la dernière ligne utilisée | Il s'ouvre toujours sur la première |
| « Ne plus suivre le profil … » coupé | Texte plus court et ligne plus large |
| Tuiles « Installer : … » avec le menu de Kodi | Une seule entrée : installer |
| Réglage « Lancer la lecture dès le clic » : menus de l'accueil pas à jour | Les rangées se relisent |

## Essais

- Tests automatiques : `tests/test_card_menu_2231.py`, au moins un par défaut.
- Kodi 21 sur PC : télécommande, souris (comme la Magic Remote), mode tactile à la souris, profil Enfants, français
  et anglais, apparence d'origine de Kodi, chaque entrée du menu lancée pour de vrai.
- Pas essayé : une vraie Mi Box, un téléphone, une TV LG.
