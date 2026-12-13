# -*- coding: utf-8 -*-
"""TV en direct dans Kodi : analyse des 6 listes, liste filtrée, réglage d'IPTV Simple."""
import json
import os
import re
import socket
import threading
import time

try:
    from urllib.parse import urlparse
except ImportError:  # pragma: no cover
    from urlparse import urlparse

import xbmc
import xbmcgui
import xbmcvfs

from . import iptv, iptvorg, tvtools, kodi
from .kodi import T

SLOTS = 6
PVR_ID = 'pvr.iptvsimple'
INSTANCE_NAME = 'Raketa TV'
MIN_HEIGHTS = (0, 480, 720, 1080)
ORGANIZE = ('category', 'country', 'source')


def _paths():
    return (kodi.profile_path('iptv', 'raketa.m3u'), kodi.profile_path('iptv', 'report.json'))


def configured_sources():
    """Listes à lire : la liste Raketa Flow (vérifiée chaque nuit par GitHub, toujours en premier,
    hors des 6 cases), puis les 6 cases de l'utilisateur."""
    sources = []
    raketa = raketa_source()
    if raketa:
        sources.append(raketa)
    for slot in range(1, SLOTS + 1):
        url = kodi.setting('iptv_url%d' % slot).strip()
        if raketa and url == raketa[1]:
            continue                  # ancienne installation : la liste était mise dans une case
        if url and kodi.setting_bool('iptv_on%d' % slot, True):
            name = kodi.setting('iptv_name%d' % slot).strip() or T(32600) % slot
            sources.append((name, url))
    return sources


def sources_changed():
    """True si les listes réglées ne sont plus celles de la dernière analyse (liste ajoutée, retirée,
    ou liste Raketa Flow arrivée avec une mise à jour) : il faut analyser sans attendre un jour."""
    _, report_path = _paths()
    try:
        with open(report_path, 'r', encoding='utf-8') as handle:
            before = set(s.get('url') for s in json.load(handle).get('sources') or [])
    except (IOError, OSError, ValueError):
        return False                  # jamais analysé : l'analyse automatique s'en charge déjà
    return before != set(url for _, url in configured_sources())


# Version des règles d'analyse : augmentée quand une mise à jour de Raketa Flow change ce que la TV
# reçoit (liste Raketa Flow intégrée, tri, chaînes écartées…). Une analyse plus ancienne est refaite
# dès que la box est libre, sans attendre le lendemain.
SCAN_FORMAT = 2


def scan_outdated():
    """True si la dernière analyse a été faite avec des règles plus anciennes que celles-ci."""
    _, report_path = _paths()
    try:
        with open(report_path, 'r', encoding='utf-8') as handle:
            made = json.load(handle).get('format', 1)
    except (IOError, OSError, ValueError):
        return False                  # jamais analysé : l'analyse automatique s'en charge déjà
    try:
        return int(made) < SCAN_FORMAT
    except (TypeError, ValueError):
        return True


def last_scan_age():
    _, report_path = _paths()
    try:
        with open(report_path, 'r', encoding='utf-8') as handle:
            return time.time() - json.load(handle).get('time', 0)
    except (IOError, OSError, ValueError):
        return None


# --- Analyse reprise après une coupure ----------------------------------------------------------
# L'avancement est noté sur la box pendant l'analyse. Si Kodi s'arrête (télé éteinte, box en
# veille, Quitter), le service la relance au démarrage suivant et ne refait que ce qui manque.

CHECKPOINT_MAX_AGE = 2 * 86400        # au-delà, les chaînes ont pu changer : on repart de zéro
CHECKPOINT_EVERY = 20                 # secondes entre deux sauvegardes de l'avancement
MAX_RESUMES = 10                      # une analyse qui ne finit jamais n'est pas relancée sans fin


def _checkpoint_path():
    return kodi.profile_path('iptv', 'scan_progress.json')


def load_checkpoint(path=None, now=None):
    try:
        with open(path or _checkpoint_path(), 'r', encoding='utf-8') as handle:
            data = json.load(handle)
    except (IOError, OSError, ValueError):
        return {}
    if not isinstance(data, dict) or not isinstance(data.get('probes'), dict):
        return {}
    if (now or time.time()) - data.get('updated', 0) > CHECKPOINT_MAX_AGE:
        return {}
    return data


def save_checkpoint(channels, sources, pending=True, resumes=0, path=None, now=None):
    from .store import _write
    probes = {c['url']: c['probe'] for c in channels if 'probe' in c and c.get('url')}
    _write(path or _checkpoint_path(), {
        'version': 1, 'updated': int(now or time.time()), 'pending': bool(pending), 'resumes': resumes,
        'sources': [url for _, url in sources], 'probes': probes})
    return len(probes)


def clear_checkpoint(path=None):
    try:
        os.remove(path or _checkpoint_path())
    except OSError:
        pass


