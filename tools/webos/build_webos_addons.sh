#!/usr/bin/env bash
# Fabrique pour les TV LG (webOS) les deux modules binaires de Kodi 21 « Omega » dont Raketa Flow
# a besoin pour la TV en direct et les flux HLS/DASH :
#   - pvr.iptvsimple       (IPTV Simple : chaînes et guide des programmes)
#   - inputstream.adaptive (lecture HLS/DASH, aussi utilisée par YouTube)
# Kodi ne propose aucun module binaire sur webOS : son dépôt officiel n'en a pas pour cette plateforme.
#
# Résultat : webos/<id>/ (addon.xml + bibliothèque .so), lus par tools/build_repo.py, qui les met
# dans le dépôt Raketa Flow avec la plateforme « linux-armv7 » : seul un Kodi Linux ARM 32 bits
# (webOS) les voit ; les box Android et les PC les ignorent.
#
# Usage : tools/webos/build_webos_addons.sh [dossier de travail]   (défaut : .webos-build/)
# Il faut git, cmake (3.16+), make, curl, tar, xz et une machine Linux x86_64.
#
# Choix de fabrication :
#   - outils de LG libres « buildroot-nc4 » (openlgtv), les mêmes que le guide webOS de Kodi ;
#     leur bibliothèque C est la glibc 2.12 : les modules ne demandent que GLIBC_2.4, donc
#     marchent sur toutes les versions de webOS ;
#   - drapeaux de Kodi pour webOS : -mcpu=cortex-a9 -mfloat-abi=softfp, libstdc++ intégrée ;
#   - inputstream.ffmpegdirect et inputstream.rtmp deviennent facultatifs pour IPTV Simple
#     (seuls les flux rtmp:// et le retour en arrière sur le direct s'en servent) : ils ne
#     sont pas fabriqués ici.
set -euo pipefail

ROOT=$(cd "$(dirname "$0")/../.." && pwd)
WORK=${1:-$ROOT/.webos-build}
OUT=$ROOT/webos

TOOLCHAIN_NAME=arm-webos-linux-gnueabi_sdk-buildroot-x86_64.tar.gz
TOOLCHAIN_URL=https://github.com/openlgtv/buildroot-nc4/releases/download/2026.11-webos/$TOOLCHAIN_NAME
HOST=arm-webos-linux-gnueabi

# Sources exactes (branche Omega au 18/12/2026)
KODI_REV=f8815ee40f49a700c047982d752be4b2a61420e2
IPTV_REV=5a438f6223a7ccbff3626e17792ebb5b8b08efcf
ISA_REV=23408503aa0330e5b731977f451bbacf32992e4f
BENTO4_REV=f5eed3d7a4ec39bab8ed43332e58a0e6337fa189      # tag 1.6.0-641-3-Omega de xbmc/Bento4
RAPIDJSON_REV=5ec44fb9206695e5293f610b0a46d21851d0c966

log() { printf '\n== %s\n' "$*"; }

