#!/usr/bin/env bash
# Fabrique webos/script.module.raketa.armhf : les bibliothèques ARM « hard-float » qui permettent au
# programme officiel d'Elementum (linux_armv7) de tourner sur une TV LG dont la bibliothèque C est
# trop ancienne pour sa version « softfp » (webOS 4 et avant : glibc plus vieille que 2.28).
#
# Rien n'est compilé ici : les fichiers viennent tels quels des paquets armhf d'Ubuntu 22.04
# (jammy-updates), téléchargés sur ports.ubuntu.com et vérifiés par leur empreinte SHA-256
# (celle de l'index officiel « Packages » d'Ubuntu, recopiée ci-dessous). gcc-12-base ne sert qu'à
# sa licence (celle de libgcc et libstdc++).
#
# Sur la TV, Raketa Flow copie ces fichiers à côté du programme d'Elementum et lui fait utiliser
# ./ld-linux-armhf.so.3 comme chargeur (lgtorrent.py) : la bibliothèque C de la TV n'est pas touchée.
#
# Usage : tools/webos/build_armhf_runtime.sh [dossier de travail]   (défaut : .webos-build/armhf)
# Il faut curl, sha256sum et dpkg-deb (Debian ou Ubuntu).
set -euo pipefail

ROOT=$(cd "$(dirname "$0")/../.." && pwd)
WORK=${1:-$ROOT/.webos-build/armhf}
OUT=$ROOT/webos/script.module.raketa.armhf
PORTS=https://ports.ubuntu.com/ubuntu-ports

# paquet  chemin dans l'archive  SHA-256 (index jammy-updates, décembre 2026)
PACKAGES="
libc6 pool/main/g/glibc/libc6_2.35-0ubuntu3.19_armhf.deb 2d2979db5a5a14ebcf0b8609e8fc722fcfcabc9ecc5954107d8cc9b3d3bab745
libgcc-s1 pool/main/g/gcc-12/libgcc-s1_12.3.0-1ubuntu1~22.04.5_armhf.deb 4ef652b34a0311eafe06fd127b69eac4ae666e84df7c98d8015c39dacd21100f
libstdc++6 pool/main/g/gcc-12/libstdc++6_12.3.0-1ubuntu1~22.04.5_armhf.deb c7e77442425819f458131a6bc34cb7e140925ab94de12b2af6f9555f4c59bbc4
gcc-12-base pool/main/g/gcc-12/gcc-12-base_12.3.0-1ubuntu1~22.04.5_armhf.deb c06abfa392493b7ae975a2189b92a5c27f1cf86fde57b8f855b2f8e5d3a423f8
"

# fichier dans le paquet -> nom sous lequel le programme d'Elementum le cherche
FILES="
lib/arm-linux-gnueabihf/ld-linux-armhf.so.3 ld-linux-armhf.so.3
lib/arm-linux-gnueabihf/libc.so.6 libc.so.6
lib/arm-linux-gnueabihf/libm.so.6 libm.so.6
lib/arm-linux-gnueabihf/libpthread.so.0 libpthread.so.0
lib/arm-linux-gnueabihf/libdl.so.2 libdl.so.2
lib/arm-linux-gnueabihf/libresolv.so.2 libresolv.so.2
lib/arm-linux-gnueabihf/libgcc_s.so.1 libgcc_s.so.1
usr/lib/arm-linux-gnueabihf/libstdc++.so.6.0.30 libstdc++.so.6
"

mkdir -p "$WORK/deb" "$WORK/root"
echo "$PACKAGES" | while read -r name path sum; do
    [ -n "$name" ] || continue
    deb=$WORK/deb/$(basename "$path")
    if [ ! -s "$deb" ]; then
        curl -fsSL --retry 3 -o "$deb.part" "$PORTS/$path"
        mv "$deb.part" "$deb"
    fi
    echo "$sum  $deb" | sha256sum -c --quiet -
    dpkg-deb -x "$deb" "$WORK/root"
done

rm -rf "${OUT:?}/lib" "${OUT:?}/LICENSES"
mkdir -p "$OUT/lib" "$OUT/LICENSES"
echo "$FILES" | while read -r from to; do
    [ -n "$from" ] || continue
    cp -L "$WORK/root/$from" "$OUT/lib/$to"
    chmod 0755 "$OUT/lib/$to"
done
# Licences : glibc (libc6) et GCC (gcc-12-base, partagé par libgcc-s1 et libstdc++6)
cp "$WORK/root/usr/share/doc/libc6/copyright" "$OUT/LICENSES/glibc.copyright"
cp "$WORK/root/usr/share/doc/gcc-12-base/copyright" "$OUT/LICENSES/gcc.copyright"

# Contrôles : ARM 32 bits « hard-float » uniquement, et rien d'autre que ces huit fichiers.
python3 -I - "$OUT/lib" <<'PY'
import os, struct, sys
folder = sys.argv[1]
names = sorted(os.listdir(folder))
assert len(names) == 8, names
for name in names:
    with open(os.path.join(folder, name), 'rb') as handle:
        head = handle.read(52)
    assert head[:4] == b'\x7fELF' and head[4] == 1, name           # ELF 32 bits
    assert struct.unpack_from('<H', head, 18)[0] == 40, name        # ARM
    flags = struct.unpack_from('<I', head, 36)[0]
    assert flags & 0x400, name                                      # EF_ARM_ABI_FLOAT_HARD
print('ok : %d bibliothèques ARM hard-float' % len(names))
PY
(cd "$OUT/lib" && sha256sum -- * > ../SHA256SUMS)

# Source exacte de la glibc (LGPL) publiée à côté, dans webos/sources-armhf (empreintes de l'index
# « Sources » d'Ubuntu). Celle de GCC (90 Mo) reste sur l'archive d'Ubuntu : adresses et
# empreintes dans le README du module.
SRC=$ROOT/webos/sources-armhf
ARCHIVE=http://archive.ubuntu.com/ubuntu/pool/main/g/glibc
GLIBC_SOURCES="
glibc_2.35.orig.tar.xz 5123732f6b67ccd319305efd399971d58592122bcc2a6518a1bd2510dd0cf52e
glibc_2.35.orig.tar.xz.asc 853aaaf17d7366817e814057a467625ee7c0b26240e8b878db0f33c389c7bcb6
glibc_2.35-0ubuntu3.19.debian.tar.xz 2bfce7e90af197568ee0e176ab08bb0df5696a2b7c5927cae655ea3da4682d3e
glibc_2.35-0ubuntu3.19.dsc 6d92cce9e459cc392e37506c1d686a757150daf80ee60e2471b32ffe9ab79b4e
"
mkdir -p "$SRC"
echo "$GLIBC_SOURCES" | while read -r name sum; do
    [ -n "$name" ] || continue
    if [ ! -s "$SRC/$name" ]; then
        curl -fsSL --retry 3 -o "$SRC/$name.part" "$ARCHIVE/$name"
        mv "$SRC/$name.part" "$SRC/$name"
    fi
    echo "$sum  $SRC/$name" | sha256sum -c --quiet -
done
(cd "$SRC" && sha256sum -- glibc_* > SHA256SUMS)
echo "Fait : $OUT"
