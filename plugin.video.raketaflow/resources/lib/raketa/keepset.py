# -*- coding: utf-8 -*-
"""Réglages abîmés par une coupure de courant ou une box pleine : remis tout seuls.

Kodi vide un fichier de réglages, puis le réécrit : coupé entre les deux, il reste vide ou à moitié écrit.
- Réglages d'une extension (Raketa Flow, vStream…) : Kodi ne sait alors plus les lire et refuse ensuite tout
  enregistrement. Comptes et choix oubliés pour de bon, assistant à chaque démarrage.
- Réglages de Kodi (guisettings.xml) : il repart de zéro, en anglais, avec sa propre apparence.
Une copie saine est donc gardée dans le dossier de Raketa Flow (elle contient des comptes : jamais dans le journal, ni
partagée). Aucun import de Kodi ici, sauf dans les fonctions."""
import os
import time

FILE, COPY = 'settings.xml', 'settings.keep.xml'
KODI_FILE, KODI_COPY, KODI_WAITS = 'guisettings.xml', 'guisettings.keep.xml', 'guisettings.waits'
OTHERS = 'keep'                 # dossier des copies des autres extensions
ADDONS = ('plugin.video.vstream', 'plugin.video.elementum', 'script.elementum.burst', 'script.trakt',
          'service.subtitles.a4ksubtitles')
SKIN = b'>skin.raketaflow<'
QUIET = 3                       # s sans écriture avant de copier (Kodi écrit parfois plusieurs réglages à la suite)
_SEEN = {}                      # {fichier: signature déjà copiée}


def _read(path):
    with open(path, 'rb') as handle:
        return handle.read()


def whole(data):
    """Fichier écrit jusqu'au bout. (Pas l'analyseur XML de Python : il refuse des textes que Kodi accepte.)"""
    text = data.strip()
    if not text or b'\0' in data:
        return False
    if text.endswith(b'</settings>'):
        return True
    start = text.rfind(b'<settings')
    return start >= 0 and text.endswith(b'/>') and b'<' not in text[start + 1:]      # (aucun réglage : <settings … />)


def _ours(data):
    """Réglages de Kodi avec l'apparence Raketa Flow (jamais ceux d'un Kodi reparti de zéro)."""
    return whole(data) and SKIN in data


def _signature(path):
    stat = os.stat(path)
    return stat.st_mtime_ns, stat.st_size


def _write(path, data):
    temp = '%s.%d.tmp' % (path, os.getpid())
    try:
        with open(temp, 'wb') as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp, path)
    finally:
        if os.path.exists(temp):
            os.remove(temp)


def _kept(copy, good=whole):
    try:
        data = _read(copy)
    except OSError:
        return b''
    return data if good(data) else b''


def pairs(folder):
    """[(réglages, copie)] : ceux de Raketa Flow d'abord, puis ceux des extensions qui travaillent avec lui."""
    data = os.path.dirname(os.path.normpath(folder))
    return [(os.path.join(folder, FILE), os.path.join(folder, COPY))] + [
        (os.path.join(data, addon, FILE), os.path.join(folder, OTHERS, addon + '.xml')) for addon in ADDONS]


def repair(path, copy, wait=time.sleep):
    """Avant que rien ne lise un réglage. Renvoie 'restored' (copie remise), 'cleared' (pas de copie : Kodi repart de
    zéro mais enregistre de nouveau) ou '' (rien à faire)."""
    try:
        if whole(_read(path)):
            return ''
        wait(1)                                   # Kodi l'écrit peut-être en ce moment
        if whole(_read(path)):
            return ''
    except OSError:                               # pas encore de réglages, ou illisible à cet instant : rien n'est touché
        return ''
    kept = _kept(copy)
    if kept:
        _write(path, kept)
        return 'restored'
    os.remove(path)
    return 'cleared'


def keep(path, copy, now=None, good=whole):
    """Copie le fichier s'il a changé et qu'il est entier. True : copie refaite."""
    try:
        signature = _signature(path)
        if _SEEN.get(path) == signature or 0 <= (now or time.time()) - signature[0] / 1e9 < QUIET:
            return False
        data = _read(path)
        if not good(data) or _signature(path) != signature:
            return False
        same = _kept(copy) == data
        if not same:
            os.makedirs(os.path.dirname(copy), exist_ok=True)
            _write(copy, data)
        _SEEN[path] = signature
        return not same
    except OSError:                               # pas là, ou box pleine : l'ancienne copie reste
        return False


# --- Réglages de Kodi -----------------------------------------------------------------------------------

def kodi_restarted_from_zero(log_text):
    """Kodi l'écrit au tout début de son journal quand il n'a pas pu lire ses propres réglages."""
    return any('unable to load settings from' in line and KODI_FILE in line for line in log_text.splitlines())


def kodi_reset(folder, profile, log_text, skin):
    """Kodi est reparti de zéro (ce démarrage, ou un précédent sans avoir été fermé proprement depuis) alors qu'une
    copie de ses réglages existe : remise tout de suite, au cas où il serait coupé. Mais il réécrit les siens en
    quittant : finish() la remet après. True : à dire à l'utilisateur."""
    waits = os.path.join(folder, KODI_WAITS)
    if skin == 'skin.raketaflow':
        if os.path.exists(waits):
            os.remove(waits)                      # tout est revenu
        return False
    if not (os.path.exists(waits) or kodi_restarted_from_zero(log_text)) \
            or not _kept(os.path.join(folder, KODI_COPY), _ours):
        return False
    _write(waits, b'1')
    return finish(folder, profile)


def finish(folder, profile):
    """Kodi a fini d'enregistrer ses réglages (il s'arrête) : la copie saine passe après lui."""
    kept = _kept(os.path.join(folder, KODI_COPY), _ours)
    if not kept or not os.path.exists(os.path.join(folder, KODI_WAITS)):
        return False
    _write(os.path.join(profile, KODI_FILE), kept)
    return True


def keep_kodi(folder, profile, now=None):
    if os.path.exists(os.path.join(folder, KODI_WAITS)):
        return False
    return keep(os.path.join(profile, KODI_FILE), os.path.join(folder, KODI_COPY), now, good=_ours)
