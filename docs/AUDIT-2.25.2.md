# Raketa Flow 2.25.2 : la langue des vidéos MULTI

Trois demandes : changer la langue d'une vidéo MULTI sans refaire la recherche, pouvoir avancer après ce changement, et un
bouton « Passer l'intro » plus discret. Le code a été relu trois fois par des relecteurs indépendants, puis essayé dans Kodi 21.

## Pourquoi ça bloquait

Une vidéo MULTI donne souvent chaque langue dans une liste à part. Le lecteur de Kodi téléchargeait **toutes** les langues en
même temps que l'image. Sur une connexion lente ou lointaine, le changement de langue restait donc figé ; Raketa Flow croyait
le lien mort et relançait la recherche. Les avances qui suivaient se bloquaient pour la même raison.

## Changer de langue

| Avant | Maintenant |
|---|---|
| Vidéo figée jusqu'à 45 s, puis « ce lien ne répond plus » et un autre lien | Même vidéo, même endroit, dans l'autre langue : 4 à 5 s sur une bonne connexion, environ 8 s sur une connexion lente |
| Avancer après le changement restait bloqué | Moins de 1 s sur une bonne connexion, 3 à 6 s sur une connexion lente |
| Démarrage d'une vidéo MULTI : 15 s sur une connexion lente | 7 à 8 s : une seule langue est téléchargée |
| Il fallait la rechoisir à chaque épisode | La langue est retenue pour toute la série (ou le film), pour chaque profil |
| L'écran montrait les étapes d'une recherche | Une seule ligne, par exemple « Son : Japonais, aussi pour les épisodes suivants » |

Dans le lecteur : bouton **Langue**, puis la langue voulue. La liste montre toutes les langues de la vidéo.

## La langue n'est pas dans la vidéo

- **Autre langue…**, en bas de la même liste, montre les autres liens du titre dans une autre langue. S'il n'y en a pas, la
  recherche se fait **pendant que la vidéo continue**, avec la petite jauge en haut à droite.
- Le lien choisi reprend au même endroit. S'il est mort, les autres liens de cette langue sont essayés, puis **la vidéo d'avant
  revient** au même endroit, avec un message. Les liens déjà connus comme morts sont marqués dans la liste.
- Aucun lien dans une autre langue : un message le dit et la vidéo continue.
- Pour revenir au français, choisis « Français » dans la même liste.

## Passer l'intro

Petite pastille sombre et transparente à la place du gros bouton blanc. Elle s'atténue encore après quelques secondes, reste
plus grande au doigt sur le téléphone, et **Retour** arrête la vidéo même quand elle est affichée.

## Corrigé aussi

- Quand la vidéo s'arrêtait pendant que la liste des sources était ouverte, un lien pouvait se lancer tout seul.
- La langue choisie pour un titre ne change pas celle des autres : le réglage de Kodi est remis après chaque vidéo.
- Un lien coupé reprend dans la même langue que celui que tu avais choisi.
- **Stop pendant la question « durée suspecte »** : une autre source partait toute seule. Plus maintenant.
- **Fenêtre « Échec de lecture » de Kodi** laissée par une vidéo abandonnée : elle retenait le titre suivant jusqu'à 45 s.

## À savoir

- Le changement de langue rouvre la vidéo : l'image s'arrête quelques secondes. Un fichier qui contient déjà toutes les
  langues (MKV) change sans se rouvrir.
- Si une langue n'a pas de son sur le serveur, la vidéo repart avec la liste entière et la langue que Kodi trouve.

## Essais

- **Tests automatiques** : 2179, tous passent, plus la vérification du code en Python 3.11 (celui de Kodi sur Android).
- **Dans Kodi 21 sur PC**, avec des vidéos en trois langues sur des serveurs simulés (rapides, lents, une seule connexion) :
  changement de langue à la télécommande, avances après le changement, Retour en plein changement, « Autre langue… » avec et
  sans autre lien, lien choisi mort, pastille de l'intro sur la box et au doigt.
- **Pas encore** sur une vraie box, un téléphone ni une TV LG, ni avec les vrais hébergeurs.
