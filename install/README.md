# Installation sur Kodi / Mi Box

## Installation depuis une source Kodi

1. Dans Kodi, ouvre **Paramètres → Gestionnaire de fichiers → Ajouter une source → Aucun**.
2. Entre `https://vagnondily.github.io/raptd/` et donne-lui le nom **VStream Flow**.
3. Va dans **Extensions → Installer depuis un fichier ZIP**, choisis la source **VStream Flow**, puis `repository.vstreamflow-1.0.0.zip`. Accepte l’activation des sources inconnues si Kodi le demande.
4. Ouvre **Installer depuis un dépôt → VStream Flow Repository → Extensions programmes → VStream Flow - Installation simple → Installer**.
5. L’installateur installe le skin et ouvre les réglages d’interface pour activer VStream Flow.

## VStream et DNSPython

VStream possède un dépôt séparé. Dans **Gestionnaire de fichiers → Ajouter une source**, ajoute [`https://kodi-vstream.github.io/repo/`](https://kodi-vstream.github.io/docs/installation/). Puis ouvre **Installer depuis un fichier ZIP**, sélectionne cette source et installe `repository.vstream-x.x.x.zip`. Termine par **Installer depuis un dépôt → vStream Repository → Extensions vidéo → vStream**.

Après l’ajout du dépôt VStream, tu peux aussi installer **DNSPython** depuis **Accueil → Réglages faciles → Installer DNSPython**. Ce module est facultatif et ne bloque pas l’installation du skin.

## Première configuration

Depuis l’accueil, ouvre **Réglages faciles**. Les boutons ouvrent les réglages des extensions installées ou proposent leur installation depuis les dépôts Kodi configurés. Pour la TV, installe **PVR IPTV Simple Client**, puis indique l’URL ou le chemin local d’une playlist autorisée dans ses réglages. Les comptes Trakt et les identifiants IPTV restent personnels et ne sont jamais intégrés au paquet.

Elementum et Burst sont facultatifs. Leur guide officiel est disponible sur [elementumorg.github.io](https://elementumorg.github.io/). Ils ne sont pas nécessaires au skin et aucun catalogue de fournisseurs ni lien de contenu n’est inclus. Utilise uniquement des contenus et sources que tu as le droit d’utiliser.

L’extension Trakt de Kodi synchronise le suivi et la bibliothèque. Le bouton **Trakt** de VStream ouvre ses menus Trakt pour films et séries; connecte ton compte depuis VStream pour les activer.

## Installation directe du skin

Le ZIP du skin est disponible dans le dépôt sous `packages/skin.vstreamflow/skin.vstreamflow-0.3.1.zip`. Il peut être installé avec **Installer depuis un fichier ZIP**. L’installateur du dépôt n’impose aucune extension IPTV ou vidéo.
