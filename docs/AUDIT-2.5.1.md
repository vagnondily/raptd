# Audit de Raketa Flow 2.5.1

Audit fait sur la version 2.5.0, corrigé dans la 2.5.1.

Repères dans ce document :
- **[Kodi]** : vérifié à la main dans Kodi 21.2 (Omega) sur PC ;
- **[auto]** : couvert par un test automatique (`python3 -m pytest tests`) ;
- **[code]** : corrigé dans le code, sans test dédié.

## Ce qui a été vérifié

1. **Relecture du code** en 4 parties, chacune lue en entier :
   - navigation, profils, listes, téléchargements et fichiers ;
   - TV (IPTV, guide, favoris) et comptes premium ;
   - service de fond, installation et mises à jour ;
   - chaîne de lecture (recherche des sources, choix, lecteur, épisode suivant).

   Chaque défaut signalé a été vérifié dans le code avant d'être corrigé. Un seul signalement était faux (l'appel `Player.GetAudioDelay` est correct pour Kodi 21) et n'a rien changé.
2. **Contrôles automatiques de cohérence** sur tout le projet : chaque texte affiché existe en français et en anglais, chaque réglage lu existe, chaque action appelée par le skin existe dans l'extension, chaque image utilisée existe, et toutes les fenêtres XML se lisent. Résultat : aucun problème.
3. **Analyse statique** (pyflakes) de l'extension, des outils et des tests : propre.
4. **136 tests automatiques**, dont 26 nouveaux dans `tests/test_audit.py`. Tous passent.
5. **Essai complet dans Kodi 21.2** avec un vStream simulé, puis avec le vrai vStream 4.3.3 pour sa rubrique.

## Défauts trouvés et corrigés

### Profils, listes et fichiers

- **Deux tâches qui écrivent le même fichier en même temps** (reprise, listes, favoris, téléchargements) : l'une pouvait effacer ce que l'autre venait d'écrire. Chaque écriture passe maintenant par un verrou et un fichier temporaire unique, puis remplace l'ancien d'un coup. [auto]
- **Retour sur « Qui regarde ? » au démarrage** ouvrait le profil actif même s'il était protégé par un code. Le code est maintenant demandé. [auto]
- **Depuis le profil Enfants**, on pouvait créer un nouveau profil sans code. Le code du profil principal est maintenant exigé. [code]
- **Suggestions sous le clavier** : le profil Enfants voyait les affiches de toutes les suggestions TMDB. Elles sont maintenant filtrées comme les résultats. [auto]
- **Listes de lecture** : en créant une liste, la file « À suivre » et les autres rangées se décalaient d'un cran. [Kodi]
- **Liste pleine** (200 titres) : l'ajout échouait sans rien dire. Il est maintenant refusé avec un message. [auto]
- **« Continuer »** : un épisode terminé par l'épisode suivant automatique (pendant le générique) restait dans « Continuer » au lieu du suivant. [Kodi]
- **Lecture instantanée** : la préparation des liens au repos faisait remonter des titres en tête de « Continuer ». [auto]
- **Position de lecture** enregistrée toutes les minutes pendant la vidéo. Avant, une coupure de courant faisait perdre toute la séance. [code]
- **Écran des profils** : avec peu de profils, la rangée de tuiles pouvait défiler et sortir de l'écran. Elle est maintenant juste centrée. [Kodi]
- **Panneau Audio / Sous-titres** : si une colonne était vide (une seule piste audio, par exemple), la télécommande n'avait plus rien à sélectionner. [code]
- **Message « Rien trouvé »** affiché à tort dans le profil Enfants. [code]

### Téléchargements

