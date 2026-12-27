# -*- coding: utf-8 -*-
"""Ce qui ne va pas, dit en clair.

- Une erreur de Raketa Flow est gardée avec le titre concerné, la cause et l'endroit du code, et
  un message Raketa dit où la voir (au lieu de « Raketa Flow error — Check the log » de Kodi).
- Le « Journal de Raketa Flow » ne lit que la fin du journal de Kodi : il s'ouvre tout de suite,
  même quand Kodi a écrit des dizaines de Mo. Il commence par un résumé en phrases simples.
- Une extension TV étrangère à Raketa Flow (pvr.dvbviewer, pvr.hts…) qui ne trouve pas son serveur
  réessaie toutes les 10 s et bloque la TV de Kodi : elle est désactivée, et c'est dit.
"""
import errno
import json
import os
import re
import sys
import time
import traceback

import xbmc

from . import kodi
from .kodi import T

ERRORS = 'errors.json'        # dernières erreurs de Raketa Flow (titre, cause, endroit)
FIXES = 'fixes.json'          # ce que Raketa Flow a réparé de lui-même
KEEP = 10
TAIL_BYTES = 512 * 1024       # le journal de Kodi peut peser des dizaines de Mo sur une box
RAW_LINES = 250
OUR_PVR = 'pvr.iptvsimple'    # la seule extension TV dont Raketa Flow se sert
PVR_FAILS = 3                 # échecs de connexion (dans la fin du journal) avant de la désactiver

PVR_LINE = re.compile(r'AddOnLog: (pvr\.[\w.]+): (.*)')
# Connexion réussie après des échecs (Wi-Fi revenu après la veille) : les échecs d'avant ne comptent plus.
PVR_SUCCESS = re.compile(r"(?<!not )(?<!n't )\b(connected to|connection (established|restored|successful)"
                         r"|logged in|login successful|successfully connected)\b", re.I)
RECENT = 86400                # « En bref » : réparations et erreurs des dernières 24 h seulement
PVR_SEEN = 'raketa.pvrguard.seen'   # heure de la dernière ligne du journal déjà regardée
STAMP = re.compile(r'^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d(\.\d+)?)')
PVR_FAILURE = re.compile(r"(unable to|could not|couldn't|cannot|can't|failed to) (open|connect|reach|log ?in)"
                         r"|connection\b.{0,40}\b(refused|failed|timed out)|not reachable"
                         r"|didn't return a status line", re.I)
CURL_FAILED = re.compile(r'CCurlFile::Open - <(?:https?://)?([^/:>]+)')
ERROR_CONTENTS = re.compile(r'Error Contents: (.*)')
ERROR_TYPE = re.compile(r"Error Type: <class '([\w.]+)'>")
ADDON_PATH = re.compile(r'[/\\]addons[/\\]([\w.\-]+)[/\\]')
RAW_LINE = re.compile(r'\b(error|fatal|critical)\s*<|Traceback|Error Contents|lowmemorykiller|out of memory', re.I)
STAMP = re.compile(r'^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)')


# --- Fin d'un fichier, sans tout lire ---------------------------------------------------------

def read_tail(path, max_bytes=TAIL_BYTES):
    """Dernières lignes d'un fichier : seuls les max_bytes derniers octets sont lus."""
    try:
        with open(path, 'rb') as handle:
            handle.seek(0, os.SEEK_END)
            size = handle.tell()
            handle.seek(max(0, size - max_bytes))
            data = handle.read()
    except (IOError, OSError):
        return []
    lines = data.decode('utf-8', 'replace').splitlines()
    if size > max_bytes and lines:
        lines = lines[1:]                  # la première ligne est coupée en son milieu
    return lines


def kodi_log_path(old=False):
    import xbmcvfs
    return xbmcvfs.translatePath('special://logpath/%s' % ('kodi.old.log' if old else 'kodi.log'))


# --- Petits fichiers de la box ----------------------------------------------------------------

