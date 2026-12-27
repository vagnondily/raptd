# Raketa Flow 2.25.6 : le bruit à la fin de la bande-annonce

Demande : « l'arrêt de la bande-annonce pendant la recherche fait un bruit bizarre ». Le son sorti de Kodi 21 a été
**enregistré** avant et après la correction, puis les changements ont été relus par d'autres, défaut par défaut.

## Le bruit

- Kodi coupe le son d'une vidéo **d'un coup**, en pleine note, puis rouvre la sortie audio : c'est le « ploc » entendu.
- Le son de la bande-annonce **s'efface maintenant en une demi-seconde**, puis elle s'arrête en silence, et le film démarre avec
  son volume normal. Enregistré : avant, le son passe de plein à rien en moins d'un dixième de milliseconde ; après, il
  descend tout droit, sans aucune coupure nette.
- Le fondu se fait pendant que Raketa Flow vérifie les liens : dans les essais, le film ne démarre pas plus tard.
- Même chose avec Retour, même si la bande-annonce vient juste de commencer. L'accueil revient tout de suite.
- Le volume est toujours rendu, même si Kodi est fermé à cet instant précis : il est remis au démarrage suivant.

## Kodi qui se fermait tout seul (trouvé pendant ces essais)

- Kodi s'arrêtait net quand la TV était relancée **pendant qu'elle chargeait encore** sa liste et son guide : c'est un défaut
  de l'extension TV de Kodi (IPTV Simple). Raketa Flow attend maintenant la fin du chargement, puis que Kodi ait vraiment
  lâché la TV, avant de la rallumer. Et jamais dans les 45 secondes qui suivent une vidéo.
- Bouton « TV » pendant cette relance : le message s'affiche tout de suite, et la page TV ne s'ouvre plus par-dessus un film
  lancé entre-temps. Une chaîne, un film ou la page TV ouverts pendant l'attente ne sont pas dérangés : la liste est relue
  plus tard.
- Protégés de la même façon, après la seconde relecture : la première installation (TV éteinte puis rallumée quelques
  secondes après), une deuxième source TV à côté de la nôtre, une mise à jour de Raketa Flow en pleine relance, une box qui se
  met à l'heure, et l'arrêt d'une autre extension TV en panne (Kodi rouvre alors aussi la nôtre).

## Aussi corrigé

- **Titre dont les liens sont déjà connus** : une bande-annonce était lancée pour rien, et le film attendait que YouTube
  réponde (2 à 14 s). Elle ne part plus.
- **« Bande-annonce sans le son », Retour, puis une chaîne** : la chaîne restait muette jusqu'à la fin de la recherche.
- **« Retour : Annuler la recherche »** : la télécommande répond avant la fin du fondu.
- Un ancien lancement qui se termine n'efface plus la bande-annonce du titre suivant, même quand c'est la même (deux épisodes
  d'une série).
- **Retour pendant que YouTube prépare la bande-annonce** : Raketa Flow croyait YouTube en panne et n'en montrait plus pendant
  6 heures. Et la chaîne ou la vidéo ouverte juste après était prise pour elle, donc arrêtée au bout d'une seconde (vu dans
  Kodi).

## Essais

- Tests automatiques : les 2 636 passent, dont `tests/test_box_2256.py` (son, volume, relance de la TV).
- Kodi 21 sur PC, avec le son enregistré : fin de recherche, Retour, Retour dans la première demi-seconde, même film recliqué,
  processeur bridé, son coupé, Kodi fermé en plein fondu, clics au hasard, relance de la TV.
- Les cas de la TV trouvés par la relecture ont été rejoués dans un modèle de Kodi écrit d'après son code, avant et après.
- **Pas encore entendu sur une vraie box** : l'enregistrement vient d'un PC.

## Ce qui reste

- Retour **pile** pendant que YouTube prépare la bande-annonce : Kodi attend que YouTube ait fini avant de rendre la main (une
  à quelques secondes, 5 s au plus). Ensuite, la bande-annonce s'arrête tout de suite.
- « Vérifier les liens » éteint : le film attend la fin du fondu, soit une seconde de plus.
