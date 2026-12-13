# Modules et dépôts copiés dans le dépôt Raketa Flow

## Modules du dépôt officiel de Kodi

vStream a besoin de `script.module.qrcode` et `script.module.requests`, Trakt (`script.trakt`) de
`script.module.dateutil`, et Elementum de `script.module.kodi-six` : ils viennent
normalement du dépôt officiel de Kodi. Quand ce dépôt ne répond pas (box neuve, réseau lent,
dépôt désactivé), Kodi refuse d'installer vStream : « la dépendance … n'a pas pu être satisfaite ».

Une copie de ces modules est donc aussi publiée dans le dépôt Raketa Flow. Ils viennent tels quels
de https://github.com/xbmc/repo-scripts (branche `matrix`, valable pour Kodi 19 à 21) ; chaque
dossier garde sa licence d'origine. Kodi prend toujours la version la plus récente, que ce soit
celle du dépôt officiel ou celle-ci.

`script.module.pil` n'est pas copié : il est livré avec Kodi. `script.module.dnspython` non plus : Burst
en contient déjà sa propre copie (`resources/site-packages/dns`), et aucune extension d'Elementum ne le
demande ; le dépôt officiel de Kodi ne le publie d'ailleurs plus depuis Kodi 19.

Mise à jour : recopier les dossiers depuis repo-scripts, puis `python3 tools/build_repo.py`.

## Dépôt d'Elementum (`repository.elementumorg`)

Elementum et Burst ne sont publiés que par leur propre dépôt, dont le zip se télécharge
normalement sur GitHub ou sur elementum.surge.sh, avec un navigateur. Ce zip est donc copié ici
tel quel : https://github.com/ElementumOrg/repository.elementumorg, version `v0.0.9`
(`git archive`, sans `Makefile` ni `release.sh`, qui ne servent qu'à le construire), licence MIT
(voir `LICENSE`).

C'est un dépôt « virtuel » : une fois installé, son service lit les versions d'Elementum, Burst et
leurs modules directement sur GitHub, sur la box. L'assistant de Raketa Flow l'installe tout seul,
puis installe Elementum et Burst. Ses mises à jour arrivent ensuite par lui-même.
