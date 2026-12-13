# Raketa Flow

Un skin Kodi léger, façon Netflix, pour les petites box Android TV comme la Mi Box. Il s’accompagne d’une extension qui lance la meilleure source en un clic, reprend là où tu t’étais arrêté et ne garde que les chaînes TV qui marchent.

- **Skin** `skin.raketaflow` : l’apparence (menu à gauche, rangées d’affiches, TV, lecteur).
- **Extension** `plugin.video.raketaflow` : la lecture en un clic, la reprise, le catalogue tiré de vStream et le tri des chaînes IPTV.
- **Dépôt** `repository.raketaflow` : installe les deux et les met à jour.

Kodi 21 (Omega) est nécessaire. L’installation pas à pas est dans [install/README.md](install/README.md).

## Ce que fait Raketa Flow

### Un écran simple, à la Netflix

- **Menu à gauche** : Rechercher, Accueil, Films, Séries, Animes, Documentaires, Replay, TV en direct, Ma liste (Trakt) et Réglages. Fermé, il ne montre que les icônes. Il s’ouvre avec ← et la rubrique en cours est en orange.
- **Accueil en rangées** : une grande image et le résumé du titre sélectionné, puis une rangée à la fois (Continuer à regarder, Films à l’affiche, Séries populaires, Chaînes TV…). Changer de rubrique ramène sur la première rangée.
- **Même habillage partout** : en entrant dans les dossiers de vStream, d’Elementum ou de Raketa, on garde le menu et le design. Films, séries et saisons s’affichent en affiches, les épisodes en vignettes, et les menus en liste avec un panneau de détails.
- **Pas d’élément « .. »** en haut des dossiers : la touche Retour suffit. L’assistant règle cela.

### Lecture en un clic

On clique sur un film ou un épisode, et ça se lance. Raketa Flow cherche le titre dans vStream, ouvre les pages des sites, rassemble les liens et les classe selon tes réglages :

1. la langue (par défaut : MULTI, puis VF, puis VOSTFR) ;
2. la qualité voulue (par défaut : 720p au minimum, sans limite haute) ;
3. jamais de version filmée en salle (CAM, TS), sauf si tu l’autorises ;
4. les hébergeurs que tu préfères passent devant ; ceux à éviter (netu, uptobox…) passent derrière.

Si rien ne remplit les exigences, il se rabat sur une qualité plus basse, ce que tu peux interdire. Si un lien ne démarre pas, le suivant est essayé automatiquement (5 essais par défaut, 30 s maximum chacun). Le lien qui a marché est retenu pour la fois suivante.

Pour choisir soi-même, utilise le menu contextuel d’un titre (touche Menu, ou appui long sur OK) puis **Choisir la source**.

### Reprise et touche Retour

- **Retour pendant une vidéo ou une chaîne : la lecture s’arrête net** au lieu de continuer en arrière-plan. Tu peux désactiver ce comportement dans **Réglages → Retour pendant une vidéo**.
- La position est enregistrée à l’arrêt. Relancer le même titre reprend à cet endroit, 5 s avant, sans question par défaut. Tu peux choisir « Me demander » ou « Toujours depuis le début ».
- La rangée **Continuer à regarder** montre ce qui est en cours, avec « Il reste N min ». Elle disparaît quand il n’y a rien. Un titre vu à plus de 92 % est considéré comme terminé.

### TV en direct, façon Canal+

- Un écran dédié : la chaîne sélectionnée en grand avec le programme en cours, son avancement et « Ensuite à », les groupes de chaînes en onglets et une grille de logos. Les chaînes sans logo affichent leur nom.
- Le bouton **Reprendre la dernière chaîne**. Pendant le direct, l’OSD propose « Chaîne − » et « Chaîne + ».
- **Jusqu’à 6 listes IPTV** (M3U) dans les réglages de l’extension. **Analyser les chaînes** les teste toutes :
  - les chaînes mortes sont écartées ;
  - les doublons sont fusionnés en gardant la meilleure version ;
  - les chaînes sous la qualité choisie sont écartées ;
  - le résultat est branché sur IPTV Simple.
- Le **rapport** dit combien de chaînes ont été gardées, et pourquoi les autres ont été écartées.
- L’analyse se refait seule chaque jour ou chaque semaine, au choix.

Raketa Flow ne fournit **aucune liste de chaînes**. Utilise des listes que tu as le droit d’utiliser :

