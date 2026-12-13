# Raketa Flow

Un skin Kodi léger, façon Netflix et Crunchyroll, pour les petites box Android TV comme la Mi Box. Son extension lance la meilleure source en un clic, enchaîne les épisodes, passe les intros, reprend là où tu t’étais arrêté et ne garde que les chaînes TV qui marchent.

- **Skin** `skin.raketaflow` : l’apparence (menu à gauche, rangées d’affiches, lecteur, TV, guide).
- **Extension** `plugin.video.raketaflow` : lecture en un clic, épisode suivant, reprise, catalogue vStream, TV IPTV, assistant d’installation.
- **Dépôt** `repository.raketaflow` : installe les deux, les met à jour, et ajoute le dépôt de vStream.

Kodi 21 (Omega) est nécessaire. L’installation pas à pas est dans [install/README.md](install/README.md).

![Écran de démarrage](docs/captures/01-demarrage.jpg)

## En images

Captures prises dans Kodi 21.2 (Omega), interface en français, avec un vStream simulé : les affiches et les vidéos sont des images de test.

| | |
|---|---|
| ![Accueil](docs/captures/02-accueil.jpg) Accueil : « Parce que tu as regardé… » | ![Top 10](docs/captures/03-top10.jpg) Top 10 du jour |
| ![Défilement continu](docs/captures/04-defilement-continu.jpg) Pages vStream mises bout à bout | ![Chargement](docs/captures/05-chargement.jpg) Recherche de la meilleure source |
| ![Reprise](docs/captures/06-reprise.jpg) Reprendre ou recommencer | ![Lecteur](docs/captures/07-lecteur.jpg) Lecteur et aperçu de l’épisode suivant |
| ![Épisode suivant](docs/captures/08-episode-suivant.jpg) Épisode suivant avec compte à rebours | ![Passer l’intro](docs/captures/09-passer-intro.jpg) Passer l’intro |
| ![Fin de film](docs/captures/10-fin-de-film.jpg) Suggestions en fin de film | ![TV en direct](docs/captures/11-tv-direct.jpg) TV en direct |
| ![Guide TV](docs/captures/12-guide-tv.jpg) Guide des programmes | ![Extensions](docs/captures/13-extensions.jpg) Mes extensions |
| ![Réglages](docs/captures/14-reglages.jpg) Réglages | ![Réglages du lecteur](docs/captures/15-reglages-lecteur.jpg) Réglages du lecteur |
| ![Installation](docs/captures/16-installation.jpg) Écran d’installation (la télécommande reste active) | |

## Ce que fait Raketa Flow

### Un écran simple

- **Menu à gauche**, comme sur Netflix et Crunchyroll : Rechercher, Accueil, Films, Séries, Animés, Documentaires, Replay, Mes extensions, TV en direct, Guide TV, Ma liste (Trakt, quand Elementum est installé) et Réglages. Fermé, il ne montre que les icônes ; il s’ouvre avec ←.
- **Accueil en rangées** : la grande image et le résumé du titre sélectionné, puis Continuer à regarder, « Parce que tu as regardé… », Top 10 du jour (avec les grands chiffres), Films à l’affiche, Séries populaires, Chaînes TV, Films populaires et Animés.
- **Même habillage partout** : dans les dossiers de vStream, d’Elementum ou d’autres extensions, le menu et le design restent. Films, séries et saisons s’affichent en affiches, les épisodes en vignettes, les menus en liste.
- **Défilement continu** : vStream découpe ses listes en pages. Raketa Flow les met bout à bout, et la suite se charge seule quand on approche de la fin, sans élément « Page 2 > ».
- **Écran de démarrage Raketa Flow** dès le lancement de Kodi : l’assistant remplace celui de Kodi.

### Lecture en un clic

On clique sur un film ou un épisode, et ça se lance. Raketa Flow cherche le titre dans vStream, rassemble les liens et les classe selon tes réglages :

1. la langue (par défaut : MULTI, puis VF, puis VOSTFR) ;
2. la qualité (par défaut : 720p au minimum, sans limite haute) ;
3. jamais de version filmée en salle (CAM, TS), sauf si tu l’autorises ;
4. tes hébergeurs préférés devant, ceux à éviter derrière.

Ensuite :