def scan_pending():
    """Une analyse a été coupée avant la fin : elle doit reprendre."""
    data = load_checkpoint()
    return bool(data.get('pending')) and data.get('resumes', 0) < MAX_RESUMES and bool(configured_sources())


def restore_probes(channels, data):
    """Remet les résultats déjà obtenus : seules les chaînes pas encore testées le seront."""
    probes = data.get('probes') or {}
    restored = 0
    for channel in channels:
        probe = probes.get(channel.get('url'))
        if isinstance(probe, dict):
            channel['probe'] = probe
            restored += 1
    return restored


# Serveurs toujours en ligne (stall.REFERENCE_HOSTS) : si le serveur d'une liste ne répond plus
# mais qu'eux répondent, c'est ce serveur qui est en panne, pas la connexion de la box. L'analyse
# continue alors au lieu d'attendre indéfiniment un retour qui ne viendra peut-être pas.
from .stall import REFERENCE_HOSTS  # noqa: E402


def network_check(sources, timeout=5, reference=REFERENCE_HOSTS):
    """Fonction qui dit si la box est encore connectée à Internet (sans rien télécharger) :
    d'abord les serveurs des listes TV, puis des serveurs de référence."""
    hosts = []
    for _, url in sources:
        try:
            parts = urlparse(url)
        except ValueError:
            continue
        if parts.scheme in ('http', 'https') and parts.hostname:
            target = (parts.hostname, parts.port or (443 if parts.scheme == 'https' else 80))
            if target not in hosts:
                hosts.append(target)
    cache = {'at': 0.0, 'ok': True}

    def online():
        if not hosts:
            return True                     # listes sur la box : rien à vérifier
        if time.time() - cache['at'] < 8:
            return cache['ok']
        ok = False
        for host, port in hosts[:3] + list(reference):
            try:
                socket.create_connection((host, port), timeout).close()
                ok = True
                break
            except (OSError, socket.error):
                continue
        cache.update(at=time.time(), ok=ok)
        return ok
    return online


class ScanScreen(object):
    """Barre de l'analyse des chaînes. Au premier plan, Retour propose de continuer en
    arrière-plan (petite barre en bas à droite) au lieu d'attendre devant l'écran."""

    def __init__(self, background):
        self.monitor = xbmc.Monitor()
        self.background = background
        self.stop = False
        self.pct, self.text = 0, T(32603)
        if background:
            self._open_background()
        else:
            self.dialog = xbmcgui.DialogProgress()
            self.dialog.create(kodi.NAME, T(32603))

    def _open_background(self):
        self.dialog = xbmcgui.DialogProgressBG()
        self.dialog.create(kodi.NAME, T(32602))
        kodi.set_activity(T(32602))

    def set(self, pct, text):            # depuis n'importe quel fil
        self.pct, self.text = pct, text

    def poll(self):
        """Fil principal seulement : affiche l'avancement et traite Retour."""
        if self.monitor.abortRequested():
            self.stop = True
        if self.stop:
            return True
        if not self.background and self.dialog.iscanceled():
            self.dialog.close()
            try:
                go_on = xbmcgui.Dialog().yesno(kodi.NAME, T(32972), nolabel=T(32973), yeslabel=T(32974),
                                               defaultbutton=xbmcgui.DLG_YESNO_YES_BTN)
            except (TypeError, AttributeError):
                go_on = xbmcgui.Dialog().yesno(kodi.NAME, T(32972), nolabel=T(32973), yeslabel=T(32974))
            if not go_on:
                self.stop = True
                return True
            self.background = True
            self._open_background()
            kodi.log('Analyse TV : continue en arrière-plan')
        kodi.HOME.setProperty(SCAN_TEXT, '%s  ·  %d %%' % (self.text, self.pct))   # page TV vide
        if self.background:
            self.dialog.update(self.pct, kodi.NAME, self.text)
            kodi.set_activity('%s  %d %%' % (T(32602), self.pct))
        else:
            self.dialog.update(self.pct, '%s[CR][COLOR FF6B7289]%s[/COLOR]' % (self.text, T(32975)))
        return False

    def wait(self, thread, hook=None):
        while thread.is_alive():
            self.poll()
            kodi.HOME.setProperty(SCAN_BEAT, str(time.time()))
            if hook:
                hook()
            self.monitor.waitForAbort(0.3)

    def close(self):
        kodi.HOME.clearProperty(SCAN_TEXT)
        try:
            self.dialog.close()
        finally:
            kodi.set_activity('')


SCAN_BEAT = 'raketa.tvscan.beat'      # signe de vie de l'analyse en cours (une seule à la fois)
SCAN_TEXT = 'raketa.tvscan.text'      # où en est l'analyse, montré sur la page TV encore vide
EARLY_MIN = 150                         # premières chaînes publiées après au moins ce nombre de tests


def _scan_running():
    try:
        return time.time() - float(kodi.HOME.getProperty(SCAN_BEAT) or 0) < 30
    except ValueError:
        return False


def _tv_playing():
    return xbmc.getCondVisibility('Player.HasVideo + VideoPlayer.Content(livetv)')