def _read(name):
    try:
        with open(kodi.profile_path(name), encoding='utf-8') as handle:
            data = json.load(handle)
        return [e for e in data if isinstance(e, dict)] if isinstance(data, list) else []
    except (IOError, OSError, ValueError):
        return []


def _append(name, entry):
    from . import store
    store._write(kodi.profile_path(name), (_read(name) + [entry])[-KEEP:])


def recorded():
    return _read(ERRORS)


def fixes():
    return _read(FIXES)


def note_fix(text, now=None):
    try:
        _append(FIXES, {'time': int(now or time.time()), 'text': text})
    except Exception as error:
        kodi.log('Journal : %s' % error, xbmc.LOGWARNING)


# --- Erreurs de Raketa Flow -------------------------------------------------------------------

def where(tb):
    """« torrents.py, ligne 56 » : la dernière ligne de Raketa Flow traversée par l'erreur."""
    frames = traceback.extract_tb(tb) if tb else []
    ours = [f for f in frames if 'raketa' in f.filename.replace('\\', '/').split('/')] or frames
    if not ours:
        return ''
    return T(33380) % (os.path.basename(ours[-1].filename), ours[-1].lineno)


def describe(action, params):
    """Ce que l'utilisateur faisait, en clair (le titre lancé, sinon l'action)."""
    title = (params or {}).get('t') or ''
    if title:
        if (params or {}).get('s') and (params or {}).get('e'):
            return '%s S%02dE%02d' % (title, int(params['s']), int(params['e'])) \
                if str(params['s']).isdigit() and str(params['e']).isdigit() else title
        return title
    return action or T(33381)


def record(what, error, tb, now=None):
    entry = {'time': int(now or time.time()), 'what': what,
             'error': ('%s: %s' % (type(error).__name__, error))[:300],
             'where': where(tb), 'version': kodi.ADDON.getAddonInfo('version')}
    try:
        _append(ERRORS, entry)
    except Exception as failure:
        kodi.log('Journal : %s' % failure, xbmc.LOGWARNING)
    return entry


def report(action, params, handle):
    """Appelé dans le « except » de l'entrée de l'extension : rien ne remonte à Kodi.

    L'erreur complète va dans le journal de Kodi (pour les développeurs), un résumé dans le
    Journal de Raketa Flow ; Kodi reçoit sa réponse (fin du « Loading… ») et un message clair
    dit où regarder."""
    _etype, error, tb = sys.exc_info()
    kodi.log('Erreur (%s) :\n%s' % (action or 'accueil', traceback.format_exc()), xbmc.LOGERROR)
    what = describe(action, params)
    record(what, error, tb)
    if handle is not None and handle >= 0:
        import xbmcgui
        import xbmcplugin
        try:
            if action in ('play', 'page_play', 'choose', 'tv', 'yt_live'):
                xbmcplugin.setResolvedUrl(handle, False, xbmcgui.ListItem())
            else:
                xbmcplugin.endOfDirectory(handle, succeeded=False, cacheToDisc=False)
        except Exception:
            pass                               # Kodi avait déjà eu sa réponse
    try:
        if getattr(error, 'errno', None) in (errno.ENOSPC, errno.EDQUOT):
            from . import listing
            listing.box_full(error, always=True)     # « Plus de place sur la box » : on sait quoi faire
            return
        titled = bool((params or {}).get('t'))   # un titre parle ; un nom d'action (« devlog ») non
        kodi.notify(T(33382) % what if titled else T(33394), ms=8000)
    except Exception:
        pass


# --- Extensions TV étrangères qui échouent sans fin --------------------------------------------

def failing_pvr(lines, minimum=PVR_FAILS):
    """{extension TV: nombre d'échecs de connexion} dans ces lignes (sans celle de Raketa Flow)."""
    counts = {}
    for line in lines:
        found = PVR_LINE.search(line)
        if not found or found.group(1) == OUR_PVR:
            continue
        if PVR_FAILURE.search(found.group(2)):
            counts[found.group(1)] = counts.get(found.group(1), 0) + 1
        elif PVR_SUCCESS.search(found.group(2)):
            counts.pop(found.group(1), None)        # elle s'est reconnectée : elle marche
    return dict((name, n) for name, n in counts.items() if n >= minimum)


