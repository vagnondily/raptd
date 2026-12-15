# Installer Raketa Flow sur Kodi / Mi Box

Il faut Kodi 21 (Omega). Sur la Mi Box, installe ou mets à jour Kodi depuis le Google Play Store.

**Raketa Flow est déjà installé ?** Ne désinstalle rien. Depuis la 2.2.0, quand une nouvelle version existe, un point rouge apparaît sur **Réglages** : ouvre-les et choisis **Installer la mise à jour de Raketa Flow** (tout en haut). Sinon : **Extensions → Mes extensions → Raketa Flow → Mettre à jour**, pour l’apparence et pour l’extension. Kodi le fait aussi tout seul en moins de 24 heures, et tes réglages, ta liste et tes reprises sont gardés. Depuis la 2.9.0, après une mise à jour faite par Kodi, Raketa Flow le dit et propose **Redémarrer** (quelques secondes, sans quitter Kodi), jamais pendant une vidéo ou une chaîne.

Si Raketa Flow n’apparaît pas dans **Mes extensions**, c’est que les zips ont été installés sans le dépôt : le bouton ci-dessus installe le dépôt en même temps que la mise à jour.

## 1. Autoriser les sources inconnues

**Paramètres → Système → Extensions → Sources inconnues** : active-le et confirme.

## 2. Ajouter le dépôt Raketa Flow

1. **Paramètres → Gestionnaire de fichiers → Ajouter une source → <Aucun>**.
2. Tape `https://vagnondily.github.io/raptd/`, nomme la source **Raketa**, puis **OK**.
3. **Extensions → Installer depuis un fichier zip → Raketa → `repository.raketaflow-1.1.0.zip`**.

Ce dépôt donne aussi accès à **vStream** et aux modules dont il a besoin (`script.module.qrcode`, `script.module.requests`…), ainsi qu’à **Trakt** : ils s’installent même si le dépôt officiel de Kodi ne répond pas.

## 3. Installer le skin

**Extensions → Installer depuis un dépôt → Raketa Flow Repository → Apparences → Raketa Flow → Installer**.

L’extension Raketa Flow s’installe en même temps. Kodi propose ensuite de passer à la nouvelle apparence : réponds **Oui**.

## 4. Laisser faire l’assistant

Au premier démarrage, l’assistant s’ouvre tout seul (il reste dans **Réglages → Assistant d’installation**). Choisis la langue, puis les extras voulus.

Un **écran d’installation** s’affiche alors : à gauche, chaque module avec son état (en attente, en cours, prêt, indisponible) et la progression ; à droite, une présentation des fonctions de Raketa Flow en images. La télécommande reste active :

- **← →** font défiler la présentation ;
- **Retour** ou **Continuer en arrière-plan** : l’installation continue, une petite barre en bas à droite la suit, et tu peux déjà naviguer ;
- à la fin, **Terminer**, ou **Réessayer ce qui manque** si un module n’a pas pu être installé.

L’assistant :

1. ajoute les dépôts nécessaires (vStream, Elementum, TMDb Helper). Le dépôt d’Elementum est copié dans le dépôt Raketa Flow : pas besoin de navigateur ni de télécharger un zip ;
2. installe la langue de Kodi, vStream, IPTV Simple, InputStream Adaptive, InputStream FFmpeg Direct et a4kSubtitles ;
3. installe les extras choisis : YouTube, Catch-up TV & More, Trakt, Elementum + Burst, TMDb Helper ;
4. règle vStream sur les vues Raketa Flow, ainsi qu’Elementum et Burst (mêmes règles que vStream, toutes les sources publiques) et TMDb Helper (Elementum en lecteur par défaut) ;
5. règle les sous-titres automatiques, la mémoire de lecture (64 Mo conseillés sur Mi Box) et le clavier ;
6. retire l’élément « .. » des dossiers et installe l’écran de démarrage Raketa Flow ;
7. demande quelle box tu utilises : **petite box** (Mi Box, Fire TV Stick : mode économe) ou **box puissante** (Mi Box S, Shield, Fire TV 4K Max : mode confort, images HD, Elementum toujours prêt). Tu peux changer d’avis dans **Réglages → Réglages Raketa Flow → Box et performances** ;
8. prépare le catalogue de l’accueil (« Préparation du catalogue »), pour que les rangées s’affichent tout de suite ensuite.