def iptv_scan(background=False, interactive=False):
    """background : l'analyse tourne sans bloquer l'écran (petite barre en bas, Kodi utilisable).
    interactive : demandée par l'utilisateur (messages s'il n'y a rien à analyser ou si une analyse
    tourne déjà)."""
    if _scan_running():
        # Deux analyses en même temps doublent la charge de la box : la seconde ne démarre pas.
        if not background or interactive:
            kodi.notify(T(32457))
        return False
    kodi.HOME.setProperty(SCAN_BEAT, str(time.time()))
    done = threading.Event()

    def heartbeat():
        # Signe de vie aussi pendant les longues attentes (guide TV, chaîne regardée) : sinon une
        # deuxième analyse croirait la première finie et démarrerait en même temps.
        while not done.wait(10):
            kodi.HOME.setProperty(SCAN_BEAT, str(time.time()))
    beat = threading.Thread(target=heartbeat)
    beat.daemon = True
    beat.start()
    try:
        return _iptv_scan(background, interactive)
    finally:
        done.set()
        kodi.HOME.clearProperty(SCAN_BEAT)
        kodi.HOME.clearProperty(SCAN_TEXT)


def _iptv_scan(background=False, interactive=False):
    sources = configured_sources()
    if not sources:
        if (not background or interactive) and xbmcgui.Dialog().yesno(
                kodi.NAME, T(32601)):
            iptv_pick()
        return False
    try:
        tv_gate()                     # pas de TV bloquée « starting up » pendant toute l'analyse
    except Exception as error:
        kodi.log('IPTV Simple : %s' % error, xbmc.LOGWARNING)
    resume = load_checkpoint()
    resumes = resume.get('resumes', 0) + 1 if resume.get('pending') else 0
    if not resume.get('pending') or resumes > MAX_RESUMES:
        resume = {}                    # analyse demandée à neuf : tout est retesté
        resumes = 0
    if background and interactive and not resume:
        kodi.notify(T(33159), ms=6000)
    screen = ScanScreen(background)
    channels, errors, guides, covered = [], [], [], []
    retest = kodi.setting_bool('iptv_retest_ready', False)
    github = raketa_covered() if raketa_source() and not retest else set()
    for index, (name, url) in enumerate(sources):
        screen.set(int(5 * index / len(sources)), T(32604) % name)
        kodi.HOME.setProperty(SCAN_BEAT, str(time.time()))
        if screen.poll():
            break
        if index and url in github:
            # Même adresse que l'une des listes vérifiées cette nuit par GitHub : ses chaînes qui
            # marchent sont déjà dans la liste Raketa Flow, inutile de tout retester sur la box.
            covered.append(name)
            kodi.log('Analyse TV : « %s » déjà vérifiée par GitHub, non retestée' % name)
            continue
        try:
            text = iptv.load_playlist(url, timeout=25)
            guides += [g for g in iptvorg.header_epg(text) if g not in guides]
            found = iptv.parse_m3u(text, name)
            if not retest:
                for channel in found:            # liste Raketa Flow : déjà testée par GitHub
                    checked = iptv.checked_probe(channel)
                    if checked:
                        channel['probe'] = checked
            channels.extend(found)
        except Exception as error:
            errors.append('%s : %s' % (name, str(error)[:80]))
    seen, unique = set(), []
    for channel in channels:
        if channel['url'] not in seen:
            seen.add(channel['url'])
            unique.append(channel)
    # Liste mondiale (11 000 chaînes) : Madagascar et les pays voisins d'abord, et un plafond.
    favourites = [c for c in (kodi.setting('iptv_favourite') or 'mg').replace(';', ',').split(',') if c.strip()]
    lang = 'fr' if (xbmc.getLanguage(xbmc.ISO_639_1) or 'fr') == 'fr' else 'en'
    limit = max(100, kodi.setting_int('iptv_max_test', 1200))
    if _light():
        limit = min(limit, 800)
    try:
        from . import tvfav
        starred = tvfav.favourites().names()
    except Exception:
        starred = []
    # Les chaînes déjà testées par GitHub ne coûtent rien : le plafond de tests ne s'applique
    # qu'aux autres. Un second plafond, plus large, garde une TV légère sur une petite box.
    unique, skipped = plan_tests(unique, favourites, lang, limit, ready_cap(), starred)
    total = len(unique)
    done_count = [0]
    restored = restore_probes(unique, resume) if resume else 0
    if restored:
        kodi.log('Analyse TV : reprise, %d chaînes déjà testées sur %d' % (restored, total))
        kodi.notify(T(33160) % restored, ms=5000)
    save_checkpoint(unique, sources, pending=True, resumes=resumes)   # une coupure dès maintenant reprendra
    saved = {'at': time.time(), 'clock': time.time(), 'offline': False}

    def progress(done, count):
        done_count[0] = done
        if not saved['offline']:
            screen.set(5 + int(90 * done / max(1, count)), T(32605) % (done, count))

    def offline_changed(is_offline):
        saved['offline'] = is_offline
        kodi.log('Analyse TV : connexion %s' % ('perdue, en attente' if is_offline else 'revenue, reprise'))
        if is_offline:
            screen.set(screen.pct, T(33161))

    def keep_progress():
        """Fil principal, toutes les 0,3 s : premières chaînes, sauvegarde de l'avancement, veille."""
        now = time.time()
        if now - saved['clock'] > 60:
            kodi.log('Analyse TV : la box sortait de veille (%d s), les tests en cours sont refaits'
                     % int(now - saved['clock']))
        saved['clock'] = now
        first_channels()
        if now - saved['at'] >= CHECKPOINT_EVERY:
            saved['at'] = now
            try:
                save_checkpoint(unique, sources, pending=True, resumes=resumes)
            except Exception as error:
                kodi.log('Analyse TV : avancement non sauvegardé (%s)' % error, xbmc.LOGWARNING)

    m3u_path, report_path = _paths()
    min_height = MIN_HEIGHTS[min(3, max(0, kodi.setting_int('iptv_min_quality', 0)))]
    early = {'done': not total, 'at': min(total, max(EARLY_MIN, sum(
        1 for c in unique if iptvorg.country_of(c) in [f.strip().lower() for f in favourites])))}

    def first_channels():
        """La TV n'a encore aucune chaîne : les premières qui marchent sont publiées tout de suite,
        sans attendre la fin de l'analyse."""
        if early['done'] or done_count[0] < early['at']:
            return
        early['done'] = True
        if (_read_text(m3u_path) or '').strip() or _tv_playing():
            return
        found = iptv.select([c for c in unique if 'probe' in c], min_height=min_height,
                            keep_unknown=kodi.setting_bool('iptv_keep_unknown', True),
                            dedupe=kodi.setting_bool('iptv_dedupe', True))
        if not found:
            early['done'] = done_count[0] >= total
            early['at'] = done_count[0] + EARLY_MIN
            return
        iptv.write_m3u(arrange(found), tvtools.all_path(), '')
        tvtools.publish()             # sans les chaînes masquées ni les pays décochés
        configure_pvr(m3u_path, '')
        kodi.notify(T(32456) % len(found), ms=5000)
        kodi.log('Analyse TV : %d premières chaînes publiées' % len(found))

    workers = max(1, kodi.setting_int('iptv_workers', 6))
    if background or _light():
        workers = min(workers, 3)        # en arrière-plan ou sur une petite box : la navigation d'abord
    worker = threading.Thread(target=iptv.probe_all, args=(unique,), kwargs=dict(
        timeout=max(3, kodi.setting_int('iptv_timeout', 8)), workers=workers, progress=progress,
        should_stop=lambda: screen.stop,
        # une vidéo démarre pendant l'analyse en arrière-plan : on lui laisse tout le débit ;
        # mémoire de la box presque pleine : on attend (sinon Android ferme Kodi)
        should_pause=lambda: (screen.background and xbmc.Player().isPlaying()) or _memory_tight(),
        online=network_check(sources), offline_changed=offline_changed))
    worker.daemon = True
    if not screen.stop:
        worker.start()
        screen.wait(worker, keep_progress)
    stopped = screen.stop
    background = screen.background
    if stopped and (background or screen.monitor.abortRequested()):
        # Kodi s'arrête pendant l'analyse en arrière-plan : on garde la liste d'avant plutôt
        # qu'une liste à moitié testée, et l'analyse reprendra là où elle en est au prochain démarrage.
        tested = save_checkpoint(unique, sources, pending=True, resumes=resumes)
        kodi.log('Analyse TV : interrompue (%d/%d testées), reprise au prochain démarrage' % (tested, total))
        screen.close()
        return False
    if stopped:
        clear_checkpoint()        # arrêtée par l'utilisateur : rien à reprendre
    kept = iptv.select([c for c in unique if 'probe' in c], min_height=min_height,
                       keep_unknown=kodi.setting_bool('iptv_keep_unknown', True),
                       dedupe=kodi.setting_bool('iptv_dedupe', True))
    if stopped and not background:
        screen.close()
        if not xbmcgui.Dialog().yesno(kodi.NAME, T(32606) % (sum(1 for c in unique if 'probe' in c), total)):
            return False
    if not kept:
        clear_checkpoint()
        screen.close()
        tv_gate()
        if background:
            kodi.notify(T(32607) % (errors[0] if errors else ''), ms=6000)
        else:
            xbmcgui.Dialog().ok(kodi.NAME, T(32607) % '[CR]'.join(errors[:5]))
        return False

    kept = arrange(kept)
    epg = kodi.setting('iptv_epg').strip() or (guides[0] if guides else '')
    before = _read_text(m3u_path)
    iptv.write_m3u(kept, tvtools.all_path(), epg)     # toutes les chaînes qui marchent
    tvtools.publish()                                   # la TV : sans les chaînes masquées ni les pays décochés
    screen.set(97, T(32976))
    screen.poll()
    try:
        guide = prepare_guide(epg, _read_text(m3u_path),
                              should_stop=lambda: xbmc.Monitor().abortRequested())
    except InterruptedError:
        guide = _guide_path() if os.path.exists(_guide_path()) else epg
    screen.close()
    stats = iptv.summary(unique, kept)
    stats['skipped'] = len(skipped)
    report = {
        'time': int(time.time()), 'format': SCAN_FORMAT, 'stats': stats, 'errors': errors, 'epg': epg, 'guides': guides,
        'guide_local': guide if guide != epg else '',
        'groups': _group_counts(kept),
        'sources': [{'name': n, 'url': u} for n, u in sources],
        'covered': covered,
        'failed': [{'name': c['name'], 'source': c['source'], 'error': c['probe'].get('error', '')}
                   for c in unique if 'probe' in c and not c['probe'].get('ok')][:300],
    }
    from .store import _write
    _write(report_path, report)
    clear_checkpoint()            # tout est écrit : plus rien à reprendre (une coupure avant reprend ici)
    if _read_text(m3u_path) != before or not _pvr_uses(m3u_path, guide):
        # La TV redémarre pour relire la liste : jamais au milieu d'une chaîne.
        monitor = xbmc.Monitor()
        while _tv_playing() and not monitor.abortRequested():
            monitor.waitForAbort(5)
        configure_pvr(m3u_path, guide)
    else:
        kodi.log('Analyse TV : mêmes chaînes qu\'avant, la TV ne redémarre pas')
    quality = ', '.join('%d %s' % (n, q) for q, n in sorted(stats['by_quality'].items()))
    kodi.notify(T(32608) % (stats['kept'], stats['total'], quality), ms=6000)
    return True


