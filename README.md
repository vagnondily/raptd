<p align="center"><img src="docs/banner.png" alt="Raketa Flow : le streaming en un clic, pensé pour la télécommande" width="100%"></p>

# Raketa Flow

Un skin Kodi léger et premium, pensé pour la télécommande, pour les petites box Android TV comme la Mi Box. Son extension lance la meilleure source en un clic, enchaîne les épisodes, passe les intros, reprend là où tu t’étais arrêté et ne garde que les chaînes TV qui marchent. Elle utilise aussi tes comptes premium (Real-Debrid…) et Elementum quand vStream ne trouve rien.

- **Skin** `skin.raketaflow` : l’apparence (menu à gauche, rangées d’affiches, lecteur, TV, guide).
- **Extension** `plugin.video.raketaflow` : lecture en un clic, épisode suivant, reprise, catalogue vStream, TV IPTV, assistant d’installation.
- **Dépôt** `repository.raketaflow` : installe les deux, les met à jour, et ajoute le dépôt de vStream.

Kodi 21 (Omega) est nécessaire. L’installation pas à pas est dans [install/README.md](install/README.md).

<p align="center"><img src="docs/demo.gif" alt="Démo : démarrage, accueil, bande-annonce pendant la recherche, reprise, épisode suivant, passer l’intro, TV en direct, profils" width="800"></p>

## Points forts

| | |
|---|---|
| ![Accueil](docs/captures/02-accueil.jpg)<br>**Un accueil en rangées**<br>Menu court à gauche (profil en haut), grande image du titre, « Sélection pour toi », Top 10 et tendances. | ![Bande-annonce](docs/captures/37-bande-annonce.jpg)<br>**Un clic, ça se lance**<br>Raketa Flow choisit la meilleure source pendant que la bande-annonce passe. |
| ![Page d’un film](docs/captures/48-page-film.jpg)<br>**Un clic, la page du titre**<br>Résumé, **Continuer** ou **Recommencer**, toute la saga et des titres proches. | ![Page d’une série](docs/captures/49-page-serie.jpg)<br>**Saisons et épisodes côte à côte**<br>Les saisons à gauche, les épisodes à droite ; un clic sur un épisode le lance. |
| ![Épisode suivant](docs/captures/08-episode-suivant.jpg)<br>**Les épisodes s’enchaînent**<br>Le suivant est prêt avant la fin, avec un compte à rebours. | ![Passer l’intro](docs/captures/09-passer-intro.jpg)<br>**Passer l’intro**<br>Temps exacts pour les animés, appris pour les autres séries. |
| ![Reprise](docs/captures/06-reprise.jpg)<br>**Reprendre ou recommencer**<br>Retour arrête net ; la reprise repart à la bonne minute. | ![TV en direct](docs/captures/11-tv-direct.jpg)<br>**TV en direct et guide**<br>Seules les chaînes qui marchent sont gardées, Madagascar en tête. |
| ![Pour toi](docs/captures/40-pour-toi.jpg)<br>**Pour toi**<br>Tes goûts analysés d’après ce que tu regardes : une grande sélection et des rangées par genre. | ![Plateformes](docs/captures/42-plateformes.jpg)<br>**Catalogues par plateforme**<br>Netflix, Prime Video, Disney+… chacune rangée par genre, plus tes listes Trakt. |
| ![Qui regarde ?](docs/captures/17-qui-regarde.jpg)<br>**Un profil par personne**<br>Reprises, listes et historique séparés, profil Enfants, code PIN. | ![Mise à jour](docs/captures/38-mise-a-jour.jpg)<br>**Toujours à jour**<br>Kodi installe les nouvelles versions tout seul ; Raketa Flow le dit quand rien ne joue, sans rien recharger. |

## En images

Captures prises dans Kodi 21.2 (Omega), interface en français, avec un vStream simulé : les affiches, les vidéos et la bande-annonce sont des images de test.

<details>
<summary><b>Voir les 47 captures</b></summary>

| | |
|---|---|
| ![Accueil](docs/captures/02-accueil.jpg) Accueil : « Sélection pour toi » | ![Top 10](docs/captures/03-top10.jpg) Top 10 du jour |
| ![Défilement continu](docs/captures/04-defilement-continu.jpg) Pages vStream mises bout à bout | ![Chargement](docs/captures/05-chargement.jpg) Recherche de la meilleure source |
| ![Reprise](docs/captures/06-reprise.jpg) Reprendre ou recommencer | ![Lecteur](docs/captures/07-lecteur.jpg) Lecteur et aperçu de l’épisode suivant |
| ![Épisode suivant](docs/captures/08-episode-suivant.jpg) Épisode suivant avec compte à rebours | ![Passer l’intro](docs/captures/09-passer-intro.jpg) Passer l’intro |
| ![Fin de film](docs/captures/10-fin-de-film.jpg) Suggestions en fin de film | ![TV en direct](docs/captures/11-tv-direct.jpg) TV en direct |
| ![Guide TV](docs/captures/12-guide-tv.jpg) Guide des programmes | ![Extensions](docs/captures/13-extensions.jpg) Mes extensions |
| ![Réglages](docs/captures/14-reglages.jpg) Réglages | ![Réglages du lecteur](docs/captures/15-reglages-lecteur.jpg) Réglages du lecteur |
| ![Installation](docs/captures/16-installation.jpg) Écran d’installation : chaque fonction montrée avec les vrais films et séries du moment (ici le film libre Big Buck Bunny, la machine de test n’ayant pas accès à TMDb) | ![Qui regarde ?](docs/captures/17-qui-regarde.jpg) « Qui regarde ? » : un profil par personne |
| ![Profil Enfants](docs/captures/18-profil-enfants.jpg) Profil Enfants : menu réduit, rangées pour enfants | ![Code PIN](docs/captures/19-code-pin.jpg) Code à 4 chiffres pour protéger un profil |
| ![Téléchargements](docs/captures/20-telechargements.jpg) Téléchargements hors connexion | ![Prêt](docs/captures/21-pret-et-telecharge.jpg) Badges « Prêt » et « Téléchargé » sur « Continuer » |
| ![Réglages premium](docs/captures/22-reglages-premium.jpg) Réglages → Premium | ![Ouverture](docs/captures/23-ouverture-accueil.jpg) Accueil préparé pendant l’écran d’ouverture |
| ![Recherche des liens](docs/captures/24-recherche-des-liens.jpg) Recherche des liens : étapes et pourcentage | ![Calage du son](docs/captures/25-calage-du-son.jpg) Calage du son avec la vidéo de test |
| ![Reprise des chaînes](docs/captures/26-chaines-reprise.jpg) Analyse des chaînes reprise après une coupure | ![Chargement](docs/captures/27-chargement-pendant-la-video.jpg) « Chargement… » quand la vidéo se fige |
| ![Connexion perdue](docs/captures/28-connexion-perdue.jpg) « Connexion perdue » : la vidéo repart toute seule | ![Reprise au retour du réseau](docs/captures/29-reprise-au-retour-du-reseau.jpg) Position gardée, reprise dès le retour du réseau |
| ![TV pendant l’analyse](docs/captures/30-tv-pendant-l-analyse.jpg) TV en direct pendant l’analyse des chaînes | ![Rapport d’arrêt](docs/captures/31-rapport-arret-brusque.jpg) Rapport d’un arrêt brusque de Kodi dans le Journal |
| ![Gestionnaire de chaînes](docs/captures/32-gestionnaire-de-chaines.jpg) Gestionnaire de chaînes de Kodi, habillé (il fermait Kodi avant la 2.7.0) | ![Page TV](docs/captures/33-tv-rechercher-mes-chaines.jpg) Page TV : Rechercher et Mes chaînes |
| ![Mes chaînes](docs/captures/34-mes-chaines.jpg) Mes chaînes : principales, masquées, pays affichés | ![Mode tactile](docs/captures/35-mode-tactile.jpg) Mode tactile : catalogues en pastilles et grille d’affiches, comme la page TV |
| ![Barre tactile](docs/captures/36-barre-de-lecture-tactile.jpg) Mode tactile : toucher la barre pour aller à un endroit | ![Bande-annonce](docs/captures/37-bande-annonce.jpg) Bande-annonce pendant la recherche des liens |
| ![Mise à jour](docs/captures/38-mise-a-jour.jpg) Après une mise à jour : « Raketa Flow est à jour », jamais pendant une vidéo | ![Menu tactile](docs/captures/39-menu-tactile.jpg) Mode tactile : toutes les rubriques en grosses tuiles |
| ![Pour toi](docs/captures/40-pour-toi.jpg) « Pour toi » : rangées par genre d’après tes visionnages | ![Marqueurs](docs/captures/41-marqueurs-et-plateforme.jpg) Page Netflix : marqueur « Vu » et barre de lecture sur les affiches |
| ![Plateformes](docs/captures/42-plateformes.jpg) Mes listes → Plateformes | ![Plateforme en mode tactile](docs/captures/43-plateforme-tactile.jpg) Page Crunchyroll en mode tactile, avec « S1 · E6 » sur la série en cours |
| ![Menu court](docs/captures/44-menu-court.jpg) Menu court : le profil en haut, l’essentiel ensuite | ![Explorer](docs/captures/45-explorer.jpg) Rangée « Explorer » de l’accueil : les autres rubriques en tuiles |
| ![Liste TV Time](docs/captures/46-liste-tv-time.jpg) Une liste TV Time ajoutée dans Plateformes | ![Explorer en mode tactile](docs/captures/47-explorer-tactile.jpg) « Explorer » en mode tactile |
| ![Débit de la connexion](docs/captures/50-debit-connexion.jpg) Débit de la connexion pendant la recherche des liens : général, réception ↓ et envoi ↑ (en haut une connexion rapide, en bas une connexion lente, en orange) | |

</details>

## Ce que fait Raketa Flow

### Un écran simple

- **Menu court à gauche** : ton **profil** en haut (pour changer de profil), puis Rechercher, Accueil, Films, Séries, Animés, Mes listes, TV en direct, **Réglages** et **Quitter**. Fermé, il ne montre que les icônes ; il s’ouvre avec ←.
- **Rangée « Explorer »** (2ᵉ rangée de l’accueil) : les autres rubriques en grandes tuiles, **Pour toi**, **Documentaires**, **Replay**, **Guide TV**, **Catalogue vStream**, **Mes extensions** et **Ma liste** (Trakt, quand Elementum est relié à ton compte Trakt). Une tuile ouvre la rubrique ; Retour ramène au menu, sur « Accueil ».
- **Accueil en rangées** : la grande image et le résumé du titre sélectionné, puis Continuer à regarder, Explorer, À suivre, « Parce que tu as regardé… », « La saga … », Top 10 du jour (avec les grands chiffres), Films tendance et Séries tendance (Trakt), Chaînes TV (tes favoris en premier), Films à l’affiche et Animés tendance.
- **16 rangées par rubrique**, chargées au fur et à mesure :
  - **Films** : à l’affiche, Top 10, tendances, populaires et box-office Trakt, puis par genre (action, comédie, horreur, science-fiction, thriller, famille, romance) et films français ;
  - **Séries** : tendances et populaires Trakt, puis par genre (policier, drame, comédie, science-fiction, action, mystère), K-dramas et séries françaises ;
  - **Animés** : Top 10 des animés, tendances, populaires et films d’animation japonais (Trakt), puis **par genre** : action, comiques, fantastiques et SF, dramatiques, mystère et suspense, pour toute la famille ;
  - **Documentaires** : documentaires populaires (Trakt) en tête.

  Dans chaque rubrique, la rangée **Par genre** vient juste après le Top 10 (2.16.0). Les rangées Trakt viennent des listes publiques de Trakt : **aucun compte n’est nécessaire**. Depuis la 2.16.0, Raketa Flow lit lui-même les rangées TMDB et Trakt, en un seul appel, avec la clé de vStream (bien plus rapide sur une Mi Box 2) ; au moindre souci, la rangée repasse par vStream. Un dossier que tu ouvres passe avant les rangées qui se chargent en fond, et une rangée qui n’arrive pas affiche **Réessayer** au lieu d’un dossier vide. Une rangée vide est simplement masquée.
- **Rubrique vStream** : tout le menu de vStream (Films, Séries, Japanimes, Documentaires, Dramas, sites…) dans le design Raketa Flow, sans quitter le skin.
- **Recherche rangée par catégories** : Films, Séries, Animés, Sagas, Chaînes TV et « Sur les sites », chacune avec son nombre de résultats.
- **Page d’un titre** (2.17.0) : **un clic sur un film ou une série ouvre sa page** (affiche, résumé, année, genre, durée, note), comme sur les grandes plateformes. La lecture part de là :
  - **film** : **Lecture** ; s’il est commencé, **Continuer** (« Il reste 12 min ») et **Recommencer** ; en dessous, **Toute la saga** (Dune, Dune : Deuxième partie…) dans l’ordre de sortie ;
  - **série ou animé** : **Lecture S1 · É1** si tu ne l’as jamais lancée, sinon **Continuer S2 · É5** (l’épisode en cours, ou le suivant s’il est fini) et **Recommencer** (depuis l’épisode 1). Continuer et Recommencer ne reposent pas la question « Reprendre ? » ;
  - **deux colonnes pour une série** : les **Saisons** à gauche, les **épisodes** de la saison choisie à droite (image, numéro, titre, résumé, « Vu » ou avancement). La page s’ouvre sur la saison et l’épisode à reprendre ; **un clic sur un épisode le lance** directement ;
  - **Tu pourrais aimer** : des titres proches ; un clic ouvre leur page.

  Les épisodes, **Continuer à regarder** et les **Téléchargements** se lancent toujours d’un clic, sans page. Pour retrouver la lecture directe partout : **Réglages → Lecture → Lancer la lecture dès le clic sur un titre (sans sa page)**. L’appui long → **Informations** ouvre aussi cette page.
- **Sagas** : sur un film qui fait partie d’une saga (Dune, Harry Potter…), le menu contextuel propose **Voir la saga**, et la rangée « La saga … » de l’accueil montre les autres opus dans l’ordre de sortie.
- **Mes listes** : tes listes de lecture (6 au plus), la file **À suivre** et la rangée **Plateformes** (voir plus bas). Le menu contextuel d’un titre propose **Lire ensuite** et **Ajouter à une liste**.
- **Même habillage partout** : dans les dossiers de vStream, d’Elementum ou d’autres extensions, le menu et le design restent. Films, séries et saisons s’affichent en affiches, les épisodes en vignettes, les menus en liste.
- **Défilement continu** : vStream découpe ses listes en pages. Raketa Flow les met bout à bout, et la suite se charge seule quand on approche de la fin, sans élément « Page 2 > ».
- **Écran de démarrage Raketa Flow** dès le lancement de Kodi (« powered by Kodi »), puis un écran d’ouverture avec une vraie barre de progression, son pourcentage et l’étape en cours.
- **Accueil préparé avant de s’ouvrir** : pendant l’écran d’ouverture, Raketa Flow charge les rangées de l’accueil qui manquent ou sont périmées (deux à la fois, celles qui manquent d’abord). L’accueil s’ouvre quand elles sont prêtes, au plus 20 s après (35 s sur une petite box) ; **OK** l’ouvre tout de suite. Avec plusieurs profils, « Qui regarde ? » passe d’abord et l’accueil est préparé pour le profil choisi. Ensuite, Films, Séries, Animés, Documentaires… se mettent à jour en arrière-plan, dans l’ordre du menu, quand la box ne fait rien.
- **Recherche avec suggestions** : pendant la frappe, des affiches de films et de séries (TMDB) apparaissent au-dessus du clavier, avec tes recherches récentes. **↑** pour y aller, **OK** pour lancer la recherche.
- **Pastille d’activité** en bas à droite : elle dit ce qui se passe en arrière-plan (chargement du catalogue, ouverture d’un dossier, réveil d’Elementum…) pour que l’écran ne paraisse jamais figé.

