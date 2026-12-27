# -*- coding: utf-8 -*-
"""Arrêts brusques de Kodi (plantage, Android qui le ferme faute de mémoire, prise débranchée) :
repérés au démarrage suivant, avec ce qui tournait, la mémoire libre juste avant et la fin du
journal de Kodi. Le résumé s'affiche en tête du « Journal de Raketa Flow »."""
import json
import os
import re
import threading
import time

import xbmc
import xbmcvfs

from . import kodi
from .kodi import T

BEAT_EVERY = 60            # s : l'état de la session est noté une fois par minute
LOW_MEMORY_MB = 90         # en dessous, les travaux de fond attendent (la box est à bout)
RECENT_ERRORS = 120        # s : seules les erreurs des 2 dernières minutes avant l'arrêt comptent
UNUSED_GAP = 30 * 60       # s : relancé si longtemps après son dernier signe de vie, Kodi ne servait plus
UNUSED_IDLE = 5 * 60       # s sans touche au dernier signe de vie : Kodi était laissé de côté
KEEP_LOUD = 3 * 86400      # s : un vrai arrêt brusque reste lisible, pas remplacé par un arrêt sans gravité
BRIEF_ERRORS = 2           # dernières erreurs reprises dans « En bref »
LOG_PREFIX = re.compile(r'^\s*(?:\d{4}-\d\d-\d\d )?(\d\d:\d\d:\d\d)(?:\.\d+)?\s+T:\d+\s+\w+\s*<[^>]*>:\s*')
STAMP = re.compile(r'(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)')
CLEAN_MARKS = ('Exiting the application', 'application stopped', 'Application stopped')
ERROR_LINE = re.compile(r'\b(error|fatal|critical)\s*<|Traceback|Segmentation|SIGSEGV|SIGABRT|'
                        r'signal 11|OutOfMemory|out of memory|lowmemorykiller', re.I)


def _flag_path():
    return kodi.profile_path('session.json')


def report_path():
    return kodi.profile_path('last_stop.txt')


def quiet_path():
    """Présent quand le dernier arrêt n'était pas un plantage (Kodi fermé pendant qu'il ne servait pas)."""
    return kodi.profile_path('last_stop.quiet')


def closed_unused(report, flag, now):
    """Arrêt sans aucune erreur, sans vidéo ni chaîne en cours, et Kodi relancé longtemps après son
    dernier signe de vie : Android l'a fermé en arrière-plan (téléphone, box qui manque de mémoire)
    ou la box a été débranchée pendant qu'elle ne servait pas. Pas un plantage à signaler."""
    if not report or flag.get('frozen'):
        return False
    when = flag.get('beat') or flag.get('started') or 0
    doing = flag.get('doing') or ''
    if not when or T(33177) in doing or T(33178) in doing:
        return False
    if flag.get('away'):
        unused = True              # derrière une autre application (bouton Accueil) : Android l'a fermé
    elif 'idle' in flag:
        # Inactivité au dernier signe de vie (Kodi en arrière-plan, ou laissé sur l'accueil) : un arrêt
        # pendant qu'on s'en servait reste signalé, même relancé le lendemain.
        try:
            unused = float(flag['idle']) >= UNUSED_IDLE
        except (TypeError, ValueError):
            unused = False
    else:
        unused = now - when >= UNUSED_GAP      # signe de vie d'une ancienne version
    if not unused:
        return False
    return T(33175) not in report         # aucune erreur dans la fin du journal de Kodi


def read_flag(path=None):
    try:
        with open(path or _flag_path(), encoding='utf-8') as handle:
            data = json.load(handle)
        return data if isinstance(data, dict) else {}
    except (IOError, OSError, ValueError):
        return {}


_FLAG_LOCK = threading.RLock()       # boucle du service et surveillance de Kodi figé écrivent ensemble


def write_flag(data, path=None):
    from .store import temp_name
    path = path or _flag_path()
    temp = temp_name(path)           # (propre à ce fil : deux écritures ne se mélangent plus)
    with _FLAG_LOCK:
        with open(temp, 'w', encoding='utf-8') as handle:
            json.dump(data, handle)
        os.replace(temp, path)


def update_flag(change, path=None):
    """Lire, modifier, écrire l'état de la session sous verrou : un « Kodi figé » effacé par la
    surveillance ne revient plus, réécrit par un signe de vie lu juste avant.
    change(data) modifie data ; False : rien n'est écrit."""
    with _FLAG_LOCK:
        data = read_flag(path)
        if change(data) is False:
            return data
        write_flag(data, path)
        return data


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
    window = kodi.label('System.CurrentWindow')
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
    report = [T(33171) % kodi.day_time(when) if when else T(33171) % '?']
    if flag.get('frozen'):
        # Kodi ne répondait plus (écran figé, souvent noir), vu par le guet de recover.py.
        report.append((T(33374) if flag.get('frozen_quit') else T(33373)) % int(flag['frozen']))
    if flag.get('black'):
        # Apparence absente (Kodi l'avait retirée pour la mettre à jour) : écran noir.
        report.append(T(33433) % int(flag['black']))
    if flag.get('doing'):
        report.append(T(33172) % flag['doing'])
    if flag.get('free_mb'):
        report.append(T(33173) % flag['free_mb'])
    if flag.get('version'):
        # (un arrêt juste après une mise à jour se voit tout de suite)
        report.append(T(33452) % flag['version'])
    end = _stamp(tail[-1]) if tail else None
    from . import problems
    errors = [line for line in tail if ERROR_LINE.search(line)
              and (end is None or (_stamp(line) or end) >= end - RECENT_ERRORS)][-12:]
    if errors:
        report.append(T(33175))
        report.extend('  ' + problems.hide_account(line)[:220] for line in errors)
    else:
        report.append(T(33174))
    report.append(T(33176))
    report.extend('  ' + problems.hide_account(line)[:220] for line in tail[-8:])
    return report