fetch_rev() {               # dépôt, commit, dossier [chemins pour un checkout partiel]
    local repo=$1 rev=$2 dir=$3; shift 3
    if [ -d "$dir/.git" ] && [ "$(git -C "$dir" rev-parse HEAD)" = "$rev" ]; then return; fi
    rm -rf "${dir:?}"
    git init -q "$dir"
    git -C "$dir" remote add origin "https://github.com/$repo"
    if [ $# -gt 0 ]; then
        git -C "$dir" sparse-checkout set --no-cone "$@"
        git -C "$dir" fetch -q --depth 1 --filter=blob:none origin "$rev"
    else
        git -C "$dir" fetch -q --depth 1 origin "$rev"
    fi
    git -C "$dir" -c advice.detachedHead=false checkout -q FETCH_HEAD
}

fetch_file() {              # adresse, fichier (déjà là : gardé)
    if [ ! -s "$2" ]; then
        curl -fsSL --retry 3 -o "$2.part" "$1"
        mv "$2.part" "$2"
    fi
}

mkdir -p "$WORK/dl" "$WORK/src"
cd "$WORK"

log "Outils de compilation webOS"
fetch_file "$TOOLCHAIN_URL" "dl/$TOOLCHAIN_NAME"
TC=$WORK/tc/arm-webos-linux-gnueabi_sdk-buildroot
if [ ! -x "$TC/bin/$HOST-gcc" ]; then
    mkdir -p tc
    tar xzf "dl/$TOOLCHAIN_NAME" -C tc
fi
SYSROOT=$TC/$HOST/sysroot
"$TC/bin/$HOST-gcc" --version | sed -n 1p

log "Sources de Kodi et des modules"
fetch_rev xbmc/xbmc "$KODI_REV" xbmc /cmake/ /xbmc/addons/kodi-dev-kit/ /xbmc/addons/AddonBindings.cmake \
    /version.txt /xbmc/interfaces/json-rpc/schema/version.txt
fetch_rev kodi-pvr/pvr.iptvsimple "$IPTV_REV" pvr.iptvsimple
fetch_rev xbmc/inputstream.adaptive "$ISA_REV" inputstream.adaptive
fetch_rev xbmc/Bento4 "$BENTO4_REV" src/bento4
fetch_rev Tencent/rapidjson "$RAPIDJSON_REV" src/rapidjson

log "Dépendances (empreintes vérifiées contre celles des modules)"
fetch_file https://github.com/zeux/pugixml/releases/download/v1.14/pugixml-1.14.tar.gz src/pugixml-1.14.tar.gz
fetch_file https://github.com/zeux/pugixml/releases/download/v1.13/pugixml-1.13.tar.gz src/pugixml-1.13.tar.gz
fetch_file https://github.com/madler/zlib/releases/download/v1.3.1/zlib-1.3.1.tar.xz src/zlib-1.3.1.tar.xz
fetch_file https://github.com/tukaani-project/xz/releases/download/v5.4.3/xz-5.4.3.tar.xz src/xz-5.4.3.tar.xz
tar czf src/bento4.tar.gz --exclude=.git -C src bento4
tar czf src/rapidjson.tar.gz --exclude=.git -C src rapidjson

check_sum() {               # dossier de dépendance du module, archive locale
    local want got
    want=$(cut -d' ' -f1 "$1"/*.sha256)
    got=$(sha256sum "$2" | cut -d' ' -f1)
    [ "$want" = "$got" ] || { echo "Empreinte différente pour $2" >&2; exit 1; }
}
D=pvr.iptvsimple/depends/common
check_sum $D/pugixml src/pugixml-1.14.tar.gz
check_sum $D/zlib src/zlib-1.3.1.tar.xz
check_sum $D/xz-utils src/xz-5.4.3.tar.xz
echo "pugixml $WORK/src/pugixml-1.14.tar.gz" > $D/pugixml/pugixml.txt
echo "zlib $WORK/src/zlib-1.3.1.tar.xz" > $D/zlib/zlib.txt
echo "xz-utils $WORK/src/xz-5.4.3.tar.xz" > $D/xz-utils/xz-utils.txt
D=inputstream.adaptive/depends/common
check_sum $D/pugixml src/pugixml-1.13.tar.gz
echo "pugixml $WORK/src/pugixml-1.13.tar.gz" > $D/pugixml/pugixml.txt
# Bento4 et rapidjson viennent de git (même commit que l'archive de GitHub, mais une autre archive) :
rm -f $D/bento4/bento4.sha256 $D/rapidjson/rapidjson.sha256
echo "bento4 $WORK/src/bento4.tar.gz" > $D/bento4/bento4.txt
echo "rapidjson $WORK/src/rapidjson.tar.gz" > $D/rapidjson/rapidjson.txt
rm -rf "${D:?}/googletest"            # tests seulement, jamais construits en compilation croisée

# IPTV Simple : FFmpeg Direct et RTMP facultatifs (pas de version webOS)
sed -i 's#<import addon="inputstream.ffmpegdirect" minversion="\([0-9.]*\)"/>#<import addon="inputstream.ffmpegdirect" minversion="\1" optional="true"/>#;
        s#<import addon="inputstream.rtmp" minversion="\([0-9.]*\)"/>#<import addon="inputstream.rtmp" minversion="\1" optional="true"/>#' \
    pvr.iptvsimple/pvr.iptvsimple/addon.xml.in
grep -q 'inputstream.ffmpegdirect" minversion="[0-9.]*" optional="true"' pvr.iptvsimple/pvr.iptvsimple/addon.xml.in

build() {                   # dossier court, id du module
    local key=$1 id=$2
    log "Compilation de $id"
    mkdir -p "defs/$id"         # la définition indique seulement l'id : la source est le dossier local
    echo "$id https://github.com/placeholder/$id Omega" > "defs/$id/$id.txt"
    echo all > "defs/$id/platforms.txt"
    cat > "toolchain-$key.cmake" <<EOF
set(OS linux)
set(CPU armeabi-v7a)
set(PLATFORM webos)
set(APP_RENDER_SYSTEM gles)
set(CMAKE_SYSTEM_NAME Linux)
set(CMAKE_SYSTEM_PROCESSOR arm)
set(CORE_SYSTEM_NAME linux)
set(CORE_PLATFORM_NAME webos)
set(CMAKE_SYSTEM_VERSION 1)
set(CMAKE_C_COMPILER $TC/bin/$HOST-gcc)
set(CMAKE_CXX_COMPILER $TC/bin/$HOST-g++)
set(CMAKE_AR $TC/bin/$HOST-ar CACHE FILEPATH "Archiver")
set(CMAKE_RANLIB $TC/bin/$HOST-ranlib CACHE FILEPATH "Ranlib")
set(CMAKE_NM $TC/bin/$HOST-nm CACHE FILEPATH "Nm")
set(CMAKE_STRIP $TC/bin/$HOST-strip CACHE FILEPATH "Strip")
set(CMAKE_FIND_ROOT_PATH $WORK/deps-$key $SYSROOT)
set(CMAKE_C_FLAGS "-fPIC -DPIC -mcpu=cortex-a9 -mtune=cortex-a53 -mfloat-abi=softfp")
set(CMAKE_CXX_FLAGS "-fPIC -DPIC -mcpu=cortex-a9 -mtune=cortex-a53 -mfloat-abi=softfp -static-libstdc++")
set(CMAKE_C_FLAGS_RELEASE "-Os -DNDEBUG")
set(CMAKE_CXX_FLAGS_RELEASE "-Os -DNDEBUG")
set(CMAKE_SHARED_LINKER_FLAGS_INIT "-static-libstdc++ -static-libgcc -Wl,--no-as-needed -lpthread -ldl -lrt")
set(CMAKE_MODULE_LINKER_FLAGS_INIT "-static-libstdc++ -static-libgcc -Wl,--no-as-needed -lpthread -ldl -lrt")
set(CMAKE_FIND_ROOT_PATH_MODE_PROGRAM NEVER)
set(CMAKE_FIND_ROOT_PATH_MODE_LIBRARY ONLY)
set(CMAKE_FIND_ROOT_PATH_MODE_INCLUDE ONLY)
set(CMAKE_FIND_ROOT_PATH_MODE_PACKAGE BOTH)
set(ADDONS_PREFER_STATIC_LIBS ON)
set(KODI_DEPENDSBUILD 1)
EOF
    rm -rf "build-$key" "out-$key" "deps-$key"
    mkdir "build-$key"
    (cd "build-$key" && cmake -DADDONS_TO_BUILD="$id" -DADDON_SRC_PREFIX="$WORK" -DADDONS_DEFINITION_DIR="$WORK/defs" \
        -DCMAKE_BUILD_TYPE=Release -DCMAKE_TOOLCHAIN_FILE="$WORK/toolchain-$key.cmake" \
        -DCMAKE_INSTALL_PREFIX="$WORK/out-$key" -DPACKAGE_ZIP=ON -DADDON_DEPENDS_PATH="$WORK/deps-$key" \
        "$WORK/xbmc/cmake/addons" > cmake.log 2>&1 && make -j"$(nproc)" > make.log 2>&1) \
        || { tail -40 "build-$key/make.log" "build-$key/cmake.log" >&2; exit 1; }

    log "Contrôles de $id"
    local src=out-$key/$id lib
    lib=$(sed -n 's/.*library_linux="\([^"]*\)".*/\1/p' "$src/addon.xml")
    [ -f "$src/$lib" ]
    # Seulement des bibliothèques présentes sur toute TV webOS, et rien après GLIBC_2.4
    local needed
    needed=$("$TC/bin/$HOST-readelf" -d "$src/$lib" | sed -n 's/.*NEEDED.*\[\(.*\)\]/\1/p' | sort | tr '\n' ' ')
    for n in $needed; do
        case $n in libc.so.6|libm.so.6|libpthread.so.0|libdl.so.2|librt.so.1|libgcc_s.so.1|ld-linux.so.3) ;;
            *) echo "Bibliothèque inattendue : $n" >&2; exit 1 ;;
        esac
    done
    local versions attrs
    versions=$("$TC/bin/$HOST-objdump" -T "$src/$lib" | grep -o 'GLIBC_[0-9.]*' | sort -u | tr '\n' ' ')
    if [ "$versions" != "GLIBC_2.4 " ]; then
        echo "$lib demande une glibc plus récente que 2.4 : $versions" >&2; exit 1
    fi
    attrs=$("$TC/bin/$HOST-readelf" -A "$src/$lib")
    case $attrs in *"Tag_ABI_VFP_args: VFP registers"*)
        echo "$lib est en « hard-float » : webOS est en softfp" >&2; exit 1 ;;
    esac
    echo "Bibliothèques demandées : $needed"

    rm -rf "${OUT:?}/$id"
    mkdir -p "$OUT/$id"
    cp -r "$src/resources" "$OUT/$id/"
    for f in addon.xml changelog.txt icon.png fanart.jpg; do
        [ -f "$src/$f" ] && cp "$src/$f" "$OUT/$id/"
    done
    # Licences du module (GPL-2.0-or-later, plus celles des bibliothèques intégrées)
    cp "$WORK/$id/LICENSE.md" "$OUT/$id/"
    if [ -d "$WORK/$id/LICENSES" ]; then cp -r "$WORK/$id/LICENSES" "$OUT/$id/"; fi
    "$TC/bin/$HOST-strip" --strip-unneeded -o "$OUT/$id/$lib" "$src/$lib"
    # Plateforme précise : seul un Kodi Linux ARM 32 bits (webOS) installe ce module
    sed -i 's#<platform>linux</platform>#<platform>linux-armv7</platform>#' "$OUT/$id/addon.xml"
    grep -q '<platform>linux-armv7</platform>' "$OUT/$id/addon.xml"
    echo "$id prêt dans webos/$id ($(du -h "$OUT/$id/$lib" | cut -f1))"
}

