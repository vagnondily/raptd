# VStream Flow

Skin Kodi sombre et élégant, pensé pour une navigation simple à la télécommande et les ressources limitées d’une Mi Box.

## Ce que contient cette version

- Accueil 1080p qui expose les répertoires VStream (films, séries, animes, documentaires et replays), la navigation Trakt, la TV/IPTV et les réglages; interface volontairement plus légère que Titan Bingie.
- Rangée VStream activable ou masquable dans **Réglages faciles**.
- Écran de réglages en français avec raccourcis vers VStream, DNSPython, Elementum/Burst, Trakt, IPTV Simple et le lecteur Kodi.
- Listes vidéo en affiches, chargement limité à un élément en avance et absence de lecture automatique de bande-annonce.
- OSD de lecture épuré avec pause/reprise, arrêt, navigation de lecture et bouton **Épisode suivant** quand Kodi a un élément suivant en file.
- Dépôt Kodi et archives installables sous `packages/`.
- Installateur **VStream Flow - Installation simple** : installe le skin seul. IPTV Simple, Trakt, VStream et DNSPython restent séparés pour qu’une dépendance externe ne bloque pas l’installation.

## Installation

Les étapes sont dans [install/README.md](install/README.md). Sur Mi Box, ajoute la source `https://vagnondily.github.io/raptd/`, installe le ZIP du dépôt, puis lance **VStream Flow - Installation simple** depuis ce dépôt. VStream se configure ensuite depuis son propre dépôt; les comptes et URLs personnels restent à saisir dans Kodi.

## Extensions et sources

VStream, Elementum/Burst, Trakt, DNSPython et PVR IPTV Simple sont des extensions séparées. Elles se configurent depuis **Réglages faciles**. DNSPython est facultatif et s’installe depuis le dépôt VStream après son ajout; il ne bloque pas le skin. VStream expose ses catégories et Trakt dans l’accueil. L’extension Trakt officielle sert au suivi et à la synchronisation de la bibliothèque; Elementum/Burst reste un lecteur/catalogue optionnel. Le skin ne sélectionne pas automatiquement des sources tierces. Pour la télévision, l’utilisateur fournit une playlist officielle, gratuite ou autorisée; le projet n’intègre ni identifiants ni abonnement IPTV.

Exemple de playlist publique indiquée dans la discussion : [Free-TV IPTV playlist](https://raw.githubusercontent.com/Free-TV/IPTV/master/playlist.m3u8). Sa disponibilité varie par chaîne et par pays; aucune chaîne de Madagascar n’est garantie. Les listes restent modifiables au fil du temps dans les réglages IPTV.

## Compatibilité et limites

- Cible de développement : Kodi 21, interface 1920×1080. La compatibilité Kodi 22 et le rendu sur Mi Box restent à vérifier sur appareil.
- Le skin ne vérifie pas lui-même la disponibilité des liens vidéo et ne choisit pas un hébergeur VStream. Seule l’extension qui fournit le média peut le résoudre et le lire.
- L’OSD **Épisode suivant** appelle la commande Kodi `Next` et s’affiche seulement lorsque le lecteur a un élément suivant en file. VStream possède aussi son propre mécanisme Up Next pour les séries.
- Les images sont chargées par Kodi lors de la navigation; aucune vidéo n’est préchargée en arrière-plan.
- Aucun logiciel ne peut être garanti sans défaut avant des essais sur le matériel et les extensions exacts de l’utilisateur.

## Développement

`addon.xml` déclare le skin. `1080i/Home.xml`, `1080i/MyVideoNav.xml`, `1080i/SkinSettings.xml` et `1080i/VideoOSD.xml` contiennent les fenêtres principales. `repository.vstreamflow/addon.xml` déclare le dépôt Kodi. `script.vstreamflow.setup` installe le skin et ses dépendances de base. Les archives versionnées sont générées depuis ces sources et référencées dans `addons.xml`.

VStream Flow garde peu de rangées et un préchargement limité pour privilégier la navigation et la fluidité sur Mi Box. Titan Bingie sert seulement d’inspiration pour les raccourcis configurables.
