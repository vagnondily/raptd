# -*- coding: utf-8 -*-
"""Arrêts brusques de Kodi (plantage, Android qui le ferme faute de mémoire, prise débranchée) :
repérés au démarrage suivant, avec ce qui tournait, la mémoire libre juste avant et la fin du
journal de Kodi. Le résumé s'affiche en tête du « Journal de Raketa Flow »."""
import json
import os
import re
import time

import xbmc
import xbmcvfs

from . import kodi
from .kodi import T

BEAT_EVERY = 60            # s : l'état de la session est noté une fois par minute
LOW_MEMORY_MB = 90         # en dessous, les travaux de fond attendent (la box est à bout)
RECENT_ERRORS = 120        # s : seules les erreurs des 2 dernières minutes avant l'arrêt comptent
STAMP = re.compile(r'(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)')
CLEAN_MARKS = ('Exiting the application', 'application stopped', 'Application stopped')
ERROR_LINE = re.compile(r'\b(error|fatal|critical)\s*<|Traceback|Segmentation|SIGSEGV|SIGABRT|'
                        r'signal 11|OutOfMemory|out of memory|lowmemorykiller', re.I)


def _flag_path():
    return kodi.profile_path('session.json')


def report_path():
    return kodi.profile_path('last_stop.txt')


def read_flag(path=None):
    try:
        with open(path or _flag_path(), encoding='utf-8') as handle:
            data = json.load(handle)
        return data if isinstance(data, dict) else {}
    except (IOError, OSError, ValueError):
        return {}


def write_flag(data, path=None):
    path = path or _flag_path()
    temp = path + '.tmp'
    with open(temp, 'w', encoding='utf-8') as handle:
        json.dump(data, handle)
    os.replace(temp, path)


def free_mb():
    """Mémoire libre de la box en Mo (0 si Kodi ne la donne pas)."""
    text = xbmc.getInfoLabel('System.Memory(free)') or ''
    digits = ''.join(c for c in text if c.isdigit())
    if not digits:
        return 0
    return int(digits) * 1024 if 'GB' in text.upper() else int(digits)


def memory_low():
    mb = free_mb()
    return 0 < mb < LOW_MEMORY_MB


def doing_now():
    """Ce qui tourne en ce moment, en quelques mots (pour le rapport d'arrêt)."""
    parts = []
    if xbmc.getCondVisibility('PVR.IsPlayingTV'):
        parts.append(T(33178))
    elif xbmc.getCondVisibility('Player.HasVideo'):
        parts.append(T(33177))
    activity = kodi.HOME.getProperty('raketa.activity')
    if activity:
        parts.append(activity)
    window = xbmc.getInfoLabel('System.CurrentWindow')
    if window:
        parts.append(window)
    return ' · '.join(parts)


def analyse(lines, flag):
    """Fin du journal de la session précédente -> lignes du rapport, ou [] si Kodi s'est
    arrêté normalement (ou si rien n'indique une session en cours)."""
    if not flag.get('running'):
        return []
    tail = [line.rstrip('\r\n') for line in lines if line.strip()][-400:]
    if any(mark in line for line in tail[-20:] for mark in CLEAN_MARKS):
        return []
    when = flag.get('beat') or flag.get('started') or 0
    report = [T(33171) % time.strftime('%d/%m %H:%M', time.localtime(when)) if when else T(33171) % '?']
    if flag.get('frozen'):
        # Kodi ne répondait plus (écran figé, souvent noir), vu par le guet de recover.py.
        report.append((T(33374) if flag.get('frozen_quit') else T(33373)) % int(flag['frozen']))
    if flag.get('doing'):
        report.append(T(33172) % flag['doing'])
    if flag.get('free_mb'):
        report.append(T(33173) % flag['free_mb'])
    end = _stamp(tail[-1]) if tail else None
    errors = [line for line in tail if ERROR_LINE.search(line)
              and (end is None or (_stamp(line) or end) >= end - RECENT_ERRORS)][-12:]
    if errors:
        report.append(T(33175))
        report.extend('  ' + line[:220] for line in errors)
    else:
        report.append(T(33174))
    report.append(T(33176))
    report.extend('  ' + line[:220] for line in tail[-8:])
    return report


def _stamp(line):
    """Heure d'une ligne du journal de Kodi (« 2026-12-13 15:40:30.184 … »), en secondes."""
    found = STAMP.match(line.lstrip('\ufeff'))
    if not found:
        return None
    try:
        return time.mktime(time.strptime(found.group(1), '%Y-%m-%d %H:%M:%S'))
    except ValueError:
        return None


def _old_log_lines():
    from . import problems
    return problems.read_tail(xbmcvfs.translatePath('special://logpath/kodi.old.log'), 256 * 1024)[-600:]


def start(now=None, report=True):
    """Au démarrage du service : rapport si la session précédente s'est arrêtée brusquement,
    puis la session en cours est marquée « en marche ». Service relancé par Kodi (mise à jour)
    pendant qu'il tourne : pas de rapport (Kodi ne s'est pas arrêté)."""
    now = now or time.time()
    previous = read_flag()
    found = []
    try:
        found = analyse(_old_log_lines(), previous) if report else []
    except Exception as error:
        kodi.log('Arrêt précédent : analyse impossible (%s)' % error, xbmc.LOGWARNING)
    report = found
    cleaned = []
    if report:
        try:
            from . import recover
            cleaned = recover.after_crash(previous, now)   # caches vidés, mode prudent si ça replante
        except Exception as error:
            kodi.log('Récupération après l’arrêt brusque : %s' % error, xbmc.LOGWARNING)
        report = report[:1] + cleaned + report[1:]
        with open(report_path(), 'w', encoding='utf-8') as handle:
            handle.write('\n'.join(report) + '\n')
        for line in report[:4]:
            kodi.log('Arrêt brusque précédent : %s' % line.strip())
        if previous.get('frozen_quit'):
            kodi.notify(T(33375), ms=10000)
        elif cleaned:
            kodi.notify(T(33376), ms=8000)
        else:
            kodi.notify(T(33170), ms=8000)
    write_flag({'running': True, 'started': now, 'beat': now, 'free_mb': free_mb(), 'doing': '',
                'version': kodi.ADDON.getAddonInfo('version')})
    return bool(report)


def beat(now=None):
    data = read_flag()
    if not data.get('running'):
        return
    data.update(beat=now or time.time(), free_mb=free_mb(), doing=doing_now())
    write_flag(data)


def stop():
    """Kodi s'arrête normalement (Quitter, redémarrage) : pas d'arrêt brusque à signaler."""
    data = read_flag()
    data['running'] = False
    write_flag(data)


def last_report():
    try:
        with open(report_path(), encoding='utf-8') as handle:
            return handle.read().strip()
    except (IOError, OSError):
        return ''