def _short(line, limit=160):
    """Ligne du journal de Kodi sans date ni fil (« 21:01:55 ERROR: … ») : lisible sur la TV."""
    line = line.strip()
    found = LOG_PREFIX.match(line)
    if found:
        line = '%s %s' % (found.group(1), line[found.end():])
    return line[:limit]


def brief(text, errors=BRIEF_ERRORS):
    """Lignes clés d'un rapport d'arrêt pour « En bref » (après sa 1re ligne) : ce qui tournait,
    la mémoire, la version, puis les dernières erreurs du journal de Kodi (ou « aucune erreur »).
    Lu sur le texte du rapport : les lignes du journal y sont en retrait, après leur titre ;
    deux blocs en retrait = les erreurs, puis la fin du journal."""
    lines = [line for line in (text or '').splitlines()[1:] if line.strip()]
    heads, blocks = [], {}               # blocks : rang du titre -> ses lignes en retrait
    for line in lines:
        if not line.startswith('  '):
            heads.append(line)
        elif heads:
            blocks.setdefault(len(heads) - 1, []).append(line)
    out = [head for at, head in enumerate(heads) if at not in blocks]   # ce qui tournait, mémoire…
    if len(blocks) >= 2:                 # « Dernières erreurs » puis « Fin du journal »
        out.extend(T(33453) % _short(line) for line in blocks[min(blocks)][-errors:])
    return out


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
    if report and closed_unused(report, previous, now):
        # Rien de cassé : pas de cache vidé, pas de mode prudent, pas d'alerte. Une ligne pour le
        # journal (détails), hors du résumé « En bref ».
        when = previous.get('beat') or previous.get('started') or now
        report = [T(33425) % kodi.day_time(when)] + report[1:]
        if _recent_loud_report(now):
            # Un vrai arrêt brusque de moins de 3 jours reste à lire (on vient peut-être d'en
            # envoyer la photo) : celui-ci, sans gravité, ne le remplace pas.
            # La session en cours est quand même notée plus bas (sinon l'arrêt suivant serait jugé
            # sur l'ancienne session : « sans gravité » à tort, ancienne version dans le rapport).
            kodi.log('Arrêt précédent (sans gravité, rapport précédent gardé) : %s' % report[0])
        else:
            _write_report(report, quiet=True)
            kodi.log('Arrêt précédent : %s' % report[0])
        report = []
    elif report:
        try:
            from . import recover
            cleaned = recover.after_crash(previous, now)   # caches vidés, mode prudent si ça replante
        except Exception as error:
            kodi.log('Récupération après l’arrêt brusque : %s' % error, xbmc.LOGWARNING)
        report = report[:1] + cleaned + report[1:]
        _write_report(report, quiet=False)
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


def _write_report(lines, quiet):
    with open(report_path(), 'w', encoding='utf-8') as handle:
        handle.write('\n'.join(lines) + '\n')
    try:
        if quiet:
            with open(quiet_path(), 'w', encoding='utf-8') as handle:
                handle.write('1')
        elif os.path.exists(quiet_path()):
            os.remove(quiet_path())
    except (IOError, OSError):
        pass


def _recent_loud_report(now):
    try:
        return not last_stop_was_quiet() and now - os.path.getmtime(report_path()) < KEEP_LOUD
    except OSError:
        return False


def last_stop_was_quiet():
    return os.path.exists(quiet_path())


def report_age(now=None):
    """Âge du dernier rapport d'arrêt (s) ; très grand s'il n'y en a pas."""
    try:
        return (now or time.time()) - os.path.getmtime(report_path())
    except OSError:
        return float('inf')


def stop_is_fresh(now=None):
    """Un vrai arrêt brusque de moins de 3 jours : en tête du journal. Plus vieux, ou sans gravité
    (Kodi fermé pendant qu'il ne servait pas) : une ligne parmi les choses plus anciennes."""
    return not last_stop_was_quiet() and report_age(now) < KEEP_LOUD


def beat(now=None):
    try:
        idle = int(xbmc.getGlobalIdleTime())
    except Exception:
        idle = 0
    fields = dict(beat=now or time.time(), free_mb=free_mb(), doing=doing_now(), idle=idle)

    def change(data):
        if not data.get('running'):
            return False
        data.update(fields)
    update_flag(change)


def stop():
    """Kodi s'arrête normalement (Quitter, redémarrage) : pas d'arrêt brusque à signaler."""
    update_flag(lambda data: data.update(running=False))


def last_report():
    try:
        with open(report_path(), encoding='utf-8') as handle:
            return handle.read().strip()
    except (IOError, OSError):
        return ''