_TIGHT = {'since': 0}


def _memory_tight(clock=time.time):
    from . import crashwatch
    if crashwatch.memory_low():
        if not _TIGHT['since']:
            _TIGHT['since'] = clock()
            kodi.log('Analyse TV : mémoire presque pleine (%d Mo libres), en attente' % crashwatch.free_mb())
        return True
    if _TIGHT['since']:
        kodi.log('Analyse TV : mémoire revenue après %d s, reprise' % int(clock() - _TIGHT['since']))
        _TIGHT['since'] = 0
    return False


def _light():
    try:
        from . import perf
        return perf.light_mode()
    except Exception:
        return False


def _read_text(path):
    try:
        with open(path, encoding='utf-8', errors='replace') as handle:
            return handle.read()
    except (IOError, OSError):
        return None


def _pvr_uses(m3u_path, guide=''):
    """IPTV Simple lit-il déjà cette liste et ce guide (instance « Raketa TV » active) ?"""
    if not kodi.has_addon(PVR_ID) or not xbmc.getCondVisibility('System.AddonIsEnabled(%s)' % PVR_ID):
        return False
    folder = xbmcvfs.translatePath('special://profile/addon_data/%s/' % PVR_ID)
    for path in _instance_files(folder).values():
        text = _read_text(path) or ''
        if '>%s<' % INSTANCE_NAME in text and m3u_path in text and (not guide or _escape(guide) in text):
            return True
    return False