### Pour toi, marqueurs et plateformes

- **Marqueurs sur les affiches**, partout (accueil, rubriques, recherche, listes) :
  - **Vu** sur un film terminé ;
  - une **barre de lecture** sur un titre commencé ;
  - **S1 · E6** sur une série en cours (le dernier épisode lancé) ;
  - une petite icône en haut à droite : un **signet** pour un titre de tes listes, une **flèche de téléchargement** pour un titre téléchargé.

  Ils se mettent à jour tout seuls après chaque visionnage.
- **Pour toi** (tuile de la rangée « Explorer ») : Raketa Flow analyse ce que tu regardes (genres des films et des séries, ce qui est récent compte plus) et en tire :
  - **Sélection pour toi** : un grand mélange de tes genres préférés ;
  - des rangées **par genre** (« Action : films pour toi », « Drame : films pour toi »…), surtout des films, et des rangées de séries d’après les genres des séries que tu regardes ;
  - les titres **déjà vus** sont retirés.

  Sans historique, la rubrique propose des genres variés. Chaque profil a sa propre analyse ; le profil Enfants reste limité à ses genres.
- **Plateformes** (dans **Mes listes**) : Netflix, Prime Video, Disney+, Apple TV+, Canal+, Max, Paramount+, Hulu et Crunchyroll. Chaque plateforme ouvre sa page, dans le design de l’accueil :
  - films et séries populaires, nouveautés, mieux notés ;
  - des rangées **par genre** (films d’action, comédies, thrillers ; séries dramatiques, policières, de science-fiction) ;
  - Crunchyroll : animés populaires, nouveaux, mieux notés, films d’animation japonaise et animés par genre ;
  - la rangée **Listes Trakt : Netflix** (par exemple) : les listes publiques Trakt à son nom, les plus aimées d’abord.

  Les catalogues viennent de TMDB (« disponible sur ») et sont lus par vStream. Les noms sont écrits en texte sur les tuiles : aucun logo officiel. Le pays des catalogues se choisit dans **Réglages Raketa Flow → Lecture → Pays des catalogues des plateformes** (France par défaut ; Hulu est toujours lu aux États-Unis).
- **Tes listes Trakt et TV Time** : la tuile **Ajouter une liste Trakt…** de la rangée Plateformes demande une adresse. Elle accepte :
  - une liste trakt.tv, par exemple `https://trakt.tv/users/<nom>/lists/<liste>` (l’adresse `app.trakt.tv` marche aussi) ;
  - une liste TV Time, par exemple `https://tvtime.trakt.tv/lists/32385660?name=Amazon+Prime+Shows&owner=14164134` ;
  - un **profil** entier, par exemple `https://tvtime.trakt.tv/profile/<nom>/lists` ou `https://trakt.tv/users/<nom>/lists` : toutes ses listes publiques s’ajoutent.

  Chaque liste devient une tuile, avec ses films et ses séries ; un appui long sur la tuile la retire (elle ne revient pas, même ajoutée depuis un profil).

  **Mises à jour toutes seules** : le contenu des listes est relu toutes les 6 heures (comme les autres rangées, réglable dans **Réglages Raketa Flow → Reprise et mémoire → Garder les listes en cache**). Une fois par jour, Raketa Flow met aussi à jour leur nom et leur nombre de titres, et ajoute les **nouvelles listes** des profils suivis. Il n’y a rien à refaire.

### Lecture en un clic

On clique sur un film ou un épisode, et ça se lance. Raketa Flow cherche le titre dans vStream, rassemble les liens et les classe selon tes réglages :

1. la langue (par défaut : MULTI, puis VF, puis VOSTFR) ;
2. la qualité (par défaut : 720p au minimum, sans limite haute) ;
3. jamais de version filmée en salle (CAM, TS), sauf si tu l’autorises ;
4. tes hébergeurs préférés devant, ceux à éviter derrière.

Ensuite :

- **Les liens sont vérifiés avant la lecture** : les pages supprimées (« file not found », erreur 404, hébergeur fermé) passent en dernier.
- **Si aucune source n’atteint la qualité minimale**, Raketa Flow se rabat sur une qualité plus basse. Tu peux l’interdire : il ne lance alors rien et te propose de chercher toi-même.
- **Recherche limitée dans le temps** : dès qu’une bonne source est trouvée, Raketa Flow n’attend pas les sites lents plus de 12 s (35 s au plus en tout).
- **Si un lien ne démarre pas** ou n’a pas de vidéo, le suivant est essayé automatiquement (5 essais de 30 s au plus, réglables). Si tous échouent, une fenêtre le dit et propose de choisir une source ou de chercher dans vStream.
- **Si vStream ne trouve rien**, Elementum cherche en torrent (automatiquement, après confirmation ou jamais, au choix), avec les mêmes règles et sur l’écran de Raketa Flow : jamais de liste de sources à choisir. S’il ne trouve rien non plus, une fenêtre **« Aucune source pour … pour l’instant »** propose de **relancer la recherche** ou de **chercher dans vStream** toi-même, au lieu de relancer d’office toute la recherche de vStream.
- **Retour pendant la recherche** : elle continue en arrière-plan (une petite barre l’indique) et le titre se lance dès qu’il est prêt. Si tu choisis un autre titre entre-temps, Raketa Flow demande s’il faut le **lire après** (il passe dans À suivre) ou **maintenant**.
- **Qualité adaptative** : si la vidéo cale plusieurs fois, Raketa Flow passe à la source plus légère au même endroit. Quand la connexion redevient rapide pendant 10 minutes, il propose de revenir à la qualité d’origine. Désactivable dans les réglages.
- Le lien qui a marché est retenu pour la fois suivante. Pour choisir toi-même : menu contextuel du titre (touche Menu ou appui long sur OK), puis **Choisir une source**.
- **Quelle source joue ?** Dans le lecteur, sous le titre : « Source : uqload · 1080p · MULTI » ou « Torrent : <nom du torrent> », puis « ✓ durée vérifiée » ou « ! durée bien plus courte que le titre ». Si la vidéo est bien plus courte que le titre (un extrait, une bande-annonce ou un faux), Raketa Flow te demande : **Garder cette vidéo** ou **Autre source**.
- **Changer de source** : bouton **Source** dans la rangée du bas du lecteur. Depuis la 2.16.0, **la vidéo continue** pendant que Raketa Flow cherche les autres liens et torrents (petite jauge en haut à droite) ; quand ils sont prêts, la liste s’ouvre et tu choisis. Rien n’est lancé tant que Kodi attend encore un hébergeur (c’est ce qui faisait planter Kodi), et choisir la source qui joue déjà ne relance rien. **La source choisie est retenue** : c’est elle qui part la fois suivante, sur cette box et sur tes box reliées. **✕ Mauvaise source** écarte celle qui joue pour ce titre (sur toutes tes box reliées) et lance la suivante.
- **Lien retenu qui ne marche plus** (le tien ou celui d’une autre box) : il est retiré tout de suite (pour toutes tes box reliées) et la recherche normale prend le relais, avec tes règles. Il n’y a rien à faire.
- **Animés et torrents** : le lien ou le torrent qui a marché pour un épisode est retenu comme pour un film : le relancer ne refait pas la recherche. Pour l’épisode suivant, Raketa Flow cherche d’abord **le même genre de lien**, dans la même langue : le même site et le même hébergeur, ou un torrent de la même équipe (« [AnoZu] », « -ToonsHub »…) ; sinon, il passe aux autres, dans l’ordre habituel.
- **Saisons** : la saison 1 d'abord, les épisodes spéciaux (saison 0) à la fin, sous le nom « Épisodes spéciaux ».

### Un lecteur complet

- **Barre de progression qu’on fait défiler** : **↑** depuis les boutons, puis **← →** pour avancer ou reculer. Chaque appui ajoute un pas (10 s, 30 s, 1 min…), la position visée s’affiche, et la vidéo y saute une seule fois.
- **Commandes centrées qui se cachent seules** : après 5 s sans toucher la télécommande (15 s en pause). Elles restent si un menu Audio ou Sous-titres est ouvert.
- **Barre d’options** en bas de l’écran : −10 s, Lecture/Pause, +10 s, Épisodes, Audio, Sous-titres, Synchro son, Vitesse (0,8× à 1,5×), Source, Image et Arrêter. En direct : Chaîne −, Chaîne + et Guide TV.
- **Épisode suivant préparé à l’avance, sans couper la vidéo** (2.11.0, bouton en haut à droite depuis la 2.11.2) :
  - dès le début de l’épisode, Raketa Flow vérifie s’il y a une suite. S’il y en a une, le bouton **Épisode suivant** s’affiche **en haut à droite**, sous l’heure (▲ depuis la barre de lecture) ; sélectionné, il montre l’épisode et son état (« Appuyer : se prépare pendant la vidéo », recherche en cours, prêt). Il est grisé si aucune source ne marche pour cet épisode ; **sans suite (dernier épisode), il n’y a pas de bouton** ;
  - **à la moitié de l’épisode**, Raketa Flow cherche tout seul un lien qui marche pour l’épisode suivant. Une jauge ronde s’affiche en haut à droite quelques secondes, puis se replie en une **fine barre presque invisible** en haut à droite ; elle revient en entier quand les commandes du lecteur sont ouvertes, et disparaît quand c’est prêt ;
  - **Suivant pressé pendant l’épisode** (même avant la moitié) : la vidéo continue, la même jauge suit la recherche. **L’épisode n’est jamais coupé sans te demander** (2.16.0) : quand la suite est prête, une petite carte « La suite est prête » propose **Lire maintenant** ou **Continuer à regarder** (le lien reste prêt : **Suivant** le relance aussitôt). Pendant que la suite remplace la vidéo, son écran de chargement s’affiche (image, résumé, étapes), pas l’accueil ;
  - **durée suspecte** (épisode bien plus court que prévu) : si tu ne réponds pas à la question, l’épisode continue au lieu de passer à une autre source ;
  - la question « épisode suivant ? » de vStream, qui arrivait avant la moitié de l’épisode, est coupée : Raketa Flow s’en occupe.
- **Enchaînement automatique** : 40 s avant la fin, une carte « Épisode suivant » apparaît avec un compte à rebours de 10 s, **Lire maintenant** et **Voir le générique**. Après 3 épisodes d’affilée sans toucher la télécommande, Raketa Flow demande « Tu regardes toujours ? ».
- **Passer l’intro** (séries et animés seulement, jamais pour un film ni la TV) :
  - pour les animés, les temps exacts viennent d’AniSkip (MyAnimeList) : le bouton flottant « Passer l’intro » apparaît en bas à droite au bon moment ;
  - quand les commandes du lecteur sont ouvertes, pendant les 15 premières minutes d’un épisode, un bouton flottant **Passer l’intro** est posé au-dessus de la barre de lecture (2.11.2 ; il n’est plus dans la rangée de boutons). Il saute jusqu’à la fin de l’intro quand elle est connue, sinon de 85 s, et disparaît une fois l’intro passée ;
  - pour toutes les séries, Raketa Flow apprend : quand tu sautes l’intro avec ce bouton, il propose de la passer au même moment dans les épisodes suivants ;
  - le saut peut être automatique.
- **Fin de film** : des titres proches de celui que tu viens de voir (recommandations TMDB) sont proposés.
- **Sous-titres** : a4kSubtitles les télécharge automatiquement dans la langue de l’interface quand l’audio est dans une autre langue. Depuis la 2.16.6, rien ne s’affiche pendant la recherche (plus de fenêtre « a4kSubtitles — Searching… » au milieu de la vidéo) : Raketa Flow passe par l’API d’a4kSubtitles, dans un appel à part, et dit juste en bas de l’écran, 3 s, quels sous-titres il a ajoutés. Avec une vieille version d’a4kSubtitles sans API, l’ancienne fenêtre revient.
- **Audio, Sous-titres et Décalage** : choix de la piste audio, des sous-titres, de leur taille et de leur décalage (avance ou retard) sans quitter la vidéo.
- **Décalage des sous-titres** : dans le lecteur, **Audio et sous-titres → Décalage des sous-titres**. **←** et **→** les avancent ou les retardent de 0,1 s (au doigt : **‹** et **›**), **OK** ou **Retour** ferme. La valeur choisie s’affiche dans le panneau. Pendant l’intro d’un épisode, le bouton « Passer l’intro » s’efface le temps du réglage.

### Son calé sur l’image

Sur certaines installations (barre de son, enceinte Bluetooth, son de la TV), le son arrive toujours un peu après l’image, dans toutes les vidéos et toute la TV. Raketa Flow le règle une fois pour tout Kodi :

- **Réglages → Lecteur → Son → Régler le calage du son (test bip + flash)** : une vidéo fait un flash blanc et un bip chaque seconde. **←** avance le son, **→** le retarde, par pas de 25 ms, jusqu’à ce que le bip tombe pile sur le flash. **OK** garde le réglage.
- Le même panneau s’ouvre **pendant une vidéo** (bouton **Synchro son** du lecteur, ou **Décalage audio** dans le panneau Audio), pour régler sur quelqu’un qui parle. **Retour** annule.
- Le réglage gardé s’applique à **chaque lecture** : films, séries, TV en direct et Elementum, même si Kodi avait mémorisé un autre décalage pour un fichier.
- **Son qui démarre et s’arrête avec l’image** : Raketa Flow garde la sortie audio de Kodi éveillée en continu. Sinon, la barre de son ou la TV se rendort entre deux sons, et le début de chaque son est coupé ou en retard. Les **sons de navigation** (clics des menus) sont coupés par défaut ; ils se remettent dans les réglages.
- **Un réglage par box** : le calage est gardé dans la box où il a été fait. Si une seule box a le son en retard (par exemple une Mi Box 2 en bas, alors que la Mi Box S en haut est bonne), règle-le sur celle-là seulement ; l’autre reste à 0. Le retard dépend de la box, de sa version d’Android et de la TV ou de la barre de son branchée dessus.
- Si un peu de son continue après l’arrêt d’une vidéo, il vient de la mémoire de l’enceinte ou de la barre de son (surtout en Bluetooth) : un câble HDMI ou optique le supprime.

### Reprise et touche Retour

- **Retour pendant une vidéo ou une chaîne : la lecture s’arrête net** au lieu de continuer en arrière-plan, et l’écran d’où tu venais réapparaît tout de suite (plus d’écran noir depuis la 2.3.0). Désactivable dans **Réglages**.
- **Reprendre ou recommencer** : relancer un titre commencé ouvre une fenêtre avec l’image, la progression, **Reprendre à 1:13** et **Reprendre depuis le début**. Tu peux aussi choisir de toujours reprendre, ou de toujours repartir du début.
- **Quitter Kodi proprement** : bouton **Quitter** dans le menu (fermer ou redémarrer Kodi, redémarrer ou éteindre la box), ou **appui long sur Retour** depuis l’accueil. Android ne laisse pas une application intercepter la touche Accueil de la télécommande.
- **Continuer à regarder** montre ce qui est en cours. Un titre vu à plus de 92 % est considéré comme terminé, et une position n’est enregistrée qu’après 60 s de lecture.

