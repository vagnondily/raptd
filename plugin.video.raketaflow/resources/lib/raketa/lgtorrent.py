# -*- coding: utf-8 -*-
"""Elementum sur TV LG (webOS) : vérifié tout seul, avec une solution de secours.

Elementum publie un programme ARM « softfp » (linux_armv7_softfp), le type de programme de webOS,
et le choisit tout seul sur une TV LG. Il demande une bibliothèque C 2.28 ou plus récente : c'est
le cas des TV webOS 5 et après (2020 et après). On vérifie qu'il répond.

S'il ne répond pas (TV plus ancienne), solution de secours : le programme ARM « hard-float »
officiel d'Elementum (linux_armv7), avec ses propres bibliothèques d'Ubuntu (glibc 2.35, GCC 12,
paquet script.module.raketa.armhf du dépôt Raketa Flow). On les copie à côté du programme et on
change son chargeur en « ./ld-linux-armhf.so.3 » : Elementum lance son programme depuis ce dossier
(cwd) avec LD_LIBRARY_PATH sur ce dossier, il trouve donc tout à côté de lui. Le système de la TV
n'est pas touché.

Les bibliothèques ne sont acceptées que si leur empreinte SHA-256 est celle de RUNTIME_FILES :
Elementum les exécute, on ne lance rien d'autre que ces fichiers-là.
"""

import hashlib
import io
import json
import os
import shutil
import stat
import struct
import threading
import time
import zipfile

import xbmc

from . import kodi
from .kodi import T

ELEMENTUM = 'plugin.video.elementum'
RUNTIME_ID = 'script.module.raketa.armhf'
RUNTIME_VERSION = '1.0.0'
RUNTIME_URL = ('https://raw.githubusercontent.com/vagnondily/raptd/main/packages/%s/%s-%s.zip'
               % (RUNTIME_ID, RUNTIME_ID, RUNTIME_VERSION))
LOADER = 'ld-linux-armhf.so.3'
LOCAL_LOADER = './' + LOADER
SOFT = 'linux_armv7_softfp'           # choix automatique d'Elementum sur TV LG
HARD = 'linux_armv7'                  # solution de secours
# Fichiers du paquet (webos/script.module.raketa.armhf/SHA256SUMS) : rien d'autre n'est copié.
RUNTIME_FILES = {
    'ld-linux-armhf.so.3': 'b05f677fb57368203f1aee40e0eed0a9c712f950950b32460da8ee8e27d7b7de',
    'libc.so.6': 'e847cf971497542d29d0c796a8a4b347d33666a75092966a3f84c9f8e86b869c',
    'libdl.so.2': '19794d42793f0306643a26de7bec575428327ac262dc990ae9a20fcdeda7c8ae',
    'libgcc_s.so.1': 'd043cc80766d962a431c940485ac372278ab83fadb6cbbec302a7e3b28bf6086',
    'libm.so.6': '55dfca55cc1ea628da40028b34da607963300de83e34714c499358bab25ba67b',
    'libpthread.so.0': '5582630277539445bad21a256765dc8469deea6cb288f06b9f37e583d835d8a8',
    'libresolv.so.2': '05488c7313c28f8c9751738c2792b04f85ed9cd30349629e7fe2db3d9ab562a0',
    'libstdc++.so.6': '0c8782e489cc6909b3b1a0d53fd246bfb00f7765ddebb3707384755b48abcfd8',
}
STATE = 'lgtorrent.json'
PROP = 'raketa.lg.torrents'           # « ok » : Elementum répond sur cette TV (réglages, Trakt…)
OK_MODES = ('official', 'runtime')
FIRST_WAIT = 480        # s : premier démarrage = téléchargement du programme (45 à 90 Mo)
START_WAIT = 120        # s : démarrage d'Elementum, programme déjà là
RECHECK = 24 * 3600     # mode secours : chargeur revérifié chaque jour (mise à jour d'Elementum)
RETRY = 6 * 3600        # programme pas encore téléchargé (réseau, GitHub) : nouvel essai
BUSY = 'raketa.lg.checking'           # vérification en cours (service ou réglages : deux processus)
BUSY_MAX = 20 * 60
_RUNNING = threading.Lock()


# --- Programme ELF : chargeur (PT_INTERP) -------------------------------------------------------

