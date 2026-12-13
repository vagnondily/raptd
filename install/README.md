# Installer Raketa Flow sur Kodi / Mi Box

Il faut Kodi 21 (Omega). Sur la Mi Box, installe ou mets à jour Kodi depuis le Google Play Store.

## 1. Autoriser les sources inconnues

**Paramètres → Système → Extensions → Sources inconnues** : active-le et confirme.

## 2. Ajouter le dépôt Raketa Flow

1. **Paramètres → Gestionnaire de fichiers → Ajouter une source → <Aucun>**.
2. Tape `https://vagnondily.github.io/raptd/`, nomme la source **Raketa**, puis **OK**.
3. **Extensions → Installer depuis un fichier zip → Raketa → `repository.raketaflow-1.1.0.zip`**.

Ce dépôt donne aussi accès à **vStream** : pas besoin d’ajouter son dépôt à la main.

## 3. Installer le skin

**Extensions → Installer depuis un dépôt → Raketa Flow Repository → Apparences → Raketa Flow → Installer**.

L’extension Raketa Flow s’installe en même temps. Kodi propose ensuite de passer à la nouvelle apparence : réponds **Oui**.

## 4. Laisser faire l’assistant

Au premier démarrage, l’assistant s’ouvre tout seul (il reste dans **Réglages → Assistant d’installation**). Choisis la langue, puis les extras voulus. Il :

1. ajoute les dépôts nécessaires (vStream, Elementum, TMDb Helper) ;
2. installe la langue de Kodi, vStream, IPTV Simple, InputStream Adaptive, InputStream FFmpeg Direct et a4kSubtitles ;
3. installe les extras choisis : YouTube, Catch-up TV & More, Trakt, Elementum + Burst, TMDb Helper ;
4. règle vStream sur les vues Raketa Flow, ainsi qu’Elementum et Burst (mêmes règles que vStream, toutes les sources publiques) et TMDb Helper (Elementum en lecteur par défaut) ;
5. règle les sous-titres automatiques, la mémoire de lecture (64 Mo conseillés sur Mi Box) et le clavier ;
6. retire l’élément « .. » des dossiers et installe l’écran de démarrage Raketa Flow.

Si un dépôt ne répond pas, l’assistant le dit : relance-le plus tard, il installe ce qui manque.

Pour Trakt, connecte ensuite ton compte : **Réglages → Connecter mon compte Trakt**.

## 5. Ajouter des chaînes TV (facultatif)

- **Listes publiques iptv-org** : **Réglages → Ajouter des listes iptv-org**, puis choisis par pays (Madagascar, France…), langue, catégorie ou région.
- **Tes propres listes** : **Réglages → Réglages Raketa Flow → TV en direct**. Remplis jusqu’à 6 listes (un nom, et l’adresse ou le chemin du fichier M3U). Tu peux y ajouter un guide des programmes XMLTV : une adresse web, ou un fichier sur clé USB.
- Lance ensuite **Réglages → Analyser les chaînes TV**. Les chaînes qui marchent, dans la qualité choisie, apparaissent dans **TV en direct** et dans le **Guide TV**, rangées par catégorie avec Madagascar en tête (réglable).

Utilise uniquement des listes que tu as le droit d’utiliser. Raketa Flow n’en fournit pas de privée, et Canal+ demande un abonnement.

## Conseils pour la Mi Box

- **Torrents** : branche une clé USB, choisis un dossier dessus dans **Réglages Raketa Flow → Torrents et Trakt → Dossier de cache des torrents**, puis appuie sur **Appliquer ces réglages à Elementum et Burst**.
- **Rangée figée ou vide** : **Réglages → Vider le cache des listes**.
- **Changer la langue** : **Réglages → Langue de l’interface** (français ou anglais).
- **Revenir à l’apparence d’origine** : **Réglages → Revenir à l’apparence Estuary**.

## Installer sans le dépôt

Les zips sont aussi dans `packages/`. Installe d’abord `plugin.video.raketaflow`, puis `skin.raketaflow`, avec **Installer depuis un fichier zip**. Sans le dépôt, les mises à jour ne sont pas automatiques et vStream doit être installé depuis son propre dépôt.