def _stamp(line):
    found = STAMP.match(line)
    return found.group(1) if found else ''


def new_lines(lines, seen):
    """Lignes écrites après la dernière vérification (heure en tête de chaque ligne du journal)."""
    if not seen:
        return list(lines)
    return [line for line in lines if _stamp(line) > seen]


def addon_name(addon_id):
    try:
        import xbmcaddon
        return xbmcaddon.Addon(addon_id).getAddonInfo('name') or addon_id
    except Exception:
        return addon_id


def check_foreign_pvr(lines=None):
    """Service : désactive une extension TV étrangère qui ne trouve pas son serveur. Rend les noms."""
    if not kodi.setting_bool('pvr_guard', True) or kodi.playing():
        return []                         # rien pendant une vidéo ou une chaîne
    lines = read_tail(kodi_log_path(), 256 * 1024) if lines is None else lines
    # Seulement les lignes nouvelles depuis la dernière vérification : des échecs anciens (avant
    # une reconnexion, avant que l'utilisateur la rallume) ne l'éteignent pas de nouveau.
    seen = kodi.HOME.getProperty(PVR_SEEN)
    fresh = new_lines(lines, seen)
    failing = [found for found in sorted(failing_pvr(fresh).items()) if kodi.addon_enabled(found[0])]
    from . import iptvkodi
    if failing and iptvkodi.tv_busy():
        return []                         # Kodi rouvrirait aussi IPTV Simple, qui charge : il s'arrêterait net
    last = next((_stamp(line) for line in reversed(lines) if _stamp(line)), '')
    if last and last > seen:
        kodi.HOME.setProperty(PVR_SEEN, last)
    stopped = []
    for addon_id, count in failing:
        name = addon_name(addon_id)       # avant de l'éteindre : Kodi ne donne plus son nom après
        reloaded = iptvkodi.note_tv_reloaded()
        kodi.jsonrpc('Addons.SetAddonEnabled', {'addonid': addon_id, 'enabled': False})
        kodi.log('Extension TV %s désactivée : %d échecs de connexion' % (addon_id, count), xbmc.LOGWARNING)
        note_fix(T(33383) % ('%s (%s)' % (name, addon_id), count))
        kodi.notify(T(33384) % name, ms=10000)
        stopped.append(addon_id)
        if reloaded:
            break                         # une seule à la fois : la suivante, une fois IPTV Simple rechargé
    return stopped


# --- Résumé en clair du journal ---------------------------------------------------------------

def _python_errors(lines):
    """[(extension, cause)] des erreurs Python des extensions, dans l'ordre."""
    found, current = [], None
    for line in lines:
        kind = ERROR_TYPE.search(line)
        if kind:
            current = {'type': kind.group(1).split('.')[-1], 'text': '', 'addons': []}
            continue
        if current is None:
            continue
        contents = ERROR_CONTENTS.search(line)
        if contents:
            current['text'] = contents.group(1).strip()
            continue
        path = ADDON_PATH.search(line)
        if path and 'File "' in line:
            current['addons'].append(path.group(1))
            continue
        if 'End of Python script error report' in line:
            addon = current['addons'][0] if current['addons'] else '?'
            found.append((addon, ('%s: %s' % (current['type'], current['text']))[:160]))
            current = None
    return found


def _day_time(entry):
    return kodi.day_time(entry.get('time', 0))


def _fix_line(entry):
    return '• %s · %s' % (_day_time(entry), entry.get('text', ''))


def _error_line(entry):
    return '• ' + T(33385) % (_day_time(entry), entry.get('what', ''), entry.get('error', ''),
                              entry.get('where', ''), entry.get('version', ''))