- **Reprise d'une vidéo HLS** après une coupure : des morceaux pouvaient être écrits en double et abîmer le fichier. La reprise repart maintenant exactement du dernier morceau complet. [auto]
- **Changement de source pendant une reprise** : la fin d'une autre vidéo pouvait être collée au début de la première. Les morceaux de l'ancienne source sont maintenant jetés. [auto]
- **Clé USB ou mémoire pleine** : le téléchargement échouait en boucle. Il se met maintenant en pause avec un message clair. [auto]
- **Téléchargement supprimé** : ses fichiers partiels restaient sur le disque. [auto]
- **Coupure réseau** au milieu d'un téléchargement : il est relancé jusqu'à 3 fois avant d'abandonner. [code]

### TV en direct et guide

- **Noms de chaînes avec une virgule** coupés en deux. [auto]
- **En-têtes des listes M3U** (`#EXTVLCOPT`, `#KODIPROP`, `#EXTHTTP` : User-Agent, Referer) ignorés pendant l'analyse. Des chaînes qui marchent étaient jugées mortes. [auto]
- **Flux rtmp, rtsp, udp et plugin://** écartés parce qu'ils ne se testent pas en HTTP. Ils sont maintenant gardés, marqués « non testés ». [auto]
- **Flux HLS chiffrés et flux DASH** rejetés à tort. [auto]
- **Doublons** : la même chaîne de deux pays différents était fusionnée en une seule, et les noms non latins étaient mal comparés. [auto]
- **Chaînes favorites** coupées par la limite de 1 200 chaînes à tester. Elles sont maintenant testées en premier. [auto]
- **Guide TV** : quand la liste et le guide n'utilisaient pas le même identifiant de chaîne, les programmes n'apparaissaient pas. Le guide allégé reprend maintenant les identifiants de la liste. [auto]
- **Allègement du guide** : sur un gros guide, il pouvait faire attendre la fermeture de Kodi. Il s'interrompt maintenant. [auto]
- **Listes M3U enregistrées avec un BOM** (certains éditeurs Windows) : un caractère invisible restait collé au début de la liste. Il est maintenant retiré à la lecture. [auto]
- **Analyse arrêtée en arrière-plan** : elle écrivait une liste incomplète. Elle ne change plus rien quand on l'arrête. [code]
- **Deux analyses en même temps** pouvaient démarrer sur une analyse longue. [code]
- **Liste personnelle dans IPTV Simple** : Raketa Flow pouvait la remplacer. Il la laisse maintenant tranquille. [auto]
- **Groupe « ⭐ Favoris »** affiché avec un carré vide (l'emoji n'existe pas dans la police). Il s'appelle maintenant « ★ Favoris ». L'ancien groupe est remplacé à la prochaine analyse ou au prochain favori. [auto] [Kodi : défaut vu à l'écran]

### Comptes premium

- **Real-Debrid** : le jeton n'était renouvelé qu'une fois expiré, ce qui pouvait faire échouer une lecture. Il est maintenant renouvelé 4 heures avant et transmis à vStream. [auto]
- **Coupure réseau pendant la connexion d'un compte** : la fenêtre plantait. Un message clair s'affiche maintenant. [code]

### Service de fond et installation

- **Verrou des appels à vStream** : un verrou périmé pouvait être libéré par une autre tâche, ou faire attendre la fermeture de Kodi. [auto]
- **Rechargement des rangées** : seules les 10 premières étaient rechargées, les rangées 11 à 16 gardaient de vieilles données. [code]
- **Fenêtres d'installation** : Raketa Flow y répondait seul même quand l'utilisateur était en train de s'en servir. Il ne répond plus que si la télécommande n'a pas été touchée. [code]
- **Tâches de fond pendant l'installation des modules** : elles ralentissaient l'installation. Elles attendent maintenant la fin. [code]
- **Horaires des tâches** (analyse TV, guide, Trakt) calculés en temps réel, et plus en nombre de tours de boucle qui dérivait sur une box lente. [code]
- **Compte Trakt d'Elementum** non retrouvé quand Elementum était désactivé. [code]
- **Menu de gauche** : en revenant des Réglages, le mauvais bouton pouvait être sélectionné. [code]

### Lecture

- **Choix du bon titre** :
  - « Dune » pouvait lancer « Dune 2 » (et l'inverse) ;
  - un film dont le titre finit par un nombre (« Blade Runner 2049 ») perdait ce nombre ;
  - un dérivé ou une page de navigation pouvait passer devant le titre exact.

  [auto]
- **Langue de la source** : des mots du titre du film (« The French Dispatch ») étaient lus comme la langue du lien. [auto]
- **Recherche des sources** : ses tâches continuaient de tourner après la fin, ce qui occupait le processeur de la Mi Box. [auto]
- **Recherche passée en arrière-plan** :
  - une course entre deux tâches pouvait laisser une fenêtre fantôme ;
  - « Lire maintenant » laissait l'indicateur de recherche affiché.

  [code]
- **Recherche annulée** : une liste de sources incomplète était mise en cache et resservie la fois suivante. [code]
- **Choix manuel de la source** : la question « Reprendre ou recommencer ? » n'était pas posée. [code]
- **Épisode suivant** préparé même après l'arrêt de la lecture. [code]
- **Changer de source** sans liste en cache : rien ne s'affichait pendant la recherche. Une fenêtre de progression annulable s'affiche maintenant. [code]
- **Qualité adaptative** : en voulant baisser la qualité, elle pouvait choisir une source plus lourde. [code]
- **Épisodes spéciaux (saison 0)** : leur liste restait vide, et à la fin d'un épisode spécial, « Suivant » lançait le premier épisode de la série. [code]

### Skin

- **Badge « Chargement du catalogue… » bloqué** : une rangée masquée (file « À suivre » vide, par exemple) restait « en chargement » pour Kodi, et le badge ne disparaissait jamais. Seules les rangées visibles comptent maintenant. [Kodi]

## Essai dans Kodi 21.2

Tout ce qui suit a fonctionné, sans erreur Raketa Flow dans le journal de Kodi.

- **Démarrage** : « Qui regarde ? » avec les 4 tuiles, puis l'accueil.
- **Toutes les rubriques** chargées rangée par rangée, chacune en moins de 0,5 seconde : Accueil, Films (16 rangées), Séries, Animés, Documentaires, Replay et vStream.
- **Mes listes** : création de la liste « Soirée », ajout d'un titre, rangées au bon endroit.
- **Épisode suivant** : la carte « S1 · É3 » apparaît pendant le générique, l'épisode 3 se lance seul, l'épisode 2 est marqué vu, et « Continuer » propose l'épisode 3. Retour arrête bien la lecture.
- **TV en direct et guide** : chaînes, groupes, guide des programmes.
- **Hub Réglages** : les 12 tuiles ouvrent la bonne fenêtre (Apparence, réglages de l'extension, Extensions, Interface, Lecteur, Médias, TV, Services, Système, Fichiers, Infos système, Évènements). Les fenêtres natives de Kodi s'affichent dans le style du skin.
- **Profil Enfants** : menu réduit, rangées familiales, recherche qui ne garde que l'animation (« Les Saisons d'Ambre » trouvé, « Orbite Noire », un film d'action, écarté).
- **Rubrique vStream avec le vrai vStream 4.3.3** : les 8 rangées se remplissent (sites de films, séries, animés, documentaires, direct, replay et « Mes vidéos » : Coflix, ADKami, French Stream…).

## Ce qui n'a pas pu être essayé

- **Une vraie Mi Box** : tout a été essayé sur PC.
- **Les vrais sites de vStream en lecture**, **TMDB** et **Trakt** : ils ne sont pas joignables depuis la machine de test. Les rangées TMDB et Trakt y restent donc vides, rapidement et sans erreur.
- **Les comptes premium avec de vrais comptes.**
- **Le message « Playback failed » pendant la recherche Elementum**, signalé plus tôt : toujours ouvert, faute de pouvoir faire tourner Elementum ici.
