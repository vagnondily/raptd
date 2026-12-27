# Raketa Flow 2.25.5 : analyse approfondie de la 2.25.4

Nouvel angle : au lieu de relire le code, on l'a placé dans des **situations que les tests n'avaient jamais eues**. Les
fichiers écrits par chacune des anciennes versions, une box qui se réveille avec une fausse date, une clé USB protégée ou
trop petite, des sites très lents, le vrai code de vStream, d'Elementum et de Trakt, des milliers d'entrées au hasard, et
Kodi bridé à la vitesse d'une Mi Box 2. Chaque défaut a été vérifié par quelqu'un d'autre, et les corrections relues.

## Box plus légère

- **L'accueil et le guide TV se redessinaient sans arrêt, même quand rien ne bougeait** (barres de progression vides et
  guide d'une hauteur mal divisée). Sur le PC d'essai, le processeur passe de 250–314 % à 22 % sur l'accueil et de 248 % à
  19 % dans le guide. Sur une petite box, c'est autant de moins à chauffer, et plus de place pour la vidéo.

## Date fausse (après une coupure de courant)

- Une box éteinte de force peut repartir avec une vieille date : tous les sites la refusent, et rien ne disait pourquoi.
  Raketa Flow **le voit, le dit**, et relit les rangées tout seul dès que l'heure est bonne.
- Le bon lien d'un film était jugé mort et oublié. Il **se lit quand même**, et il est gardé.
- Des films sortis depuis des années étaient annoncés « pas encore sortis ».
- Box endormie puis réveillée : plus d'« écran noir » de plusieurs heures dans le journal, ni d'accueil rechargé pour rien.

## Téléchargements

- **Internet coupé une minute : tous les téléchargements passaient en échec** et ne repartaient jamais. Ils attendent et
  reprennent tout seuls.
- **Clé USB abîmée ou protégée** : le même film était retéléchargé sans fin, ou toute la liste tombait en échec avec un
  message technique. C'est dit une fois (et redit si tu appuies sur « Réessayer »), la raison est écrite à côté du titre, et
  les liens trouvés sont gardés. **Clé arrachée en plein téléchargement** : le titre attend qu'on la rebranche.
- **Clé au mauvais contact ou usée** : le morceau déjà reçu est gardé, et après trois essais sans avancer, c'est dit.
- Un titre qui n'arrive pas à se télécharger ne bloque pas ceux d'après, même si la date de la box reste fausse.
- **Film de plus de 4 Go sur une clé FAT32** : 4 Go étaient reçus pour rien, puis encore à chaque essai. C'est vu avant.
- Film supprimé de la liste pendant que sa clé était débranchée : son fichier restait dessus pour toujours. Il est effacé
  quand la clé revient (pas si un autre fichier a pris son nom).
- Les messages d'erreur sont en clair, en français ou en anglais.

## Recherche, torrents, Trakt

- **Sites lents** : « Demon Slayer » ou « Monstre » répondaient « aucune source », car le titre court, celui que les sites
  écrivent, n'était jamais demandé. Il l'est maintenant.
- **Clic perdu** : si une recherche en arrière-plan se terminait dans la même demi-seconde que ton clic sur un autre titre, elle
  prenait l'écran et ton clic s'arrêtait sans un mot. Le dernier titre cliqué passe devant.
- L'écran de chargement ne peut plus disparaître pendant une recherche où un site reste muet.
- **Elementum** : ses réglages (dossier, mémoire, aucune question à l'écran) sont remis dès son réveil. Dossier effacé, protégé
  ou sur le réseau : il garde la vidéo en mémoire au lieu d'échouer.
- **Trakt** : avec l'extension officielle Trakt allumée, chaque titre vu était noté deux fois ; et une chaîne ouverte
  par-dessus un film pouvait faire noter ce film « vu ».
- Internet revenu pendant qu'un téléchargement attendait : les rangées vides de l'accueil se relisent toujours.
- Titre retiré de TMDB : la rangée où il se trouvait ne se mettait plus jamais à jour.

## Box installées avec une vieille version

- La recherche de sous-titres prenait le premier résultat sans montrer la liste (box installées avant la 2.4).
- TMDb Helper gardait un vieux lecteur « Raketa » : écran de recherche et « Continuer à regarder » sans titre.

## Textes et fenêtres

- Clavier : le nom de la disposition (« French AZERTY ») était coupé et les touches de droite touchaient le bord ;
  le logo de l'accueil se devinait derrière les propositions.
- Changer la langue de Kodi : les titres des rangées se remettent bien en page.
- Dates et nombres écrits comme dans le pays choisi dans Kodi ; plus de phrases du genre « 1 titres ».
- Une liste TV illisible dit si le serveur est lent ou si la connexion a été coupée.

## Essais

- Tests automatiques : 2 576, dont 74 nouveaux.
- Kodi 21 sur PC, avec des sites, des torrents et des chaînes simulés : démarrage avec une date vieille d'un an puis remise à
  l'heure, tous les écrans en anglais et en français, et plusieurs minutes de touches au hasard avec le processeur bridé
  comme sur une Mi Box 2.
- Un vrai disque virtuel retiré en pleine écriture, à trois moments différents : le titre attend, avec un seul message.

## Ce qui n'a pas pu être essayé

- Rien sur une vraie Mi Box, un téléphone ou la TV LG, ni avec les vrais sites, le vrai Elementum et le vrai Trakt.
- Un film enregistré par une version d'avant la 2.24 **sans numéro TMDB**, et dont le titre contient « œ » ou « · », peut
  rester dans « À suivre » après avoir été vu. Il suffit de l'en retirer à la main.
- Si un seul site a une série et n'écrit pas son année, l'autre série du même nom peut encore partir.
