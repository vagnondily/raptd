# Bibliothèques ARM pour Elementum (TV LG)

Huit fichiers d'Ubuntu 22.04 « armhf », **non modifiés** : le chargeur et la bibliothèque C
(glibc 2.35), libgcc et libstdc++ (GCC 12). Raketa Flow ne s'en sert que sur une TV LG dont la
bibliothèque C est trop ancienne pour la version « softfp » d'Elementum (webOS 4 et avant). Il
copie alors ces fichiers à côté du programme officiel d'Elementum (`linux_armv7`) et lui fait
utiliser `./ld-linux-armhf.so.3` comme chargeur. Rien n'est changé dans le système de la TV.

Fabrication : `tools/webos/build_armhf_runtime.sh` (téléchargement sur ports.ubuntu.com et
vérification des empreintes SHA-256 de l'index officiel d'Ubuntu). Empreintes des fichiers :
`SHA256SUMS`.

| Paquet Ubuntu (armhf) | Version | Fichiers |
|---|---|---|
| `libc6` | 2.35-0ubuntu3.19 | `ld-linux-armhf.so.3`, `libc.so.6`, `libm.so.6`, `libpthread.so.0`, `libdl.so.2`, `libresolv.so.2` |
| `libgcc-s1` | 12.3.0-1ubuntu1~22.04.5 | `libgcc_s.so.1` |
| `libstdc++6` | 12.3.0-1ubuntu1~22.04.5 | `libstdc++.so.6` (`libstdc++.so.6.0.30`) |

## Licences et sources

- **glibc** : LGPL-2.1 ou ultérieure (texte et détails : `LICENSES/glibc.copyright`). Source
  exacte, copiée dans ce dépôt (dossier `webos/sources-armhf` de
  https://github.com/vagnondily/raptd) : `glibc_2.35.orig.tar.xz`,
  `glibc_2.35-0ubuntu3.19.debian.tar.xz` et `glibc_2.35-0ubuntu3.19.dsc` (empreintes dans
  `SHA256SUMS`).
- **libgcc et libstdc++** : GPL-3.0 ou ultérieure avec l'exception « GCC Runtime Library »
  (`LICENSES/gcc.copyright`). Source exacte (paquet `gcc-12`, version
  12.3.0-1ubuntu1~22.04.5), sur l'archive d'Ubuntu :
  - http://archive.ubuntu.com/ubuntu/pool/main/g/gcc-12/gcc-12_12.3.0.orig.tar.gz
    (SHA-256 `62b0fc89b6d41f9df2470d0fb4995f6ff5885f910518a2c6a44a6888ea5a9ea1`)
  - http://archive.ubuntu.com/ubuntu/pool/main/g/gcc-12/gcc-12_12.3.0-1ubuntu1~22.04.5.debian.tar.xz
    (SHA-256 `e5546d52d169d77e5238ad0ca52b89c21a37dec7d82f937995ebe6e48c8b9331`)
  - http://archive.ubuntu.com/ubuntu/pool/main/g/gcc-12/gcc-12_12.3.0-1ubuntu1~22.04.5.dsc
    (SHA-256 `b8bc4f46ece0c6b97a74e2cec54f11c4afdcd79c15cc13e60d7755467b8251b3`)
  - Copie permanente sur Launchpad :
    https://launchpad.net/ubuntu/+source/gcc-12/12.3.0-1ubuntu1~22.04.5
