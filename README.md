# VStream Flow

Skin Kodi sombre et élégant, pensé pour une navigation simple à la télécommande et les ressources limitées d’une Mi Box.

## Ce que contient cette version

- Accueil 1080p avec accès direct à VStream, ses films/séries, sa recherche, IPTV et Elementum s’il est installé.
- Rangée VStream activable ou masquable dans **Réglages faciles**.
- Écran de réglages en français avec raccourcis vers les paramètres de VStream, Elementum, Burst, Trakt, IPTV Simple et du lecteur Kodi.
- Listes vidéo en affiches, chargement limité à un élément en avance et absence de lecture automatique de bande-annonce.
- OSD de lecture épuré avec pause/reprise, arrêt, navigation de lecture et bouton **Épisode suivant** quand Kodi a un élément suivant en file.
- Dépôt Kodi et archives installables sous `packages/`.
- Installateur unique **VStream Flow - Installation simple** : installe le skin et les dépendances de base IPTV Simple et Trakt.

## Installation

Les étapes sont dans [install/README.md](install/README.md). Sur Mi Box, ajoute la source `https://vagnondily.github.io/raptd/`, installe le ZIP du dépôt, puis lance **VStream Flow - Installation simple** depuis ce dépôt. L’installation configure les valeurs par défaut; comptes et URLs personnels restent à saisir dans Kodi.

## Extensions et sources

VStream, Elementum/Burst, Trakt et PVR IPTV Simple sont des extensions séparées. L’installateur ajoute IPTV Simple et Trakt; VStream et Elementum/Burst restent facultatifs et se configurent depuis l’accueil quand installés. Aucun catalogue de fournisseurs ou lien de film n’est inclus. Pour la télévision, l’utilisateur fournit une playlist officielle, gratuite ou autorisée; le projet n’intègre ni identifiants ni abonnement IPTV.

La playlist publique Free-TV indiquée dans la discussion peut être ajoutée dans PVR IPTV Simple, mais sa disponibilité varie par chaîne et par pays; aucune chaîne de Madagascar n’est garantie. Les listes restent modifiables au fil du temps dans les réglages IPTV.

## Compatibilité et limites

- Cible de développement : Kodi 21, interface 1920×1080. La compatibilité Kodi 22 et le rendu sur Mi Box restent à vérifier sur appareil.
- Le skin ne vérifie pas lui-même la disponibilité des liens vidéo et ne choisit pas un hébergeur VStream. Seule l’extension qui fournit le média peut le résoudre et le lire.
- L’OSD **Épisode suivant** appelle la commande Kodi `Next` et s’affiche seulement lorsque le lecteur a un élément suivant en file. VStream possède aussi son propre mécanisme Up Next pour les séries.
- Les images sont chargées par Kodi lors de la navigation; aucune vidéo n’est préchargée en arrière-plan.
- Aucun logiciel ne peut être garanti sans défaut avant des essais sur le matériel et les extensions exacts de l’utilisateur.

## Développement

`addon.xml` déclare le skin. `1080i/Home.xml`, `1080i/MyVideoNav.xml`, `1080i/SkinSettings.xml` et `1080i/VideoOSD.xml` contiennent les fenêtres principales. `repository.vstreamflow/addon.xml` déclare le dépôt Kodi. `script.vstreamflow.setup` installe le skin et ses dépendances de base. Les archives versionnées sont générées depuis ces sources et référencées dans `addons.xml`.

Titan Bingie sert d’inspiration pour les rangées et raccourcis personnalisables. VStream Flow reste volontairement moins dépendant d’extensions auxiliaires afin de privilégier la simplicité et la fluidité sur Mi Box.