def _split(entries, now, recent):
    """(récentes, plus anciennes) : sans durée, tout est récent."""
    if not recent:
        return list(entries), []
    new = [e for e in entries if now - e.get('time', 0) < recent]
    return new, [e for e in entries if now - e.get('time', 0) >= recent]


def earlier(errors=None, done=None, now=None, recent=RECENT):
    """Réparations et erreurs de plus de 24 h : déjà réglées, elles ne sont plus « En bref » (une
    extension TV éteinte il y a 3 jours y passait pour un problème en cours)."""
    now = now or time.time()
    old_done = _split(done if done is not None else fixes(), now, recent)[1]
    old_errors = _split(errors if errors is not None else recorded(), now, recent)[1]
    return [_fix_line(e) for e in reversed(old_done)] + [_error_line(e) for e in reversed(old_errors)]


def summary(lines, errors=None, done=None, now=None, enabled=None, recent=None):
    """Lignes en clair : ce que Raketa Flow a réparé, ses erreurs, puis ce que la fin du journal
    de Kodi montre (extensions en erreur, extensions TV qui échouent, sites injoignables).
    recent : seulement les réparations et erreurs plus jeunes (secondes), les autres vont à earlier()."""
    now = now or time.time()
    out = []
    for entry in reversed(_split(done if done is not None else fixes(), now, recent)[0]):
        out.append(_fix_line(entry))
    for entry in reversed(_split(errors if errors is not None else recorded(), now, recent)[0]):
        out.append(_error_line(entry))
    grouped = {}
    for addon, cause in _python_errors(lines):
        if addon == kodi.ADDON_ID:
            continue                           # déjà dites plus haut, avec le titre
        grouped.setdefault((addon, cause), 0)
        grouped[(addon, cause)] += 1
    for (addon, cause), count in sorted(grouped.items(), key=lambda item: -item[1])[:5]:
        out.append('• ' + T(33386) % (addon, cause, count))
    for addon, count in sorted(failing_pvr(lines).items(), key=lambda item: -item[1]):
        if enabled is None or enabled(addon):      # déjà éteinte (par Raketa ou à la main) : rien à dire
            out.append('• ' + T(33387) % (addon, count))
    hosts = {}
    for line in lines:
        found = CURL_FAILED.search(line)
        if found and found.group(1) not in ('127.0.0.1', 'localhost'):
            hosts[found.group(1)] = hosts.get(found.group(1), 0) + 1
    for host, count in sorted(hosts.items(), key=lambda item: -item[1])[:5]:
        out.append('• ' + T(33388) % (host, count))
    if any(re.search(r'lowmemorykiller|out of memory|OutOfMemory', line, re.I) for line in lines):
        out.append('• ' + T(33389))
    return out


_SECRET = re.compile(r'(?i)([?&](?:user(?:name)?|pass(?:word)?|token|key|api_?key)=)[^&\s<>()"\']+')
_PANEL = re.compile(r'(?i)(https?://(?!api\.themoviedb\.org/|127\.0\.0\.1|localhost)[^/\s<>"\']+/(?:(?:live|movie|series|timeshift)/)?)'
                    r'[^/\s<>"\']+/[^/\s<>"\']+(/\d+(?:\.\w+)?(?=[\s<>"\'|?)]|$))')


def hide_account(text):
    """Nom et mot de passe d'un abonnement (« …?username=… », « /live/NOM/MOTDEPASSE/123.ts ») : Kodi écrit les
    adresses entières dans son journal, et cette page est faite pour être photographiée."""
    return _PANEL.sub(r'\1***/***\2', _SECRET.sub(r'\1***', text or ''))


def raw_lines(lines, limit=RAW_LINES):
    """Lignes utiles du journal de Kodi, les plus récentes en haut (pour les développeurs)."""
    keep = [line for line in lines if kodi.ADDON_ID in line or RAW_LINE.search(line)]
    return [hide_account(line) for line in reversed(keep[-limit:])]
