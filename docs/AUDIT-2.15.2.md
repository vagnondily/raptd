# Audit de Raketa Flow 2.15.1 → corrections de la 2.15.2

Audit fait le 14/12/2026 sur la version 2.15.1, en quatre parties lues chacune par un relecteur indépendant, puis vérifiées une par une (expérience ou lecture du code) avant correction :

- **A** : chaîne de lecture (recherche des liens, Elementum, bande-annonce, épisode suivant) ;
- **B** : service de fond, démarrage, profils, téléchargements ;
- **C** : listes, partage entre box, comptes premium, suggestions ;
- **D** : TV en direct, guide, liste GitHub, skin.

Chaque défaut corrigé a son test automatique (`tests/test_audit_2152.py`, `tests/test_audit_2152_tv.py`, `tests/test_iptv_clean.py`). Après les corrections : **558 tests automatiques passent**, puis les essais dans Kodi 21 (voir la fin).

## Le défaut le plus grave : trouvé pendant les essais dans Kodi, avant la publication

En corrigeant A1 et B1 (plus aucun objet du lecteur de Kodi créé dans un fil de calcul qui se termine), Raketa Flow a d’abord cru que l’appel de Kodi venait d’un fil secondaire : Kodi lance l’extension dans un fil que Python appelle « Dummy », pas dans son fil principal. Résultat dans Kodi : une vidéo qui jouait était notée « Source sans lecture », et Raketa Flow essayait d’autres sources puis Elementum. Raketa Flow retient maintenant le fil qui l’a lancé. Un test vérifie ce cas, et dans Kodi un film démarre de nouveau en 0,4 s.

## A. Chaîne de lecture

| # | Défaut | Ce qu’on voyait | Correction |
|---|---|---|---|
| A1 | Le fil de la bande-annonce créait un objet « Monitor » de Kodi | plantage possible au premier lancement d’un titre (le cas qui faisait planter Kodi 21 en 2.10) | attente par simple pause, sans objet Kodi |
| A2 | Le service essayait les sources dans des fils de courte durée | plantage possible après un changement de qualité, « autre source » ou une reconnexion | ces relances passent par l’extension elle-même (`a=job`), dans le fil de Kodi |
| A3 | Le lien torrent d’une autre box ne répondait jamais à Kodi | attente sans fin sur certains titres | réponse à Kodi dans tous les cas |
| A4 | Un lien d’une autre box passait outre « bloquer les versions filmées en salle » | une version CAM pouvait se lancer | les règles de la box qui lit sont appliquées |
| A5 | Le README disait que les torrents avec moins de 3 sources étaient écartés | explication fausse | c’était voulu : ceux sans source sont écartés, ceux qui en ont 1 ou 2 sont essayés après les autres ; README corrigé |
| A6 | Baisser la qualité pouvait perdre la vidéo | arrêt de la vidéo si la source plus légère ne marchait pas | la source qui jouait est relancée à la même minute |
| A7 | Un lien mémorisé raté pendant « Suivant » posait deux fois la question de reprise | double fenêtre « Reprendre ? » | une seule question |
| A8 | Le titre attendu par Elementum n’était pas oublié après un échec | mauvais titre noté au lancement suivant | oublié à chaque échec |
| A9 | Le classement mis en mémoire ignorait 3 h les réglages changés | nouvelle langue ou qualité sans effet | classement refait quand les réglages changent |
| A10 | L’épisode suivant par Elementum ignorait la reprise | l’épisode repartait du début | reprise au bon endroit |

Reportés, jugés plausibles mais rares : A11 (reconnexion automatique pour un torrent), A12 (un torrent lent pas arrêté avant le suivant), A13 (réponse double à Kodi après une erreur).

## B. Service de fond, démarrage, profils, téléchargements

| # | Défaut | Ce qu’on voyait | Correction |
|---|---|---|---|
| B1 | Objets « Player » et « Monitor » de Kodi créés dans des fils qui se terminent (sous-titres, analyse TV, préparation de l’accueil, assistant) | plantages possibles sur Android | objets partagés du fil principal, ou simple lecture de l’état de Kodi |
| B2 | « Qui regarde ? » au démarrage : un enfant pouvait créer ou modifier un profil sans code | profil Enfants contourné | le code du profil principal est demandé |
| B3 | Le garde-fou des extensions TV coupait une extension qui marchait | extension TV coupée après une coupure Wi-Fi | seuls les échecs récents et sans réussite après comptent, jamais pendant une chaîne |
| B4 | Après un arrêt brusque, des « places » vStream restaient prises | rangées vides 60 s au redémarrage | places d’un ancien Kodi libérées |
| B5 | Reprise d’un téléchargement : fichier partiel jeté | 90 % d’un film perdus après une coupure | fichier gardé, coupure en cours de bloc reprise |
| B6 | Entretien de fond bloqué à « préparer le catalogue » | rangées plus mises à jour | étape réessayée toutes les 30 min, sans bloquer le reste |
| B7 | « Redémarrer ? » pouvait rester par-dessus une vidéo revenue | OK redémarrait Kodi en pleine vidéo | question fermée dès qu’une vidéo joue |
| B8 | Deux téléchargements pouvaient avoir le même nom de fichier | un téléchargement écrasait l’autre | nom unique |
| B9 | Écritures de fichiers sans verrou | une suppression ou un changement de profil perdu | écritures verrouillées |

