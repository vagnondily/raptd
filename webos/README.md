# Modules de Kodi pour TV LG (webOS)

Kodi 21 pour webOS existe, mais Kodi ne publie aucun module « binaire » pour cette plateforme :
sans eux, pas de TV en direct (IPTV Simple) ni de flux HLS/DASH (InputStream Adaptive, dont
YouTube a besoin). Raketa Flow les fabrique donc lui-même et les publie dans son dépôt Kodi.

| Module | Version | Source (commit exact) |
|---|---|---|
| `pvr.iptvsimple` | 21.11.0 | https://github.com/kodi-pvr/pvr.iptvsimple, `5a438f6223a7ccbff3626e17792ebb5b8b08efcf` |
| `inputstream.adaptive` | 21.5.26 | https://github.com/xbmc/inputstream.adaptive, `23408503aa0330e5b731977f451bbacf32992e4f` |

Bibliothèques intégrées : pugixml 1.14 et 1.13, zlib 1.3.1, xz 5.4.3 (archives officielles,
empreintes vérifiées), Bento4 de Kodi (`xbmc/Bento4`, tag `1.6.0-641-3-Omega`, commit
`f5eed3d7a4ec39bab8ed43332e58a0e6337fa189`), RapidJSON (`Tencent/rapidjson`, commit
`5ec44fb9206695e5293f610b0a46d21851d0c966`). Kodi : `xbmc/xbmc`, branche Omega, commit
`f8815ee40f49a700c047982d752be4b2a61420e2`.

## Fabrication

`tools/webos/build_webos_addons.sh` refait ces dossiers à l'identique depuis ces sources :

```
tools/webos/build_webos_addons.sh          # environ 2 min, Linux x86_64, git, cmake, make, curl
python3 tools/build_repo.py
```

- Outils : `buildroot-nc4` d'openlgtv (version `2026.11-webos`), comme le guide webOS de Kodi.
  Leur glibc est la 2.12 : les modules ne demandent que `GLIBC_2.4` et marchent sur toutes les
  versions de webOS.
- Drapeaux de Kodi pour webOS : `-mcpu=cortex-a9 -mtune=cortex-a53 -mfloat-abi=softfp`,
  libstdc++ intégrée (`-static-libstdc++`).
- IPTV Simple : `inputstream.ffmpegdirect` et `inputstream.rtmp` deviennent facultatifs. Ils ne
  sont pas fabriqués (FFmpeg et librtmp sont lourds) : seuls les flux `rtmp://` et le retour en
  arrière sur le direct en ont besoin. Raketa Flow retire de la liste des chaînes la ligne qui
  demande un module absent : Kodi lit alors la chaîne avec son lecteur normal.
- Contrôles du script avant de copier un module : seulement des bibliothèques présentes sur toute
  TV webOS (libc, libm, libpthread, libdl, librt, libgcc_s), rien après `GLIBC_2.4`, pas de
  « hard-float ». Les tests (`tests/test_webos.py`) revérifient l'en-tête ARM soft-float.
- `addon.xml` : la plateforme `linux` devient `linux-armv7`. Kodi sur Android, Windows, macOS et
  PC Linux ne voit donc pas ces modules.

Pour une nouvelle version : changer les commits en tête du script, le relancer, puis
`python3 tools/build_repo.py`.

## Limites

- Faits pour **Kodi 21** : Kodi 22 demandera de nouvelles versions.
- Vérifiés sans TV LG : symboles et versions comparés à la bibliothèque C de webOS ; pas encore
  lancés sur une vraie TV.
- Un autre Kodi Linux ARM 32 bits (Raspberry Pi avec LibreELEC ou OSMC en 32 bits) voit aussi la
  plateforme `linux-armv7`, mais il est en « hard-float » : ces modules ne s'y chargent pas.
  N'ajoute pas le dépôt Raketa Flow sur un tel appareil pour la TV.
- **Elementum** n'est pas là : son programme ARM officiel est « hard-float » et demande une glibc
  2.28, ce que webOS n'a pas. Raketa Flow ne l'installe donc pas sur une TV LG (`"when":
  "not_webos"` dans `partners.json`).

## Licences

IPTV Simple et InputStream Adaptive sont sous **GPL-2.0-or-later** (`LICENSE.md` dans chaque
dossier ; licences des parties intégrées dans `inputstream.adaptive/LICENSES/`). Leurs sources
complètes, aux commits ci-dessus, sont publiées à côté d'eux dans `webos/sources/` (empreintes dans
`SHA256SUMS`), avec le script de fabrication `tools/webos/build_webos_addons.sh`, qui fait les
seules retouches (dépendances locales, FFmpeg Direct et RTMP facultatifs).