Si un dépôt ne répond pas, l’écran l’indique en rouge : relance plus tard **Réglages → Installer ou réparer les modules**, qui installe seulement ce qui manque, sans reposer les questions.

Pour Trakt, connecte ensuite ton compte : **Réglages → Connecter mon compte Trakt**.

Tu as un compte **Real-Debrid**, AllDebrid, Premiumize, TorBox ou Debrid-Link ? **Réglages → Comptes premium**. Real-Debrid et AllDebrid affichent un code à taper sur ton téléphone ; pour les autres, copie la clé API de ton compte. Sans compte, rien ne change.

## 5. Ajouter des chaînes TV (facultatif)

- **Liste Raketa Flow** : intégrée d’office depuis la 2.8.0, en plus de tes 6 listes. Elle est vérifiée chaque nuit sur GitHub (chaînes mortes et doublons retirés, aucune chaîne payante) ; la box ne reteste pas ces chaînes, donc l’analyse va vite. Pour choisir Madagascar seulement ou la couper : réglages de Raketa Flow, onglet TV, **Liste Raketa Flow prête**. Sur une autre box ou dans une autre application (VLC, TiviMate…), utilise l’adresse `https://raw.githubusercontent.com/vagnondily/raptd/iptv-list/raketa-clean.m3u` (ou `raketa-mg.m3u` pour Madagascar seulement).
- **Listes publiques iptv-org** : **Réglages → Ajouter des listes de chaînes**, puis choisis par pays (Madagascar, France…), langue, catégorie ou région.
- **Tes propres listes** : **Réglages → Réglages Raketa Flow → TV en direct**. Remplis jusqu’à 6 listes (un nom, et l’adresse ou le chemin du fichier M3U). Tu peux y ajouter un guide des programmes XMLTV : une adresse web, ou un fichier sur clé USB.
- Lance ensuite **Réglages → Analyser les chaînes TV**. Les chaînes qui marchent, dans la qualité choisie, apparaissent dans **TV en direct** et dans le **Guide TV**, rangées par catégorie avec Madagascar en tête (réglable).

Ensuite, sur la page **TV en direct** : **Rechercher** trouve une chaîne par son nom, et **Mes chaînes** permet de choisir tes chaînes principales (en tête, avec une ★), de masquer des chaînes et de choisir les pays affichés.

Utilise uniquement des listes que tu as le droit d’utiliser. Raketa Flow n’en fournit pas de privée. Canal+, Novelas TV, Novegasy, GSTV et les autres chaînes du bouquet Canal+ demandent un abonnement : elles ne sont dans aucune liste Raketa Flow.

## Sur un téléphone ou une tablette Android

Installe Kodi depuis le Play Store, puis suis les mêmes étapes. Raketa Flow voit que l’écran n’est pas celui d’une TV et passe en **mode tactile** : touche un élément pour l’ouvrir, appui long pour ses options, glisse pour faire défiler, bouton **←** en haut à gauche pour revenir. Pendant une vidéo, touche l’écran pour voir les commandes, puis touche la barre de progression pour aller à cet endroit. Le mode se change dans **Réglages → Apparence Raketa → Mode tactile**.

## Conseils pour la Mi Box

- **Torrents** : branche une clé USB, choisis un dossier dessus dans **Réglages Raketa Flow → Torrents et Trakt → Dossier de cache des torrents**, puis appuie sur **Appliquer ces réglages à Elementum et Burst**.
- **Rangée figée ou vide** : **Réglages → Vider le cache des listes**.
- **Box qui manque de place ou de mémoire** : **Réglages → Réglages Raketa Flow → Box et performances → Libérer de la place**. Le mode économe est choisi tout seul sur une box à 2 Go.
- **Quitter Kodi** : bouton **Quitter** dans le menu, ou **appui long sur Retour** depuis l’accueil. La touche Accueil de la télécommande renvoie à Android sans fermer Kodi ; c’est Android qui le décide.
- **Changer la langue** : **Réglages → Langue de l’interface** (français ou anglais).
- **Réglages de Kodi** (ajouter des extensions, interface, lecteur…) : entrée **Réglages** du menu de gauche. Les réglages de Raketa Flow sont les deux premières cases.
- **Liste de chaînes énorme** (plus de 10 000) : règle tes pays dans **Réglages Raketa Flow → TV en direct → Pays en premier** (`mg` pour Madagascar) ; ils sont testés d’abord, et l’analyse s’arrête à 1 200 chaînes (réglable).
- **Revenir à l’apparence d’origine** : **Réglages → Revenir à l’apparence Estuary**.
- **Téléchargements sur clé USB** : la mémoire de la Mi Box est petite. Branche une clé, puis choisis un dossier dessus dans **Réglages Raketa Flow → Premium → Dossier des téléchargements**. Garde la qualité à 720p : un film fait alors environ 1 à 2 Go.
- **Profils** : **Réglages Raketa Flow → Premium → Gérer les profils** pour en ajouter (Enfants ou non), les renommer, changer leur couleur ou poser un code. Un profil protégé ne se modifie qu’avec son code.
- **Code oublié** : dans Kodi, **Réglages → Gestionnaire de fichiers → Dossier du profil → addon_data → plugin.video.raketaflow**, supprime le fichier `profiles.json`. Les profils et leurs codes disparaissent ; ce que tu regardais sur le profil principal reste.

