# Installer Raketa Flow sur Kodi / Mi Box

Il faut Kodi 21 (Omega). Sur la Mi Box, installe ou mets à jour Kodi depuis le Google Play Store.

## 1. Autoriser les sources inconnues

**Paramètres → Système → Extensions → Sources inconnues** : active-le et confirme.

## 2. Ajouter le dépôt Raketa Flow

1. **Paramètres → Gestionnaire de fichiers → Ajouter une source → <Aucun>**.
2. Tape `https://vagnondily.github.io/raptd/`, nomme la source **Raketa**, puis **OK**.
3. **Extensions → Installer depuis un fichier zip → Raketa → `repository.raketaflow-1.0.0.zip`**.

## 3. Ajouter les dépôts vStream et Elementum

L’extension tire son catalogue de vStream et lit Trakt avec Elementum + Burst. Ces extensions ont leurs propres dépôts : ajoute-les de la même façon (source, puis zip du dépôt).

| Extension | Source à ajouter |
|---|---|
| vStream | `https://kodi-vstream.github.io/repo/` |
| Elementum + Burst (facultatif, pour Trakt en torrent) | `https://elementum.surge.sh/` |

## 4. Installer le skin

**Extensions → Installer depuis un dépôt → Raketa Flow Repository → Apparences → Raketa Flow → Installer**.

L’extension Raketa Flow s’installe en même temps. Kodi propose ensuite de passer à la nouvelle apparence : réponds **Oui**.

## 5. Lancer l’assistant

Au premier démarrage, l’accueil affiche **Lancer l’assistant**. Tu le retrouves aussi dans **Réglages → Assistant d’installation**. Il :

1. installe vStream et IPTV Simple si leurs dépôts sont présents ;
2. propose Elementum + Burst et les règle : lecture automatique, pas de CAM, même qualité que vStream ;
3. installe l’extension Trakt (connecte ensuite ton compte dans ses réglages) ;
4. règle la mémoire tampon de lecture (64 Mo conseillés sur Mi Box) ;
5. retire l’élément « .. » en haut des dossiers ;
6. propose d’ouvrir les réglages pour ajouter tes listes de chaînes.

## 6. Ajouter tes chaînes TV (facultatif)

1. **Réglages → Langues, qualité, listes IPTV → TV en direct**.
2. Remplis jusqu’à 6 listes : un nom, et l’adresse ou le chemin du fichier M3U. Ajoute si tu veux l’adresse d’un guide des programmes (XMLTV).
3. **Réglages → Analyser les chaînes TV**. Les chaînes qui marchent, dans la qualité choisie, apparaissent dans **TV en direct**.

Utilise uniquement des listes que tu as le droit d’utiliser. Raketa Flow n’en fournit aucune, et Canal+ demande un abonnement.

## Conseils pour la Mi Box

- **Torrents** : branche une clé USB, puis choisis un dossier dessus dans **Réglages de l’extension → Torrents et Trakt → Dossier de cache des torrents** et appuie sur **Appliquer ces réglages à Elementum et Burst**.
- **Rangée figée ou vide** : **Réglages → Vider le cache des listes**.
- **Revenir à l’apparence d’origine** : **Réglages → Revenir à l’apparence Estuary**.

## Installer sans le dépôt

Les zips sont aussi dans `packages/`. Installe d’abord `plugin.video.raketaflow`, puis `skin.raketaflow`, avec **Installer depuis un fichier zip**. Sans le dépôt, les mises à jour ne sont pas automatiques.