def _enabled_line(text):
    found = re.search(r'<setting id="kodi_addon_instance_enabled"[^>]*(/>|>[^<]*</setting>)', text or '')
    return found.group(0) if found else ''


def _escape(value):
    return (value or '').replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')


def _guide_path():
    return kodi.profile_path('iptv', 'guide.xml')


def prepare_guide(epg, m3u_text, should_stop=None):
    """Guide allégé (chaînes gardées, 3 jours) dans un petit fichier local : la TV démarre vite.
    Renvoie son chemin, ou l'adresse d'origine si le guide est illisible.
    should_stop : une vidéo démarre ou Kodi s'arrête -> on garde le guide d'avant (InterruptedError)."""
    if not epg:
        return ''
    from . import epgslim
    ids, names = epgslim.channel_keys(m3u_text)
    kodi.set_activity(T(32976))
    started = time.time()
    try:
        stream = epgslim.open_source(epg, timeout=60)
        try:
            count, programmes = epgslim.slim(stream, ids, names, _guide_path(), days=3,
                                             rename=epgslim.channel_map(m3u_text), should_stop=should_stop)
        finally:
            stream.close()
    except InterruptedError:
        kodi.log('Guide TV allégé : interrompu (vidéo ou arrêt), nouvel essai plus tard')
        raise
    except Exception as error:
        kodi.log('Guide TV allégé impossible (%s) : %s' % (epg, error), xbmc.LOGWARNING)
        return epg
    finally:
        kodi.set_activity('')
    kodi.log('Guide TV allégé : %d chaînes, %d programmes en %.0f s' % (count, programmes, time.time() - started))
    return _guide_path() if count else epg


