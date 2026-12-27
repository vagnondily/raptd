# -*- coding: utf-8 -*-
"""Réglages de Raketa Flow abîmés par une coupure de courant ou une box pleine : remis tout seuls.

Kodi vide settings.xml, puis le réécrit : coupé entre les deux, le fichier reste vide ou à moitié écrit. Il ne sait
alors plus le lire et refuse ensuite tout enregistrement : réglages et comptes oubliés pour de bon, assistant à chaque
démarrage. Une copie saine est donc gardée à côté (elle contient les comptes : jamais dans le journal ni partagée).
"""
import os
import time

FILE, COPY = 'settings.xml', 'settings.keep.xml'
QUIET = 3                       # s sans écriture avant de copier (Kodi écrit parfois plusieurs réglages à la suite)
_SEEN = {}                      # {dossier: signature du fichier déjà copié}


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


def repair(folder, wait=time.sleep):
    """Avant que rien ne lise un réglage. Renvoie 'restored' (copie remise), 'cleared' (pas de copie : Kodi repart de
    zéro mais enregistre de nouveau) ou '' (rien à faire)."""
    path, copy = os.path.join(folder, FILE), os.path.join(folder, COPY)
    try:
        if whole(_read(path)):
            return ''
        wait(1)                                   # Kodi l'écrit peut-être en ce moment
        if whole(_read(path)):
            return ''
    except OSError:                               # pas encore de réglages, ou illisible à cet instant : rien n'est touché
        return ''
    try:
        kept = _read(copy)
    except OSError:
        kept = b''
    if whole(kept):
        _write(path, kept)
        return 'restored'
    os.remove(path)
    return 'cleared'


def keep(folder, now=None):
    """Copie le fichier s'il a changé et qu'il est entier. True : copie refaite."""
    path = os.path.join(folder, FILE)
    try:
        signature = _signature(path)
        if _SEEN.get(folder) == signature or 0 <= (now or time.time()) - signature[0] / 1e9 < QUIET:
            return False
        data = _read(path)
        if not whole(data) or _signature(path) != signature:
            return False
        copy = os.path.join(folder, COPY)
        try:
            same = _read(copy) == data
        except OSError:
            same = False
        if not same:
            _write(copy, data)
        _SEEN[folder] = signature
        return not same
    except OSError:                               # box pleine : réessayé plus tard, l'ancienne copie reste
        return False