- **Canal+** demande un abonnement : il n’y a pas de version gratuite légale, et le projet n’en intègre pas.
- **Madagascar** : les listes publiques comme iptv-org n’ont pas de flux malgaches qui marchent aujourd’hui. Les chaînes malgaches qui diffusent en ligne le font sur leurs propres sites ou applications.

### Trakt avec Elementum et Burst

- La rubrique **Ma liste** (visible quand Elementum est installé) montre tes séries en cours, ta liste Trakt, les recommandations et les tendances.
- L’assistant règle Elementum et Burst avec les mêmes règles que vStream : lecture automatique, pas de CAM, qualité minimale et maximale.
- Dans **Réglages de l’extension → Torrents et Trakt**, tu peux choisir un **dossier sur une clé USB** pour le cache des torrents. Il soulage la mémoire de la Mi Box et évite les coupures.

## Pensé pour la Mi Box

- **Rangées progressives** : l’accueil charge 3 rangées. Les suivantes se chargent quand on s’en approche, au lieu de lancer 6 extensions à la fois.
- **Cache des listes** : 6 h par défaut, réglable. Une rangée déjà vue s’affiche tout de suite.
- **Une seule liste par rangée**, qui passe d’affiches à vignettes selon le contenu, et **pas de bande-annonce** ni de vidéo d’arrière-plan.
- **Polices allégées** : Inter, limitée aux alphabets latin, grec et cyrillique.
- **Mémoire tampon de lecture** réglée par l’assistant : 64 Mo conseillés sur Mi Box, 32 Mo ou 128 Mo au choix.

## Réglages

**Réglages** (en bas du menu) regroupe :

- **Langues, qualité, listes IPTV** : les réglages de l’extension, en 5 onglets (Lecture, Reprise et mémoire, TV en direct, Torrents et Trakt, Installation).
- **Analyser les chaînes TV** et **Rapport de la dernière analyse**.
- **Retour pendant une vidéo : arrêter**.
- **Assistant d’installation**, **Connecter mon compte Trakt**, **Réglages vStream**, **Réglages Elementum** et **Vider le cache des listes**.
- Les réglages de Kodi (lecteur vidéo ; langue, région, écran de veille ; système et réseau) et **Revenir à l’apparence Estuary**.

## Limites connues

- Les tests ont été faits sur PC, avec Kodi 20 et un **vStream simulé** : navigation, lecture en un clic avec passage au lien suivant, touche Retour, reprise, rangée « Continuer », écran TV et analyse IPTV. Rien n’a encore été essayé sur une vraie Mi Box ni avec Kodi 21.
- Le choix automatique repose sur ce que les sites écrivent dans le nom des liens (VF, MULTI, 1080p, CAM…). Un site qui n’indique rien est classé « inconnu », derrière les liens bien décrits.
- Le dépôt Kodi pointe sur la branche `main` de ce dépôt GitHub : il ne fonctionne qu’une fois ces fichiers sur `main`.

## Développement

```
skin.raketaflow/            le skin (1080i/, couleurs, polices, images)
plugin.video.raketaflow/    l’extension (resources/lib/raketa/)
repository.raketaflow/      le dépôt Kodi
packages/, addons.xml       les paquets générés (ne pas modifier à la main)
tests/                      tests de l’extension (pytest)
tools/                      outils de génération
```

| Outil | Rôle |
|---|---|
| `python3 tools/gen_sections.py` | Génère `Includes_Sections.xml` (menu, rubriques, rangées) et `Timers.xml`. Pour changer une rangée, modifier `SECTIONS` dans ce script. |
| `python3 tools/build_repo.py` | Construit les zips, `addons.xml`, `addons.xml.md5` et le zip du dépôt (`tools/build-repo.ps1` fait la même chose sous Windows). |
| `python3 tools/make_fonts.py --src <dossier Inter>` | Régénère les polices allégées (Kodi n’affiche que les polices TrueType). |
| `python3 tools/make_assets.py` | Régénère le logo, les icônes et les images du skin. |
| `python3 -m pytest tests` | Lance les tests de l’extension. |

Pour publier une mise à jour :

1. Augmenter la `version` dans le `addon.xml` concerné.
2. Lancer `python3 tools/build_repo.py`.
3. Pousser sur `main` : Kodi propose alors la mise à jour.