def refresh_guide_if_due(max_age=20 * 3600, should_stop=None):
    """Service : le guide allégé est refait chaque jour (sans retester les chaînes), jamais pendant
    une vidéo (should_stop -> InterruptedError). IPTV Simple le relit au démarrage suivant de la TV."""
    m3u_path, report_path = _paths()
    try:
        with open(report_path, 'r', encoding='utf-8') as handle:
            report = json.load(handle)
    except (IOError, OSError, ValueError):
        return False
    if not report.get('guide_local') or not report.get('epg') or not os.path.exists(m3u_path):
        return False
    try:
        if time.time() - os.path.getmtime(_guide_path()) < max_age:
            return False
    except OSError:
        pass
    return prepare_guide(report['epg'], _read_text(m3u_path), should_stop=should_stop) == _guide_path()


def iptv_report():
    _, report_path = _paths()
    try:
        with open(report_path, 'r', encoding='utf-8') as handle:
            report = json.load(handle)
    except (IOError, OSError, ValueError):
        xbmcgui.Dialog().ok(kodi.NAME, T(32609))
        return
    stats = report['stats']
    lines = [
        T(32610) % time.strftime('%d/%m/%Y %H:%M', time.localtime(report['time'])),
        T(32611) % stats['total'],
        T(32612) % stats['working'],
        T(32613) % stats['kept'],
        T(32614) % ', '.join('%s %d' % (q, n) for q, n in sorted(stats['by_quality'].items())),
        T(32615) % (report.get('epg') or T(32616)),
    ]
    if report.get('groups'):
        lines += ['', T(32617)] + ['  • %s : %d' % (g, n) for g, n in report['groups']]
    lines += ['', T(32618)] + ['  • %s' % s['name'] for s in report.get('sources', [])]
    if report.get('errors'):
        lines += ['', T(32619)] + ['  • %s' % e for e in report['errors']]
    if report.get('failed'):
        lines += ['', T(32620)]
        lines += ['  • %s (%s) : %s' % (f['name'], f['source'], f['error'] or T(32621))
                  for f in report['failed']]
    xbmcgui.Dialog().textviewer(T(32622), '\n'.join(lines))


def _group_counts(channels):
    counts, order = {}, []
    for channel in channels:
        group = channel.get('group') or ''
        if group not in counts:
            order.append(group)
            counts[group] = 0
        counts[group] += 1
    return [(g, counts[g]) for g in order]


def arrange(channels):
    """Bouquet rangé : pays favoris en tête (Madagascar), puis catégories, pays ou listes."""
    mode = ORGANIZE[min(2, max(0, kodi.setting_int('iptv_organize', 0)))]
    favourites = [c for c in kodi.setting('iptv_favourite', 'mg').replace(';', ',').split(',') if c.strip()]
    lang = 'fr' if xbmc.getLanguage(xbmc.ISO_639_1) == 'fr' else 'en'
    return iptvorg.organize(channels, mode, favourites, lang)


def iptv_pick():
    """Ajoute des listes publiques iptv-org (pays, langue, catégorie, région) dans les cases libres."""
    kinds = [('raketa', T(33182)), ('countries', T(32623)), ('languages', T(32624)), ('categories', T(32625)),
             ('regions', T(32626))]
    dialog = xbmcgui.Dialog()
    kind = dialog.select(T(32627), [label for _, label in kinds])
    if kind < 0:
        return
    kind = kinds[kind][0]
    if kind == 'raketa':
        return pick_raketa_list(dialog)
    options = iptvorg.choices(kind)
    picked = dialog.multiselect(T(32628), [label for _, label in options])
    if not picked:
        return
    free = [slot for slot in range(1, SLOTS + 1) if not kodi.setting('iptv_url%d' % slot).strip()]
    added = []
    for index in picked:
        code, label = options[index]
        address = iptvorg.url(kind, code)
        if any(kodi.setting('iptv_url%d' % s).strip() == address for s in range(1, SLOTS + 1)):
            continue
        if not free:
            dialog.ok(kodi.NAME, T(32629))
            break
        slot = free.pop(0)
        kodi.set_setting('iptv_name%d' % slot, 'iptv-org · %s' % label)
        kodi.set_setting('iptv_url%d' % slot, address)
        kodi.set_setting('iptv_on%d' % slot, 'true')
        added.append(label)
    if added and dialog.yesno(kodi.NAME, T(32630) % ', '.join(added)):
        iptv_scan(background=True, interactive=True)     # la sélection faite, tout se fait en arrière-plan


# Liste refaite chaque nuit par GitHub (tools/iptv_clean.py) : chaînes gratuites qui marchent,
# sans chaîne payante, Madagascar en tête. Ses chaînes sont publiées sans être retestées.
RAKETA_LISTS = (('raketa-clean.m3u', 33183), ('raketa-mg.m3u', 33184))
RAKETA_LIST_BASE = 'https://raw.githubusercontent.com/vagnondily/raptd/iptv-list/'


RAKETA_REPORT = RAKETA_LIST_BASE + 'report.json'
READY_CAP = (2000, 6000)              # chaînes déjà vérifiées gardées : petite box, box rapide


