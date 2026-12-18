# Audit de Raketa Flow 2.20.0 → corrections de la 2.20.1

Audit fait le 18/12/2026 sur la version 2.20.0 (Raketa Flow adapté à la TV LG) et sur le reste du code. Quatre relecteurs indépendants ont chacun relu une partie du code. Chaque défaut a ensuite été vérifié, par une expérience ou par la lecture du code de Kodi 21, avant d'être corrigé :

- **Partage entre box, démarrage et journal** ;
- **Adaptation à la TV LG** (touches de couleur, molette, pointeur, mode développeur) ;
- **Ce qui manque sur LG** (Elementum, TMDb Helper, assistant, extensions) ;
- **Lecture, TV et journal**.

Chaque défaut corrigé a son test automatique. Les tests sont surtout dans `tests/test_audit_2201.py`, `tests/test_lg_remote.py`, `tests/test_osd.py`, `tests/test_sync_2187.py`, `tests/test_journal_2185.py`, `tests/test_profile_first.py`, `tests/test_resume_once.py`, `tests/test_touch.py` et `tests/test_webos.py`. Après les corrections, **923 tests automatiques passent**. Les essais dans Kodi 21 sont décrits à la fin.

## TV LG : télécommande

| # | Défaut | Ce qu'on voyait | Correction |
|---|---|---|---|
| L1 | Touche de couleur sur la page d'un titre | Kodi refuse d'ouvrir une rubrique tant qu'une fenêtre « modale » est ouverte. Bleu ne faisait qu'un bip, mais l'accueil passait sur « Mes listes » derrière la page : en la fermant, on tombait sur la mauvaise rubrique. Rouge et Jaune ne faisaient qu'un bip. Vert ouvrait le clavier par-dessus la page. | La page se ferme d'abord, puis la rubrique s'ouvre. Le skin attend en plus qu'aucune fenêtre modale ne soit ouverte avant de changer l'accueil. |
| L2 | Touche de couleur pendant qu'une fenêtre attend une réponse (« Reprendre ? », « Qui regarde ? », menu d'une affiche, panneau des sous-titres) ou pendant l'écran d'ouverture | Même bip, et l'accueil changeait derrière. Pendant une chaîne, avec le panneau des sous-titres ouvert, Jaune notait « garder la chaîne derrière le guide » sans ouvrir le guide : le Retour suivant laissait la chaîne jouer. | La touche est ignorée. |
| L3 | Deux appuis rapides sur Jaune (Passer l'intro) | Python met environ 1 s à démarrer sur la TV, alors on appuie souvent deux fois. Le second appui sautait 85 s de plus dans l'épisode et retenait une fausse intro pour la série. | Un second appui dans les 6 s est ignoré. Jaune ne propose plus l'intro une fois qu'elle est passée. |
| L4 | Molette de la souris sur l'accueil | Le changement fait pour la Magic Remote (molette = rangée du dessus ou du dessous) touchait aussi les souris sur Android et sur PC. | Il ne s'applique que sur la TV LG. |
| L5 | Touches de couleur sous une autre apparence (assistant d'installation sous Estuary) | Kodi perdait ses propres raccourcis. Une rubrique notée pour plus tard s'ouvrait au retour de Raketa Flow. | Sous une autre apparence, les touches font ce que fait Kodi (TV, Vidéos, Musique, Images). |
| L6 | Horloge de la TV en avance quand la dernière prolongation a été notée | Plus aucune prolongation du mode développeur jusqu'à cette date : Kodi pouvait être effacé de la TV. | Une date dans le futur est oubliée. |
| L7 | Session du mode développeur illisible depuis Kodi | Ce n'était écrit que dans le journal : on croyait la TV prolongée jusqu'au jour où Kodi était effacé. | Un rappel s'affiche à l'écran, une fois par semaine. |
| L8 | Écran tactile et Magic Remote reconnus pendant la première installation, sous Estuary | Le réglage était écrit dans l'apparence d'Estuary. La première séance sous Raketa Flow avait les rangées « télécommande » : un clic de la Magic Remote lançait l'affiche de gauche, pas celle pointée. | La reconnaissance n'a lieu que sous Raketa Flow. Le service la refait toutes les 15 s tant qu'elle n'est pas faite. |

## TV LG : ce qui n'existe pas pour la TV

| # | Défaut | Ce qu'on voyait | Correction |
|---|---|---|---|
| M1 | « Ma liste Trakt (Elementum) » dans le menu de l'extension, et « Connecter mon compte Trakt dans Elementum » dans les réglages | Ces entrées menaient à Elementum, qui n'existe pas sur la TV. | Elles sont cachées sur la TV LG quand Elementum manque. |
| M2 | TMDb Helper proposé sur la TV | Sans Elementum, il n'avait pas de lecteur Raketa utile. Le lecteur « Elementum (Raketa) » était même écrit quand Elementum manquait. | TMDb Helper n'est plus proposé sur LG. Sans Elementum, son lecteur Elementum est retiré et Raketa Flow (vStream) passe en premier. |
| M3 | Assistant d'installation sur la TV | L'introduction parlait d'Elementum et de TMDb Helper, et les modules sautés n'apparaissaient nulle part. | Une introduction propre à la TV. Les modules sautés sont montrés avec « Pas pour TV LG ». |
| M4 | « Installer » une extension depuis la page Extensions | Si son dépôt n'était pas installé (groupe passé dans l'assistant), Kodi répondait « dépôt indisponible ». | Le dépôt est installé d'abord. |
| M5 | Chaînes qui demandent FFmpeg Direct avec l'ancien nom `inputstreamclass` | Sur la TV, qui n'a pas ce module, elles n'étaient pas réparées et ne s'ouvraient pas. | Les trois noms sont reconnus. |
| M6 | Changer « Box puissante » ou « Box économe » | Le réglage de la bande-annonce ne suivait pas le profil. | Il suit le profil, comme dans l'assistant. |

## Partage entre box, démarrage, journal

| # | Défaut | Ce qu'on voyait | Correction |
|---|---|---|---|
| S1 | Box reliée ou déliée depuis la fenêtre des réglages | Le jeton GitHub et la clé du partage étaient écrits en clair dans un fichier de secours (`settings-pending.json`). | Le fichier ne garde plus qu'une empreinte. Si la fenêtre est fermée par Annuler, la valeur est reprise de la copie de secours du lien. |
| S2 | Ordre d'écriture du lien entre box | Une coupure entre les deux écritures pouvait perdre le lien. | La copie de secours est écrite d'abord. |
| S3 | Arrêt brusque gardé face à un arrêt sans gravité | La nouvelle séance n'était pas notée : le prochain arrêt brusque passait inaperçu. | La séance est toujours notée. |
| S4 | Vieux arrêt ou arrêt sans gravité dans le journal | Il apparaissait en tête d'« En bref » comme un plantage actuel. | Seul un arrêt brusque de moins de 3 jours est en tête. Les autres sont plus bas, avec les réparations plus anciennes. |
| S5 | Ajout ou suppression d'un profil | L'apparence n'était pas prévenue. Au démarrage suivant d'une Mi Box 2, l'accueil s'ouvrait avant « Qui regarde ? ». | Elle est prévenue tout de suite. |

## Lecture, TV, écrans

| # | Défaut | Ce qu'on voyait | Correction |
|---|---|---|---|
| P1 | « Lire » dans le menu d'un téléchargement commencé | La vidéo repartait du début sans rien demander. | La question « Reprendre ? » de Raketa Flow s'affiche. |
| P2 | Reprise d'une analyse des chaînes coupée | « 4 850 chaînes reprises » comptait les chaînes vérifiées par GitHub, que la box ne teste pas. La question « Continuer ? » donnait aussi de faux nombres. | Seules les chaînes vraiment testées par la box sont comptées. |
| P3 | « Reprendre ? » et « Et maintenant ? » pour un titre sans affiche | Un grand carré blanc s'affichait. | Une carte sombre avec le logo s'affiche. |

## Pas corrigé (jugé rare, voulu ou sans effet visible)

- **Chaînes `rtmp://` sur la TV LG** : elles ne sont pas retirées. Le lecteur de Kodi sait peut-être les lire sans FFmpeg Direct, et les box font pareil.
- **Chaînes impossibles à tester** : elles comptent toujours pour décider de relancer la TV. C'est voulu.
- **Lignes du journal de Kodi dans « En bref »** : elles ne sont pas triées par âge. Ce journal ne couvre que la séance en cours.
- **Comptes premium (Real-Debrid…) changés dans la fenêtre des réglages** : leur jeton passe encore par le fichier de secours, comme il est déjà dans les réglages de l'extension. Il n'y a pas de copie de secours d'où le reprendre.
- **Touches de couleur sur Android** : elles font maintenant les actions Raketa sur toute télécommande qui en a (télécommande de TV par HDMI-CEC), au lieu de Vidéos, Musique et Images de Kodi. C'est voulu : ces fenêtres ne servent pas dans Raketa Flow.

## Essais dans Kodi 21

Avec un vStream, des fiches et des chaînes de test (TMDB, Trakt, LG et les vrais sites ne sont pas joignables depuis la machine de test) :

- toutes les entrées du menu de gauche s'ouvrent sans erreur Raketa Flow, et la TV montre ses 179 chaînes ;
- page d'une série, touche bleue : la page se ferme et « Mes listes » s'ouvre, sans bip ni refus dans le journal de Kodi ;
- « Reprendre ? » ouvert, touche bleue : ignorée, l'accueil reste sur l'Accueil ;
- « Reprendre ? » d'un film sans affiche : carte sombre avec le logo ;
- avant les corrections (2.20.0) : un épisode et ses commandes, Retour qui arrête la vidéo, la touche rouge qui ouvre la TV puis lance TVM HD.

Pas encore essayé sur une vraie TV LG, ni sur une Mi Box, ni sur un téléphone.