Reporté : B10 (le mode tactile peut se tromper sur un écran 16:10), B11 (double démarrage possible du service, non reproduit).

## C. Listes, partage, comptes premium, suggestions

| # | Défaut | Ce qu’on voyait | Correction |
|---|---|---|---|
| C1 | Objets « Monitor » créés en boucle en attendant vStream | jusqu’à 200 objets Kodi par attente | attente sans objet Kodi |
| C2 | « Tout lire » / « Lire ensuite » ne passait pas à la saison suivante | après le dernier épisode d’une saison, recherche d’un épisode qui n’existe pas | passage à la saison suivante |
| C3 | Une panne passagère de Real-Debrid ou AllDebrid déconnectait le compte | il fallait se reconnecter | le compte est gardé, nouvel essai plus tard |
| C4 | Le menu de « Continuer » envoyait un titre faux et sans numéro TMDB | « … S00E00 » dans les listes, pas de marqueurs | titre, saison, épisode et numéro gardés |
| C5 | Épisodes des listes Trakt et d’Elementum sans numéro TMDB | pas de marque « Vu » ni de barre de lecture | numéro ajouté |
| C6 | Une limite de GitHub effaçait la connexion du partage | il fallait se reconnecter sur github.com | la connexion est gardée |
| C7 | Real-Debrid : la clé était renouvelée trop tard | vStream gardait une clé expirée 2 h sur 3 | renouvelée juste avant son expiration |
| C8 | « Page suivante » perdait le repère « animé » | pas de saut d’intro sur les animés après la page 1 | repère gardé |
| C9 | Un profil Trakt ou TV Time suivi ne pouvait plus être quitté | ses nouvelles listes revenaient chaque jour | « Ne plus suivre le profil » dans le menu de la tuile « Ajouter une liste » |
| C10 | Les fiches TMDB introuvables étaient redemandées à chaque fois | rangées « Pour toi » et « Continuer » lentes | échec gardé en mémoire 30 min |

## D. TV en direct, guide, liste GitHub, skin

| # | Défaut | Ce qu’on voyait | Correction |
|---|---|---|---|
| D1 | Une liste injoignable perdait ses chaînes | liste TV passée de 51 à 1 chaîne | chaînes de la dernière analyse gardées |
| D2 | Analyse reprise sans réseau : le point de reprise était effacé | 500 chaînes à retester | point de reprise gardé, nouvel essai plus tard |
| D3 | Les chaînes de ton pays dans une liste déjà vérifiée par GitHub n’étaient pas testées sur la box | chaîne réservée à Madagascar jamais affichée | testées sur la box |
| D4 | Objets Kodi créés pendant l’analyse des chaînes | plantage possible | lecture de l’état de Kodi |
| D5 | « Guide TV » dans le lecteur arrêtait la chaîne | la chaîne s’arrêtait derrière le guide | la chaîne continue |
| D6 | Un guide vide remplaçait le bon guide | guide vide pendant un jour | ancien guide gardé |
| D7 | Des chaînes payantes passaient le filtre (« Eurosport1 », « beINSPORTS 1 », « Canal-Plus »…) | chaînes payantes dans la liste publique | filtre revu, `tvg-id` aussi vérifié |
| D8 | Le pays d’une chaîne ne venait jamais de son groupe ni de sa liste | chaînes malgaches rangées dans « Sans pays » | pays lu dans le groupe et l’adresse de la liste |
| D9 | Le guide se préparait pendant une vidéo | image saccadée sur la Mi Box | préparation arrêtée pendant une vidéo |
| D10 | Le guide ne couvrait que les chaînes affichées | pas de programme pour une chaîne réaffichée | guide de toutes les chaînes |
| D11 | Le fichier de l’extension TV écrit sans protection | fichier tronqué après une coupure de courant | écriture sûre |
| D12 | Recherche de chaînes : chaînes masquées affichées pendant le démarrage de la TV | chaînes masquées dans les résultats | filtre appliqué |

Le libellé « Écran de connexion au démarrage » du profil était coupé : texte raccourci.

## RTA

La chaîne « RTA » de la liste n’était pas la télévision malgache : c’était la télévision d’État afghane (serveur `rta-tv.akamaized.net`), prise pour une chaîne malgache à cause du nom. Plusieurs chaînes malgaches ont un nom porté aussi ailleurs (`iptv/madagascar-homonyms.txt`) : pour elles, il faut maintenant une preuve (pays MG, `tvg-id` en « .mg », serveur en .mg ou liste de Madagascar). Les listes publiques ne contiennent aujourd’hui aucun flux de la RTA malgache qui marche.

## Essais dans Kodi 21 (PC)

- toutes les entrées du menu de gauche et les tuiles « Explorer » s’ouvrent, sans erreur Raketa Flow dans le journal ;
- un film démarre en 0,4 s, et le départ de la vidéo est bien vu ;
- une relance par le service (`a=job`) reprend à la bonne minute ;
- la page TV affiche ses 167 chaînes.

Pas essayé : une vraie coupure réseau pendant une vidéo (la vidéo de test était déjà en mémoire), les vrais sites, une vraie Mi Box.
