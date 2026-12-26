# Raketa Flow 2.25.1 : analyse approfondie de la 2.25.0

Toute la 2.25.0 a été relue en six parties (lancement et lecture, recherche des liens, TV, catalogues, téléchargements et
réglages, apparence), puis essayée dans Kodi 21. Chaque défaut a été reproduit sur le vrai code avant d'être corrigé, et les
corrections ont été relues à leur tour par des relecteurs indépendants.

## Kodi figé

| Ce qui se passait | Maintenant (Kodi 21 sur PC) |
|---|---|
| **Fin ou arrêt d'une vidéo dont l'hébergeur ne répond plus** : Kodi redemande la date du fichier au serveur, tout l'écran figé jusqu'à 40 s | Plus rien n'est demandé : l'arrêt est immédiat, le titre suivant part en 2 s |
| **Vidéo en morceaux** : la liste vient d'un serveur qui marche, les morceaux d'un serveur mort. Retour, puis un autre titre : écran figé 35 s, et le titre ne partait jamais | Le titre suivant part en 6 à 8 s |
| **Retour pendant « Mise en mémoire… » d'un torrent** : l'écran restait 8 à 16 s | Retour à l'accueil en 2 s |
| **Touche Stop** (télécommande LG, application du téléphone) pendant l'ouverture d'une vidéo qui passe par le cache de Raketa Flow : écran figé 17 s | Moins d'une seconde (mesuré avec le vrai code, sans Kodi) |
| Chaîne quittée pendant son ouverture, alors que ses images viennent d'un deuxième serveur qui ne répond pas : la chaîne choisie ensuite était perdue pendant plusieurs minutes (très rare) | Environ 11 s (mesuré avec le vrai code, sans Kodi) |
| Kodi redémarré pendant une chaîne : Retour pouvait de nouveau attendre un serveur muet | Immédiat aussi |
| Box ou réseau qui annonce l'IPv6 sans le faire marcher : 5 s perdues à chaque lien | Payées une seule fois |

## Lecture et torrents

| Ce qui se passait | Correction |
|---|---|
| Torrent donné en fichier `.torrent` (YTS…) : Elementum efface ce fichier après la lecture, donc relancer le titre échouait, et les autres box ne recevaient rien | Retenu et partagé sous une forme qui marche toujours (lien magnet) |
| Le ménage de la semaine retirait le dossier d'Elementum pendant qu'il tournait : plus aucun torrent de ce genre jusqu'au redémarrage | Dossier gardé |
| Série à jour (tout vu) : la page proposait de « continuer » un épisode déjà vu | « Recommencer », et les saisons s'ouvrent là où tu en es |
| Film téléchargé, ouvert depuis un autre catalogue qui donne une autre année : cherché en ligne | Lu depuis la box |
| Titre téléchargé pendant une mise à jour de vStream : refusé | Lu quand même |
| « Suivant » affiché pendant une bande-annonce | Retiré |

## Téléchargements et place

- Le téléchargement prend lui aussi **le français d'abord** ; la taille choisie ne fait plus passer une version sous-titrée devant.
- Un film dont le site n'écrit pas l'année (deux films du même nom) est signalé, comme à la lecture.
- **Box pleine** : l'erreur dit « Plus de place sur la box » au lieu d'un message technique.
- « Vider le cache » garde ce que tu as marqué « Mauvaise source » et le genre de lien préféré de chaque série.
- Les vieilles listes de liens sont retirées toutes seules au bout de deux jours.

## TV et radio

| Ce qui se passait | Correction |
|---|---|
| **Abonnement IPTV à une seule connexion** : l'analyse testait plusieurs chaînes à la fois, le serveur en refusait, et de bonnes chaînes disparaissaient (presque toutes, sur certains serveurs) | Ces chaînes sont retestées une par une, et l'analyse reprend sa vitesse dès que le serveur l'accepte |
| Même abonnement utilisé sur un autre écran pendant l'analyse : la liste pouvait se vider | La liste d'avant est gardée |
| Une seule adresse mal écrite dans une liste arrêtait toute l'analyse | Elle est ignorée |
| Internet coupé pendant les dernières chaînes : elles étaient déclarées mortes | La coupure est reconnue, elles sont retestées |
| Pays choisis : des chaînes françaises cachées comme « Sans pays », parce que leur liste dit le pays seulement dans le nom du groupe | Le pays est lu dans le groupe ; un message dit combien de chaînes restent cachées faute de pays |
| Liste enregistrée sous Windows : accents abîmés | Lus correctement |
| Page Radio : titre « TV en direct », station sans nom, retour vers la TV | Vrai titre, nom de la station, menu allumé au bon endroit ; « Radio » s'ajoute aux outils TV quand tu as des radios |

## Apparence

- Dans les fenêtres à deux colonnes, la ligne choisie reste lisible quand le curseur passe aux boutons.
- Des boutons de fenêtres de secours ne faisaient rien : reliés, ou retirés.
- Quatre textes trop longs, coupés à l'écran, sont raccourcis.
- Barres fines nettes (écran de démarrage, menu du téléphone, sous-titres actifs) : c'était un rond écrasé, en pointe aux bouts.

## À savoir

- La correction de la fin de vidéo passe en partie par `advancedsettings.xml`, que Kodi lit seulement à son démarrage :
  **redémarrer Kodi une fois** après la mise à jour. Si tu avais déjà choisi ta propre valeur, elle est gardée.
- Dans la base de Kodi, une vidéo porte maintenant la date du jour où tu l'as lue, au lieu de la date du fichier. Raketa Flow
  ne s'en sert pas.

## Essais

- **Tests automatiques** : 2000, tous passent, plus la vérification du code en Python 3.11 (celui de Kodi sur Android).
- **Dans Kodi 21 sur PC**, avec un vStream, un TMDB, un Trakt et des serveurs simulés (lents, muets, coupés) : Retour, Stop et
  fin de vidéo avec un serveur muet, morceaux sur un serveur mort (avec et sans la correction), épisode suivant, torrent
  arrêté pendant la mise en mémoire, téléchargement puis lecture hors connexion, radio, guide, profil Enfants, et des touches
  de télécommande au hasard pendant plusieurs minutes.
- **Par simulation seulement** : les abonnements IPTV à une ou deux connexions (des centaines d'analyses, avec des serveurs plus
  ou moins lents à rendre la place). Un serveur qui garde la place 8 s après chaque chaîne fait encore perdre des chaînes.
- **Pas essayé** : une vraie Mi Box, un téléphone, une TV LG, un vrai abonnement IPTV, le vrai Trakt et les vrais sites.