- **Les liens sont vérifiés avant la lecture** : les pages supprimées (« file not found », erreur 404, hébergeur fermé) passent en dernier.
- **Si aucune source n’atteint la qualité minimale**, Raketa Flow se rabat sur une qualité plus basse. Tu peux l’interdire : il ne lance alors rien et te propose de chercher toi-même.
- **Si un lien ne démarre pas** ou n’a pas de vidéo, le suivant est essayé automatiquement (5 essais de 30 s au plus, réglables). Si tous échouent, une fenêtre le dit et propose de choisir une source ou de chercher dans vStream.
- Le lien qui a marché est retenu pour la fois suivante. Pour choisir toi-même : menu contextuel du titre (touche Menu ou appui long sur OK), puis **Choisir une source**.

### Un lecteur complet, comme sur Crunchyroll

- **Barre d’options** en bas de l’écran : −10 s, Lecture/Pause, +10 s, Intro, Suivant, Épisodes, Audio, Sous-titres, Vitesse (0,8× à 1,5×), Source, Image et Arrêter. En direct : Chaîne −, Chaîne + et Guide TV.
- **Épisode suivant préparé à l’avance** : pendant que tu regardes, Raketa Flow trouve déjà un lien qui marche pour l’épisode suivant. Le bouton **Suivant** montre l’épisode et son état (recherche en cours, prêt). Il est grisé si aucune source ne marche pour cet épisode, et disparaît après le dernier épisode.
- **Enchaînement automatique** : 40 s avant la fin, une carte « Épisode suivant » apparaît avec un compte à rebours de 10 s, **Lire maintenant** et **Voir le générique**. Après 3 épisodes d’affilée sans toucher la télécommande, Raketa Flow demande « Tu regardes toujours ? ».
- **Passer l’intro** :
  - pour les animés, les temps exacts viennent d’AniSkip (MyAnimeList) ;
  - pour toutes les séries, Raketa Flow apprend : quand tu sautes l’intro avec le bouton **Intro**, il propose de la passer au même moment dans les épisodes suivants ;
  - le saut peut être automatique.
- **Fin de film** : des titres proches de celui que tu viens de voir (recommandations TMDB) sont proposés.
- **Sous-titres** : a4kSubtitles les télécharge automatiquement dans la langue de l’interface quand l’audio est dans une autre langue.

### Reprise et touche Retour

- **Retour pendant une vidéo ou une chaîne : la lecture s’arrête net** au lieu de continuer en arrière-plan. Désactivable dans **Réglages**.
- **Reprendre ou recommencer** : relancer un titre commencé ouvre une fenêtre avec l’image, la progression, **Reprendre à 1:13** et **Reprendre depuis le début**. Tu peux aussi choisir de toujours reprendre, ou de toujours repartir du début.
- **Continuer à regarder** montre ce qui est en cours. Un titre vu à plus de 92 % est considéré comme terminé, et une position n’est enregistrée qu’après 60 s de lecture.

### Chargement rapide

- **Mémoire de lecture** réglée par l’assistant : 64 Mo conseillés sur Mi Box (32 ou 128 Mo au choix), remplie 10 fois plus vite que la lecture. La vidéo prend de l’avance en arrière-plan et ne cale pas.
- **Torrents** : le cache d’Elementum peut aller sur une **clé USB**.
- **Écran de chargement** avec l’image du titre et la source en cours d’essai.

### TV en direct et guide des programmes

- **Écran TV** : la chaîne sélectionnée en grand, le programme en cours et le suivant, les groupes de chaînes en onglets et une grille de chaînes. Le bouton **Reprendre la dernière chaîne** relance la dernière regardée.
- **Guide TV** en grille (chaînes et heures), avec le détail du programme sélectionné. Il vient d’un fichier XMLTV, donné par une adresse web ou un fichier sur une clé USB.
- **Jusqu’à 6 listes M3U**. **Analyser les chaînes** les teste toutes :
  - les chaînes mortes sont écartées ;
  - les doublons sont fusionnés en gardant la meilleure version ;
  - les chaînes sous la qualité minimale sont écartées ;
  - le résultat est branché sur IPTV Simple.

  Le **rapport** dit ce qui a été gardé et pourquoi le reste a été écarté. L’analyse peut se refaire seule chaque jour ou chaque semaine.