### Coupure du réseau pendant une vidéo

- Si l’image se fige parce que la connexion ralentit, un écran **« Chargement… »** s’affiche par-dessus la vidéo au bout de quelques secondes, au lieu d’une image figée sans explication.
- Si rien ne revient au bout de 15 s, il devient **« Connexion perdue »** : la vidéo repartira toute seule au retour du réseau, et **Retour** arrête.
- Quand Kodi abandonne la vidéo, la position est gardée (elle reste dans **Continuer à regarder**) et une pastille « Connexion perdue · reprise dès son retour » reste affichée. Dès que le réseau revient, la vidéo **repart toute seule au même endroit**, sur le même lien puis sur les autres liens déjà trouvés, sans nouvelle recherche. Une chaîne TV coupée est relancée de la même façon.
- Raketa Flow attend le retour du réseau jusqu’à 15 minutes et fait 3 essais. Sans succès, il le dit, et le titre reste dans **Continuer à regarder**. Si tu lances autre chose entre-temps, il n’y touche pas.
- Désactivable dans les réglages de Raketa Flow, onglet **Lecture** : « Reprendre tout seul après une coupure du réseau ».
- La barre « PVR manager starting up » que Kodi affichait à chaque démarrage est masquée : la TV se prépare en silence et la pastille d’activité dit ce qui se passe.

### Arrêts brusques de Kodi

- Si Kodi s’est fermé sans passer par **Quitter** (Android qui le ferme faute de mémoire, box débranchée, plantage), Raketa Flow le signale au démarrage suivant.
- Un **rapport** apparaît en tête de **Réglages → Journal de Raketa Flow** : l’heure du dernier signe de vie, ce qui tournait (vidéo, chaîne TV, écran ouvert), la mémoire libre juste avant et les dernières erreurs du journal de Kodi. Sans erreur dans le journal, c’est en général Android qui a fermé Kodi.
- **Kodi fermé pendant qu’il ne servait pas** (2.16.3) : sur un téléphone, Android ferme Kodi resté en arrière-plan ; une box peut aussi être débranchée la nuit. Quand Kodi est relancé plus de 30 minutes après son dernier signe de vie, sans aucune erreur dans son journal et sans vidéo ni chaîne en cours, ce n’est plus présenté comme un plantage : pas de message au démarrage, pas de cache vidé, pas de mode prudent, rien dans **EN BREF**. Une ligne le note quand même dans les détails du journal.
- L’analyse des chaînes se met en pause quand la mémoire de la box est presque pleine, et reprend quand elle se libère.
- **Récupération automatique** (2.15.0) : au démarrage qui suit un arrêt brusque, Raketa Flow vide les fichiers temporaires de Kodi, retire les listes enregistrées abîmées (elles se rechargent seules) et refait le cache de vStream s’il est abîmé. Un message dit ce qui a été fait. Si Kodi replante dans les 30 minutes, Raketa Flow passe en **mode prudent** pendant 30 minutes : accueil ouvert sans préparation, pas de bande-annonce, pas de torrents préparés en avance, analyse des chaînes reportée.
- **Kodi figé** (écran noir ou immobile) : Raketa Flow vérifie toutes les 5 s que Kodi répond. S’il ne répond plus depuis 3 minutes, il le note puis ferme Kodi (comme « Forcer l’arrêt »), pour que tu puisses le relancer proprement ; le démarrage suivant vide le cache. Réglages de l’extension, onglet **Box et performances** : **Vider le cache après un plantage** et **Fermer Kodi s’il reste figé 3 min**.
- **Écran noir après une mise à jour** (2.17.2) : pendant une mise à jour, Kodi retire l’apparence (écran noir) et ne la remet qu’à la fin de l’installation. L’apparence exigeait la version exacte de l’extension : Kodi attendait, écran noir, que l’extension finisse de s’installer, et l’écran restait noir si cela échouait (il fallait forcer l’arrêt de Kodi). Maintenant :
  - l’apparence ne dépend plus de la version exacte de l’extension, donc l’écran noir ne dure que le temps de copier ses fichiers (une fraction de seconde sur PC) ;
  - l’ancien service de Raketa Flow s’arrête en moins d’une seconde (avant, plus de 5 s, puis Kodi le tuait) ;
  - après la mise à jour, l’apparence n’est plus rechargée une seconde fois : le message dit « Raketa Flow est à jour, tout est déjà appliqué » ;
  - l’analyse des chaînes, le ménage et le partage attendent 2 minutes, pour ne pas tout faire pendant que Kodi recharge l’accueil ;
  - **filet de sécurité** : l’apparence donne un signe de vie au service. S’il n’en a plus depuis 20 s alors que tu appuies sur la télécommande, que rien ne joue et que Kodi n’installe plus rien, Raketa Flow remet l’apparence tout seul et le dit (« Écran noir réparé »). Si Kodi s’arrête pendant cet écran noir, le journal l’explique au démarrage suivant.
- **Plus de « Playback failed »** (2.15.1) : Kodi affichait ce message quand une lecture échouait plus de 20 s après le clic (longue recherche vStream puis Elementum qui ne trouve rien), ou dès le titre suivant après un premier échec dans la même séance (par exemple après une bande-annonce). Raketa Flow écrit deux réglages dans `advancedsettings.xml` de Kodi (`playlistretries` à -1, `playlisttimeout` à 0) pour qu’il ne l’affiche plus ; les autres réglages du fichier sont gardés, et un fichier illisible n’est pas touché. Kodi ne lit ce fichier qu’au démarrage : **quitte et relance Kodi une fois** après la mise à jour.
- **Erreur imprévue de Raketa Flow** (2.15.0) : elle n’arrête plus tout. La bande-annonce s’arrête, Kodi reçoit sa réponse (plus d’attente sans fin) et un message court dit où lire le détail. L’erreur est notée dans le journal avec le titre, le fichier et la ligne.
- **Extension TV d’un autre fournisseur qui échoue en boucle** (2.15.0) : une extension TV de Kodi qui ne trouve pas son serveur (par exemple DVBViewer, ou TVHeadend sans serveur) bloque toute la TV de Kodi. Après 10 échecs, Raketa Flow la désactive et le dit ; tu peux la rallumer dans **Extensions › Mes extensions › Clients PVR**. Réglage : **Désactiver une extension TV qui échoue sans cesse**. L’extension TV de Raketa Flow n’est jamais touchée.
- **Fenêtres de Kodi toutes présentes** (2.7.0) : quand un skin n’a pas une fenêtre que Kodi demande, Kodi affiche un écran noir, la marque comme invalide jusqu’au redémarrage, puis se ferme quand on la rouvre. C’était le cas de **Gérer… → Gestionnaire de chaînes** (vidéo de la Mi Box 3rd S). Le skin a maintenant toutes les fenêtres de Kodi 21 : gestion des chaînes et des groupes TV, recherche TV, infos d’un programme et d’un enregistrement, minuteries, et une fenêtre simple pour les plus rares (musique, photos, jeux…).

### Chargement rapide

