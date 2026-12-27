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
  Dans la simulation, il n'en manque plus aucune.
- **Radios** MP3 et Ogg : elles étaient retirées comme « pas une vidéo ».
- **Guide** : un seul caractère mal écrit dans un programme bloquait toute la mise à jour du guide.
- Le nom et le mot de passe d'un abonnement pouvaient apparaître dans le Journal, la page faite pour être photographiée. Ils
  sont cachés.

## Messages et réglages

- Les messages envoyaient vers des endroits des réglages qui n'existent pas. Tous les chemins ont été refaits un par un, et le
  **Journal Raketa** a maintenant sa tuile dans Réglages.
- Mise à jour : une box éteinte tous les soirs, dont Kodi n'arrive plus à se mettre à jour seul, finit quand même par le dire.
- Trois textes promettaient des choses qui n'arrivent jamais ; ils sont justes.