- **Organisation façon iptv-org** :
  - **Ajouter des listes iptv-org** : choisis par pays, langue, catégorie ou région (Madagascar, France, Info, Jeunesse, Afrique…). Les adresses officielles d’iptv-org remplissent les cases libres.
  - **Rangement** par catégorie (Généralistes, Info, Sport, Jeunesse…), par pays ou par liste, avec tes pays en premier (par défaut `mg` : Madagascar en tête) et des chaînes numérotées.
  - Le guide annoncé dans l’en-tête des listes (`x-tvg-url`) est repris automatiquement.

Raketa Flow ne fournit **aucune liste de chaînes privée** :

- **Canal+** demande un abonnement : il n’en existe pas de version gratuite légale, et le projet n’en intègre pas. Pour le replay et le direct gratuits et légaux, l’assistant propose **Catch-up TV & More**.
- **Madagascar** : les listes publiques d’iptv-org contiennent peu de flux malgaches, souvent hors ligne. L’analyse garde ceux qui marchent le jour où elle passe.

### Trakt, Elementum, Burst et TMDb Helper

- **Ma liste** : séries en cours, liste Trakt, recommandations et tendances.
- **Elementum + Burst** sont réglés avec les mêmes règles que vStream : lecture automatique, pas de CAM, qualité minimale et maximale.
- **Sources de Burst**, au choix : toutes les sources publiques (par défaut), toutes les sources y compris les privées avec tes comptes, ou ne rien changer.
- **TMDb Helper** : Elementum devient son lecteur par défaut, avec les mêmes règles.

### Extensions intégrées

- **Mes extensions** (dans le menu) montre tes extensions vidéo installées, et les extensions conseillées à installer d’un clic : YouTube, Catch-up TV & More, Trakt, Elementum, Burst et TMDb Helper.
- **Ajouter à l’accueil Raketa** : dans n’importe quelle extension, le menu contextuel d’un dossier en fait une rangée de « Mes extensions » (jusqu’à 6). On la retire de la même façon.
- La liste des extensions conseillées et de leurs dépôts est lue en ligne (`partners.json` sur `main`) : une adresse qui change se corrige là, sans nouvelle version.

### Installation complète au premier lancement

L’assistant démarre seul la première fois. Tu le retrouves dans **Réglages → Assistant d’installation**, et **Réglages → Installer ou réparer les modules** installe ce qui manque sans reposer de questions.

Pendant l’installation, un écran montre chaque module (en attente, en cours, prêt, indisponible) avec la progression, et présente les fonctions de Raketa Flow en images (**← →** pour les faire défiler). La télécommande reste active : **Retour** laisse l’installation finir en arrière-plan. Un module introuvable est signalé tout de suite au lieu de faire attendre.

vStream, ses modules (`qrcode`, `requests`…) et Trakt sont aussi publiés dans le dépôt Raketa Flow (dossier `mirror/`) : ils s’installent même quand le dépôt officiel de Kodi ne répond pas.

L’assistant :

1. ajoute les dépôts nécessaires (vStream, Elementum, TMDb Helper) ;
2. installe la langue de Kodi, vStream, IPTV Simple, InputStream Adaptive, InputStream FFmpeg Direct et a4kSubtitles, puis les extras que tu choisis (YouTube, Catch-up TV & More, Trakt, Elementum + Burst, TMDb Helper) ;
3. règle vStream sur les vues Raketa Flow, ainsi qu’Elementum, Burst, TMDb Helper, les sous-titres, la mémoire de lecture et le clavier (AZERTY ou QWERTY selon la langue) ;
4. retire l’élément « .. » en haut des dossiers et installe l’écran de démarrage ;
5. propose de passer à l’apparence Raketa Flow.

### Plusieurs langues

L’interface existe en **français** et en **anglais**, au choix dans **Réglages → Langue de l’interface**. La langue de Kodi, le clavier et les sous-titres suivent. Pour ajouter une langue, il suffit d’une colonne de plus dans `tools/i18n/*.tsv`.

## Pensé pour la Mi Box

- **Rangées progressives** : 3 rangées au départ, les suivantes quand on s’en approche.
- **Cache des listes** de 6 h (réglable) : une rangée déjà vue s’affiche tout de suite.
- **Une seule liste par rangée**, sans bande-annonce ni vidéo d’arrière-plan.
- **Polices allégées** : Inter, limitée aux alphabets latin, grec et cyrillique.