def raketa_source():
    """(nom, adresse) de la liste Raketa Flow choisie dans Réglages > TV, None si désactivée."""
    choice = kodi.setting_int('iptv_raketa', 0)
    if choice not in (0, 1):
        return None
    filename, label_id = RAKETA_LISTS[choice]
    return ('%s · %s' % (T(33185), T(label_id)), RAKETA_LIST_BASE + filename)


def raketa_covered(timeout=15):
    """Adresses des listes que GitHub a lues et testées cette nuit (rapport de la liste Raketa Flow)."""
    try:
        report = json.loads(iptv.load_playlist(RAKETA_REPORT, timeout=timeout))
    except Exception as error:
        kodi.log('Rapport de la liste Raketa Flow illisible : %s' % error, xbmc.LOGWARNING)
        return set()
    return set((s.get('url') or '').strip() for s in report.get('sources') or []
               if s.get('channels') and not s.get('error') and s.get('read_from') == 'url')


def plan_tests(channels, favourites, lang, limit, cap, starred=()):
    """(chaînes gardées, laissées de côté). Les chaînes déjà testées par GitHub passent hors du
    plafond de tests (elles ne coûtent rien) mais sous un plafond plus large, pour une TV légère."""
    ready, over = iptvorg.test_order([c for c in channels if 'probe' in c], favourites, lang, cap,
                                     favourite_names=starred)
    pending, skipped = iptvorg.test_order([c for c in channels if 'probe' not in c], favourites, lang,
                                          limit, favourite_names=starred)
    if skipped or over:
        kodi.log('Analyse TV : %d chaînes déjà vérifiées par GitHub, %d à tester (pays favoris et voisins '
                 'd\'abord), %d laissées de côté' % (len(ready), len(pending), len(skipped) + len(over)))
    return ready + pending, skipped + over


def ready_cap():
    return READY_CAP[0] if _light() else READY_CAP[1]


def add_raketa_list(which=0):
    """Active la liste Raketa Flow (0 : toutes les chaînes gratuites, 1 : Madagascar seulement).
    Elle ne prend aucune des 6 cases. Renvoie son libellé."""
    kodi.set_setting('iptv_raketa', str(which))
    return raketa_source()[0]


def pick_raketa_list(dialog=None):
    dialog = dialog or xbmcgui.Dialog()
    which = dialog.select(T(33182), [T(label_id) for _, label_id in RAKETA_LISTS])
    if which < 0:
        return
    added = add_raketa_list(which)
    if dialog.yesno(kodi.NAME, T(32630) % added):
        iptv_scan(background=True, interactive=True)


def iptv_apply():
    m3u_path, _ = _paths()
    if os.path.exists(m3u_path):
        epg = kodi.setting('iptv_epg').strip()
        configure_pvr(m3u_path, prepare_guide(epg, _read_text(m3u_path)) if epg else '')
        kodi.notify(T(32631))
    else:
        iptv_scan(background=True, interactive=True)


def _instance_files(folder):
    files = {}
    if os.path.isdir(folder):
        for name in os.listdir(folder):
            match = re.match(r'instance-settings-(\d+)\.xml$', name)
            if match:
                files[int(match.group(1))] = os.path.join(folder, name)
    return files


def has_channels(m3u_path=None):
    """La liste de Raketa Flow a-t-elle au moins une chaîne ?"""
    return '#EXTINF' in (_read_text(m3u_path or _paths()[0]) or '')


def tv_gate():
    """IPTV Simple allumé sans liste prête laisse la TV de Kodi bloquée sur « PVR manager is
    starting up » (elle réessaie chaque seconde, sans fin), ce qui alourdit la box pendant
    toute l'analyse des chaînes. On l'éteint donc tant qu'aucune chaîne n'est prête ; il est
    rallumé (configure_pvr) dès que les premières le sont. Jamais quand l'utilisateur a sa
    propre liste dans IPTV Simple. Renvoie True si l'add-on a été éteint.
    Des chaînes sont prêtes mais IPTV Simple ne les lit pas (instance perdue, add-on éteint) :
    la TV est réparée."""
    if has_channels():
        m3u_path, report_path = _paths()
        if kodi.has_addon(PVR_ID) and not _pvr_uses(m3u_path) and not _tv_playing():
            try:
                with open(report_path, encoding='utf-8') as handle:
                    report = json.load(handle)
            except (IOError, OSError, ValueError):
                report = {}
            kodi.log('IPTV Simple ne lisait pas la liste de Raketa Flow : TV réparée')
            configure_pvr(m3u_path, report.get('guide_local') or report.get('epg') or '')
        return False
    if pvr_has_own_list():
        return False
    if xbmc.getCondVisibility('PVR.HasTVChannels') or not kodi.has_addon(PVR_ID):
        return False
    if not kodi.addon_enabled(PVR_ID):
        return False
    kodi.jsonrpc('Addons.SetAddonEnabled', {'addonid': PVR_ID, 'enabled': False})
    kodi.log('IPTV Simple éteint : pas encore de chaîne prête (la TV démarrera avec les premières)')
    return True