- **Mémoire de lecture** réglée par l’assistant : 64 Mo conseillés sur Mi Box (32 ou 128 Mo au choix), remplie 10 fois plus vite que la lecture. La vidéo prend de l’avance en arrière-plan et ne cale pas.
- **Torrents** : le cache d’Elementum peut aller sur une **clé USB**.
- **Lancement éclair** : une source idéale (ta 1re langue, la bonne qualité, un hébergeur fiable) est lancée après 3 s de recherche, sans attendre les sites lents.
- **Hébergeurs appris** : Raketa Flow retient les hébergeurs qui démarrent vite et ceux qui échouent souvent, et essaie d'abord les fiables.
- **Box puissante** : les torrents se préparent pendant la recherche vStream (réglage dans l'onglet **Lecture**), pour démarrer tout de suite si vStream n'a rien.
- **Liens de tes autres box** : un titre déjà trouvé par une autre de tes box se lance sans recherche (voir ci-dessous).
- **Chargement animé Raketa Flow** (2.15.0) : trois orbites néon (cyan, violet, orange) tournent autour du cactus pendant la recherche des liens, pendant les attentes de Kodi (« Patiente… »), quand le réseau coupe (« Chargement… ») et sur l’écran d’ouverture. Ce sont des images fixes que Kodi fait tourner : rien de lourd pour une Mi Box 2. Elles se régénèrent avec `python3 tools/make_loader.py`. Depuis la 2.16.5, plus de fond derrière la fenêtre « Chargement… » : les orbites néon flottent seules, le texte garde une ombre. Pendant une vidéo, un halo rond à peine visible (`loader/halo.png`) aide le texte sur une image claire.
- **Écran de chargement** pendant la recherche de la source : l’image du titre, son logo, l’année, le genre, la durée, la note, le résumé, tes critères (langues, qualité minimale, compte premium) et l’avancement en clair, pour qu’on ne croie jamais que l’outil a planté :
  - les **3 étapes** (✓ faite, ● en cours) : Recherche du titre, Analyse des sites, Vérification et lancement ;
  - un **pourcentage** à côté de la barre, qui ne fait qu’avancer ;
  - **la bande-annonce** du titre à droite (2.9.0), pendant que Raketa Flow cherche : elle vient de TMDB et passe par l’extension YouTube. Elle s’arrête d’elle-même dès que la vidéo est prête, et ne compte ni dans « Continuer à regarder » ni dans l’historique. Le cadre ne s’affiche qu’une fois l’image en route ; si YouTube ne donne rien, le film n’attend que quelques secondes et les bandes-annonces sont mises en pause pendant 6 heures (2.10.1). **Réglages → Lecture → Bande-annonce pendant la recherche des liens** : avec le son, sans le son ou désactivée. Quand le lien est déjà connu, la vidéo démarre tout de suite, sans bande-annonce. Ce réglage se fait **sur chaque box** : sur une box lente, mets **Désactivée** si la recherche des liens te semble plus lente. L’image noire avec seulement le son, sur Android, est corrigée (2.11.0) ;
  - **le débit de ta connexion** (2.18.0), en petite infographie tout en bas :
    - **Général** : une note (Excellente, Bonne, Moyenne, Faible, Très faible) avec des barres de signal, et la qualité que ta connexion permet (« assez pour la 1080p »). En **orange** si c’est trop juste pour ta qualité minimale (« trop juste pour ta qualité minimale (720p) ») ;
    - **↓ Réception** et **↑ Envoi**, en Mbit/s.
    
    Raketa Flow le mesure lui-même au début de la recherche, en arrière-plan, sans la ralentir : au plus 2 Mo reçus en 2,5 s, puis 64 Ko et au plus 2 Mo envoyés (environ une seconde d’envoi : beaucoup moins sur une connexion d’envoi lente, depuis la 2.18.1). Le serveur de test de débit de Cloudflare (`speed.cloudflare.com`, proche de la box) reçoit et renvoie des octets au hasard, rien de personnel ; s’il ne répond pas, la réception est mesurée sur la liste de chaînes de Raketa Flow (GitHub) et l’envoi reste « — ». **En direct** (2.18.2) : un point rouge « EN DIRECT » pulse à côté de « Général » ; les chiffres bougent pendant la mesure, puis tant que l’écran de recherche reste affiché, la réception se remesure toutes les 10 s et l’envoi toutes les 30 s (au plus 8 fois par recherche, 2 Mo au plus à chaque fois). Une mesure de moins de 10 minutes s’affiche tout de suite, avant la suivante. Sans connexion au serveur de test, l’infographie dit « non mesuré » au lieu de garder un ancien chiffre (2.18.1). Pour la couper (connexion mobile limitée) : réglages de l’extension → onglet **Lecture** → **Mesurer le débit de la connexion (réception, envoi) pendant la recherche des liens** ;
  - ce qui se fait en ce moment : « Recherche sur Coflix, French Stream · Analyse des sites : 3/5 · 4 sources prêtes », puis « Source 1/3 : uqload · 1080p · MULTI ». Quand vStream ne donne pas d’image ni de résumé, Raketa Flow va les chercher sur TMDB ; en attendant, un fond Raketa Flow remplace l’écran noir.

### Partage entre mes box

Tes box (et ton téléphone) se passent les liens qui marchent : un film trouvé sur la Mi Box 3rd S démarre sans recherche sur la Mi Box 2.

- **Ce qui est partagé** : seulement les liens vStream et les torrents qui ont marché, les sources signalées mauvaises et la fiabilité des hébergeurs. **Jamais** ce que tu as vu, ta position de lecture, tes profils ni tes listes.
- **Où** : dans un **gist secret** de ton compte GitHub (jamais dans ce dépôt public), **chiffré** avec un code de partage de 12 chiffres. Sans ce code, le gist est illisible, même pour GitHub.
- **Un seul code pour toutes tes box** : la première box le crée et l'affiche ; chaque autre box le demande une fois. Il reste visible dans **Relier ou gérer mes box… → Voir le code de partage**.
- **Automatique** : une box envoie ce qu'elle trouve 20 s après, et lit ce que les autres ont trouvé toutes les 30 minutes (jamais pendant une vidéo). **Synchroniser maintenant** le fait tout de suite.
- **Lien mort** : s'il ne démarre plus, il est retiré pour toutes tes box et la recherche normale prend le relais.
- **Sûr** : une box n'accepte que des données chiffrées et signées avec ton code, et seulement des liens de lecture vStream et des torrents ordinaires. Un gist abîmé, modifié sans le code ou illisible est ignoré sans rien effacer.
- **Tes règles d'abord** : un lien venu d'une autre box n'est utilisé que s'il respecte les règles de cette box (langue, qualité minimale et maximale). Sinon, la recherche normale se fait.
- **Savoir si la box est reliée** : la ligne **État du partage** (réglages de l'extension, onglet **Reprise et mémoire**) affiche par exemple « Reliée · compte moi · 2 box · 15 liens », ou « Non reliée ». Le menu **Relier ou gérer mes box…** montre aussi l'heure du dernier échange et **Mes box reliées**, la liste de tes box avec le dernier échange de chacune. **Renommer cette box** lui donne un nom clair (Salon, Chambre, Téléphone…).
- **Où le régler** : réglages de l'extension, onglet **Reprise et mémoire**, partie **Partage entre mes box**. **Relier ou gérer mes box…** ouvre le menu du partage. **Utiliser les liens trouvés par mes autres box** se coupe à tout moment ; **Délier cette box** l'arrête sur cette box seulement.

**Relier une box** :

1. Sur la box : **Relier ou gérer mes box… → Relier cette box**.
2. Sur ton téléphone, ouvre **github.com/login/device** et tape le code affiché par la box. L'appli GitHub « Raketa Flow » ne demande que l'accès aux gists.
   **Connecte-toi avec le même compte GitHub sur toutes tes box** : le gist est rangé dans ce compte. N'importe quel compte convient, pas forcément celui qui a créé l'appli.
3. **Première box** : elle affiche le code de partage, note-le. **Autres box** : tape ce code. Il reste visible sur une box déjà reliée, dans **Relier ou gérer mes box… → Voir le code de partage**.
4. Un message confirme « Cette box est reliée », et la ligne **État du partage** passe à « Reliée ». La nouvelle box apparaît dans **Mes box reliées** sur toutes tes box.

Si la box affiche « Cette box n'est pas reliée » juste après la connexion GitHub, mets Raketa Flow à jour (2.14.3 ou plus récent) et refais « Relier cette box » : les versions d'avant ne gardaient pas la connexion faite depuis la fenêtre des réglages.

Code oublié : sur une box non reliée, après trois codes faux, Raketa Flow propose de **recommencer le partage avec un nouveau code**. Les liens déjà partagés sont effacés et tes autres box devront être reliées à nouveau.

### TV en direct et guide des programmes

- **Écran TV** : la chaîne sélectionnée en grand, le programme en cours et le suivant, les groupes de chaînes en onglets et une grille de chaînes. Le bouton **Reprendre la dernière chaîne** relance la dernière regardée.
- **Guide TV** en grille (chaînes et heures), avec le détail du programme sélectionné. Il vient d’un fichier XMLTV, donné par une adresse web ou un fichier sur une clé USB.
- **Liste Raketa Flow vérifiée chaque jour** : chaque nuit, GitHub teste les chaînes de 7 listes publiques (iptv-org Madagascar, France et Afrique, Broadcast Atlas, Nexonic, M3U Player Pro), retire les mortes, les doublons et **toutes les chaînes payantes**, puis publie la liste rangée sur la branche [`iptv-list`](https://github.com/vagnondily/raptd/tree/iptv-list) avec un rapport. Depuis la 2.8.0, elle est **intégrée d’office**, en plus de tes 6 listes et sans prendre de case : réglage **Liste Raketa Flow prête** de l’onglet **TV en direct** des réglages de Raketa Flow (toutes les chaînes gratuites, Madagascar seulement, ou désactivée). La box ne reteste pas ses chaînes déjà vérifiées par GitHub, et elles ne comptent pas dans la limite de chaînes testées (2 000 au plus sur une petite box, 6 000 sur une box rapide) ; une de tes listes déjà vérifiée par GitHub la même nuit n’est pas retestée non plus. L’analyse repart toute seule quand tes listes changent. Adresses pour une autre box ou une autre application (VLC, TiviMate…) :
  - toutes les chaînes : `https://raw.githubusercontent.com/vagnondily/raptd/iptv-list/raketa-clean.m3u`
  - Madagascar seulement : `https://raw.githubusercontent.com/vagnondily/raptd/iptv-list/raketa-mg.m3u`

  Les sources se changent dans `iptv/sources.json`, les chaînes payantes dans `iptv/blocklist.txt`, et `iptv/madagascar-channels.csv` sert à reconnaître les chaînes malgaches.
- **Chaînes à jour sans tout retester** (2.10.0) :
  - **dès que GitHub publie une liste plus récente**, la box la reprend en quelques secondes, sans rien retester : toutes les heures, quand rien ne joue, elle regarde si la liste de la nuit a changé (le gros fichier n’est téléchargé que dans ce cas). Les chaînes de tes propres listes testées à la dernière analyse sont gardées. **Réglages → TV en direct → Chercher une liste de chaînes plus récente (sans analyse)** le fait tout de suite (aussi dans le menu des outils TV) ;
  - **les chaînes mortes ne sont plus retestées à chaque analyse** : GitHub publie le résultat de chaque chaîne testée (`raketa-tested.json`, mortes comprises), et la box note aussi celles qu’elle trouve mortes. Une chaîne morte chez GitHub ou sur ta box depuis moins de 3 jours est écartée sans test (une chaîne morte coûtait 8 s à chaque analyse). Les chaînes de **Madagascar** gardent leur test sur la box (une chaîne réservée au pays peut être bloquée chez GitHub), et tes **chaînes principales ★** sont toujours testées. **Tout retester sur cette box** ignore ces résultats ;
  - **la TV relit sa liste et son guide seulement quand elle ne sert pas** : jamais pendant une vidéo ou une chaîne, ni sur une page TV, ni pendant que tu te sers de la télécommande. IPTV Simple ne relit son guide qu’à son démarrage : le guide refait chaque jour est donc relu aussi, sinon une box jamais éteinte finissait avec un guide vide au bout de 3 jours ;
  - en haut de la page **TV en direct** : « Chaînes mises à jour le 13/12 à 18:57 · 167 chaînes · liste GitHub du 13/12, vérifiée à 06:10 ». L’heure dit quand la box a regardé GitHub pour la dernière fois, même s’il n’y avait rien de neuf (2.16.2) ;
  - **chaîne qui ne s’ouvre pas** (2.16.3) : après 7 s sans image, la box teste elle-même le flux (liste, puis un morceau de vidéo). S’il ne répond pas depuis ta connexion (chaîne souvent réservée à son pays, ou serveur en panne), Raketa Flow arrête la chaîne aussitôt, au lieu des 30 s d’attente de Kodi, et dit pourquoi. La chaîne est **retirée de ta liste pour 3 jours**, puis retestée ; si la liste de GitHub a une autre adresse pour la même chaîne, elle la remplace. Tes **chaînes principales ★** et celles de **Madagascar** ne sont jamais retirées sur un seul échec : le message le dit, et l’analyse suivante les reteste. Si c’est Internet qui ne répond pas, le message le dit et rien n’est retiré. Une chaîne que Kodi refuse tout de suite (erreur 403…) est testée de la même façon, juste après son message ;
  - **Analyse automatique des chaînes sur cette box** sur **Jamais** coupe seulement les tests sur la box. Depuis la 2.16.2, la liste de GitHub est quand même reprise dès qu’elle change, sans aucun test (avant, « Jamais » coupait aussi cette reprise et la TV restait sur une vieille liste). Le réglage **Reprendre la liste de GitHub dès qu’elle est publiée** la coupe si tu le veux.
  La tâche de la nuit sur GitHub se réactive à chaque passage : GitHub coupe les tâches planifiées d’un dépôt public après 60 jours sans activité. GitHub retarde ou saute parfois une tâche planifiée (le 14/12 : 15 h de retard, et le 15/12 elle n’était pas partie à l’heure). Depuis la 2.16.2, un second passage à 14:17 UTC (17:17 à Madagascar) rattrape celui de la nuit ; s’il voit la liste du jour déjà publiée, il s’arrête aussitôt (une seule liste par jour).
- **Rappels** : sur un programme du guide, appui long → **Ajouter un rappel**. À l’heure, la fenêtre « Rappel » propose **Regarder** ou **Annuler**. Kodi 21 lisait « Annuler » comme « Enregistrer » avec IPTV Simple et recréait le rappel, qui revenait sans fin ; corrigé en 2.8.0 (Retour annule aussi).
- **Rechercher une chaîne** : bouton **Rechercher** de la page TV. Tape une partie du nom (« tvm », « afric »…) : les chaînes trouvées s’affichent, **OK** lance la chaîne.
- **Mes chaînes** (bouton de la page TV, et dans Réglages) :
  - **Mes chaînes principales** : coche-les ; elles passent en tête avec une ★ (même chose que les favoris TV) ;
  - **Chaînes à afficher ou masquer** : décoche une chaîne pour la cacher de la TV et du guide, sans la supprimer ;
  - **Pays affichés** : coche les pays à garder (Madagascar, France, Belgique…, « Sans pays » pour les autres).

  L’analyse garde toujours toutes les chaînes qui marchent ; seules celles que tu as choisies arrivent dans la TV, et tes chaînes principales restent toujours visibles. Si tes choix ne laissaient aucune chaîne, la liste complète est gardée pour que la TV ne se bloque pas.
- **Jusqu’à 6 listes M3U**. **Analyser les chaînes** les teste toutes :
  - les chaînes mortes sont écartées ;
  - les doublons sont fusionnés en gardant la meilleure version ;
  - les chaînes sous la qualité minimale sont écartées ;
  - le résultat est branché sur IPTV Simple.

  Le **rapport** dit ce qui a été gardé et pourquoi le reste a été écarté. L’analyse peut se refaire seule chaque jour ou chaque semaine.
- **TV réparée toute seule** (2.16.0) : si l’extension IPTV Simple ou un module de Kodi dont elle a besoin (comme inputstream.adaptive ou ffmpegdirect) a été éteint après une erreur, Raketa Flow le rallume à l’ouverture de la TV et le dit. Si plusieurs chaînes restent sans image, la TV est relancée sur la liste de Raketa Flow. Une chaîne dont le flux est en panne à la source affiche « Cette chaîne ne répond pas » au lieu de l’écran noir.
  Depuis la 2.16.1 : la TV n’est jamais relancée sous une chaîne ou une vidéo qui joue (elle l’est dès qu’elle ne sert plus) ; une TV simplement lente à charger (longue liste, petite box) n’est plus relancée au bout de 20 s ; un module que Kodi refuse de rallumer n’est plus annoncé comme réparé ni redemandé à chaque chaîne ; l’instance « Raketa TV » que tu éteins toi-même dans IPTV Simple reste éteinte (Kodi n’éteint jamais une instance tout seul) ; et si Kodi est coupé pendant une relance de la TV, elle est rallumée au démarrage suivant.
- **TV qui démarre une fois prête** : IPTV Simple reste éteint tant qu’aucune chaîne n’est prête, sinon Kodi tourne en boucle sur « PVR manager is starting up ». Il est allumé une seule fois, dès les premières chaînes. L’instance vide qu’IPTV Simple crée tout seul est reprise par Raketa Flow ou éteinte, et la TV est réparée au démarrage si des chaînes sont prêtes mais qu’IPTV Simple ne les lisait pas. Pendant l’analyse, **TV en direct** et **Guide TV** affichent l’avancement au lieu de l’erreur « aucune extension enregistreur » de Kodi, et la page TV montre où en est l’analyse.
- **Analyse toujours en arrière-plan** : une fois tes listes choisies, l’analyse démarre sans bloquer l’écran. Une petite barre en bas à droite montre l’avancement et tu peux utiliser Kodi. Elle se met en pause pendant une vidéo ou une chaîne, se cache en plein écran, et IPTV Simple n’est relancé que si la liste a changé. Une seule analyse tourne à la fois.
- **Reprise après une coupure** : l’avancement est noté sur la box toutes les 20 s. Si la télé s’éteint, si la box se met en veille ou si Kodi est fermé, l’analyse **reprend toute seule** au démarrage suivant de Kodi (environ 40 s après), là où elle s’était arrêtée, sans retester les chaînes déjà faites. Si la connexion tombe pendant l’analyse, elle attend son retour, et les chaînes testées pendant la coupure sont retestées au lieu d’être jugées mortes. Si seul le serveur d’une liste est en panne alors qu’Internet marche, ses chaînes sont jugées mortes et l’analyse continue.
- **Grandes listes** (plus de 10 000 chaînes) : les chaînes de tes pays favoris passent en premier, puis les pays voisins (France, Belgique, Suisse, Canada, Afrique francophone… pour une interface en français), puis le reste. **1 200 chaînes testées au plus** (800 sur une petite box, réglable). Dès que les premières chaînes de tes pays sont prêtes, la TV marche déjà, sans attendre la fin.
- **Favoris TV** : sur une chaîne, le menu contextuel (touche Menu ou appui long sur OK) propose **Ajouter aux favoris TV** ou **Retirer des favoris TV**. C’est le seul bouton favori de ce menu (2.11.2 : celui de Kodi, qui ne servait à rien ici, est masqué, comme ses entrées réservées aux vidéos). Les favoris ont une ★, passent en tête de la rangée « Chaînes TV » de l’accueil et de la recherche, et forment le groupe **⭐ Favoris** en premier dans la TV en direct.
- **La liste des chaînes ne remonte plus en haut** pendant que tu la parcours (2.11.2) : tes favoris, tes choix de « Mes chaînes » et une nouvelle analyse sont appliqués quand tu quittes les pages TV (« ★ Favoris mis à jour en quittant la TV »).
- **Chaîne sans logo** (ou logo introuvable) : une icône TV discrète à la place d’une case vide (2.11.3). Dans le guide, une case sans programme sélectionnée affiche « Pas de guide pour cette chaîne ».
- **Guide allégé** : Raketa Flow ne garde du fichier XMLTV que tes chaînes et les 3 prochains jours, et le rafraîchit une fois par jour. Sur une box à 2 Go, Kodi garde aussi moins de jours de guide et ne le met plus à jour pendant que tu regardes la TV.
- **Organisation façon iptv-org** :
  - **Ajouter des listes de chaînes** : la liste Raketa Flow (réglage intégré, hors des 6 cases), ou les listes iptv-org par pays, langue, catégorie ou région (Madagascar, France, Info, Jeunesse, Afrique…). Les adresses officielles d’iptv-org remplissent les cases libres.
  - **Rangement** par catégorie (Généralistes, Info, Sport, Jeunesse…), par pays ou par liste, avec tes pays en premier (par défaut `mg` : Madagascar en tête) et des chaînes numérotées.
  - Le guide annoncé dans l’en-tête des listes (`x-tvg-url`) est repris automatiquement.

Raketa Flow ne fournit **aucune liste de chaînes privée** :

- **Canal+** et son bouquet à Madagascar (**Novelas TV**, **Novegasy**, **GSTV**, A+…) demandent un abonnement : il n’en existe pas de version gratuite légale, et ces chaînes sont retirées de la liste Raketa Flow. Pour le replay et le direct gratuits et légaux, l’assistant propose **Catch-up TV & More**.
- **Madagascar** : les listes publiques contiennent peu de flux malgaches, souvent hors ligne. Plusieurs chaînes malgaches ont un nom porté aussi ailleurs (`iptv/madagascar-homonyms.txt`) : la « RTA » trouvée jusqu’à la 2.15.1 était la télévision d’État afghane. Pour ces chaînes, le nom ne suffit plus : il faut le pays MG, un `tvg-id` en « .mg », un serveur en .mg ou une liste de Madagascar. La liste Raketa Flow garde ceux qui marchent le jour où elle passe, et son rapport dit quelles chaînes de `madagascar-channels.csv` ont été trouvées et lesquelles manquent.

### Comptes premium

**Réglages → Comptes premium** : Real-Debrid, AllDebrid, Premiumize, TorBox et Debrid-Link. Real-Debrid et AllDebrid se connectent avec un code à taper sur le téléphone ; Premiumize, TorBox et Debrid-Link avec la clé API du compte.

- Sans compte, rien ne change : tout reste inactif.
- Avec un compte, les liens des hébergeurs pris en charge sont débridés et passent en tête (désactivable), même ceux d’un hébergeur que tu évites d’habitude.
- Les comptes Real-Debrid, AllDebrid et Debrid-Link sont aussi transmis à vStream.

### Options premium

Ce qu’offrent les abonnements « Premium » des grandes plateformes, réglable dans **Réglages → Premium** :

- **Profils « Qui regarde ? »** (jusqu’à 5) : chaque personne a sa reprise (« Continuer à regarder »), ses listes, sa file « À suivre » et son historique de recherche. Le choix s’affiche au démarrage quand il y a plusieurs profils (désactivable) ; on change aussi de profil depuis le menu (icône personne). Le premier profil garde les données d’avant : rien ne se perd avec la mise à jour. Les favoris TV restent communs à la maison.
- **Profil Enfants** : menu réduit (Rechercher, Accueil, Films, Séries, Animés, Mes listes), rangées pour enfants (films tous publics, animation, séries pour enfants, animés…), recherche et suggestions filtrées. Pas de TV, de replay, de sites vStream, de réglages ni de téléchargement. Un titre sans genre connu est écarté.
- **Code à 4 chiffres** : protège un profil. Depuis le profil Enfants, on ne peut pas y entrer sans le code. Après la création d’un profil Enfants, Raketa Flow propose de protéger le profil principal.
- **Lecture instantanée** : quand la box est au repos, les premiers titres de « Continuer » et de la file « À suivre » (3 par défaut, 2 en mode économe) sont préparés : le lien qui a marché est revérifié, sinon les sources sont cherchées et gardées. Au clic, la vidéo part sans recherche. Ces tuiles portent le badge **⚡ Prêt**.
- **Téléchargements hors connexion** : menu contextuel d’un film ou d’un épisode → **Télécharger**. Raketa Flow choisit la meilleure source selon tes règles, jusqu’à la qualité choisie (720p par défaut : 1080p, 720p ou 480p), et la garde dans le dossier choisi (une clé USB par exemple). Un titre téléchargé se lit depuis le fichier, même sans Internet, et porte le badge **Téléchargé**. Le téléchargement se met en pause pendant une vidéo, reprend là où il était après une coupure, et vérifie qu’il reste au moins 800 Mo libres. La rangée **Téléchargements** de l’accueil et de « Mes listes » montre l’avancement ; le menu d’un téléchargement permet de le mettre en pause, le relancer ou le supprimer.
- **Image et son premium** : 4K, HDR / Dolby Vision et 5.1 / Atmos sont repérés dans le nom des liens et affichés sur l’écran de recherche. Deux réglages (coupés par défaut, à activer seulement avec une TV HDR ou un ampli) les font passer devant à qualité égale. Les comptes premium (Real-Debrid…) passent déjà en tête.

### Trakt, Elementum, Burst et TMDb Helper

- **Rangées Trakt** (tendances, populaires, box-office, animés, documentaires) : listes publiques, sans compte.
- **Ma liste** : séries en cours, liste Trakt, recommandations et tendances. Les listes viennent d’Elementum, mais un titre touché se lance par Raketa Flow comme partout (vStream d’abord, puis Elementum). Elle n’apparaît qu’une fois Elementum relié à ton compte Trakt (**Réglages Raketa Flow → Torrents et Trakt → Connecter mon compte Trakt dans Elementum**). L’extension Trakt reliée pendant l’installation sert, elle, à noter ce que tu regardes (« scrobbling »).
- **Choix du torrent par Raketa Flow** (Elementum 0.1.115 ou plus récent) : Raketa Flow demande à Elementum la liste des torrents, sans afficher sa fenêtre, puis :
  - écarte les faux fichiers (`.exe`, `.zip`, `.rar`… : n’ouvre jamais un tel fichier), les versions filmées en salle, la mauvaise année ou le mauvais épisode et les torrents sans aucune source (ceux qui en ont moins de 3 sont essayés après les autres) ;
  - classe le reste avec tes règles (langue, qualité, sources) et lance le meilleur, avec l’avancement de la mise en mémoire sur son écran ;
  - si un torrent ne donne pas de vidéo, essaie le suivant (3 au plus) ;
  - ne cherche pas en torrent un film qui n’est pas encore sorti (ce sont presque toujours des faux).
  - avec une version plus ancienne d’Elementum, ses propres règles s’appliquent (lancement sans question quand la lecture automatique est active).
- **Elementum + Burst** suivent les mêmes règles que vStream, réappliquées à chaque lecture et toutes les 10 minutes : ordre des langues (MULTI, VF, VOSTFR, VO), qualité minimale et maximale, pas de version filmée en salle (CAM, TS, screener), tri par langue ou par qualité, lancement sans question quand la lecture automatique est active.
- **Épisode suivant avec Elementum** : une série lancée par Elementum (repli de Raketa Flow, TMDb Helper ou les menus d’Elementum) est reconnue ; le bouton **Suivant** et l’enchaînement automatique marchent, et l’épisode suivant est cherché par Elementum si vStream n’a rien. La série est retrouvée par son nom sur TMDB quand Elementum ne la donne pas.
- **Sources de Burst**, au choix : toutes les sources publiques (par défaut), toutes les sources y compris les privées avec tes comptes, ou ne rien changer.
- **TMDb Helper** : Elementum devient son lecteur par défaut, avec les mêmes règles. Il passe par Raketa Flow, qui réveille Elementum s’il dort.
- **Elementum sur un téléphone ou une box Android 10 et plus** (2.16.3) : Android y refuse de lancer le programme d’Elementum (« Unable to start binary: [Errno 13] Permission denied » dans le journal). Elementum démarre alors en **mode bibliothèque**, mais seulement après cet échec, noté en erreur à chaque démarrage. Dès que Raketa Flow voit ce message dans le journal de Kodi, il règle Elementum pour démarrer directement en mode bibliothèque (son réglage `local_force_library`) ; le message disparaît au démarrage suivant.

### Extensions intégrées

- **Mes extensions** (tuile de la rangée « Explorer ») montre tes extensions vidéo installées, et les extensions conseillées à installer d’un clic : YouTube, Catch-up TV & More, Trakt, Elementum, Burst et TMDb Helper.
- **Ajouter à l’accueil Raketa** : dans n’importe quelle extension, le menu contextuel d’un dossier en fait une rangée de « Mes extensions » (jusqu’à 6). On la retire de la même façon.
- La liste des extensions conseillées et de leurs dépôts est lue en ligne (`partners.json` sur `main`) : une adresse qui change se corrige là, sans nouvelle version.

### Installation complète au premier lancement

L’assistant démarre seul la première fois. Tu le retrouves dans **Réglages → Assistant d’installation**, et **Réglages → Installer ou réparer les modules** installe ce qui manque sans reposer de questions.

Pendant l’installation, un écran montre chaque module (en attente, en cours, prêt, indisponible) avec la progression, et présente les fonctions de Raketa Flow en 8 scènes (**← →** pour les faire défiler) : accueil, lecture en un clic, reprise, épisode suivant, passer l’intro, langues, TV et guide. Elles sont remplies avec les **vrais films, séries et animés du moment** (tendances de la semaine sur TMDb, dès que vStream est installé). Sans connexion, les cases restent vides : aucun contenu inventé. La télécommande reste active : **Retour** laisse l’installation finir en arrière-plan. Un module introuvable est signalé tout de suite au lieu de faire attendre.

vStream, ses modules (`qrcode`, `requests`…), Trakt et `kodi-six` (demandé par Elementum ; `dnspython` est déjà inclus dans Burst) sont aussi publiés dans le dépôt Raketa Flow (dossier `mirror/`) : ils s’installent même quand le dépôt officiel de Kodi ne répond pas.

L’assistant :

1. ajoute les dépôts nécessaires (vStream, Elementum, TMDb Helper) ;
2. installe la langue de Kodi, vStream, IPTV Simple, InputStream Adaptive, InputStream FFmpeg Direct et a4kSubtitles, puis les extras que tu choisis (YouTube, Catch-up TV & More, Trakt, Elementum + Burst, TMDb Helper) ;
3. règle vStream sur les vues Raketa Flow, ainsi qu’Elementum, Burst, TMDb Helper, les sous-titres, la mémoire de lecture et le clavier (AZERTY ou QWERTY selon la langue) ;
4. retire l’élément « .. » en haut des dossiers et installe l’écran de démarrage ;
5. demande quelle box tu utilises : **petite box** (mode économe) ou **box puissante** (Mi Box S, Shield… : mode confort) ;
6. prépare tout le catalogue de l’accueil, pour que les rangées s’affichent tout de suite ensuite ;
7. propose de passer à l’apparence Raketa Flow.

### Mode tactile (téléphone, tablette)

- **Allumé tout seul** sur un téléphone ou une tablette Android (écran qui n’est pas en 16:9, contrairement aux TV et aux box) et sur un iPhone ou un iPad (2.11.3), avec un message. Il se change dans **Réglages → Apparence Raketa → Mode tactile** ; l’affichage se recharge aussitôt.
- **Accueil et rubriques comme la page TV** (2.12.1) : en haut, les catalogues de la rubrique en **pastilles** (Continuer, Top 10, Films tendance…) ; en dessous, une **grille d’affiches** qui défile au doigt. Toucher une pastille affiche son catalogue, toucher une affiche lance **celle-ci**, un appui long donne ses options. Le titre, l’année, le genre et la note de l’affiche choisie s’affichent en haut.
- **Barre de navigation à gauche**, avec le nom sous chaque icône (chaque bouton fait environ 7 mm sur un téléphone de 6,5 pouces) :
  - **Retour** : dossier précédent, ou l’Accueil depuis une autre rubrique ;
  - **Accueil** (allumé quand tu y es) et **Rechercher** ;
  - **Menu** ouvre toutes les rubriques en grosses tuiles, avec **Fermer** en haut à droite.
- **Moins de catalogues** : 5 par rubrique (plus Continuer, Téléchargements et À suivre). Mes listes, Mes extensions et les résultats d’une recherche gardent tout.
- **Bouton ✕** en haut à droite de chaque fenêtre (choix, informations, réglages, sous-titres, guide…) et **←** dans les réglages de Kodi. Sur le menu de l’appui long, le ✕ ferme sans rien choisir. Les lignes des listes de choix et du menu de l’appui long sont plus hautes.
- **Toucher** ouvre, **appui long** donne les options d’un élément, **glisser** fait défiler la grille. Le geste Retour d’Android marche aussi (il ramène à l’Accueil depuis une autre rubrique).
- **Pendant une vidéo** : toucher l’écran montre les commandes ; toucher la barre de progression envoie la vidéo à cet endroit ; −10 s et +10 s sont dans les boutons. Un appui long ouvre les commandes au lieu de quitter la vidéo.
- La ligne d’aide en bas de l’écran parle de gestes au lieu des touches de la télécommande.
- **Mode box inchangé** : sans le mode tactile, la télécommande garde l’accueil en rangées et le menu à gauche.

### Sur iPhone ou iPad

Kodi n’est pas sur l’App Store. Deux façons de regarder :

- **Raketa Flow complet** : installer Kodi sur l’iPhone depuis un ordinateur : le paquet Kodi pour iOS de kodi.tv, signé et installé avec un outil comme AltStore ou Sideloadly et un identifiant Apple (marche à suivre : page « HOW-TO:Install Kodi on iOS » du wiki de Kodi). Avec un identifiant Apple gratuit, il faut renouveler l’installation tous les 7 jours ; un compte développeur Apple payant tient un an. Ensuite, ajouter le dépôt Raketa Flow comme sur la box : le mode tactile s’allume tout seul. Elementum (torrents) risque de ne pas marcher sur iPhone ; vStream, la TV et le reste, oui. Pas encore essayé sur un vrai iPhone.
- **Seulement la TV, sans Kodi** : dans **VLC** (gratuit sur l’App Store), **Réseau → Ouvrir un flux réseau**, puis coller l’adresse de la liste de chaînes vérifiée par GitHub : `https://raw.githubusercontent.com/vagnondily/raptd/iptv-list/raketa-clean.m3u`. Les chaînes de Madagascar seules : `…/iptv-list/raketa-mg.m3u`.

### Plusieurs langues

L’interface existe en **français** et en **anglais**, au choix dans **Réglages → Langue de l’interface**. La langue de Kodi, le clavier et les sous-titres suivent. Depuis la 2.11.3, les titres de l’accueil (téléchargements, listes, extensions…) changent de langue tout de suite, sans redémarrer Kodi. Pour ajouter une langue, il suffit d’une colonne de plus dans `tools/i18n/*.tsv`.

## Pensé pour la Mi Box

- **Deux profils** (**Réglages → Box et performances**) :
  - **économe**, choisi tout seul sur une box à 2 Go : images plus petites, Elementum lancé seulement quand on en a besoin et arrêté après 20 min sans s’en servir ;
  - **confort**, pour une box plus rapide : images HD, Elementum toujours prêt, 4 rangées chargées en même temps au lieu de 2.
- **Pas plus de 2 appels à vStream en même temps** : changer vite de rubrique ne fait plus fermer Kodi faute de mémoire. Une rangée qui n’est plus affichée abandonne son tour.
- **Catalogue préparé à l’avance** : à l’installation, puis en arrière-plan quand la box ne sert pas (jamais pendant une vidéo). Une rangée déjà vue s’affiche tout de suite, puis se met à jour en silence.
- **Rangées progressives** : 3 rangées au départ, les suivantes quand on s’en approche.
- **Cache des listes** de 6 h (réglable).
- **Nettoyage chaque semaine** : vieux paquets d’installation et listes périmées. **Réglages → Box et performances → Libérer de la place** le fait tout de suite.
- **Mises à jour automatiques** : Kodi installe seul les nouvelles versions de vStream et de Raketa Flow, sans désinstaller. Quand vStream change de version, les rangées se rechargent pour montrer les nouveautés.
  Depuis la 2.16.1, l’option **Mettre à jour Raketa Flow automatiquement** (réglages de l’extension → onglet **Installation**, activée d’office) s’assure que Kodi peut le faire : elle remet les mises à jour de Kodi sur **automatique**, retire un blocage de mise à jour posé sur Raketa Flow ou son dépôt, et, tant qu’une nouvelle version attend, fait relire le dépôt toutes les heures. Après l’installation, Raketa Flow propose de redémarrer, jamais pendant une vidéo. Décochée, Raketa Flow ne touche plus aux réglages de Kodi.
- **Après une mise à jour de Raketa Flow** (2.9.0) : une fenêtre dit « Raketa Flow a été mis à jour : 2.8.0 → 2.9.0 » et propose **Redémarrer** (sélectionné d’office), **Plus tard** ou **Nouveautés** (ce qui change, version par version). Elle n’apparaît **jamais pendant une vidéo ou une chaîne** : Raketa Flow attend la fin de la lecture, puis 15 s sans fenêtre ouverte. **Redémarrer** recharge Raketa Flow en quelques secondes, sans quitter Kodi. Si Kodi fait la mise à jour en pleine vidéo, la vidéo continue et Raketa Flow continue de la suivre (reprise, épisode suivant). La **liste des chaînes est refaite** après une mise à jour qui change les règles de l’analyse, quand la box ne fait rien.
- **Bouton « Installer la mise à jour »** : Raketa Flow vérifie GitHub toutes les 12 h. Quand une version plus récente existe, un message le dit, un point rouge apparaît sur **Réglages** et le bouton s’affiche en haut. Il installe la nouvelle version sur place, sans désinstaller, même si le dépôt Raketa Flow n’était pas installé.
- **Nouveautés à chaque démarrage** : les rangées gardées en mémoire depuis plus de 30 min sont revérifiées en arrière-plan. Celles qui ont de nouveaux titres se rechargent dès que tu quittes l’accueil.
- **Messages d’erreur techniques de vStream masqués** (adresses, délais dépassés…). **Réglages → Afficher les erreurs techniques de vStream** les remet.
- **Une seule liste par rangée**, sans vidéo d’arrière-plan sur l’accueil. La seule vidéo en plus est la bande-annonce pendant la recherche des liens, qu’on peut couper.
- **Polices allégées** : Inter, limitée aux alphabets latin, grec et cyrillique.

## Réglages

**Réglages** (en bas du menu) ouvre tous les réglages de Kodi, avec en tête **Apparence Raketa** et **Lecture et sources** (les réglages de Raketa Flow), puis Extensions, Interface, Lecteur, Médias, Enregistreur / TV, Services, Système, Fichiers, Infos sur le système et Évènements.

**Apparence Raketa** est rangée en **5 rubriques** à gauche (2.16.0) : **Lecture**, **TV**, **Extensions**, **Interface** et **Kodi**. ← et → passent des rubriques aux réglages ; une aide à droite explique la rubrique ou le réglage sélectionné.

Les réglages de Raketa Flow regroupent :

- les réglages de l’extension, en 9 onglets : Lecture, Lecteur, Reprise et mémoire, TV en direct, Torrents et Trakt, Comptes premium, Premium, Box et performances, Installation ;
- pour la TV : les listes iptv-org, l’analyse des chaînes, son rapport et le guide ;
- l’assistant, les extensions intégrées, Trakt, vStream, Elementum et le vidage du cache ;
- la langue, le clavier, les réglages de Kodi et **Revenir à l’apparence Estuary** ;
- **Journal de Raketa Flow** (Réglages de l’extension → onglet **Box et performances** → **Journal de Raketa Flow**, ou **Raketa Flow log** si Kodi est en anglais). Il s’ouvre tout de suite (2.15.0) et se lit de haut en bas :
  - **EN BREF** : ce qui n’allait pas, en clair (dernier arrêt brusque, erreur de Raketa Flow avec le titre concerné, extension TV qui bloque, site injoignable, manque de mémoire), ou « Rien d’anormal repéré » ;
  - **DÉTAILS POUR LES DÉVELOPPEURS** : les dernières lignes utiles du journal de Kodi, les plus récentes en haut, dont chaque étape du démarrage avec son temps ;
  - le rapport du dernier arrêt brusque, puis l’emplacement du fichier journal de Kodi.

Dans une fenêtre de réglages d’extension, **Retour enregistre** tes changements, comme **OK**. Seul **Annuler** les oublie. C’est vrai aussi pour vStream, Elementum et les autres extensions.

**Téléchargements** (réglages de l’extension → onglet **Premium**) : **Proposer « Télécharger »** ajoute **Télécharger** au menu de l’appui long des films et des épisodes ; le changement compte tout de suite (2.16.0). **Ouvrir mes téléchargements** ferme les réglages (en gardant tes changements) et ouvre la liste ; si elle est vide, une fenêtre explique comment télécharger.

## Tests

- **Tests automatiques** (`python3 -m pytest tests`, 794 tests). Ils couvrent :
  - le choix de la source ;
  - le repli quand aucune source n’atteint la qualité minimale, et l’absence de lecture quand ce repli est interdit ;
  - le cas où toutes les sources sont mortes ou sans vidéo ;
  - la vérification des liens, l’épisode suivant et le saut d’intro ;
  - le rangement IPTV et les pages vStream mises bout à bout ;
  - le temps limite de la recherche, la file d’attente des appels à vStream, la connexion Real-Debrid, la qualité adaptative et les suggestions de recherche ;
  - le guide allégé, la pause de l’analyse des chaînes, le repérage des nouveautés et l’installation d’une mise à jour ;
  - la recherche par catégories, les sagas, les listes de lecture, les rangées Trakt et l’ordre de test des grandes listes de chaînes ;
  - les favoris TV (ajout, retrait, ordre, groupe dans la liste M3U) ;
  - les réglages : Retour enregistre, aucune écriture avec une copie périmée, un fournisseur de sous-titres coupé reste coupé ;
  - le choix des torrents d’Elementum (faux fichiers, année, épisode, classement) et la lecture des titres de « Mes listes » par Raketa Flow ;
  - 2.16.0 : la page d’un titre (saga, saisons, épisodes, suggestions), la recherche d’autres sources derrière la vidéo, le même genre de lien pour l’épisode suivant, la réparation de la TV, les rubriques de la fenêtre Réglages et l’ouverture des téléchargements depuis les réglages ;
  - 2.16.1 : la mise à jour automatique (réglage de Kodi, blocages retirés, dépôt relu), chaque réglage qui agit vraiment (son en continu, comptes premium et sous-titres suivis, trackers privés, pays favori vide, fins d’épisode), Retour pendant la mise en mémoire d’un torrent, chaque source avec sa propre attente, la bande-annonce qui ne retarde plus le film, la TV jamais relancée sous une chaîne, les rangées Trakt incomplètes, la saga du profil Enfants et la page d’un titre ;
  - 2.17.1 : les corrections de l’audit (boutons d’une page précédente, reprise d’un film sous une autre année, saisons des séries de listes, Retour et sélection du menu, chaînes mortes, Internet coupé, épisode suivant par Elementum) — détail dans `docs/AUDIT-2.17.1.md` ;
  - 2.17.2 (`tests/test_update_crash.py`) : l’apparence ne dépend plus de la version exacte de l’extension, son signe de vie, l’arrêt immédiat des fils du service, l’écran noir réparé seulement quand quelqu’un appuie sur la télécommande (ni pendant une vidéo, ni pendant une installation, ni avec une autre apparence), le message « à jour » sans second rechargement, le travail lourd décalé après une mise à jour ;
  - 2.18.0 (`tests/test_netspeed.py`) : débit de réception sans le temps d’ouverture ni le début du téléchargement, arrêt après 2,5 s, envoi mesuré par la différence entre un petit et un gros envoi, taille de l’envoi selon la réception, note générale et qualité permise, orange sous la qualité minimale, virgule ou point selon la langue, « mesure en cours… », mesure reprise pendant 10 minutes, repli sur GitHub quand Cloudflare ne répond pas, réglage coupé, infographie en bas de l’écran de recherche et effacée avec lui ;
  - 2.18.1 (`tests/test_audit_2181.py`) : les corrections de l’audit de la 2.18.0 (qualité minimale avant « même genre de lien », torrents filmés en salle venus d’une autre box, « Mauvaise source » respectée partout, pas de qualité adaptative pendant un torrent, jauge de « Changer de source » gardée, saison suivante sans épisode 1, chaînes de Madagascar retestées, liste coupée en route refusée, instance TV éteinte à la main, chaîne qui refuse un 2ᵉ accès, Kodi quitté pendant l’analyse, envoi d’environ une seconde, « non mesuré ») — détail dans `docs/AUDIT-2.18.1.md` ;
  - 2.18.2 (`tests/test_netspeed.py`, `tests/test_trailer.py`) : chiffres du moment pendant la réception et l’envoi, arrêt dès que l’écran de recherche se ferme (rien n’est noté), mesure en direct toutes les 10 s et envoi une fois sur trois, au plus 8 fois, attente de l’ouverture de l’écran, mesure complète seulement après 10 minutes, barre de volume de Kodi cachée quand la bande-annonce coupe ou rend le son.
  - le pack premium : titres à préparer, badge « Prêt », file des téléchargements, reprise d’un téléchargement coupé (serveur local), vidéos HLS assemblées, pause, repérage HDR / 5.1, filtre et profils Enfants.
  - la 2.15.1 (`tests/test_playback_failed.py`) : réglages avancés de Kodi écrits une seule fois (fichier neuf, réglages et commentaires de l’utilisateur gardés, autre valeur remplacée une fois, fichier abîmé ou étranger laissé tel quel, fichier avec BOM, fichier illisible jamais réécrit), « actif » après le redémarrage, appelés par le service avant sa boucle ;
  - la 2.15.0 (`tests/test_search_crash.py`, `tests/test_recover.py`) : dates lues sans `datetime.strptime` (qui plante dans le Python de Kodi sur Android dès le 2ᵉ script), erreur de la préparation des torrents sans effet sur la recherche, bande-annonce arrêtée quand la recherche échoue, partage entre box qui ne fait jamais échouer une lecture, erreur imprévue notée et annoncée en clair, vidéo ramenée en plein écran après une bande-annonce ratée (et jamais pendant une fenêtre, une lecture audio ou la bande-annonce elle-même), extension TV qui échoue en boucle repérée et désactivée, résumé « EN BREF » du journal, vidage du cache après un plantage, mode prudent et Kodi figé ;
  - l’audit 2.5.1 (`tests/test_audit.py`) : écritures simultanées des fichiers, reprise HLS sans morceau en double, changement de source pendant un téléchargement, disque plein, listes pleines, virgules et en-têtes des listes M3U, flux non-http, chaînes de deux pays, favoris testés en premier, guide renommé et interruptible, jeton Real-Debrid, verrou de vStream, titres à numéro (« Dune » / « Dune 2 »), langue lue dans le nom du lien et arrêt réel de la recherche de sources.
  - la 2.6.0 (`tests/test_sound_and_startup.py`) : calage du son (limites, application à chaque lecture, nouvel essai quand Kodi refuse, réglages audio conseillés, sons de navigation), pourcentage de la recherche des liens qui ne recule jamais avec le nom des sites, reprise de l’analyse des chaînes (point de reprise gardé, périmé après 2 jours, coupure réseau, veille de la box, vraie chaîne morte, serveur d’une liste en panne alors qu’Internet marche), préparation de l’accueil au démarrage (rangées manquantes d’abord, temps limite, rien à faire si tout est frais).
  - la 2.6.1 (`tests/test_stall.py`) : image figée vue « lente » puis « perdue », pause et démarrage qui ne comptent pas, coupure distinguée d’une vraie fin ou de Retour, position gardée sans épisode suivant, relance au même endroit au retour du réseau (une seule fois, nouvel essai si elle échoue, rien si autre chose joue), chaîne TV relancée, ordre des liens repris, lecture instantanée qui ne jette pas ses liens hors connexion.
  - la 2.6.2 (`tests/test_tv_start.py`) : IPTV Simple éteint tant qu’aucune chaîne n’est prête et laissé allumé avec des chaînes, une liste à soi ou des chaînes déjà dans Kodi ; réparation quand la liste est prête mais pas lue ; instance vide de Kodi reprise, autre instance vide éteinte, liste à soi gardée ; menu TV pendant l’analyse ; rapport d’arrêt brusque (sortie propre ignorée, erreurs récentes seulement, cas sans erreur) ; pause quand la mémoire est presque pleine.
  - la 2.7.0 (`tests/test_iptv_clean.py`, `tests/test_tv_choices.py`, `tests/test_touch.py`) : liste Raketa Flow (chaînes payantes jamais gardées, doublons, Madagascar en tête et reconnu grâce au CSV, TVM du Mozambique pas prise pour une chaîne malgache, groupes devinés ou rangés par pays, source en panne notée dans le rapport, guide d’une source pas recopié), chaînes déjà vérifiées pas retestées sur la box, ajout de la liste dans une case libre ; chaînes masquées, pays affichés, chaînes principales toujours gardées, liste complète gardée si les choix ne laissent rien, recherche de chaîne ; repérage d’un téléphone ou d’une tablette, fait une seule fois.
  - la 2.9.0 (`tests/test_trailer.py`, `tests/test_updates.py`) : choix de la bande-annonce (TMDB, YouTube seulement si l’extension est là), arrêt immédiat à la fin de la recherche, jamais une vraie vidéo arrêtée à sa place, réglage avec ou sans le son ; mise à jour repérée au redémarrage du service par Kodi ou au démarrage suivant, version d’avant retrouvée depuis une 2.8, question posée seulement au repos et une seule fois, « Nouveautés » puis « Redémarrer », pas de faux rapport d’arrêt brusque après une mise à jour, liste des chaînes refaite quand les règles changent.
  - la 2.13.0 (`tests/test_foryou_marks_platforms.py`) : marqueurs (vu, en cours, série en cours, listes et téléchargements), analyse des goûts (genres des films et des séries à part, récent qui compte plus), rangées « Pour toi » riches et sans titres vus, profil Enfants, page de chaque plateforme (pays, Hulu aux États-Unis, genres, nouveautés datées, page animés), adresses Trakt et TV Time acceptées et refusées, tuiles et textes présents ;
  - la 2.14.0 (`tests/test_sync.py`, `tests/test_speed.py`) : première box qui crée un gist chiffré (sans lien, jeton ni code en clair), deuxième box qui le rejoint avec le code après un code faux, trois codes faux qui laissent la box non reliée, nouveau code signalé aux autres box ; fusion sans perte entre deux box, lien mort retiré pour toutes, gist inchangé non relu, accès GitHub retiré ; code faux et données modifiées refusés ; lien vStream piégé refusé ; lien ou torrent d'une autre box lancé sans recherche, et recherche normale s'il est mort ; saisons dans l'ordre, source écartée, vérification de la durée, lancement après 3 s d'une source idéale, hébergeurs appris ;
  - le menu court (`tests/test_menu_explore.py`) : profil en haut, rubriques retirées du menu, rangée « Explorer » en 2ᵉ position et chargée tout de suite, ouverture de chaque tuile par le minuteur du skin, retour sur « Accueil », tuiles cachées au profil Enfants ; listes TV Time et profils Trakt (adresses, mise à jour du jour, liste retirée qui ne revient pas)
  - la 2.12.1 (`tests/test_touch.py`) : en mode tactile, accueil et rubriques faits comme la page TV (pastilles et grille, plus aucune rangée qui glisse), catalogue de la pastille choisie affiché dans la grille, titre en haut qui suit l’affiche choisie, barre de navigation avec ses noms (Retour, Accueil, Rechercher, Menu), Retour qui ramène à l’Accueil depuis une autre rubrique ;
  - la 2.12.0 (`tests/test_touch.py`) : en mode tactile, menu en texte caché et remplacé par la barre de gros boutons (au moins 110 px), ▲ / ▼ qui changent de rangée, menu en tuiles qui se ferme avant d’ouvrir la rubrique, moins de rangées par rubrique (sauf Mes listes, Mes extensions et la recherche), Retour qui ne vise plus le menu caché et ramène à l’Accueil, bouton ✕ dans chaque fenêtre (sans rien choisir sur le menu de l’appui long), affichage rechargé quand le mode tactile s’allume ;
  - la 2.11.3 (`tests/test_review_2113.py`, `tests/test_tv_scroll.py`, `tests/test_osd.py`, `tests/test_touch.py`) : boutons du lecteur assez larges pour leur texte en français et en anglais (« Synchro son » était coupé), et toujours centrés ; menu d’une chaîne qui se ferme pendant que Raketa Flow le range sans jamais toucher un bouton déjà détruit ; pas de seconde fenêtre « Passer l’intro » pendant le saut ; « Épisode suivant » retiré si la vidéo s’arrête pendant la vérification ; file « À suivre » lue toutes les 30 s seulement ; une seule relance de la TV pour un favori et une analyse ; TV bloquée réparée même sur la page TV, jamais pendant une vidéo ; entrée du menu allumée dans le Guide TV ; titres de l’accueil réécrits quand la langue de Kodi change ; iPhone et iPad en mode tactile ;
  - la 2.11.2 (`tests/test_tv_scroll.py`, `tests/test_osd.py`) : un seul bouton favori dans le menu d’une chaîne (et plus d’entrées vidéo inutiles), menus des films laissés tels quels ; favoris, choix et analyses relus seulement hors des pages TV, une seule relecture pour plusieurs clics ; rangée « Continuer » jamais rechargée sous la télécommande ; commandes du lecteur sans « Intro » ni « Suivant » en bas, bouton « Épisode suivant » en haut à droite, grisé sans lien et absent sans suite, suite vérifiée dès le début de la vidéo (même sans préparation à la moitié) ; « Passer l’intro » flottant pour les épisodes seulement, jusqu’à la fin de l’intro connue sinon +85 s, parti une fois l’intro passée, proposé à la fermeture des commandes quand l’intro arrive pendant qu’elles sont ouvertes ; écran de chargement de la suite (pas l’accueil) quand elle remplace la vidéo ;
  - la 2.11.0 (`tests/test_nextprep.py`, `tests/test_trailer.py`) : bouton Suivant allumé avant toute recherche, préparation lancée à la moitié de l’épisode, jauge ronde repliée en fine barre à l’heure, jauge qui part dès l’arrêt de la vidéo sans attendre vStream, jauge automatique qui s’efface devant Suivant pressé (et Suivant qui reprend sa recherche, restée « en vie » : jamais deux recherches à la fois), une seule jauge même quand la recherche avance sur plusieurs fils, carte « À suivre » fermée quand Suivant est pressé pendant son compte à rebours, bouton grisé (sans carte qui ne lance rien) quand la suite n’a aucun lien, question « Reprendre ? » posée sans double enchaînement si l’épisode en cours se finit pendant ce temps, aucune jauge quand le lien est déjà connu, suite trouvée tout de suite lancée sans question, recherche longue suivie de la carte « La suite est prête » (Lire maintenant, Continuer à regarder, pas de réponse, épisode fini pendant la question), enchaînement automatique sans carte ; bande-annonce lancée sur une petite box aussi (2.11.1 : seul le réglage décide) ;
  - la 2.10.1 (`tests/test_trailer.py`) : Kodi reçoit sa réponse avant la bande-annonce, aucun objet « lecteur » ni « moniteur » créé dans le fil de la bande-annonce, cadre affiché seulement quand l’image avance, film qui n’attend pas une bande-annonce qui ne part jamais (puis pause de 6 h), Retour qui répond tout de suite et arrête une bande-annonce partie en retard, bande-annonce laissée par une recherche coupée nettoyée par le service sans jamais toucher une vraie vidéo ;
  - la 2.10.0 (`tests/test_tv_update.py`, `tests/test_iptv_clean.py`) : mise à jour rapide (impossible sans première analyse, sans GitHub, avec « tout retester » ou la liste désactivée ; nouvelle liste reprise avec tes propres chaînes ; chaînes trop vieilles écartées ; rien de téléchargé quand la liste n’a pas changé), TV relue tout de suite à la demande mais jamais pendant une chaîne, relecture différée (vidéo, page TV, télécommande en main), guide du jour relu, ligne d’état de la page TV ; chaînes testées publiées par GitHub (mortes et doublons qui marchent), chaînes mortes écartées sans test, Madagascar et chaînes ★ toujours testées, chaînes mortes de la box retestées au bout de 3 jours et pas notées quand presque tout a échoué, fichier GitHub trop vieux ignoré, analyse complète qui saute les chaînes connues sauf avec « tout retester ».
  - la 2.8.0 (`tests/test_elementum.py`, `tests/test_iptv_clean.py`, `tests/test_tv_start.py`) : règles d’Elementum et de Burst tirées des réglages et écrites seulement quand elles changent, lecture Elementum reconnue après un redémarrage d’Elementum, série retrouvée par son nom, épisode suivant confié à Elementum quand vStream n’a rien ; liste Raketa Flow toujours présente sans prendre de case, chaînes vérifiées par GitHub hors de la limite, listes déjà vérifiées par GitHub reconnues ; accueil rechargé après la fermeture de « Qui regarde ? » ; « Annuler » des rappels de chaîne.
- **Kodi 21.2 (Omega)** sur PC, interface en français, avec un vStream simulé. Ont été vérifiés :
  - en 2.15.1 : deux films cliqués dans la fenêtre Vidéos avec une recherche vStream et Elementum vide : avant la correction, Kodi lançait « Playback failed » au 2ᵉ film ; après un redémarrage avec le nouveau fichier, il s’arrête sans message, deux fois de suite ;
  - en 2.15.0 : recherche d’un titre jamais lu ailleurs jusqu’au bout, avec la bande-annonce ; erreur imprévue (« Un souci est survenu ») ; bande-annonce YouTube ratée puis lecture lancée par Kodi : la vidéo partait derrière l’accueil avant la correction, elle est maintenant ramenée en plein écran, et seulement après la fermeture d’une fenêtre ouverte ; extension TV DVBViewer sans serveur désactivée avec son nom dans le message ; journal ouvert en 0,1 s avec « EN BREF » en tête ; chargement animé sur l’écran de recherche, la fenêtre « Patiente… », « Chargement… » et l’écran d’ouverture ;
  - en 2.14.5 : décalage des sous-titres pendant l'intro apprise d'un épisode : le bouton « Passer l'intro » se retire quand le panneau ou le curseur s'ouvre, le panneau affiche « +0,6 s », ← → et ‹ › (souris) règlent le décalage par 0,1 s ;
  - en 2.14.4 (avec un faux GitHub local) : ligne « État du partage » dans la fenêtre des réglages, menu du partage, « Mes box reliées », « Renommer cette box » puis envoi au gist, « Délier cette box » puis « Relier cette box » avec le code de partage et le message « Cette box est reliée » ;
  - en 2.14.0 (avec un faux GitHub local) : **Relier cette box**, code à taper sur github.com/login/device, gist créé et chiffré, code de partage affiché, puis « Relié à … · liens · torrents » ; un torrent puis un lien vStream partagés ; relancés sur une « autre box » (sans lien enregistré sur la box) sans aucune recherche, le lien vStream en 3 s ;
  - la navigation et le défilement continu ;
  - la lecture en un clic, avec passage au lien suivant ;
  - le choix entre reprendre et recommencer, et la touche Retour qui arrête ;
  - l’épisode suivant préparé puis lancé seul, et le saut d’intro appris ;
  - les suggestions de fin de film, la TV et le guide ;
  - les extensions, les réglages et l’écran de démarrage ;
  - en 2.2.0 : l’écran de chargement détaillé, la barre qu’on fait défiler, les commandes qui se cachent seules, les suggestions de l’historique, la pastille d’activité, la préparation du catalogue et l’écran d’ouverture ;
  - en 2.3.0 : Retour après une vidéo et après une chaîne (plus d’écran noir), l’analyse passée en arrière-plan, le guide allégé, les erreurs vStream masquées et la mise à jour de 2.1.0 vers 2.2.0 avec le bouton ;
  - en 2.4.0 : chaque rubrique, le menu avec Réglages et Quitter, les réglages de Kodi, la rubrique vStream et le clic sur Séries **avec le vrai vStream 4.3.3** (menus seulement : ses sites ne sont pas joignables depuis la machine de test), la recherche en arrière-plan avec « lire après », la synchro son, les favoris TV jusqu’au groupe ⭐ Favoris d’IPTV Simple, le menu contextuel centré, les alertes « Aucun élément » masquées et la fenêtre « Aucune source ».
  - en 2.4.1 : un réglage changé puis Retour (depuis la liste ou depuis les onglets) est gardé après réouverture ; Annuler l’oublie.
  - en 2.5.0 : « Qui regarde ? » au démarrage, le passage d’un profil à l’autre (l’accueil se recharge avec les bonnes rangées), le profil Enfants et son menu, le code PIN (un mauvais code redemande, le bon ouvre le profil), un téléchargement complet puis lu depuis le fichier, sa mise en pause pendant une vidéo puis sa reprise au bon endroit, la page et la rangée Téléchargements, les badges « Prêt » et « Téléchargé ».
  - en 2.5.1 : l’épisode suivant lancé seul à la fin du générique, l’épisode fini marqué vu et « Continuer » qui propose le suivant ; une liste de lecture créée puis remplie sans décaler les autres rangées ; la TV en direct et le guide ; les 12 tuiles du hub Réglages ; le profil Enfants (menu, rangées, recherche qui ne garde que l’animation) ; le badge de chargement qui disparaît ; la rubrique vStream avec le **vrai vStream 4.3.3** (ses 8 rangées remplies : Coflix, ADKami, French Stream…).
  - en 2.6.0 : le calage du son avec la vidéo de test (← ← donne 50 ms, OK garde le réglage), appliqué ensuite à d’autres vidéos ; le réglage en direct pendant une vidéo, annulé par Retour ; l’écran de chargement avec ses 3 étapes et son pourcentage ; l’accueil préparé pendant l’écran d’ouverture (barre et pourcentage, puis accueil rempli), **OK** qui ouvre tout de suite, « Qui regarde ? » avant la préparation ; l’analyse des chaînes coupée en plein milieu en fermant Kodi, puis reprise toute seule au démarrage suivant (14 chaînes déjà faites sur 32, seules les 18 restantes retestées).
  - en 2.6.1 : une vraie coupure du réseau pendant un film (serveur qui ne répond plus) : « Chargement… » par-dessus la vidéo, Kodi qui abandonne, position gardée, pastille sur l’accueil, puis reprise toute seule au même endroit dès le retour du réseau ; l’écran « Connexion perdue » ; la barre de démarrage du PVR masquée alors qu’une autre barre de progression reste visible.
  - en 2.6.2 : IPTV Simple allumé sans liste (Kodi bloqué sur « Starting ») puis éteint par Raketa Flow ; une analyse lancée en arrière-plan qui éteint la TV, l’avancement sur la page TV, **TV en direct** cliqué pendant l’analyse (message avec l’avancement), puis la TV démarrée seule à la fin de l’analyse et la page « Chaînes TV » ouverte ; la réparation au démarrage quand les chaînes sont prêtes mais pas lues ; un arrêt brusque de Kodi (processus tué) signalé au démarrage suivant avec son rapport.
  - en 2.7.0 : **Gérer… → Gestionnaire de chaînes** ouvert deux fois sans écran noir ni fermeture de Kodi, le gestionnaire de groupes, la recherche TV ; une analyse de 8 chaînes de 4 pays, puis Belgique, Cameroun et « Sans pays » décochés (5 chaînes dans IPTV Simple), une chaîne masquée (4 chaînes), une chaîne principale passée en tête avec sa ★, la recherche « afric » qui trouve et lance Africanews ; en mode tactile, avec la souris : bouton ←, ouverture d’un dossier sans toucher le menu, barre de lecture touchée à 4 endroits (5 %, 26 %, 76 %, 99 % pour 4, 25, 75 et 98 % visés). La liste GitHub a été construite et publiée par GitHub Actions.
  - en 2.9.0 : la bande-annonce qui passe à droite pendant la recherche des liens, puis s’arrête au moment où la vraie vidéo démarre ; une **vraie mise à jour automatique de Kodi** (dépôt de test local) pendant un film : le film continue, le service relancé par Kodi le suit toujours, aucune fenêtre pendant la lecture, puis après l’arrêt la question « Redémarrer » au bout de 20 s, « Nouveautés » qui montre les changements, « Redémarrer » qui recharge Raketa Flow ; la liste des chaînes refaite après la mise à jour.
  - en 2.13.0 : marqueur « Vu » et barre de lecture sur les affiches, « S1 · E6 » sur une série en cours ; « Pour toi » avec la sélection (sans les titres vus) et ses rangées Action, Drame, Romance et « Drame : séries pour toi » ; Mes listes → Plateformes (rangée qui ne se chargeait pas avant), page Netflix puis Retour vers « Mes listes » ; page Crunchyroll en mode tactile (pastilles et grille) ; adresse trakt.tv lue hors ligne (machine de test sans accès à Trakt) ;
  - menu court et « Explorer » : profil en haut (ouvre « Qui regarde ? »), tuiles Documentaires, Catalogue vStream, Guide TV et Pour toi (aussi en mode tactile), Retour qui revient sur « Accueil » dans le menu ; liste `tvtime.trakt.tv/lists/32385660?name=Amazon+Prime+Shows…` ajoutée sous le nom « Amazon Prime Shows » sans réponse de Trakt ;
  - en 2.12.1 (mode tactile, à la souris) : pastille « Films tendance » touchée, son catalogue dans la grille ; 4ᵉ affiche touchée : c’est bien ce titre qui se lance (avant : toujours la première de la rangée) ; appui long sur la 6ᵉ : ses options, fermées par ✕ ; grille qui défile ; Menu → Films, puis Retour vers l’Accueil ; page TV et dossiers vStream avec la nouvelle barre ; **mode box** (sans le mode tactile) comparé pixel par pixel à la 2.11.3 : accueil, menu, rubrique, menu de l’appui long, réglages et liste de choix identiques ;
  - en 2.12.0 (mode tactile, à la souris) : accueil avec la barre de gros boutons et deux rangées entières ; ▼ et ▲ d’une rangée à l’autre ; Menu → Films, Séries, TV en direct, Réglages et vStream ; ← depuis Films et depuis un dossier vStream ; Retour (touche) de Films à l’Accueil du premier coup ; Rechercher ouvre le clavier ; ✕ sur le menu de l’appui long (aucune action, aucun favori ajouté) et sur une liste de choix (rien de choisi) ; aucune erreur dans le journal de Kodi ;
  - en 2.11.3 (test complet) : démarrage, « Qui regarde ? », accueil, Films, Séries, Animés, Documentaires, Replay, Mes listes, vStream (dossier et sous-dossier dans le design) et Mes extensions remplis ; recherche « orbite » rangée par catégories ; un film lancé (écran de chargement, lien mort écarté), Retour, puis « Reprendre à 2:09 » ; un épisode avec « Épisode suivant » en haut et « Passer l’intro » flottant, préparé à la moitié puis enchaîné ; TV : favori ajouté sans que la liste bouge et retrouvé dans « ★ Favoris » en quittant la TV, une chaîne lancée (« EN DIRECT », ni Suivant ni Intro) puis arrêtée net par Retour ; Guide TV, réglages de Raketa Flow et de Kodi, profils, menu Quitter ; passage de Kodi en anglais puis en français ;
  - en 2.11.2 : un favori ajouté puis retiré à la 56ᵉ chaîne de la page TV : la liste reste sur la 56ᵉ (avant : retour à la 1ʳᵉ 25 s plus tard), puis relue 6 s après le retour à l’accueil ; menu d’une chaîne avec un seul bouton favori, que la télécommande parcourt sans s’arrêter sur les boutons masqués ; dans le lecteur, « Épisode suivant » en haut à droite dès 30 s pour un épisode qui a une suite, aucun bouton pour le dernier épisode, ni « Intro » ni « Suivant » pour un film ; « Passer l’intro » flottant (+85 s), puis plus de bouton ; « Épisode suivant » pressé depuis le haut : écran de chargement de l’épisode 4, lancé 5 s plus tard ;
  - en 2.11.0 : à la moitié d’un épisode, la jauge ronde en haut à droite, puis la fine barre au bout de quelques secondes, la jauge entière quand les commandes sont ouvertes, puis plus rien quand la suite est prête et l’épisode suivant lancé à la fin ; Suivant pressé pendant cette préparation (il la reprend) ; Suivant pressé à 1 min avec une recherche de 12 s : la vidéo continue, puis la carte « La suite est prête » (Lire maintenant → épisode 2 ; Continuer à regarder → l’épisode continue, et Suivant relance la suite aussitôt) ; vidéo arrêtée pendant la préparation : jauge partie en moins de 3 s, rien de lancé ; Suivant pressé pendant une recherche de 45 s du service : une seule recherche, puis la carte ; « Lire maintenant » vers un épisode déjà commencé : la question « Reprendre à 2:05 » par-dessus l’épisode en cours, sans jauge, puis l’épisode 2 repris au bon endroit ; bande-annonce toujours visible dans son cadre (sur PC) ;
  - en 2.10.1 : le plantage de Kodi reproduit avec une fausse extension YouTube lente (bande-annonce, puis plantage au moment du film, 4 fois sur 4), puis plus aucun plantage après la correction (4 essais où la bande-annonce joue avant le film, dont un avec Retour, et 2 où YouTube échoue ou est en pause) ; image de la bande-annonce dans le cadre, écran de recherche toujours affiché ; YouTube en échec : film lancé environ 4 s après la fin de la recherche, puis plus de bande-annonce ; Retour pendant la bande-annonce : arrêt immédiat, recherche en arrière-plan, film lancé ensuite ;
  - en 2.10.0 : l’analyse lancée seule après la mise à jour, avec la vraie liste GitHub (4 709 chaînes) ; « Déjà à jour : liste Raketa Flow du 13/12 » ; une liste GitHub plus récente reprise sans analyse (TV relancée tout de suite à la demande, pas relancée quand les chaînes sont les mêmes) ; une relecture demandée pendant que la page TV est ouverte, faite seulement après le retour à l’accueil ; la ligne d’état en haut de la page TV ; une chaîne morte ajoutée à une liste, testée à la 1ʳᵉ analyse puis écartée sans test à la 2ᵉ.
  - en 2.8.0 : passage d’un profil adulte au profil Enfants, puis au profil principal protégé par un code (mauvais code puis bon code), et choix au démarrage, avec chaque fois les rangées du bon profil ; Gauche sur le premier profil qui ne saute plus sur « Ajouter un profil » ; un rappel de chaîne affiché à l’heure avec « Regarder | Annuler », **Annuler** qui le ferme sans qu’il revienne (le bouton d’origine de Kodi, lui, le recréait aussitôt) ; la liste Raketa Flow intégrée qui relance l’analyse au démarrage.

Le détail des audits (ce qui a été vérifié, chaque défaut trouvé et sa correction) est dans [`docs/AUDIT-2.18.1.md`](docs/AUDIT-2.18.1.md) (35 défauts corrigés), [`docs/AUDIT-2.17.1.md`](docs/AUDIT-2.17.1.md) (23 défauts corrigés), [`docs/AUDIT-2.15.2.md`](docs/AUDIT-2.15.2.md) (41 défauts corrigés) et [`docs/AUDIT-2.5.1.md`](docs/AUDIT-2.5.1.md).

## Limites connues

- Rien n’a encore été essayé sur une **vraie Mi Box**, ni avec les vrais sites de vStream.
- **Partage entre mes box** : essayé avec un faux GitHub local, pas encore avec le vrai github.com (inaccessible depuis la machine de test).
- **Plateformes, Pour toi et listes Trakt** : TMDB et Trakt ne sont pas joignables depuis la machine de test. Les rangées ont été vérifiées avec un vStream simulé, qui ne filtre pas par plateforme ni par genre. Une plateforme dépend de ce que TMDB sait de sa disponibilité dans le pays choisi : un catalogue peut être plus petit que sur la plateforme elle-même. Une liste TV Time ajoutée sans réponse de Trakt garde le nom écrit dans son adresse ; son nombre de titres et les listes d’un profil arrivent à la mise à jour du jour suivant.
- **Mise à jour rapide des chaînes** : elle a besoin d’une première analyse complète en 2.10.0 (faite seule après la mise à jour). La reprise des chaînes mortes de GitHub n’a pas été essayée avec le vrai fichier : il sera publié par le prochain passage de la tâche GitHub (en attendant, la box teste comme avant).
- **Liste Raketa Flow** : elle est testée depuis les serveurs de GitHub (aux États-Unis). Une chaîne bloquée hors de son pays peut y paraître morte et être retirée, ou marcher là-bas et pas chez toi ; mets **Tout retester sur cette box (sans les vérifications GitHub)** (onglet **TV en direct**) pour tout revérifier depuis ta box. Sur une petite box, au-delà de 2 000 chaînes vérifiées, les dernières (pays les plus lointains) ne sont pas gardées. Les catégories des chaînes sans groupe connu sont devinées d’après leur nom.
- **Mode tactile** : essayé dans Kodi avec une souris, pas sur un vrai téléphone ni sur un iPhone ; les gestes (glisser, appui long) sont ceux de Kodi.
- **Débit de la connexion** (2.18.0) : c’est le débit vers le serveur de test de Cloudflare, proche de la box, pas vers le site de la vidéo, qui peut être plus lent. L’envoi d’une connexion très asymétrique peut être sous-estimé sur les petits envois. La mesure partage la connexion avec la recherche des liens : sur une connexion très lente, la recherche peut prendre une ou deux secondes de plus (réglage pour la couper). En direct, une recherche d’une minute utilise environ 10 à 15 Mo sur une connexion rapide (moins sur une connexion lente) : avec une connexion mobile limitée, coupe la mesure. Sur une connexion très rapide, une mesure dure moins d’une seconde : les chiffres changent alors seulement toutes les 10 s. Pas encore essayé sur une Mi Box ni sur une vraie connexion lente ; si un fournisseur d’accès bloque `speed.cloudflare.com`, la réception est mesurée sur GitHub et l’envoi n’est pas affiché.
- Le calage du son corrige un retard **constant**. Un son qui part en retard par moments (Bluetooth instable) ou qui continue un peu après l’arrêt vient de l’enceinte ou de la TV ; un câble HDMI ou optique, ou le mode « jeu » / « faible latence » de la TV, l’améliore.
- **Coupure du réseau** : Kodi donne l’heure de lecture avec un peu de retard, donc « Chargement… » peut apparaître quelques secondes après que l’image s’est figée. Selon la box, Kodi abandonne la vidéo au bout de 25 s à 1 min de coupure ; la reprise se fait ensuite au retour du réseau. Sur un vrai site, un lien qui a expiré pendant la coupure est remplacé par le suivant.
- **Arrêts brusques** : la cause exacte des fermetures de Kodi sur la Mi Box n’est pas encore prouvée. Le prochain arrêt sera décrit dans le Journal de Raketa Flow. La fermeture de Kodi figé a été essayée par les tests automatiques, pas sur une vraie box figée. Une chaîne morte n’est abandonnée qu’au bout de 8 s ; depuis la 2.10.0, elle n’est plus retestée à chaque analyse.
- La pause de l’analyse des chaînes quand la connexion tombe n’a été essayée que par les tests automatiques ; la reprise après la fermeture de Kodi, elle, a été essayée dans Kodi.
- Le choix automatique repose sur ce que les sites écrivent dans le nom des liens (VF, MULTI, 1080p, CAM…). Un lien sans indication passe après les autres.
- Pas encore essayés en vrai : les règles d’Elementum et de Burst et l’épisode suivant par Elementum (pas de sites de torrents depuis la machine de test : le choix des torrents a été essayé dans Kodi avec un Elementum simulé), les comptes premium, Elementum lancé à la demande, les suggestions TMDB pendant la recherche, la qualité adaptative sur une vraie connexion lente et l’appui long sur Retour avec une vraie télécommande.
- Les rangées Trakt, les sagas et les images TMDB de l’écran de recherche n’ont pas pu être essayées avec les vrais services : Trakt et TMDB ne sont pas joignables depuis la machine de test.
- **Téléchargements** : les vidéos HLS chiffrées sont ignorées (Raketa Flow passe à la source suivante), et l’avancement affiché dans une liste se met à jour quand on y revient, pas en direct. Les liens vStream sont ouverts quand la box est au repos, car vStream ne sait pas travailler pendant une vidéo.
- **Profil Enfants** : le tri repose sur les genres et la classification fournis par TMDB. Un titre mal classé chez TMDB peut passer ; un titre sans genre est écarté.
- **AniSkip** et les recommandations demandent Internet. Sans réponse, le bouton Intro et l’apprentissage restent disponibles.
- **Bande-annonce** : la correction de l’image noire sur Android (Mi Box) n’a pas pu être essayée sur une vraie box Android : sur PC, l’image passait déjà. Essayée dans Kodi avec une vidéo de test, pas avec la vraie extension YouTube (YouTube et TMDB ne sont pas joignables depuis la machine de test). Sans extension YouTube, ou si TMDB n’a pas de bande-annonce pour le titre, l’affiche reste à sa place. Elle prend un peu de connexion pendant la recherche : sur une connexion très lente, mets **Désactivée**.
- **Après une mise à jour** : Kodi a déjà relancé le service avec la nouvelle version et rechargé l’apparence ; il n’y a rien à redémarrer (2.17.2). Seule l’installation de secours de **Réglages → Installer la mise à jour**, quand Raketa Flow pose lui-même les fichiers, demande encore quelque chose : pour l’apparence seule, **Redémarrer** (rechargement de l’apparence) ; pour l’extension, « se terminera au prochain démarrage de Kodi », car Kodi ne relance pas son service (2.18.1). Si une installation ratée a retiré l’apparence, Kodi passe à la sienne (Estuary) : remets Raketa Flow dans Réglages → Interface → Apparence. Pour un vrai redémarrage, **Quitter → Redémarrer Kodi** reste disponible.
- **2.16.0** : la page d’un titre, la lecture directe des rangées TMDB et Trakt et la réparation de la TV ont été essayées dans Kodi avec un TMDB, un vStream et des chaînes simulés, pas avec les vrais services ; le changement de source derrière la vidéo, avec des sources simulées.
- **2.18.2** : dans Kodi 21 sur PC, recherche d’un film ralentie à 45 s : débit mesuré sur le vrai serveur de Cloudflare au début (121 / 104 Mbit/s), puis remesuré toutes les 10 s (138, 139, 142, 181 Mbit/s ; envoi remesuré à 30 s : 71 Mbit/s), avec le point « EN DIRECT » ; tout s’arrête quand le film démarre. Barre « Volume » : son coupé puis rendu comme le fait la bande-annonce, la barre reste cachée ; son coupé à la main, petite pastille « Son coupé ». Pas essayé avec la vraie extension YouTube, ni sur une Mi Box.
- **2.18.1** : audit de la 2.18.0, voir `docs/AUDIT-2.18.1.md`. Dans Kodi 21 sur PC : toutes les entrées du menu et les six tuiles « Explorer » s’ouvrent sans erreur ; recherche des liens d’un film avec le vrai serveur de Cloudflare (168 Mbit/s reçus, 67 Mbit/s envoyés), le film démarre, Retour l’arrête ; page d’une série (3 saisons, 6 épisodes, Continuer, Recommencer). Les corrections de la lecture (torrents, sources signalées, saison suivante), surtout par les tests automatiques. Pas encore essayé sur une Mi Box ni sur un téléphone.
- **2.18.0** : dans Kodi 21 sur PC, recherche d’un titre lent (10 s) : le débit a été mesuré sur le vrai serveur de Cloudflare en moins de 2 s (« Excellente · assez pour la 4K », réception 135 Mbit/s, envoi 66 Mbit/s, la machine de test étant dans un centre de données) pendant que la recherche continuait. Avec une mesure lente posée à la main (2,3 et 0,8 Mbit/s) : « Faible » en orange, « trop juste pour ta qualité minimale (720p) ». Pendant la mesure : « mesure en cours… » et « … ». Pas encore essayé sur une Mi Box ni sur une vraie connexion lente.
- **2.17.2** : dans Kodi 21 sur PC, mise à jour automatique simulée avec un dépôt local (2.17.2 vers une version plus récente) : l’ancien service s’est arrêté en 0,13 s (au lieu de plus de 5 s puis tué), l’apparence n’a manqué qu’un dixième de seconde, puis le message « Raketa Flow est à jour » ; OK ne recharge rien. Écran noir provoqué (apparence retirée) avec des appuis sur la télécommande : apparence remise seule et message « Écran noir réparé ». **Quitter** : service arrêté en 0,2 s. Pas encore essayé sur une Mi Box ni avec une installation qui échoue vraiment.
- **2.17.1** : audit de la 2.17.0, voir `docs/AUDIT-2.17.1.md`. Dans Kodi 21 : Retour depuis « Pour toi », Films et la recherche, page d’un film et d’une série (Continuer lance l’épisode sans question), TV (chaîne lancée puis arrêtée par Retour). Sur le profil Enfants, la sélection du menu après Retour peut être décalée d’une ligne pour les entrées après TV en direct. Pas encore essayé sur une Mi Box.
- **2.17.0** : dans Kodi 21, avec un vStream et des fiches de test (TMDB n’est pas joignable depuis la machine de test, donc pas de résumé ni d’affiche quand la page est ouverte sans elles) : clic sur un film et sur une série depuis l’accueil, depuis une liste complète (fenêtre Vidéos) et au doigt en mode tactile ; Continuer (reprise à 4:40 sans question), Recommencer (S1 · É1 depuis le début), clic sur un épisode de la saison 2, clic sur une suggestion, ouverture sur la bonne saison d’une série à l’autre, et le réglage de lecture directe. Pas encore essayé sur une Mi Box.
- **2.16.3** : dans Kodi 21, avec deux fausses chaînes : une qui ne répond jamais a été arrêtée au bout de 14 s (au lieu de 30) puis retirée de la TV ; une bloquée (403) a été expliquée puis retirée. Le cas « Kodi fermé pendant qu’il ne servait pas » a été essayé en tuant Kodi. Elementum en mode bibliothèque n’a été essayé que par les tests automatiques (pas de téléphone Android ni de vrai Elementum sur la machine de test). Une chaîne bloquée hors de son pays (comme RTL9 depuis Madagascar) ne peut pas être reproduite ici : c’est la box qui la teste depuis sa connexion.
- **2.16.2** : dans Kodi 21, analyse automatique sur « Jamais » : la box a quand même lu la liste de GitHub au bout de 90 s et la page TV affiche « vérifiée à … ». Le second passage de GitHub et son arrêt quand la liste du jour existe déjà ont été essayés hors de GitHub ; ils tourneront pour la première fois le 15/12 à 14:17 UTC. La vraie box n’a pas été essayée.
- **2.16.1** : la mise à jour automatique a été essayée dans Kodi 21 avec le vrai dépôt GitHub (2.15.2 → 2.16.0, puis la question « Redémarrer ») ; les corrections de la lecture et de la TV, surtout par les tests automatiques. Retour pendant la mise en mémoire d’un torrent est reconnu par une touche pressée moins de 12 s avant la fermeture de la fenêtre d’Elementum : un torrent qui échoue juste après une touche est pris pour un Retour (il reste retenu).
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
iptv/                       sources, chaînes payantes et chaînes malgaches de la liste TV Raketa Flow
docs/captures/              captures d’écran ; docs/banner.png et docs/demo.gif (en-tête du README)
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
| `python3 tools/make_loader.py` | Régénère les orbites néon du chargement animé (`skin.raketaflow/media/loader/`). |
| `python3 tools/make_readme_art.py` | Régénère la bannière et la démo animée du README à partir des captures. |
| `python3 tools/make_fonts.py --src <dossier Inter>` | Régénère les polices allégées (Kodi n’affiche que les polices TrueType). |
| `python3 tools/iptv_clean.py --out out` | Construit la liste TV Raketa Flow (`raketa-clean.m3u`, `raketa-mg.m3u`, `raketa-tested.json`, `report.json`). GitHub Actions le lance chaque nuit (`.github/workflows/iptv-clean.yml`) et publie le résultat sur la branche `iptv-list`. |
| `python3 tools/gen_pvr_dialogs.py`, `python3 tools/gen_fallback_windows.py` | Génèrent les fenêtres TV de Kodi et les fenêtres simples des parties de Kodi que le skin n’habille pas. |
| `python3 -m pytest tests` | Lance les tests de l’extension. |

Pour publier une mise à jour :

1. Augmenter la `version` dans le `addon.xml` concerné.
2. Lancer `python3 tools/build_repo.py`.
3. Pousser sur `main` : Kodi propose alors la mise à jour.
