# Raketa Flow 2.25.7 : réglages protégés, box plus rapide, TV plus sûre

Demande : « analyse approfondie et correction ». Le code avait déjà été relu ligne par ligne plusieurs fois. Cette fois, il a
été regardé sous des angles nouveaux : la vitesse sur une petite box, chaque demande depuis le début, des données piégées, des
réglages combinés, plusieurs box ensemble, et les limites laissées ouvertes dans les rapports précédents.
23 défauts trouvés, tous vérifiés par quelqu'un d'autre avant d'être corrigés. Les corrections ont ensuite été relues à leur tour.

## Le plus grave : une coupure de courant pouvait tout effacer

- Kodi vide un fichier de réglages, puis le réécrit. Courant coupé entre les deux, ou box pleine : le fichier reste vide ou à
  moitié écrit, Kodi ne sait plus le lire **et refuse ensuite tout enregistrement**. Comptes, choix et lien entre les box
  étaient perdus pour de bon, et l'assistant revenait à chaque démarrage.
- Raketa Flow garde maintenant une copie saine de ses réglages, et de ceux de vStream, Elementum, Burst, Trakt et des
  sous-titres. Au démarrage, un fichier abîmé est remplacé par sa copie, avant que quoi que ce soit ne le lise.
- **Les réglages de Kodi lui-même** ont le même défaut : il démarrait alors en anglais, sans l'apparence Raketa Flow. Une
  fenêtre l'explique et propose de fermer Kodi ; à la réouverture, tout est comme avant.
- La copie contient des comptes : elle ne quitte jamais la box, et n'est ni dans le journal ni dans le partage.
- Bouton « Par défaut » d'une page des réglages : il effaçait aussi des valeurs qu'on ne voit pas, dont tous les comptes premium
  et l'installation terminée. Plus maintenant.

## Plus rapide, surtout sur une petite box

- Chaque rangée, clic et page chargeait environ 65 modules inutiles. Ils ne sont chargés que s'ils servent.
- Une rangée jamais vue (plateformes, Trakt, premier accueil) ouvrait une connexion sécurisée par titre. La même connexion sert
  maintenant pour toute la rangée.
- Grande liste de chaînes : la rangée TV de l'accueil et la recherche de chaînes ne refont plus dix fois le même calcul.

## Recherche et lecture

- **Qualité entre crochets** (« Dune [BLURAY 1080p] (French) ») : elle n'était pas comprise. Une version française en 1080p passait
  alors après une 720p, une 480p ou une version sous-titrée.
- **Versions filmées en salle**, quand elles sont permises : elles passaient avant une version propre du même film.
- **Séries du même nom** (Charmed, MacGyver, The Office…) : quand le seul site trouvé n'écrit pas l'année, Raketa Flow compte
  maintenant ses saisons et ses épisodes pour savoir laquelle c'est.