## En cas de problème

- **Réglages qui ne restent pas** (jusqu’à la 2.4.0) : corrigé en 2.4.1. Retour enregistre maintenant les changements, comme OK ; seul Annuler les oublie.
- **Écran noir après Retour** (vidéo ou chaîne, jusqu’à la 2.2.0) : corrigé en 2.3.0. Mets à jour, puis quitte et relance Kodi.
- **Écran noir ou Kodi bloqué après une mise à jour automatique** (jusqu’à la 2.17.1) : corrigé en 2.17.2. Si l’écran est encore noir pendant la mise à jour vers la 2.17.2, force l’arrêt de Kodi une dernière fois (Paramètres Android › Applications › Kodi › Forcer l’arrêt) puis relance-le : inutile de vider le cache, Raketa Flow vide lui-même les fichiers temporaires après un arrêt brusque. Ensuite, un écran noir pendant que tu appuies sur la télécommande est réparé tout seul en moins d’une minute.
- **« Ma liste » absente ou qui demande d’autoriser Trakt** : relier l’extension Trakt pendant l’installation sert à noter ce que tu regardes. « Ma liste » passe par Elementum : relie aussi Elementum à Trakt (**Réglages Raketa Flow → Torrents et Trakt → Connecter mon compte Trakt dans Elementum**), elle apparaît alors dans le menu. Les rangées Trakt des rubriques, elles, marchent sans compte.
- **Alertes « The Movie Database — Aucun élément »** (jusqu’à la 2.3.0) : masquées en 2.4.0. Elles venaient de rangées chargées en fond.
- **La télécommande ne fait plus rien** (version 2.0) : mets à jour en 2.1 (**Extensions → Mes extensions → Raketa Flow → Mettre à jour**, ou attends la mise à jour automatique). L’installation ne bloque plus l’écran, et l’accueil se replace sur le menu de gauche quand le catalogue ne répond pas.
- **« La dépendance … n’a pas pu être satisfaite »** à l’installation de vStream : vérifie que le dépôt Raketa Flow est bien installé (étape 2), puis **Réglages → Installer ou réparer les modules**.
- **Elementum ou Burst « indisponible »** : le dépôt d’Elementum lit ses versions sur GitHub depuis la box ; il lui faut quelques secondes au premier démarrage. Relance **Réglages → Installer ou réparer les modules**. Pour l’installer à la main, sans navigateur : **Extensions → Installer depuis un dépôt → Raketa Flow → Dépôts d’extensions → ElementumOrg repository**.
- **Journal pour le développeur** : **Réglages → Réglages Raketa Flow → Box et performances → Journal de Raketa Flow** affiche les dernières lignes utiles. Chaque étape de l’installation et du démarrage y est notée (lignes `[plugin.video.raketaflow] Installation : …` et `Démarrage (0.4 s) : …`).
- **Une page web protégée par Cloudflare** (comme certains sites de chaînes) : Kodi ne sait pas passer la vérification « Je ne suis pas un robot ». Ouvre la page sur ton téléphone, copie l’adresse de la liste M3U, puis colle-la dans une des 6 listes de **TV en direct**.

## Installer sans le dépôt

Les zips sont aussi dans `packages/`. Installe d’abord `plugin.video.raketaflow`, puis `skin.raketaflow`, avec **Installer depuis un fichier zip**. Sans le dépôt, les mises à jour ne sont pas automatiques ; l’assistant installe quand même le dépôt de vStream et vStream, mais les modules dont vStream a besoin doivent alors venir du dépôt officiel de Kodi.