def _interp_segment(handle):
    """(position, taille) du chargeur d'un ELF ARM 32 bits, None si ce n'en est pas un."""
    handle.seek(0)
    head = handle.read(52)
    if len(head) < 52 or head[:4] != b'\x7fELF' or head[4] != 1 or head[5] != 1:
        return None
    if struct.unpack_from('<H', head, 18)[0] != 40:            # EM_ARM
        return None
    phoff = struct.unpack_from('<I', head, 28)[0]
    phentsize, phnum = struct.unpack_from('<HH', head, 42)
    if phentsize < 32 or phnum > 64:
        return None
    for index in range(phnum):
        handle.seek(phoff + index * phentsize)
        entry = handle.read(20)
        if len(entry) < 20:
            return None
        p_type, p_offset, _vaddr, _paddr, p_filesz = struct.unpack('<5I', entry)
        if p_type == 3:                                         # PT_INTERP
            return p_offset, p_filesz
    return None


def read_interp(path):
    """Chargeur demandé par le programme (« /lib/ld-linux-armhf.so.3 »…), '' si illisible."""
    try:
        with open(path, 'rb') as handle:
            found = _interp_segment(handle)
            if not found or not 0 < found[1] <= 256:
                return ''
            handle.seek(found[0])
            return handle.read(found[1]).split(b'\0')[0].decode('ascii', 'replace')
    except (IOError, OSError):
        return ''


def set_interp(path, loader):
    """Remplace le chargeur sur place (sans changer la taille du fichier). True si changé."""
    wanted = loader.encode('ascii')
    with open(path, 'r+b') as handle:
        found = _interp_segment(handle)
        if not found:
            raise ValueError('pas un programme ARM 32 bits')
        offset, size = found
        if len(wanted) >= size:
            raise ValueError('place insuffisante pour le chargeur')
        handle.seek(offset)
        if handle.read(size).split(b'\0')[0] == wanted:
            return False
        handle.seek(offset)
        handle.write(wanted + b'\0' * (size - len(wanted)))
    return True


def hard_float(path):
    """Programme ARM « hard-float » (drapeau EF_ARM_ABI_FLOAT_HARD) ?"""
    try:
        with open(path, 'rb') as handle:
            head = handle.read(52)
    except (IOError, OSError):
        return False
    return len(head) == 52 and head[:4] == b'\x7fELF' and bool(struct.unpack_from('<I', head, 36)[0] & 0x400)


# --- Bibliothèques de secours -------------------------------------------------------------------

def _sha256(path):
    digest = hashlib.sha256()
    with open(path, 'rb') as handle:
        for block in iter(lambda: handle.read(65536), b''):
            digest.update(block)
    return digest.hexdigest()


def runtime_dir():
    return kodi.profile_path('armhf')


def runtime_ready(folder=None):
    folder = folder or runtime_dir()
    try:
        return all(os.path.isfile(os.path.join(folder, name)) and _sha256(os.path.join(folder, name)) == digest
                   for name, digest in RUNTIME_FILES.items())
    except (IOError, OSError):
        return False


def unpack_runtime(data, folder):
    """Extrait les huit bibliothèques du zip, seulement si chaque empreinte est la bonne."""
    archive = zipfile.ZipFile(io.BytesIO(data))
    found = {}
    for name in archive.namelist():
        base = name.rsplit('/', 1)[-1]
        if base in RUNTIME_FILES and '/lib/' in '/' + name:
            content = archive.read(name)
            if hashlib.sha256(content).hexdigest() != RUNTIME_FILES[base]:
                raise ValueError('empreinte inattendue : %s' % base)
            found[base] = content
    missing = sorted(set(RUNTIME_FILES) - set(found))
    if missing:
        raise ValueError('fichiers absents : %s' % ', '.join(missing))
    if not os.path.isdir(folder):
        os.makedirs(folder)
    for base, content in found.items():
        path = os.path.join(folder, base)
        with open(path + '.part', 'wb') as handle:
            handle.write(content)
        os.chmod(path + '.part', 0o755)
        os.replace(path + '.part', path)
    return True


def fetch_runtime(getter=None):
    """Télécharge le paquet de bibliothèques (2 Mo) dans le dossier de Raketa Flow."""
    if runtime_ready():
        return True
    if getter is None:
        from .partners import _get as getter
    data = getter(RUNTIME_URL, timeout=60)
    unpack_runtime(data, runtime_dir())
    kodi.log('Elementum TV LG : bibliothèques de secours téléchargées')
    return runtime_ready()