- Film encore au cinéma : un seul faux fichier faisait dire « toutes les sources sont fausses ».
- Film lancé depuis les menus d'Elementum : il repart tout seul si son torrent s'arrête.
- Film noté par une ancienne version (« Le Cœur des hommes », « L'Odyssée ») : il reprend au bon endroit et quitte « À suivre » une
  fois vu.
- Épisode suivant sorti mais sans lien : l'écran de fin s'affiche quand même.

## TV

- **Liste de la nuit** : si une liste publique ne se téléchargeait pas une seule fois, toutes ses chaînes disparaissaient des box
  jusqu'au lendemain. GitHub réessaie maintenant trois fois.
- **Chaînes de Madagascar** : si GitHub n'arrive pas à les lire (minute lente, chaîne réservée au pays), elles ne sont plus
  retirées. La box les vérifie elle-même.
- **Abonnement à une seule connexion** dont le serveur garde la place 8 s : la moitié des bonnes chaînes manquait après l'analyse.
  Dans la simulation, il n'en manque plus qu'une, ou aucune.
- **Radios** MP3 et Ogg : elles étaient retirées comme « pas une vidéo ».
- **Guide** : un seul caractère mal écrit dans un programme bloquait toute la mise à jour du guide.
- Le nom et le mot de passe d'un abonnement pouvaient apparaître dans le Journal, la page faite pour être photographiée. Ils
  sont cachés.

## Messages et réglages

- Les messages envoyaient vers des endroits des réglages qui n'existent pas. Tous les chemins ont été refaits un par un, et le
  **Journal Raketa** a maintenant sa tuile dans Réglages.
- Mise à jour : une box éteinte tous les soirs, dont Kodi n'arrive plus à se mettre à jour seul, finit quand même par le dire.
- Trois textes promettaient des choses qui n'arrivent jamais ; ils sont justes.


## Relecture des corrections

Deux relectures par des personnes qui n'avaient pas écrit le code, puis une vérification de chaque remarque. Elles ont trouvé
des défauts dans les corrections elles-mêmes. Tous sont corrigés avant la publication :

- Liste de GitHub vieille de plus d'une semaine, et une seule chaîne de Madagascar qui répond : toute la TV était remplacée par
  trois chaînes.
- Une chaîne malgache lue le matin pouvait disparaître une heure après, à cause des nouveaux essais faits pour une autre.
- Abonnement à 4 connexions, avec des bouquets interdits en tête de liste : 124 bonnes chaînes sur 150 perdues, 20 maintenant
  (simulation). Un serveur qui devient muet ne fait plus durer l'analyse 45 minutes.
- Série du même nom : la bonne était refusée quand elle avait gagné une saison depuis la dernière réponse de TMDB. Et TMDB lent
  le lendemain faisait oublier ce qu'on savait déjà.
- Mesure du débit pendant une recherche : sur une petite box, elle envoyait jusqu'à 2 Mo au lieu de 130 Ko.
- Réglages de Kodi : box pleine, ou Kodi relancé deux fois de suite, la copie ne revenait pas. La question s'ouvrait par-dessus
  un film, et en anglais. Apparence de Kodi reprise exprès : une panne ramenait celle de Raketa Flow.

## Essais

- Tests automatiques : 2 764, dont 128 nouveaux. Les plus importants échouent bien sur le code d'avant.
- Un petit Kodi simulé rejoue des vies entières de box : coupure de courant, box pleine, Kodi relancé deux fois, « Plus tard »,
  film en cours, apparence de Kodi choisie exprès.
- Kodi 21 sur PC, avec des sites, des torrents et des chaînes simulés :
  - fichiers de réglages coupés en deux ou vidés avant le démarrage : tout revient. Pour ceux de Kodi, la question s'ouvre en
    français, Kodi se ferme, et l'ouverture suivante est comme avant ;
  - mise à jour de la 2.25.6 à la 2.25.7 pendant une recherche, une vidéo et la page d'un titre ;
  - huit minutes de touches au hasard : aucun défaut, et la mémoire reste stable ;
  - toutes les entrées du menu, la page d'un titre, la lecture, Retour, une chaîne TV.
- Vitesse, processeur bridé à 25 % : une rangée passe de 1,0–3,0 s à 0,2–0,4 s, la page d'un film de 2,0–5,2 s à 1,2–1,5 s.
- Analyse des chaînes : vrais tests de Raketa Flow contre des serveurs d'abonnement simulés.

## Ce qui n'a pas pu être essayé

- Rien sur une vraie Mi Box, un téléphone ou la TV LG, ni avec les vrais sites, le vrai Elementum, le vrai Trakt ou un vrai
  abonnement IPTV. Le courant n'a pas vraiment été coupé : les fichiers ont été abîmés à la main.
- Deux séries du même nom, chacune à moitié sur le même site : la plus récente peut rester sans lien.
- Un serveur d'abonnement qui bloque l'adresse de la box après trop de refus : l'analyse peut durer 13 à 21 minutes au lieu
  de 4 à 7 (simulation).