build iptv pvr.iptvsimple
build isa inputstream.adaptive

# Sources complètes publiées à côté des modules (licence GPL) : sources d'origine aux commits
# ci-dessus ; les seules retouches (dépendances locales, FFmpeg Direct facultatif) sont faites par
# ce script. Archives reproductibles : dates des commits, gzip sans horodatage.
log "Sources publiées dans webos/sources"
mkdir -p "$OUT/sources"
find "$OUT/sources" -mindepth 1 -delete
git_source() {              # dossier, nom d'archive, chemins (facultatifs)
    local dir=$1 name=$2; shift 2
    git -C "$dir" archive --format=tar --prefix="$name/" HEAD -- "$@" | gzip -n -9 > "$OUT/sources/$name.tar.gz"
}
git_source xbmc "kodi-omega-addon-build-${KODI_REV:0:12}" cmake xbmc/addons/kodi-dev-kit \
    xbmc/addons/AddonBindings.cmake version.txt xbmc/interfaces/json-rpc/schema/version.txt
git_source pvr.iptvsimple "pvr.iptvsimple-${IPTV_REV:0:12}"
git_source inputstream.adaptive "inputstream.adaptive-${ISA_REV:0:12}"
git_source src/bento4 "bento4-${BENTO4_REV:0:12}"
git_source src/rapidjson "rapidjson-${RAPIDJSON_REV:0:12}"
cp src/pugixml-1.14.tar.gz src/pugixml-1.13.tar.gz src/zlib-1.3.1.tar.xz src/xz-5.4.3.tar.xz "$OUT/sources/"
(cd "$OUT/sources" && sha256sum -- *.tar.* > SHA256SUMS)
du -sh "$OUT/sources" | cut -f1
log "Terminé : lance maintenant python3 tools/build_repo.py"