def patch(bin_dir, source=None):
    """Met les bibliothèques à côté du programme d'Elementum et lui donne leur chargeur.

    True si quelque chose a changé : la date du programme change alors aussi, pour qu'Elementum
    recopie tout le dossier (il ne le recopie que si son programme a changé).
    """
    source = source or runtime_dir()
    binary = os.path.join(bin_dir, 'elementum')
    if not os.path.isfile(binary):
        raise IOError('programme d\'Elementum absent : %s' % binary)
    if not hard_float(binary):
        raise ValueError('le programme d\'Elementum n\'est pas « hard-float »')
    changed = False
    for name, digest in RUNTIME_FILES.items():
        target = os.path.join(bin_dir, name)
        if os.path.isfile(target) and _sha256(target) == digest:
            continue
        origin = os.path.join(source, name)
        if _sha256(origin) != digest:
            raise ValueError('empreinte inattendue : %s' % name)
        shutil.copyfile(origin, target + '.part')
        os.replace(target + '.part', target)
        changed = True
    for name in RUNTIME_FILES:
        target = os.path.join(bin_dir, name)
        os.chmod(target, os.stat(target).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    if set_interp(binary, LOCAL_LOADER):
        changed = True
    os.chmod(binary, os.stat(binary).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    if changed:
        now = time.time()
        os.utime(binary, (now, now))
    return changed


def patched(bin_dir):
    binary = os.path.join(bin_dir, 'elementum')
    return (read_interp(binary) == LOCAL_LOADER and
            all(os.path.isfile(os.path.join(bin_dir, name)) for name in RUNTIME_FILES))


# --- Elementum ----------------------------------------------------------------------------------

def _elementum():
    # xbmcaddon.Addon refuse une extension éteinte : appelé seulement une fois Elementum allumé.
    import xbmcaddon
    return xbmcaddon.Addon(ELEMENTUM)


def _details():
    """Version et dossier d'Elementum, même éteint (Raketa l'endort quand il ne sert pas)."""
    result = kodi.jsonrpc('Addons.GetAddonDetails',
                          {'addonid': ELEMENTUM, 'properties': ['version', 'path']}) or {}
    addon = result.get('addon') if isinstance(result, dict) else None
    return addon if isinstance(addon, dict) else {}


def bin_dir(arch):
    import xbmcvfs
    path = _details().get('path') or _elementum().getAddonInfo('path')
    return os.path.join(xbmcvfs.translatePath(path), 'resources', 'bin', arch)


def elementum_version():
    return _details().get('version') or ''


def _enable():
    kodi.HOME.setProperty('raketa.elementum.used', str(int(time.time())))   # pas endormi entre-temps
    kodi.jsonrpc('Addons.SetAddonEnabled', {'addonid': ELEMENTUM, 'enabled': True})


def get_platform():
    try:
        return _elementum().getSetting('binary_platform') or 'Auto'
    except Exception:
        return 'Auto'


def set_platform(value):
    _elementum().setSetting('binary_platform', value)


def _answers():
    from . import perf
    return perf._daemon_answers(2)


def _restart(monitor):
    kodi.HOME.setProperty('raketa.elementum.used', str(int(time.time())))   # pas endormi entre-temps
    kodi.jsonrpc('Addons.SetAddonEnabled', {'addonid': ELEMENTUM, 'enabled': False})
    monitor.waitForAbort(3)
    kodi.jsonrpc('Addons.SetAddonEnabled', {'addonid': ELEMENTUM, 'enabled': True})


def _wait(test, seconds, monitor, should_stop):
    end = time.time() + seconds
    while time.time() < end:
        if should_stop() or monitor.abortRequested():
            return False
        if test():
            return True
        kodi.HOME.setProperty('raketa.elementum.used', str(int(time.time())))
        monitor.waitForAbort(2)
    return bool(test())


# --- État ---------------------------------------------------------------------------------------

def load():
    try:
        with open(kodi.profile_path(STATE), 'r') as handle:
            data = json.load(handle)
        return data if isinstance(data, dict) else {}
    except (IOError, OSError, ValueError):
        return {}


def save(state):
    path = kodi.profile_path(STATE)
    with open(path + '.part', 'w') as handle:
        json.dump(state, handle)
    os.replace(path + '.part', path)


def publish(state=None):
    state = load() if state is None else state
    kodi.HOME.setProperty(PROP, 'ok' if state.get('mode') in OK_MODES else '')


def torrents_ok():
    """Elementum utilisable ? Toujours oui ailleurs que sur TV LG (s'il est installé)."""
    if not kodi.webos():
        return True
    if kodi.HOME.getProperty(PROP) == 'ok':
        return True
    return load().get('mode') in OK_MODES and kodi.has_addon(ELEMENTUM)


def due(state, version, now=None):
    """Faut-il (re)vérifier Elementum sur cette TV ?"""
    now = now or time.time()
    mode = state.get('mode', '')
    if state.get('version') != version:
        return True                      # nouvelle version d'Elementum (ou jamais vérifié)
    if mode == 'failed' and state.get('reason') in ('start', 'download', 'patch') and not state.get('again'):
        return True                      # jugé avant la 2.24, peut-être en plein téléchargement : une fois de plus
    if mode == 'official':
        return False
    if mode == 'runtime':
        return now - state.get('checked', 0) >= RECHECK
    if mode == 'failed':
        return False                     # revu à la prochaine version d'Elementum, ou à la demande
    return now - state.get('checked', 0) >= RETRY


# --- Vérification -------------------------------------------------------------------------------

def downloaded(arch):
    """Programme d'Elementum entièrement reçu ? Il l'écrit directement à sa place (le fichier existe dès les
    premiers octets de ses 45 Mo) et n'ajoute « version » qu'à la fin."""
    folder = bin_dir(arch)
    return all(os.path.isfile(os.path.join(folder, name)) for name in ('elementum', 'version'))


def checking():
    """Vrai pendant une vérification (dans ce processus ou un autre : propriété de l'accueil)."""
    try:
        started = float(kodi.HOME.getProperty(BUSY) or 0)
    except ValueError:
        started = 0
    return time.time() - started < BUSY_MAX


def check(should_stop=lambda: False, force=False, step=lambda text: None):
    """Vérifie Elementum sur la TV LG, avec la solution de secours si besoin. Rend le mode."""
    if not kodi.webos() or not kodi.has_addon(ELEMENTUM):
        return ''
    if checking() or not _RUNNING.acquire(False):
        return load().get('mode', '')
    kodi.HOME.setProperty(BUSY, str(int(time.time())))
    try:
        return _check(should_stop, force, step)
    finally:
        kodi.HOME.clearProperty(BUSY)
        _RUNNING.release()
        kodi.set_activity('')


def _check(should_stop, force, step):
    monitor = kodi.monitor()
    version = elementum_version()
    state = load()
    if not version or (not force and not due(state, version)):
        publish(state)                   # (version illisible : rien à conclure)
        return state.get('mode', '')
    now = int(time.time())
    mode = state.get('mode', '')
    kodi.set_activity(T(33471))
    step(T(33471))
    _enable()                            # endormi par Raketa ou éteint après un échec
    if mode == 'runtime':
        try:
            if downloaded(HARD) and fetch_runtime() \
                    and patch(bin_dir(HARD)):
                kodi.log('Elementum TV LG : chargeur remis après une mise à jour d\'Elementum')
                _restart(monitor)
        except Exception as error:
            kodi.log('Elementum TV LG : %s' % error, xbmc.LOGWARNING)
    arch = HARD if mode == 'runtime' else SOFT
    wait = START_WAIT if downloaded(arch) else FIRST_WAIT
    if _wait(_answers, wait, monitor, should_stop) or (
            wait == FIRST_WAIT and downloaded(arch) and _wait(_answers, START_WAIT, monitor, should_stop)):
        result = 'runtime' if mode == 'runtime' else 'official'
        return _done(result, version, now, '')
    if should_stop() or monitor.abortRequested():
        return mode
    if mode != 'runtime' and not downloaded(SOFT) and get_platform() in ('Auto', '', SOFT):
        # Programme pas (encore) arrivé, ou en cours de téléchargement sur une connexion lente : rien à
        # conclure, nouvel essai plus tard. (Le relancer ici coupait son téléchargement, et Elementum était
        # déclaré « ne démarre pas » puis éteint pour de bon.)
        kodi.log('Elementum TV LG : programme pas encore téléchargé, nouvel essai plus tard', xbmc.LOGWARNING)
        state.update({'mode': '', 'version': version, 'checked': now, 'reason': 'download'})
        save(state)
        publish(state)
        return ''
    return _fallback(version, now, monitor, should_stop, step)


def _fallback(version, now, monitor, should_stop, step):
    kodi.log('Elementum TV LG : la version « softfp » ne répond pas, essai avec les bibliothèques de secours')
    step(T(33472))
    kodi.set_activity(T(33472))
    try:
        if not fetch_runtime():
            return _done('failed', version, now, 'runtime')
    except Exception as error:
        kodi.log('Elementum TV LG : bibliothèques de secours indisponibles (%s)' % error, xbmc.LOGWARNING)
        state = load()
        state.update({'mode': '', 'version': version, 'checked': now, 'reason': 'runtime-download'})
        save(state)
        publish(state)
        return ''
    folder = bin_dir(HARD)
    binary = os.path.join(folder, 'elementum')
    if get_platform() != HARD or not downloaded(HARD):
        if get_platform() != HARD:
            set_platform(HARD)
            _restart(monitor)              # Elementum télécharge son programme linux_armv7
        if not _wait(lambda: downloaded(HARD) and hard_float(binary), FIRST_WAIT, monitor, should_stop):
            if should_stop() or monitor.abortRequested():
                return ''
            if not downloaded(HARD):
                # Connexion lente : le téléchargement continue, la vérification reprendra plus tard.
                kodi.log('Elementum TV LG : programme de secours pas encore téléchargé, nouvel essai plus tard',
                         xbmc.LOGWARNING)
                state = load()
                state.update({'mode': '', 'version': version, 'checked': now, 'reason': 'download'})
                save(state)
                publish(state)
                return ''
            set_platform('Auto')
            _restart(monitor)
            return _done('failed', version, now, 'binary')
    try:
        patch(folder)
    except Exception as error:
        kodi.log('Elementum TV LG : %s' % error, xbmc.LOGWARNING)
        set_platform('Auto')
        _restart(monitor)
        return _done('failed', version, now, 'patch')
    _restart(monitor)
    if _wait(_answers, START_WAIT, monitor, should_stop):
        return _done('runtime', version, now, '')
    if should_stop() or monitor.abortRequested():
        return ''
    set_platform('Auto')                   # rien n'a marché : Elementum rendu tel qu'il était
    _restart(monitor)
    return _done('failed', version, now, 'start')


def _done(mode, version, now, reason):
    previous = load()
    state = {'mode': mode, 'version': version, 'checked': now, 'reason': reason,
             'fallback_on': previous.get('fallback_on', False), 'again': True}
    if mode in OK_MODES and not state['fallback_on']:
        # Première fois qu'Elementum marche sur la TV : « si vStream ne trouve rien » repasse en
        # automatique (perf l'avait coupé, et le réglage était caché : ce n'était pas un choix).
        if kodi.setting_int('elementum_fallback', 0) == 2:
            kodi.set_setting('elementum_fallback', '0')
        state['fallback_on'] = True
    save(state)
    publish(state)
    if mode == 'official':
        kodi.log('Elementum TV LG : sa version « softfp » marche sur cette TV')
    elif mode == 'runtime':
        kodi.log('Elementum TV LG : marche avec les bibliothèques de secours')
    else:
        kodi.log('Elementum TV LG : ne démarre pas sur cette TV (%s)' % reason, xbmc.LOGWARNING)
        # Il ne servirait à rien et réessaierait sans fin en tâche de fond : éteint (rallumé par
        # une nouvelle vérification, à sa prochaine version ou par « Elementum sur la TV »).
        kodi.jsonrpc('Addons.SetAddonEnabled', {'addonid': ELEMENTUM, 'enabled': False})
    try:
        from . import problems
        problems.note_fix(T(33473) if mode == 'official' else T(33474) if mode == 'runtime' else T(33475))
    except Exception:
        pass
    return mode


def maintain(busy):
    """Service : sur une TV LG, vérification en arrière-plan quand elle est due (jamais pendant une vidéo)."""
    if not kodi.webos() or not kodi.has_addon(ELEMENTUM) or busy():
        return False
    state = load()
    version = elementum_version()
    if not version or not due(state, version):
        publish(state)
        return False
    if _RUNNING.locked():
        return False
    # Lancée au repos ; seule une vidéo l'interrompt (le premier démarrage d'Elementum peut prendre
    # plusieurs minutes : téléchargement de son programme).
    worker = threading.Thread(target=check, kwargs={'should_stop': kodi.playing})
    worker.daemon = True
    worker.start()
    return True


def manage():
    """Réglages > « Elementum sur la TV » : vérifie maintenant et dit le résultat."""
    import xbmcgui
    dialog = xbmcgui.Dialog()
    if not kodi.has_addon(ELEMENTUM):
        dialog.ok(T(33476), T(33477))
        return ''
    if checking():
        dialog.ok(T(33476), T(33471))     # déjà en cours en arrière-plan : le résultat suivra
        return load().get('mode', '')
    progress = xbmcgui.DialogProgressBG()
    progress.create(T(33476), T(33471))
    try:
        mode = check(force=True, step=lambda text: progress.update(50, T(33476), text))
    finally:
        progress.close()
    text = {'official': 33473, 'runtime': 33474, 'failed': 33475}.get(mode)
    dialog.ok(T(33476), T(text) if text else T(33513))       # pas fini de télécharger n'est pas « ne démarre pas »
    return mode