TV_WINDOWS = ('TVChannels', 'TVGuide')


def tv_wait(window='TVChannels', wait=20):
    """Menu TV ou Guide alors qu'IPTV Simple est éteint (aucune chaîne prête) : on dit où on en
    est au lieu du message de Kodi « Aucune extension enregistreur vidéo activée »."""
    window = window if window in TV_WINDOWS else TV_WINDOWS[0]
    if _scan_running():
        xbmcgui.Dialog().ok(kodi.NAME, T(33180) % (kodi.HOME.getProperty(SCAN_TEXT) or T(32602)))
        return 'scanning'
    if has_channels():
        tv_gate()                        # liste prête : IPTV Simple est réglé et rallumé
        kodi.notify(T(33181), ms=4000)
        monitor = xbmc.Monitor()
        for _ in range(wait * 2):
            if xbmc.getCondVisibility('PVR.HasTVChannels') or monitor.waitForAbort(0.5):
                break
        xbmc.executebuiltin('ActivateWindow(%s)' % window)
        return 'opened'
    iptv_scan(background=True, interactive=True)    # pas de liste : en ajouter ; sinon analyser
    return 'scan'


def pvr_has_own_list():
    """IPTV Simple réglé par l'utilisateur hors de Raketa Flow (liste de son fournisseur)."""
    folder = xbmcvfs.translatePath('special://profile/addon_data/%s/' % PVR_ID)
    paths = list(_instance_files(folder).values()) + [os.path.join(folder, 'settings.xml')]
    return iptv.own_list_in((_read_text(p) or '' for p in paths), INSTANCE_NAME)


def configure_pvr(m3u_path, epg_url):
    """Crée (ou met à jour) une instance « Raketa TV » d'IPTV Simple qui lit la liste filtrée."""
    if not kodi.has_addon(PVR_ID):
        xbmc.executebuiltin('InstallAddon(%s)' % PVR_ID, True)
        if not kodi.has_addon(PVR_ID):
            kodi.notify(T(32632), ms=6000)
            return False
    folder = xbmcvfs.translatePath('special://profile/addon_data/%s/' % PVR_ID)
    if not os.path.isdir(folder):
        os.makedirs(folder, exist_ok=True)
    files = _instance_files(folder)
    texts = {number: _read_text(path) or '' for number, path in files.items()}
    target = next((files[n] for n in sorted(files) if '>%s<' % INSTANCE_NAME in texts[n]), None)
    if not target:
        # Instance vide créée par Kodi (aucune liste) : on la reprend au lieu d'en ajouter une.
        target = next((files[n] for n in sorted(files) if not iptv.instance_has_list(texts[n])), None)
    if not target:
        target = os.path.join(folder, 'instance-settings-%d.xml' % ((max(files) + 1) if files else 1))
    for number, path in files.items():
        # Une autre instance sans liste ne peut que faire échouer le démarrage de la TV : éteinte.
        text = texts[number]
        if path != target and not iptv.instance_has_list(text) and '>false<' not in _enabled_line(text):
            iptv.write_text(path, iptv.disable_instance(text))
            kodi.log('IPTV Simple : instance vide %d éteinte' % number)
    values = [
        ('kodi_addon_instance_name', INSTANCE_NAME), ('kodi_addon_instance_enabled', 'true'),
        ('m3uPathType', '0'), ('m3uPath', m3u_path), ('m3uCache', 'false'),
        ('startNum', '1'), ('numberByOrder', 'false'),
    ]
    epg_url = (epg_url or '').strip()
    if epg_url and not epg_url.lower().startswith(('http://', 'https://')):
        # Guide XMLTV sur une clé USB ou dans la mémoire de la box : chemin local
        values += [('epgPathType', '0'), ('epgPath', epg_url), ('epgUrl', ''), ('epgCache', 'true')]
    else:
        values += [('epgPathType', '1'), ('epgUrl', epg_url), ('epgPath', ''), ('epgCache', 'true')]
    values.append(('logoFromEpg', '1'))
    body = ['<settings version="2">']
    for key, value in values:
        value = (value or '').replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')
        body.append('    <setting id="%s">%s</setting>' % (key, value) if value else '    <setting id="%s" />' % key)
    body.append('</settings>')
    with open(target, 'w', encoding='utf-8') as handle:
        handle.write('\n'.join(body) + '\n')
    # Redémarrer l'add-on pour qu'il relise ses instances (un seul démarrage s'il était éteint).
    if kodi.addon_enabled(PVR_ID):
        kodi.jsonrpc('Addons.SetAddonEnabled', {'addonid': PVR_ID, 'enabled': False})
        xbmc.sleep(1500)
    kodi.jsonrpc('Addons.SetAddonEnabled', {'addonid': PVR_ID, 'enabled': True})
    kodi.log('IPTV Simple configuré : %s' % target)
    return True
