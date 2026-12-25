# Relecture complète de Raketa Flow 2.21.1 → corrections de la 2.22.0

Relecture faite entre le 24 et le 25/12/2026, après tes messages et ta vidéo (reprise qui échoue, fenêtre de note de Trakt, écran noir en revenant sur Kodi). Quatre relecteurs indépendants ont chacun relu une partie du code : lecture, démarrage et fermeture, TV, catalogues et pages. Chaque défaut a ensuite été vérifié, par une expérience dans Kodi 21 ou par la lecture du code de Kodi 21, avant d'être corrigé.

## Lecture

| Ce qu'on voyait | Cause | Correction |
|---|---|---|
| Reprendre ou avancer faisait bugger la vidéo | La vidéo s'ouvrait au début, puis plusieurs sauts se suivaient. Kodi recevait le deuxième pendant le premier, et la suite était prise pour une coupure du réseau | La vidéo s'ouvre directement au bon endroit. Un seul saut, et l'avance rapide n'est plus prise pour une coupure |
| Kodi figé pour de bon | Clic sur un titre, Retour, puis un autre clic : le clic faisait attendre Kodi lui-même, et ses scripts se bloquaient entre eux | L'écran de chargement s'affiche dès le clic et la recherche se fait à côté. Kodi n'attend plus |
| L'accueil réapparaissait entre la recherche et la vidéo | L'écran de chargement appartenait à une fenêtre que Kodi fermait trop tôt | Il a sa propre fenêtre et reste jusqu'à la première image |
| Retour ignoré pendant l'ouverture | Aucune fenêtre ne recevait la touche à ce moment-là | Retour est toujours pris en compte |
| Un lien qui marche était jeté | Lien lent, serveur sans avance rapide et lien mort étaient traités pareil | Chaque cas est traité à part. Un lien n'est oublié que s'il est vraiment mort |
| Fausse fin d'épisode, reprise en boucle | Kodi annonce un lien mort comme un arrêt normal, et un saut refusé comme une fin | La position et la durée sont vérifiées avant de décider |
| Retour puis un autre titre : reprise et « Suivant » perdus | L'ancien lancement effaçait les informations du nouveau | Un lancement remplacé ne touche plus à rien |
| OK sur « Lecture » sans effet | Sur une petite box, la page met jusqu'à 5 s à savoir quel épisode reprendre | L'extension trouve elle-même quoi lancer |
| Barre de recherche bloquée à 4 % | Rien ne bougeait tant que vStream cherchait (jusqu'à 20 s) | Elle avance doucement et ne recule jamais |
| Avertissement « durée bien plus courte » jamais affiché | Condition que Kodi ne savait pas lire | Condition réécrite |
| Fenêtre « What Did You Think? » | Option de l'extension Trakt, allumée d'office | Coupée d'office. Un réglage la rallume |

**Français en premier** : VF, puis MULTI, puis les liens sans langue indiquée, puis le sous-titré. Le son français passe avant la qualité. La règle vaut pour vStream, les torrents, les liens partagés entre box et l'épisode suivant. Dans un fichier MULTI, Kodi lance la piste française.

## Ouverture et fermeture de Kodi

Quand on quittait Kodi avec Retour, l'extension mettait trop de temps à s'arrêter. Kodi l'attend sans limite : Android gardait alors une application à moitié fermée, d'où l'écran noir en la rouvrant. L'extension rend maintenant la main tout de suite et, sur Android et sur TV LG, le programme se termine vraiment.

## Catalogues et pages

- Deux rangées vides à la suite bloquaient la touche Bas. Les rangées suivantes se chargent quand même, et une rangée en panne est relue plus tard.
- **Sans Internet** : les rangées vides le disent, lancer un film affiche un message clair (avant : « les torrents trouvés étaient des faux »), et aucun lien n'est jugé mort. Quand la connexion revient, les rangées se remplissent seules.
- Un épisode pas encore sorti affiche sa date. Il n'est ni cherché ni préparé, et un clic dessus laisse la page ouverte.
- Listes Trakt et TV Time : jusqu'à 100 titres par rangée.
- Le numéro d'épisode n'est plus écrit deux fois dans « Continuer à regarder ».
- Le logo Raketa Flow remplace le carré gris quand l'affiche manque.

## TV

- La TV pouvait rester vide après une relance : Kodi rallumait l'extension avant de l'avoir arrêtée. Il a maintenant le temps de le faire, et une seconde relance suit si la liste reste vide.
- Une chaîne n'est plus cachée sur un seul délai dépassé.
- Deux chaînes du même nom ne se mélangent plus, et les tuiles de l'accueil retrouvent leur chaîne par son nom.
- Une nuit où GitHub rate presque tout, la liste de la veille est gardée.
- Environ 107 chaînes payantes repérées dans les listes publiques sont écartées.

## Nouveautés demandées

- **Petites icônes sans texte** sur les affiches : déjà vu, dans une liste, téléchargé, prêt.
- **« Mes séries en cours »** sur l'accueil, dans Séries et dans Animés : un clic ouvre la page de la série.

## Essais