## Réglages

**Réglages** (en bas du menu) regroupe :

- les réglages de l’extension, en 6 onglets : Lecture, Lecteur, Reprise et mémoire, TV en direct, Torrents et Trakt, Installation ;
- pour la TV : les listes iptv-org, l’analyse des chaînes, son rapport et le guide ;
- l’assistant, les extensions intégrées, Trakt, vStream, Elementum et le vidage du cache ;
- la langue, le clavier, les réglages de Kodi et **Revenir à l’apparence Estuary**.

## Tests

- **Tests automatiques** (`python3 -m pytest tests`, 25 tests). Ils couvrent :
  - le choix de la source ;
  - le repli quand aucune source n’atteint la qualité minimale, et l’absence de lecture quand ce repli est interdit ;
  - le cas où toutes les sources sont mortes ou sans vidéo ;
  - la vérification des liens, l’épisode suivant et le saut d’intro ;
  - le rangement IPTV et les pages vStream mises bout à bout.
- **Kodi 21.2 (Omega)** sur PC, interface en français, avec un vStream simulé. Ont été vérifiés :
  - la navigation et le défilement continu ;
  - la lecture en un clic, avec passage au lien suivant ;
  - le choix entre reprendre et recommencer, et la touche Retour qui arrête ;
  - l’épisode suivant préparé puis lancé seul, et le saut d’intro appris ;
  - les suggestions de fin de film, la TV et le guide ;
  - les extensions, les réglages et l’écran de démarrage.

## Limites connues

- Rien n’a encore été essayé sur une **vraie Mi Box**, ni avec les vrais sites de vStream.
- Le choix automatique repose sur ce que les sites écrivent dans le nom des liens (VF, MULTI, 1080p, CAM…). Un lien sans indication passe après les autres.
- **AniSkip** et les recommandations demandent Internet. Sans réponse, le bouton Intro et l’apprentissage restent disponibles.
- Le **guide TV** n’affiche que ce que fournit le fichier XMLTV, et beaucoup de listes n’en ont pas.
- Le dépôt Kodi et la liste des extensions conseillées sont lus sur la branche `main` de ce dépôt GitHub.

## Développement

```
skin.raketaflow/            le skin (1080i/, couleurs, polices, images, langues)
plugin.video.raketaflow/    l’extension (resources/lib/raketa/ ; fenêtres du lecteur dans resources/skins/)
repository.raketaflow/      le dépôt Kodi
packages/, addons.xml       les paquets générés (ne pas modifier à la main)
partners.json               extensions conseillées et leurs dépôts (lu en ligne par l’assistant)
mirror/                     copies de modules du dépôt officiel de Kodi (vStream, Trakt), voir mirror/README.md
docs/captures/              captures d’écran
tests/                      tests de l’extension (pytest)
tools/                      outils de génération
```

| Outil | Rôle |
|---|---|
| `python3 tools/gen_sections.py` | Génère `Includes_Sections.xml` (menu, rubriques, rangées) et `Timers.xml`. Pour changer une rangée, modifier `SECTIONS` dans ce script. |
| `python3 tools/make_po.py` | Écrit les fichiers de langue du skin et de l’extension à partir de `tools/i18n/*.tsv`. |
| `python3 tools/build_repo.py` | Construit les zips, `addons.xml`, `addons.xml.md5`, `index.html` et le zip du dépôt (`tools/build-repo.ps1` l’appelle sous Windows). |
| `python3 tools/make_brand.py` | Régénère le logo, l’icône, le fanart et l’écran de démarrage à partir de `tools/brand/raketa-flow-logo.jpg`. |
| `python3 tools/make_assets.py` | Régénère les icônes et les images du skin. |
| `python3 tools/make_fonts.py --src <dossier Inter>` | Régénère les polices allégées (Kodi n’affiche que les polices TrueType). |
| `python3 -m pytest tests` | Lance les tests de l’extension. |

Pour publier une mise à jour :

1. Augmenter la `version` dans le `addon.xml` concerné.
2. Lancer `python3 tools/build_repo.py`.
3. Pousser sur `main` : Kodi propose alors la mise à jour.
