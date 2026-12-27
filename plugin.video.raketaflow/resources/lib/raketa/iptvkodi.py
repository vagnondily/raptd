# -*- coding: utf-8 -*-
"""TV en direct dans Kodi : analyse des 6 listes, liste filtrée, réglage d'IPTV Simple."""
import datetime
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

iptv.stopping = kodi.stopping        # un essai de chaîne en cours s'arrête quand Kodi se ferme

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
SCAN_FORMAT = 3                       # 3 : chaînes de tes listes gardées à part (mise à jour rapide)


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


# Analyse qui n'a trouvé aucune chaîne (abonnement fini, serveur fermé) : sans date notée, elle
# recommençait toutes les heures. Notée à part : report.json reste celui de la dernière bonne analyse.
FAILED_WAIT = 6 * 3600                # une panne passagère est ainsi réparée dans la journée


def _failed_path():
    return kodi.profile_path('iptv', 'scan_failed.json')


def note_failed_scan(sources, now=None):
    from .store import _write
    _write(_failed_path(), {'time': int(now or time.time()), 'sources': sorted(set(url for _, url in sources))})


def clear_failed_scan():
    try:
        os.remove(_failed_path())
    except OSError:
        pass


def failed_lately(now=None):
    """True si ces mêmes listes n'ont donné aucune chaîne il y a moins de 6 h : l'analyse automatique
    attend (celle que l'utilisateur demande part toujours)."""
    try:
        with open(_failed_path(), encoding='utf-8') as handle:
            data = json.load(handle)
        age = (now or time.time()) - float(data['time'])
        lists = set(data['sources'])
    except (IOError, OSError, ValueError, TypeError, KeyError):
        return False
    return 0 <= age < FAILED_WAIT and lists == set(url for _, url in configured_sources())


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
        self.monitor = kodi.monitor()
        self.background = background
        self.stop = self.closed = False
        self.pct, self.text = 0, T(32603)
        if background:
            self._open_background()
        else:
            self.dialog = xbmcgui.DialogProgress()
            self.dialog.create(kodi.NAME, T(32603))

    def _open_background(self):
        self.dialog = kodi.Bar(kodi.NAME, T(32602))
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
            if self.monitor.abortRequested():
                # Kodi s'arrête : les tests finissent leur chaîne en cours (2 s au plus ici), sans
                # boucle folle (waitForAbort ne patiente plus) ni dépassement des 5 s de Kodi.
                self.stop = True
                thread.join(2)
                return
            self.poll()
            kodi.HOME.setProperty(SCAN_BEAT, str(time.time()))
            if hook:
                hook()
            self.monitor.waitForAbort(0.3)

    def close(self):
        """Une seule fois : la deuxième effacerait le texte d'une autre tâche de fond."""
        if self.closed:
            return
        self.closed = True
        kodi.HOME.clearProperty(SCAN_TEXT)
        try:
            self.dialog.close()
        finally:
            kodi.set_activity('')


SCAN_BEAT = 'raketa.tvscan.beat'      # signe de vie de l'analyse en cours (une seule à la fois)
SCAN_ERRORS = 'raketa.tvscan.errors'  # listes toutes illisibles à la dernière analyse, et pourquoi
SCAN_TEXT = 'raketa.tvscan.text'      # où en est l'analyse, montré sur la page TV encore vide
EARLY_MIN = 150                         # premières chaînes publiées après au moins ce nombre de tests


def _nap(seconds, stop):
    """Pause des tests (réseau coupé, mémoire pleine) qui s'arrête dès que l'analyse s'arrête."""
    end = time.time() + seconds
    while not stop() and time.time() < end:
        time.sleep(min(0.5, max(0.0, end - time.time())))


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
    if not configured_sources():
        # Avant le signe de vie : la liste choisie ici lance sa propre analyse, qui croyait en voir une en cours.
        if (not background or interactive) and xbmcgui.Dialog().yesno(kodi.NAME, T(32601)):
            iptv_pick()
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
    screens = []
    try:
        return _iptv_scan(background, interactive, screens)
    finally:
        done.set()
        for screen in screens:           # erreur imprévue : la barre ne reste pas à l'écran
            screen.close()
        kodi.HOME.clearProperty(SCAN_BEAT)
        kodi.HOME.clearProperty(SCAN_TEXT)


def _iptv_scan(background=False, interactive=False, screens=None):
    sources = configured_sources()
    if not sources:
        return False
    kodi.HOME.clearProperty(SCAN_ERRORS)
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
    if screens is not None:
        screens.append(screen)
    channels, errors, guides, covered = [], [], [], []
    retest = kodi.setting_bool('iptv_retest_ready', False)
    github_report = raketa_report() if raketa_source() else {}
    if note_mg_list(github_report):
        sources = configured_sources()
    raketa = raketa_source()
    # Seule la liste complète contient les chaînes de ces listes : avec « Madagascar seulement », une
    # liste ajoutée par l'utilisateur garde les siennes (GitHub les a testées : elles ne le sont plus).
    whole = bool(raketa) and raketa[1] == RAKETA_LIST_BASE + RAKETA_LISTS[0][0]
    github = covered_in(github_report) if whole and not retest else set()
    favourites, lang, starred = _order_prefs()
    is_local = local_filter(favourites, starred)
    failed, raketa_failed = [], False
    for index, (name, url) in enumerate(sources):
        screen.set(int(5 * index / len(sources)), T(32604) % name)
        kodi.HOME.setProperty(SCAN_BEAT, str(time.time()))
        if screen.poll():
            break
        # Même adresse que l'une des listes vérifiées cette nuit par GitHub : ses chaînes qui
        # marchent sont déjà dans la liste Raketa Flow. Seules celles du pays favori et les ★ sont
        # retestées sur la box (une chaîne réservée au pays peut être bloquée chez GitHub).
        covered_source = bool(index and url in github)
        try:
            text = iptv.load_playlist(url, timeout=25)
            guides += [g for g in iptvorg.header_epg(text) if g not in guides]
            found = iptv.parse_m3u(text, name)
            if not found:
                # Page web (portail du Wi-Fi, serveur occupé) ou réponse vide : pas « plus aucune chaîne ».
                # Traitée comme une liste injoignable, elle garde ses chaînes d'hier.
                raise ValueError(T(33550))
            films = [c for c in found if iptv.is_video_file(c['url'])]
            if films and len(films) < len(found):        # (une liste faite seulement de films reste telle quelle)
                found = [c for c in found if not iptv.is_video_file(c['url'])]
                kodi.log('Analyse TV : « %s », %d films ou épisodes laissés de côté' % (name, len(films)))
            country = iptvorg.source_country(url)        # countries/mg.m3u : chaînes de Madagascar
            for channel in found:
                channel['source_url'] = url
                if country and not channel.get('country'):
                    channel['country'] = country
            if covered_source:
                found = [c for c in found if is_local(c)]
                covered.append(name)
                kodi.log('Analyse TV : « %s » déjà vérifiée par GitHub, %d chaînes locales retestées'
                         % (name, len(found)))
            if not retest:
                for channel in found:            # liste Raketa Flow : déjà testée par GitHub
                    checked = iptv.checked_probe(channel)
                    if checked:
                        channel['probe'] = checked
            channels.extend(found)
        except Exception as error:
            if covered_source:
                covered.append(name)             # ses chaînes sont dans la liste Raketa Flow
                continue
            errors.append('%s : %s' % (name, _list_error(error)))
            failed.append(name)
            raketa_failed = raketa_failed or bool(raketa and name == raketa[0])
    if failed and len(failed) == len(sources) - len(covered) and not channels:
        # Aucune liste lisible (internet coupé, serveurs en panne) : on garde la TV d'avant et
        # l'analyse en attente, rien n'est écrasé.
        kodi.log('Analyse TV : aucune liste lisible (%s), TV d\'avant gardée' % '; '.join(errors[:3]),
                 xbmc.LOGWARNING)
        screen.close()
        tv_gate()
        kodi.HOME.setProperty(SCAN_ERRORS, '\n'.join(errors))      # (montré par « Voir le dernier rapport »)
        if not background:
            xbmcgui.Dialog().ok(kodi.NAME, T(32607) % '[CR]'.join(errors[:5]))
        elif interactive:                    # « Analyse lancée en arrière-plan », puis plus rien n'était dit
            kodi.notify('%s %s' % (T(32619), errors[0]), ms=9000)
        return False
    if failed:
        # Liste injoignable ce jour-là : ses chaînes de la dernière analyse restent (retestées),
        # au lieu de disparaître jusqu'à la prochaine analyse.
        carried = previous_channels(failed, sources)
        for channel in carried:              # déjà vérifiées par GitHub : pas retestées
            checked = iptv.checked_probe(channel)
            if checked:
                channel['probe'] = checked
        channels.extend(carried)
        if carried:
            kodi.log('Analyse TV : %d chaînes reprises de la dernière analyse (%s injoignable)'
                     % (len(carried), ', '.join(failed)))
    seen, unique = set(), []
    for channel in channels:
        if channel['url'] not in seen:
            seen.add(channel['url'])
            unique.append(channel)
    # Liste mondiale (11 000 chaînes) : Madagascar et les pays voisins d'abord, et un plafond.
    dead = {} if retest else load_dead()
    known_dead = 0
    if not retest:
        # Chaînes déjà jugées (mortes ici ou chez GitHub, ou qui marchent chez GitHub) : pas de
        # nouveau test. Une chaîne morte coûte 8 s à chaque analyse.
        tested = github_tested() if raketa_source() else {}
        unique, known_dead = skip_known(unique, tested, dead, favourites, starred)
    limit = max(100, kodi.setting_int('iptv_max_test', 1200))
    if _light():
        limit = min(limit, 800)
    # Les chaînes déjà testées par GitHub ne coûtent rien : le plafond de tests ne s'applique
    # qu'aux autres. Un second plafond, plus large, garde une TV légère sur une petite box.
    unique, skipped = plan_tests(unique, favourites, lang, limit, ready_cap(), starred, trust_old=not retest)
    total = len(unique)
    # Chaînes déjà vérifiées par GitHub : rien à tester. Le compteur ne montre que les vrais tests
    # (« 5501/5988 » comptait aussi les 4 800 chaînes déjà prêtes et semblait ne jamais finir).
    verified = sum(1 for c in unique if 'checked' in (c.get('probe') or {}))
    done_count = [0]
    restored = restore_probes(unique, resume) if resume else 0
    if restored:
        # Seulement les chaînes vraiment testées par la box : les vérifiées par GitHub ne comptent
        # pas, comme sur la barre (« 4 850 déjà testées » pour une barre à 50/1 138).
        restored = max(0, sum(1 for c in unique if 'probe' in c) - verified)
    if restored:
        kodi.log('Analyse TV : reprise, %d chaînes déjà testées sur %d' % (restored, total - verified))
        kodi.notify(T(33160) % restored, ms=5000)
    save_checkpoint(unique, sources, pending=True, resumes=resumes)   # une coupure dès maintenant reprendra
    saved = {'at': time.time(), 'clock': time.time(), 'offline': False}

    def progress(done, count):
        done_count[0] = done
        if not saved['offline']:
            tests, real = max(0, done - verified), max(0, count - verified)
            screen.set(5 + int(90 * tests / max(1, real)), T(32605) % (tests, real))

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
    used = dict(_tv_settings(), raketa=raketa[1] if raketa else '')
    min_height = MIN_HEIGHTS[min(3, max(0, kodi.setting_int('iptv_min_quality', 0)))]
    early = {'done': not total, 'at': min(total, max(EARLY_MIN, sum(
        1 for c in unique if iptvorg.country_of(c) in [f.strip().lower() for f in favourites])))}

    def first_channels():
        """La TV n'a encore aucune chaîne : les premières qui marchent sont publiées tout de suite,
        sans attendre la fin de l'analyse."""
        if early['done'] or done_count[0] < early['at']:
            return
        early['done'] = True
        if has_channels(m3u_path) or _tv_playing():
            return
        found = iptv.select([c for c in unique if 'probe' in c], min_height=min_height,
                            keep_unknown=kodi.setting_bool('iptv_keep_unknown', True),
                            dedupe=kodi.setting_bool('iptv_dedupe', True))
        if not found:
            early['done'] = done_count[0] >= total
            early['at'] = done_count[0] + EARLY_MIN
            return
        iptv.write_m3u(arrange(found), tvtools.all_path(), '', missing_modules())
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
        should_pause=lambda: (screen.background and (kodi.playing() or _video_starting())) or _memory_tight(),
        online=network_check(sources), offline_changed=offline_changed,
        sleep=lambda seconds: _nap(seconds, lambda: screen.stop or screen.monitor.abortRequested())))
    worker.daemon = True
    if not screen.stop:
        worker.start()
        screen.wait(worker, keep_progress)
    # Kodi qui se ferme pendant l'écriture de l'avancement : les tests s'arrêtent d'eux-mêmes, sans que
    # wait() l'ait vu. Une analyse à moitié faite ne remplace pas la TV.
    stopped = screen.stop or screen.monitor.abortRequested()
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
    if not stopped:
        own = load_own() or []
        spare_failures(unique, own, is_local)
        unique += spare_untested(skipped, own)
    kept = iptv.select([c for c in unique if 'probe' in c], min_height=min_height,
                       keep_unknown=kodi.setting_bool('iptv_keep_unknown', True),
                       dedupe=kodi.setting_bool('iptv_dedupe', True))
    if stopped and not background:
        screen.close()
        probed = max(0, sum(1 for c in unique if 'probe' in c) - verified)
        if not xbmcgui.Dialog().yesno(kodi.NAME, T(32606) % (probed, max(0, total - verified))):
            return False
    if not kept or iptv.only_official(kept, [c for c in unique if 'probe' in c], minimum=20):
        clear_checkpoint()
        if not stopped and not raketa_failed:
            # Pas retentée toutes les heures (failed_lately). La liste de Raketa Flow pas lue (GitHub
            # muet un moment) : elle suffira peut-être dans une heure, l'essai suivant se fait.
            note_failed_scan(sources)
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
    iptv.write_m3u(kept, tvtools.all_path(), epg, missing_modules())     # toutes les chaînes qui marchent
    tvtools.publish()                                   # la TV : sans les chaînes masquées ni les pays décochés
    screen.set(97, T(32976))
    screen.poll()
    guide_retry = False
    try:
        # Toutes les chaînes qui marchent (aussi celles masquées : on peut les réafficher), et jamais
        # pendant une vidéo en arrière-plan (lecture saccadée sur une petite box) : le service le refera.
        guide = prepare_guide(epg, _read_text(tvtools.all_path()) or _read_text(m3u_path),
                              should_stop=lambda: kodi.monitor().abortRequested() or (
                                  background and kodi.playing()))
    except InterruptedError:
        guide = _guide_or(epg)
        guide_retry = True
    except GuideFailed as failed:
        # Source du guide en panne ce jour-là : le guide allégé d'hier reste (pas le gros guide
        # complet en ligne, très long à lire sur une Mi Box) et le service réessaie dans l'heure.
        guide = _guide_or(epg)
        guide_retry = failed.retry
    screen.close()
    stats = iptv.summary(unique, kept)
    stats['skipped'] = len(skipped)
    stats['known_dead'] = known_dead
    try:
        save_dead(unique, dead)
    except Exception as error:
        kodi.log('Chaînes mortes : %s' % error, xbmc.LOGWARNING)
    on_tv = set(c['url'] for c in kept)
    save_own([c if c['url'] in on_tv else dict(c, aside=True) for c in unique
              if (c.get('probe') or {}).get('ok') and (not raketa or c.get('source') != raketa[0])])
    report = {
        'time': int(time.time()), 'format': SCAN_FORMAT, 'stats': stats, 'errors': errors, 'epg': epg, 'guides': guides,
        # Liste Raketa Flow injoignable : pas de version notée, la mise à jour rapide la reprendra.
        'raketa_version': '' if raketa_failed else list_version(github_report),
        'raketa_date': '' if raketa_failed else github_report.get('date', ''),
        'github_checked': int(time.time()) if github_report and not raketa_failed else 0,
        'guide_local': guide if guide != epg else '', 'guide_retry': guide_retry,
        'groups': _group_counts(kept), 'settings': used,
        'sources': [{'name': n, 'url': u} for n, u in sources],
        'covered': covered,
        'failed': [{'name': c['name'], 'source': c['source'], 'error': c['probe'].get('error', '')}
                   for c in unique if 'probe' in c and not c['probe'].get('ok')][:300],
    }
    from .store import _write
    _write(report_path, report)
    clear_failed_scan()
    clear_checkpoint()            # tout est écrit : plus rien à reprendre (une coupure avant reprend ici)
    if _read_text(m3u_path) != before or not _pvr_uses(m3u_path, guide):
        if not _pvr_uses(m3u_path):
            # TV pas encore réglée (aucune chaîne à faire défiler) : tout de suite, mais jamais
            # au milieu d'une chaîne.
            monitor = kodi.monitor()
            while _tv_playing() and not monitor.abortRequested():
                monitor.waitForAbort(5)
            configure_pvr(m3u_path, guide)
        elif (interactive or not background) and not tv_in_use():
            configure_pvr(m3u_path, guide)               # demandée par l'utilisateur
        elif interactive or not background:
            # Sur une page TV ou pendant une chaîne : relue en la quittant (la liste des chaînes
            # repartirait sinon en haut pendant qu'on la parcourt).
            from . import tvfav
            tvfav.reload_soon('analyse terminée')
        else:
            request_tv_reload('analyse automatique')     # quand la TV ne sert pas
    else:
        kodi.log('Analyse TV : mêmes chaînes qu\'avant, la TV ne redémarre pas')
    publish_status()
    quality = ', '.join('%d %s' % (n, q) for q, n in sorted(stats['by_quality'].items()))
    kodi.notify(T(32608) % (stats['kept'], stats['total'], quality), ms=6000)
    unseen = tvtools.own_without_country()
    if unseen and not kodi.monitor().waitForAbort(6):      # (Kodi ne laisse que 1 s au premier message)
        kodi.notify(T(33540).replace('%d', str(unseen)), ms=9000)
    return True


_TIGHT = {'since': 0}


def _video_starting(clock=time.time):
    """Un film ou une chaîne se cherche ou démarre : écran de recherche des liens de Raketa Flow,
    ou « Chargement… » de Kodi pendant l'ouverture du lien. Les tests de chaînes attendent : sur
    une petite box, ils prenaient le débit et le processeur à la vidéo qui démarre."""
    try:
        busy = bool(kodi.HOME.getProperty('raketa.loading.title')) or \
            bool(xbmc.getCondVisibility(kodi.KODI_WAITING))
    except Exception:                          # jamais bloquant pour l'analyse
        busy = False
    if busy and not _STARTING['since']:
        _STARTING['since'] = clock()
        kodi.log('Analyse TV : une vidéo démarre, tests de chaînes en pause')
    elif not busy and _STARTING['since']:
        kodi.log('Analyse TV : reprise des tests après %d s' % int(clock() - _STARTING['since']))
        _STARTING['since'] = 0
    return busy


_STARTING = {'since': 0}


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
    for wait in (0.05, 0.05, 0):
        try:
            with open(path, encoding='utf-8', errors='replace') as handle:
                return handle.read()
        except (FileNotFoundError, NotADirectoryError):
            return None
        except (IOError, OSError):          # refusé un instant (trop de fichiers ouverts, stockage qui cale)
            time.sleep(wait)
    return None


def _pvr_uses(m3u_path, guide=''):
    """IPTV Simple lit-il déjà cette liste et ce guide (instance « Raketa TV » active) ?
    Une instance éteinte (par Kodi après une erreur, ou à la main) ne compte pas : la TV est vide."""
    if not kodi.has_addon(PVR_ID) or not xbmc.getCondVisibility('System.AddonIsEnabled(%s)' % PVR_ID):
        return False
    folder = xbmcvfs.translatePath('special://profile/addon_data/%s/' % PVR_ID)
    for path in _instance_files(folder).values():
        text = _read_text(path) or ''
        if ('>%s<' % INSTANCE_NAME in text and m3u_path in text and (not guide or _escape(guide) in text)
                and '>false<' not in _enabled_line(text)):
            return True
    return False


# Modules de lecture dont IPTV Simple se sert pour certaines chaînes (HLS, flux à en-têtes…).
# Kodi peut les désactiver après une erreur ou une mise à jour ratée : la TV échoue alors en
# silence (« OpenDemuxStream » dans le journal).
TV_MODULES = ('inputstream.ffmpegdirect', 'inputstream.adaptive', 'inputstream.rtmp')


def missing_modules():
    """Modules de lecture TV absents de cet appareil (FFmpeg Direct n'existe pas sur TV LG).
    Un module seulement éteint n'est pas « absent » : repair_modules le rallume."""
    # System.HasAddon : installé, allumé ou non (System.AddonIsEnabled dit s'il est allumé).
    return [addon_id for addon_id in TV_MODULES if not kodi.has_addon(addon_id)]


MODULE_RETRY = 1800                   # un module que Kodi refuse de rallumer : nouvel essai 30 min après
_MODULE_TRIED = 'raketa.tv.module.%s'


def repair_modules(now=None):
    """Rallume les modules de lecture de la TV éteints. Renvoie la liste de ceux vraiment rallumés
    (vérifié après coup). Un module que Kodi garde éteint (cassé, incompatible) n'est pas
    redemandé à chaque chaîne : un essai toutes les 30 min au plus."""
    now = time.time() if now is None else now
    fixed = []
    for addon_id in TV_MODULES:
        try:
            if not kodi.has_addon(addon_id) or kodi.addon_enabled(addon_id):
                continue
            tried = kodi.HOME.getProperty(_MODULE_TRIED % addon_id)
            if tried and now - float(tried) < MODULE_RETRY:
                continue
            kodi.HOME.setProperty(_MODULE_TRIED % addon_id, '%d' % now)
            kodi.jsonrpc('Addons.SetAddonEnabled', {'addonid': addon_id, 'enabled': True})
            if kodi.addon_enabled(addon_id):
                kodi.HOME.clearProperty(_MODULE_TRIED % addon_id)
                fixed.append(addon_id)
            else:
                kodi.log('Module TV %s : Kodi le garde éteint (nouvel essai dans 30 min)' % addon_id,
                         xbmc.LOGWARNING)
        except Exception as error:
            kodi.log('Module TV %s : %s' % (addon_id, error), xbmc.LOGWARNING)
    if fixed:
        kodi.log('Modules de la TV rallumés : %s' % ', '.join(fixed))
        from . import problems
        problems.note_fix(T(33409) % ', '.join(fixed))
    return fixed


def restart_tv(reason=''):
    """IPTV Simple relancé sur la liste de Raketa Flow (instance réécrite et rallumée)."""
    if not has_channels() or pvr_has_own_list() or instance_switched_off():
        return False
    repair_modules()
    m3u_path, _ = _paths()
    done = configure_pvr(m3u_path, current_guide())
    if done:
        kodi.log('TV relancée%s' % (' : ' + reason if reason else ''))
        from . import problems
        problems.note_fix(T(33410))
    return done


def instance_switched_off():
    """L'instance « Raketa TV » d'IPTV Simple a été éteinte à la main (Kodi n'éteint jamais une
    instance tout seul) : la TV de Raketa Flow n'est alors ni réparée ni rallumée."""
    folder = xbmcvfs.translatePath('special://profile/addon_data/%s/' % PVR_ID)
    for path in _instance_files(folder).values():
        text = _read_text(path) or ''
        if '>%s<' % INSTANCE_NAME in text and '>false<' in _enabled_line(text):
            return True
    return False


def _enabled_line(text):
    found = re.search(r'<setting id="kodi_addon_instance_enabled"[^>]*(/>|>[^<]*</setting>)', text or '')
    return found.group(0) if found else ''


def _escape(value):
    return (value or '').replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')


def _guide_path():
    return kodi.profile_path('iptv', 'guide.xml')


class GuideFailed(Exception):
    """Guide allégé pas refait. retry : guide injoignable ou illisible ce coup-ci (nouvel essai dans
    l'heure) ; sinon il n'a aucune de nos chaînes. Le guide allégé d'avant reste dans les deux cas."""

    def __init__(self, message, retry):
        Exception.__init__(self, message)
        self.retry = retry


def _site(address):
    """« Guide de tel site » : jamais l'adresse entière, elle porte souvent le compte de l'abonnement."""
    address = (address or '').strip().partition('|')[0]
    scheme, web, rest = address.partition('://')
    if address.startswith('/') or web and not scheme.lower().startswith('http'):
        return os.path.basename(address.partition('?')[0])            # fichier de la box ou du réseau
    # (tapée sans « http:// » : le nom du compte s'affichait)
    return (rest if web else address).partition('/')[0].rpartition('@')[2].partition('?')[0]


def _guide_or(epg):
    """Le guide allégé d'avant s'il existe (jamais le gros guide complet en ligne sur une petite
    box quand on en a un), sinon l'adresse d'origine."""
    return _guide_path() if os.path.exists(_guide_path()) else epg


def prepare_guide(epg, m3u_text, should_stop=None):
    """Guide allégé (chaînes gardées, 3 jours) dans un petit fichier local : la TV démarre vite.
    Renvoie son chemin ; GuideFailed si le guide n'a pas pu être refait.
    should_stop : une vidéo démarre ou Kodi s'arrête -> on garde le guide d'avant (InterruptedError)."""
    if not epg:
        return ''
    from . import epgslim
    ids, names = epgslim.channel_keys(m3u_text)
    kodi.set_activity(T(32976))
    started = time.time()
    try:
        for mend in (False, True):
            stream = epgslim.open_source(epg, timeout=60)
            try:
                count, programmes = epgslim.slim(epgslim.Mended(stream) if mend else stream, ids, names,
                                                 _guide_path(), days=3, rename=epgslim.channel_map(m3u_text),
                                                 should_stop=should_stop, spoken=epgslim.exact_names(m3u_text))
                break
            except (epgslim.ET.ParseError, LookupError, ValueError) as error:      # (ou un codage que Python ne lit pas)
                # Un seul « & » mal écrit fait refuser tout le guide (la TV, elle, le lit) : relu en le réparant.
                # (Vide ou coupé en route : il n'y a rien à réparer.)
                if mend or getattr(error, 'code', 0) in epgslim.CUT_SHORT:
                    raise
                kodi.log('Guide TV mal écrit (%s) : relu en le réparant' % error, xbmc.LOGWARNING)
            finally:
                stream.close()
    except InterruptedError:
        kodi.log('Guide TV allégé : interrompu (vidéo ou arrêt), nouvel essai plus tard')
        raise
    except Exception as error:
        kodi.log('Guide TV allégé impossible (%s) : %s' % (_site(epg), error), xbmc.LOGWARNING)
        raise GuideFailed(str(error), retry=True)
    finally:
        kodi.set_activity('')
    kodi.log('Guide TV allégé : %d chaînes, %d programmes en %.0f s' % (count, programmes, time.time() - started))
    if not count:
        raise GuideFailed('aucune chaîne de la liste dans le guide', retry=False)
    return _guide_path()


def refresh_guide_if_due(max_age=20 * 3600, should_stop=None):
    """Service : le guide allégé est refait chaque jour (sans retester les chaînes), jamais pendant
    une vidéo (should_stop -> InterruptedError). IPTV Simple le relit au démarrage suivant de la TV."""
    if _scan_running():
        return False             # l'analyse refait déjà le guide (même fichier) : pas deux à la fois
    m3u_path, report_path = _paths()
    try:
        with open(report_path, 'r', encoding='utf-8') as handle:
            report = json.load(handle)
    except (IOError, OSError, ValueError):
        return False
    if not (report.get('guide_local') or report.get('guide_retry')) or not report.get('epg') \
            or not os.path.exists(m3u_path):
        return False
    try:
        if not report.get('guide_retry') and time.time() - os.path.getmtime(_guide_path()) < max_age:
            return False
    except OSError:
        pass
    text = _read_text(tvtools.all_path()) or _read_text(m3u_path)

    def stop():
        # Une analyse a démarré entre-temps : elle refera le guide, avec ses nouvelles chaînes.
        return bool(should_stop and should_stop()) or _scan_running()
    try:
        prepare_guide(report['epg'], text, should_stop=stop)
    except GuideFailed as failed:
        if not failed.retry and report.get('guide_retry'):
            # Aucune de nos chaînes dans ce guide : inutile de le retélécharger toutes les heures.
            _update_report(guide_retry=False)
        return False                 # le guide d'avant reste ; nouvel essai à l'heure suivante
    latest = _read_report()          # relu : une analyse ou un réglage a pu le changer entre-temps
    if latest.get('epg') == report['epg'] and (latest.get('guide_retry')
                                               or latest.get('guide_local') != _guide_path()):
        _update_report(guide_local=_guide_path(), guide_retry=False)   # la TV lira le guide allégé
    # IPTV Simple ne relit son guide qu'à son démarrage : sans cela, une box jamais éteinte
    # finit avec un guide vide au bout de 3 jours.
    request_tv_reload('guide du jour')
    return True


def _list_error(error):
    """Pourquoi une liste n'a pas été lue, dans la langue de l'écran (le journal garde le message complet)."""
    kodi.log('Analyse TV : liste refusée (%s)' % error, xbmc.LOGWARNING)
    return T({'cut': 33560, 'slow': 33561}.get(getattr(error, 'why', ''), 0)) or str(error)[:80]


def iptv_report():
    _, report_path = _paths()
    unread = [line for line in kodi.HOME.getProperty(SCAN_ERRORS).split('\n') if line]
    try:
        with open(report_path, 'r', encoding='utf-8') as handle:
            report = json.load(handle)
    except (IOError, OSError, ValueError):
        xbmcgui.Dialog().ok(kodi.NAME, '[CR]'.join([T(32609)] + ([T(32619)] + unread[:4] if unread else [])))
        return
    stats = dict({'total': 0, 'working': 0, 'kept': 0, 'by_quality': {}}, **report.get('stats') or {})
    lines = [
        T(32610) % ('%s %s' % (kodi.short_day(datetime.date.fromtimestamp(report['time'])),
                               time.strftime('%H:%M', time.localtime(report['time'])))),
        T(32611) % stats['total'],
        T(32612) % stats['working'],
        T(32613) % stats['kept'],
        T(32614) % ', '.join('%s %d' % (q, n) for q, n in sorted(stats['by_quality'].items())),
        T(32615) % (_site(report.get('epg')) or T(32616)),
    ]
    if unread:                               # analyse d'après : aucune liste lue, la TV d'avant est gardée
        lines = [T(32619)] + ['  • %s' % e for e in unread] + [''] + lines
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


def favourite_countries():
    """Pays en premier : la valeur du réglage, telle quelle. Vidé, il n'y a plus de pays favori (le
    champ vide était lu comme « mg »). Madagascar n'est que la valeur de départ du réglage."""
    text = (kodi.setting('iptv_favourite') or '').replace(';', ',')
    return [iptv.country_code(c) for c in text.split(',') if c.strip()]


def marked_owners(channels):
    """{nom: pays} des chaînes marquées (★ ou masquées). La marque suit le nom : la nuit où « TVM » de Madagascar
    manquait dans la liste, celle du Mozambique prenait son nom, donc sa ★. Le nom reste à la chaîne qui le
    portait, présente ou non (iptv/owners.json : {nom: [pays, adresse]})."""
    from . import tvfav
    from .store import _write
    try:
        path = kodi.profile_path('iptv', 'owners.json')
        try:
            with open(path, encoding='utf-8') as handle:
                known = json.load(handle)
        except (IOError, OSError, ValueError):
            known = {}
        marked = set(tvfav.key(n) for n in tvfav.favourites().names() + tvtools.choices().load()['hidden'])
        owners = dict((name, known[name]) for name in marked if name in known)
        if marked - set(owners):
            for channel in iptv.parse_m3u(_read_text(tvtools.all_path()) or ''):       # la liste d'avant
                name, country = tvfav.key(channel['name']), iptvorg.country_of(channel)
                if name in marked and name not in owners and country:
                    owners[name] = [country, channel['url']]
        here = dict((channel['url'], iptvorg.country_of(channel)) for channel in channels)
        for name, (country, url) in list(owners.items()):
            owners[name] = [here.get(url) or country, url]        # (pays corrigé depuis par la liste)
        if owners != known:
            _write(path, owners)
        return dict((name, country) for name, (country, _) in owners.items())
    except Exception as error:
        kodi.log('Chaînes marquées : %s' % error, xbmc.LOGWARNING)
        return {}


def arrange(channels):
    """Bouquet rangé : pays favoris en tête (Madagascar), puis catégories, pays ou listes."""
    mode = ORGANIZE[min(2, max(0, kodi.setting_int('iptv_organize', 0)))]
    favourites = favourite_countries()
    lang = 'fr' if xbmc.getLanguage(xbmc.ISO_639_1) == 'fr' else 'en'
    named = iptvorg.distinct_names(channels, favourites, lang, marked_owners(channels))
    out = iptvorg.organize(named, mode, favourites, lang)
    for channel in out:
        # Le groupe (« France ») est remplacé dans la liste écrite : sans ce pays noté, « Pays affichés »
        # cachait la chaîne comme « Sans pays », même avec la France cochée.
        attrs, country = channel.get('attrs') or {}, iptvorg.country_of(channel)
        if country and not attrs.get('tvg-country'):
            channel['attrs'] = dict(attrs, **{'tvg-country': country.upper()})
    return out


# --- Mise à jour des chaînes sans tout retester ---------------------------------------------------
# GitHub refait la liste Raketa Flow chaque nuit. Toutes les heures (box au repos), la box regarde si
# une liste plus récente est publiée : si oui, elle la reprend telle quelle (GitHub a déjà testé ses
# chaînes), avec les chaînes de tes listes testées lors de la dernière analyse. Rien n'est retesté :
# quelques secondes au lieu d'une analyse complète. L'analyse complète garde son rythme (Réglages).

# pays : countries/mg.m3u ; source_url : adresse de sa liste ; aside : marche, mais pas gardée pour la TV
OWN_FIELDS = ('name', 'url', 'attrs', 'extras', 'source', 'source_url', 'probe', 'country', 'aside')
TV_RELOAD = 'raketa.tv.reload'        # la TV doit relire sa liste et son guide (dès qu'elle ne sert pas)
TV_STATUS = 'raketa.tv.updated'       # « Chaînes mises à jour le … » sur la page TV
TV_IN_USE = ('TVChannels', 'RadioChannels', 'TVGuide', 'TVSearch', 'TVTimers', 'TVTimerRules', 'TVRecordings')
RELOAD_IDLE = 30                      # secondes sans toucher la télécommande avant de relire la TV


def _order_prefs():
    """(pays favoris, langue, chaînes principales ★) : l'ordre des chaînes à garder."""
    favourites = favourite_countries()
    lang = 'fr' if (xbmc.getLanguage(xbmc.ISO_639_1) or 'fr') == 'fr' else 'en'
    try:
        from . import tvfav
        starred = tvfav.favourites().names()
    except Exception:
        starred = []
    return favourites, lang, starred


def _read_report():
    try:
        with open(_paths()[1], encoding='utf-8') as handle:
            report = json.load(handle)
    except (IOError, OSError, ValueError):
        return {}
    return report if isinstance(report, dict) else {}


def _update_report(**fields):
    """Change quelques champs du rapport de la dernière analyse (relu juste avant)."""
    report = _read_report()
    if report:
        from .store import _write
        report.update(fields)
        _write(_paths()[1], report)
    return report


def _tv_settings():
    """Réglages dont dépend la liste de la TV, notés avec elle dans le rapport (settings_changed)."""
    raketa = raketa_source()
    return {'raketa': raketa[1] if raketa else '', 'organize': kodi.setting_int('iptv_organize', 0),
            'favourite': favourite_countries(), 'min_quality': kodi.setting_int('iptv_min_quality', 0),
            'keep_unknown': kodi.setting_bool('iptv_keep_unknown', True),
            'dedupe': kodi.setting_bool('iptv_dedupe', True), 'epg': kodi.setting('iptv_epg').strip()}


def settings_changed():
    """(liste à refaire, guide changé) : réglages TV changés depuis que la liste de la TV a été faite (tri,
    pays en premier, qualité, doublons…). Une nouvelle adresse de guide est prise en compte ici même :
    elle ne touche pas aux chaînes, et le service refait le guide dans l'heure."""
    report = _read_report()
    if not report:
        return False, False                  # jamais analysé
    now, before = _tv_settings(), report.get('settings')
    if not isinstance(before, dict):
        _update_report(settings=now)         # rapport d'avant la 2.25 : la TV n'est pas refaite pour rien
        return False, False
    guide = False
    if now['epg'] != before.get('epg'):
        epg = now['epg'] or (report.get('guides') or [''])[0]
        fields = {'settings': dict(before, epg=now['epg'])}
        if epg != (report.get('epg') or ''):
            guide = bool(epg)
            fields.update(epg=epg, guide_retry=guide)
            if not epg:
                fields['guide_local'] = ''
        _update_report(**fields)
        if 'epg' in fields and not epg:
            _drop_guide()
        kodi.log('Guide TV : adresse changée dans les réglages')
    return any(now[key] != before.get(key) for key in now if key != 'epg'), guide


def _drop_guide():
    """Guide retiré des réglages : aussi de l'en-tête de la liste, qu'IPTV Simple lit à défaut."""
    head, _, rest = (_read_text(tvtools.all_path()) or '').partition('\n')
    if 'url-tvg=' in head:
        iptv.write_text(tvtools.all_path(), '#EXTM3U\n' + rest)
        tvtools.publish()
    request_tv_reload('guide retiré')


def rebuild_needs_scan():
    """La liste ne peut pas être refaite sans tests (quick_update) : liste Raketa Flow désactivée,
    « tout retester sur cette box », ou chaînes de tes listes jamais notées."""
    return not raketa_source() or kodi.setting_bool('iptv_retest_ready', False) or load_own() is None


def _own_path():
    return kodi.profile_path('iptv', 'own.json')


def save_own(channels):
    """Chaînes de tes listes (hors liste Raketa Flow) qui marchaient à la dernière analyse, aussi celles
    laissées de côté (doublon, qualité trop basse) : un réglage changé peut les ramener sans analyse."""
    from .store import _write
    _write(_own_path(), {'time': int(time.time()),
                         'channels': [{k: c[k] for k in OWN_FIELDS if k in c} for c in channels]})


SPARE_SCANS = 3                       # analyses ratées de suite avant de retirer une chaîne à soi


def spare_failures(channels, own, is_local):
    """Une chaîne de tes listes, ★ ou de Madagascar qui marchait à la dernière analyse et n'a pas
    répondu à temps aujourd'hui (une seule fois) reste : elle est retirée au 3e échec de suite, ou tout
    de suite si elle n'existe plus (404…). Renvoie le nombre de chaînes gardées ainsi."""
    before = {c['url']: c['probe'] for c in own if (c.get('probe') or {}).get('ok') and not c.get('aside')}
    spared = 0
    for channel in channels:
        result, last = channel.get('probe') or {}, before.get(channel['url'])
        # (refusée partout : l'abonnement à une seule connexion sert peut-être sur un autre écran)
        if (result.get('ok') or not result or not last
                or not (iptv.network_failure(result) or str(result.get('error') or '') in iptv.REFUSALS)):
            continue
        misses = int(last.get('misses') or 0) + 1
        if misses >= SPARE_SCANS:
            continue
        channel['probe'] = dict(last, misses=misses)
        spared += 1
    if spared:
        kodi.log('Analyse TV : %d chaînes de tes listes sans réponse cette fois, gardées' % spared)
    return spared


def spare_untested(skipped, own):
    """Listes plus longues que le plafond de tests : une chaîne qui marchait à la dernière analyse et n'a pas eu
    son tour (les chaînes mortes, retestées tous les 3 jours, prennent sa place) reste sur la TV, deux analyses
    de suite au plus. Renvoie ces chaînes, retirées de `skipped`."""
    before = {c['url']: c['probe'] for c in own if (c.get('probe') or {}).get('ok') and not c.get('aside')}
    spared = []
    for channel in skipped:
        last = before.get(channel['url'])
        misses = int((last or {}).get('misses') or 0) + 1
        if last and misses < SPARE_SCANS:
            channel['probe'] = dict(last, misses=misses)
            spared.append(channel)
    skipped[:] = [c for c in skipped if 'probe' not in c]
    if spared:
        kodi.log('Analyse TV : %d chaînes de tes listes au-delà du plafond de tests, gardées' % len(spared))
    return spared


def load_own():
    """Ces chaînes, ou None si aucune analyse ne les a encore notées (analyse complète nécessaire)."""
    try:
        with open(_own_path(), encoding='utf-8') as handle:
            data = json.load(handle)
    except (IOError, OSError, ValueError):
        return None
    return [c for c in data.get('channels') or [] if c.get('url') and c.get('name') and c.get('probe')]


def still_mine(own, report):
    """Chaînes de tes listes encore réglées, sous le nom actuel de leur liste. Une liste est reconnue à
    son adresse : lui donner un nom, ou passer Kodi en anglais (« Liste 1 » devient « Playlist 1 »),
    ne retire plus ses chaînes de la TV."""
    now = dict((url, name) for name, url in configured_sources())
    names, before = set(now.values()), {}
    for source in report.get('sources') or []:
        before.setdefault(source.get('name'), []).append(source.get('url'))
    unchanged = bool(before) and set(url for urls in before.values() for url in urls) == set(now)
    kept = []
    for channel in own:
        # Notée avant la 2.25 : sans l'adresse de sa liste, retrouvée par le nom d'alors.
        urls = [channel['source_url']] if channel.get('source_url') else before.get(channel.get('source')) or []
        url = next((u for u in urls if u in now), None)
        if url:
            channel = dict(channel, source=now[url], source_url=url)
        elif channel.get('source') and channel['source'] not in names \
                and (channel.get('source_url') or not unchanged):
            continue                      # liste retirée ou désactivée depuis
        kept.append(channel)
    return kept


def current_guide():
    """Guide que la TV doit lire : le guide allégé de la box, sinon l'adresse d'origine."""
    report = _read_report()
    local = report.get('guide_local') or ''
    if local and os.path.exists(local):
        return local
    return report.get('epg') or kodi.setting('iptv_epg').strip() or ''


def _raketa_list_answers():
    """GitHub répond de nouveau : sa liste n'est plus « illisible » dans le rapport (les autres listes, si)."""
    left = [line for line in kodi.HOME.getProperty(SCAN_ERRORS).split('\n')
            if line and not line.startswith(T(33185))]
    if left:
        kodi.HOME.setProperty(SCAN_ERRORS, '\n'.join(left))
    else:
        kodi.HOME.clearProperty(SCAN_ERRORS)


UNSURE_MAX = 12                   # chaînes de Madagascar que GitHub n'a pas pu lire, essayées par la box
UNSURE_WAIT = 4
UNSURE_AGAIN = 3                  # nouveaux essais, un par heure, si l'une n'a pas répondu à temps ici non plus
UNSURE_BUSY = ('429', '500', '502', '503', '504')     # serveur surchargé : une réponse d'un instant, comme un silence


def quick_update(force=False, interactive=False, should_stop=lambda: False):
    """Reprend la dernière liste Raketa Flow de GitHub, sans rien retester.
    True : chaînes mises à jour ; False : déjà à jour (ou mêmes chaînes) ; None : impossible
    (pas encore d'analyse complète, GitHub injoignable, liste trop ancienne…).
    force : même si GitHub n'a rien de neuf (réglage changé : tri, qualité…)."""
    raketa = raketa_source()
    if not raketa or _scan_running() or kodi.setting_bool('iptv_retest_ready', False):
        return None                   # « tout retester sur cette box » : seule l'analyse complète compte
    report = _read_report()
    own = load_own()
    if not report or own is None:
        return None
    used = _tv_settings()
    if isinstance(report.get('settings'), dict):
        used['epg'] = report['settings'].get('epg', '')      # le guide se suit à part (settings_changed)
    github = raketa_report()
    version = list_version(github)
    if not version:
        return None
    if note_mg_list(github):
        raketa, force = raketa_source(), True
        used['raketa'] = raketa[1]
    same = version == report.get('raketa_version')
    left = int(report.get('unsure_left') or 0) if same and not force else UNSURE_AGAIN + 1
    if same and not force and not left:
        _note_checked(report)        # « vérifiée à 06:10 » : la box a bien regardé, rien de neuf
        _raketa_list_answers()
        return False
    try:
        found = iptv.parse_m3u(iptv.load_playlist(raketa[1], timeout=25), raketa[0])
    except Exception as error:
        kodi.log('Liste Raketa Flow illisible : %s' % error, xbmc.LOGWARNING)
        return None
    if found:
        _raketa_list_answers()
    ready, gone_here = [], 0
    dead = load_dead()
    favourites, lang, starred = _order_prefs()
    for channel in found:
        checked = iptv.checked_probe(channel)
        if not checked:
            continue
        if iptv.url_key(channel['url']) in dead and not protected_channel(channel, favourites, starred):
            gone_here += 1        # morte depuis cette box (bloquée ici) : une autre adresse est prise
            continue
        channel['probe'] = checked
        ready.append(channel)
    own = [c for c in still_mine(own, report) if iptv.url_key(c['url']) not in dead
           or protected_channel(c, favourites, starred)]     # morte ici : l'adresse de GitHub la remplace
    if gone_here:
        kodi.log('Liste Raketa Flow : %d chaînes mortes sur cette box écartées' % gone_here)
    # (jugé sur ce que GitHub a vérifié, avant les essais d'ici : une liste de plus de 7 jours et une seule chaîne de
    # Madagascar qui marche remplaçaient toute la TV par trois chaînes)
    judged = [c for c in found if (c.get('attrs') or {}).get('raketa-checked')]
    if not ready or iptv.only_official(ready, judged):
        kodi.log('Liste Raketa Flow : aucune chaîne vérifiée récemment, analyse complète nécessaire')
        return None if found or not own else _note_checked(report) or False
    # Chaînes de Madagascar que GitHub n'a pas pu lire (réservées au pays, ou une mauvaise minute) : essayées ici,
    # vite (quelqu'un attend peut-être la réponse).
    local = local_filter(favourites, starred)
    unsure = [c for c in found if not (c.get('attrs') or {}).get('raketa-checked') and not iptv.official(c)
              and local(c)][:UNSURE_MAX]
    # (Déjà lues avec cette même liste : pas réessayées avec celles qui se taisent. Une minute lente les retirait.)
    known = (report.get('unsure_ok') if same else None) or {}
    for channel in unsure:
        if iptv.url_key(channel['url']) in known and iptv.url_key(channel['url']) not in dead:
            channel['probe'] = known[iptv.url_key(channel['url'])]
    if unsure:
        iptv.probe_all(unsure, timeout=UNSURE_WAIT, workers=4, should_stop=should_stop)
        if should_stop():
            return None               # une vidéo démarre : reprise plus tard, en entier
        ready += [c for c in unsure if (c.get('probe') or {}).get('ok')]
    if not any(iptv.network_failure(c.get('probe') or {}) or (c.get('probe') or {}).get('error') in UNSURE_BUSY for c in unsure):
        left = 0                      # (toutes lues, ou refusées pour de bon : plus rien à réessayer aujourd'hui)
    ready, _ = iptvorg.test_order(ready, favourites, lang, ready_cap(), favourite_names=starred)
    seen, combined = set(), []
    for channel in ready + own:
        if channel['url'] not in seen:
            seen.add(channel['url'])
            combined.append(channel)
    kept = iptv.select(combined, min_height=MIN_HEIGHTS[min(3, max(0, kodi.setting_int('iptv_min_quality', 0)))],
                       keep_unknown=kodi.setting_bool('iptv_keep_unknown', True),
                       dedupe=kodi.setting_bool('iptv_dedupe', True))
    if not kept:
        return None
    kept = arrange(kept)
    m3u_path, report_path = _paths()
    before = _read_text(m3u_path)
    iptv.write_m3u(kept, tvtools.all_path(), report.get('epg', ''), missing_modules())
    tvtools.publish()
    changed = _read_text(m3u_path) != before
    report.update({'raketa_version': version, 'raketa_date': github.get('date', ''), 'unsure_left': max(0, left - 1),
                   'unsure_ok': dict((iptv.url_key(c['url']), c['probe']) for c in unsure
                                     if (c.get('probe') or {}).get('ok')),
                   'quick_time': int(time.time()), 'github_checked': int(time.time()),
                   'groups': _group_counts(kept), 'settings': used})
    report.setdefault('stats', {})['kept'] = len(kept)
    from .store import _write
    _write(report_path, report)
    kodi.log('Chaînes mises à jour sans analyse : liste Raketa Flow du %s, %d chaînes (%s)'
             % (github.get('date', '?'), len(kept), 'changées' if changed else 'les mêmes'))
    if changed:
        if interactive and not tv_in_use():
            configure_pvr(m3u_path, current_guide())
        elif interactive:
            from . import tvfav
            tvfav.reload_soon('liste Raketa Flow du %s' % github.get('date', '?'))
        else:
            request_tv_reload('liste Raketa Flow du %s' % github.get('date', '?'))
    publish_status()
    return changed


def _note_checked(report):
    """Heure à laquelle la box a lu la liste GitHub (montrée sur la page TV)."""
    report['github_checked'] = int(time.time())
    from .store import _write
    _write(_paths()[1], report)
    publish_status()


def forget_lists(tell=None):
    """Plus aucune liste choisie (liste Raketa Flow sur « Désactivée », cases vides ou éteintes) : ses
    chaînes quittent la TV. Sans ça, elles y restaient pour toujours, de plus en plus mortes.
    « Désactivée » doit être écrit : des réglages illisibles un instant ne vident jamais la TV.
    tell : appelé dès que c'est fait (éteindre la TV peut attendre qu'elle ait fini de charger)."""
    if configured_sources() or kodi.setting_int('iptv_raketa', 0) != RAKETA_OFF or not has_channels():
        return False
    from .store import _write
    m3u_path, report_path = _paths()
    for path in (tvtools.all_path(), m3u_path):
        iptv.write_text(path, '#EXTM3U\n')
    save_own([])
    clear_checkpoint()
    _write(report_path, dict(_read_report(), time=int(time.time()), sources=[], stats={'kept': 0, 'total': 0},
                             groups=[], settings=_tv_settings(), raketa_version='', raketa_date=''))
    if tell:
        tell()
    if kodi.has_addon(PVR_ID) and kodi.addon_enabled(PVR_ID) and not pvr_has_own_list():
        if _wait_tv_loaded() is not None and not _tv_loading():
            _switch_off_tv()
    publish_status()
    kodi.log('TV : plus aucune liste choisie, ses chaînes sont retirées')
    return True


def check_now():
    """Réglages TV : « Chercher une liste plus récente » (sans analyse). Un réglage changé (tri, qualité,
    guide…) est appliqué en même temps ; des listes ajoutées ou retirées demandent une analyse."""
    if forget_lists(lambda: kodi.notify(T(33551), ms=7000)):
        return True
    kodi.notify(T(33222), ms=3000)
    lists = bool(_read_report().get('sources')) and sources_changed()     # (rapport sans listes : on ne sait pas)
    rebuild, guide = settings_changed()
    result = quick_update(force=rebuild, interactive=True)
    report = _read_report()
    day = _day(report.get('raketa_date'))
    if result:
        kodi.notify(T(33224) % day, ms=6000)
    if guide:
        kodi.notify(T(33539), ms=6000)
    if result is None or lists:
        if xbmcgui.Dialog().yesno(kodi.NAME, T(33538 if lists else 33223)):
            iptv_scan(background=True, interactive=True)
    elif not result and not guide:
        kodi.notify(T(33225) % day, ms=6000)
    return result


def request_tv_reload(reason=''):
    """La TV relira sa liste et son guide dès qu'elle ne sert pas (service)."""
    kodi.HOME.setProperty(TV_RELOAD, reason or '1')
    kodi.log('TV à relire dès qu\'elle ne sert pas (%s)' % (reason or 'liste changée'))


def tv_in_use():
    """Une vidéo ou une chaîne joue, ou une page TV est ouverte."""
    if xbmc.getCondVisibility('Player.HasMedia'):
        return True
    if any(xbmc.getCondVisibility('Window.IsActive(%s)' % window) for window in TV_IN_USE):
        return True
    # Recherche de chaînes et « Gérer les chaînes » de Raketa Flow : des pages d'extension.
    return '?a=tv' in str(kodi.label('Container.FolderPath') or '')


def reload_tv_if_due(idle=None):
    """Service : relit la TV demandée par request_tv_reload, jamais pendant une lecture, ni sur une
    page TV, ni pendant qu'on se sert de la télécommande (la box reste fluide)."""
    reason = kodi.HOME.getProperty(TV_RELOAD)
    if not reason or tv_in_use():
        return False
    if (xbmc.getGlobalIdleTime() if idle is None else idle) < RELOAD_IDLE:
        return False
    kodi.HOME.clearProperty(TV_RELOAD)
    if not has_channels():
        return False
    from . import tvfav
    # Favoris changés juste avant (relecture prévue par tvfav) : la liste est déjà écrite, cette
    # relance la lit aussi ; pas de seconde relance d'IPTV Simple quelques secondes après.
    kodi.HOME.clearProperty(tvfav.RELOAD_PROPERTY)
    kodi.HOME.clearProperty(tvfav.REASON_PROPERTY)
    configure_pvr(_paths()[0], current_guide())
    kodi.log('TV : liste et guide relus (%s)' % reason)
    return True


def _day(value):
    """'2026-12-13' -> '13/12'."""
    parts = str(value or '').split('-')
    if len(parts) != 3 or not (parts[1].isdigit() and parts[2].isdigit()):
        return value or '?'
    return kodi.day_month(int(parts[2]), int(parts[1]))


def status_text(report=None):
    """« Chaînes mises à jour le 13/12 à 06:10 · 412 chaînes · liste GitHub du 13/12 »."""
    report = _read_report() if report is None else report
    stamp = max(int(report.get('time') or 0), int(report.get('quick_time') or 0))
    if not stamp:
        return ''
    text = T(33226) % tuple(kodi.day_time(stamp).split(' '))
    count = (_read_text(_paths()[0]) or '').count('#EXTINF')
    if count:
        text += '  ·  ' + T(33227) % count
    if report.get('raketa_date'):
        text += '  ·  ' + T(33228) % _day(report['raketa_date'])
        checked = int(report.get('github_checked') or 0)
        if checked and time.time() - checked < 86400:
            day, hour = kodi.day_time(checked).split(' ')
            if day == kodi.day_time(time.time()).split(' ')[0]:
                text += T(33419) % hour
            else:
                text += T(33432) % (day, hour)      # hier soir : « vérifiée le 14/12 à 23:30 »
    return text


def publish_status():
    try:
        kodi.HOME.setProperty(TV_STATUS, status_text())
    except Exception as error:
        kodi.log('État de la TV : %s' % error, xbmc.LOGWARNING)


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
    options = iptvorg.choices(kind, tvtools._lang())
    picked = dialog.multiselect(T(32628), [label for _, label in options])
    if not picked:
        return
    free = [slot for slot in range(1, SLOTS + 1) if not kodi.setting('iptv_url%d' % slot).strip()]
    added, known = [], []
    for index in picked:
        code, label = options[index]
        address = iptvorg.url(kind, code)
        there = [s for s in range(1, SLOTS + 1) if kodi.setting('iptv_url%d' % s).strip() == address]
        if there:
            if any(kodi.setting_bool('iptv_on%d' % s, True) for s in there):
                known.append(label)
            else:                            # déjà dans une case, mais éteinte : rien ne se passait
                kodi.set_setting('iptv_on%d' % there[0], 'true')
                added.append(label)
            continue
        if not free:
            dialog.ok(kodi.NAME, T(32629))
            break
        slot = free.pop(0)
        kodi.set_setting('iptv_name%d' % slot, 'iptv-org · %s' % label)
        kodi.set_setting('iptv_url%d' % slot, address)
        kodi.set_setting('iptv_on%d' % slot, 'true')
        added.append(label)
    if known and not added:
        kodi.notify(T(33555).replace('%s', ', '.join(known)))
    if added and dialog.yesno(kodi.NAME, T(32630) % ', '.join(added)):
        iptv_scan(background=True, interactive=True)     # la sélection faite, tout se fait en arrière-plan


# Liste refaite chaque nuit par GitHub (tools/iptv_clean.py) : chaînes gratuites qui marchent,
# sans chaîne payante, Madagascar en tête. Ses chaînes sont publiées sans être retestées.
RAKETA_LISTS = (('raketa-clean.m3u', 33183), ('raketa-mg.m3u', 33184))
RAKETA_OFF = 2                        # réglage « Liste Raketa Flow » sur « Désactivée »
RAKETA_LIST_BASE = 'https://raw.githubusercontent.com/vagnondily/raptd/iptv-list/'


RAKETA_REPORT = RAKETA_LIST_BASE + 'report.json'
READY_CAP = (2000, 7000)              # chaînes déjà vérifiées gardées : petite box, box rapide


RAKETA_TESTED = RAKETA_LIST_BASE + 'raketa-tested.json'
DEAD_MAX_AGE = 3 * 86400              # chaîne morte sur cette box : retestée au bout de 3 jours


def github_tested(timeout=20, now=None):
    """Chaînes testées par GitHub la nuit : {'date', 'dead': {empreintes}, 'alive': {empreinte: hauteur}}.
    {} si le fichier est illisible ou date de plus d'une semaine."""
    try:
        data = json.loads(iptv.load_playlist(RAKETA_TESTED, timeout=timeout))
        day = data.get('date') or ''
        stamp = time.mktime(time.strptime(day, '%Y-%m-%d'))
    except Exception as error:
        kodi.log('Chaînes testées par GitHub illisibles : %s' % error, xbmc.LOGWARNING)
        return {}
    if (now or time.time()) - stamp > iptv.CHECKED_MAX_AGE:
        return {}
    return {'date': day, 'dead': set(data.get('dead') or []), 'alive': dict(data.get('alive') or {})}


def _dead_path():
    return kodi.profile_path('iptv', 'dead.json')


def load_dead(now=None):
    """{empreinte: heure} des chaînes trouvées mortes sur cette box depuis moins de 3 jours."""
    try:
        with open(_dead_path(), encoding='utf-8') as handle:
            data = json.load(handle)
    except (IOError, OSError, ValueError):
        return {}
    now = now or time.time()
    dead = {}
    for key, stamp in (data.get('dead') or {}).items():
        try:
            if now - float(stamp) < DEAD_MAX_AGE:
                dead[key] = float(stamp)
        except (TypeError, ValueError):
            continue
    return dead


def save_dead(channels, previous, now=None):
    """Note les chaînes que cette box vient de trouver mortes (et oublie celles qui remarchent).
    Seuls les vrais tests de la box comptent, pas les résultats repris de GitHub. Si presque tout a
    échoué, la connexion était sans doute en cause : rien n'est noté. Renvoie le nombre de chaînes notées."""
    now = now or time.time()
    tested = [c for c in channels if c.get('probe') and not c['probe'].get('checked')]
    failed = [c for c in tested if not c['probe'].get('ok')]
    if len(tested) >= 20 and len(failed) > 0.9 * len(tested):
        kodi.log('Analyse TV : presque tout a échoué, les chaînes mortes ne sont pas notées')
        return len(previous)
    from .store import _write, locked
    with locked(_dead_path()):
        dead = dict(previous)
        # Chaînes notées mortes pendant l'analyse (chaîne ouverte et arrêtée par la box) : gardées.
        for key, stamp in load_dead(now).items():
            if stamp > dead.get(key, 0):
                dead[key] = stamp
        for channel in tested:
            key = iptv.url_key(channel['url'])
            if channel['probe'].get('ok'):
                dead.pop(key, None)
            else:
                dead[key] = now
        _write(_dead_path(), {'time': int(now), 'dead': dead})
    return len(dead)


# --- Chaîne qui ne s'ouvre pas sur cette box -------------------------------------------------------

OPEN_PROBE_TIMEOUT = 7          # s par requête du test fait pendant qu'une chaîne s'ouvre


def channel_by_name(name, text=None):
    """La chaîne de la liste de la TV qui porte ce nom (comme parse_m3u la donne), ou None."""
    from . import tvfav
    wanted = tvfav.key(name)
    if not wanted:
        return None
    text = _read_text(_paths()[0]) if text is None else text
    def bare(label):
        return (label or '').lstrip(u'\u2605 ').strip()      # « ★ TVM » de la TV = « TVM » de la liste
    exact, close = [], []
    for block in tvtools.parse_blocks(text or '')[1]:
        label = iptv.split_extinf(block[0])[1]
        if bare(label) == bare(name):
            exact.append(block)
        elif tvfav.key(label) == wanted:
            close.append(block)
    # Même nom simplifié pour deux chaînes (TVM de Madagascar et de Malte, 720p et 1080p) : sans le
    # nom exact, on ne devine pas, la mauvaise adresse serait testée (et peut-être retirée).
    blocks = exact if len(exact) == 1 else (close if not exact and len(close) == 1 else [])
    if not blocks:
        return None
    found = iptv.parse_m3u('#EXTM3U\n' + '\n'.join(blocks[0]))
    return found[0] if found else None


def address_of(name):
    """Adresse d'une chaîne de la TV, trouvée sans relire toute la liste (elle s'ouvre en ce moment même)."""
    text = _read_text(_paths()[0]) or ''
    mark = ',%s\n' % name
    at = text.find(mark)
    if at < 0 or text.find(mark, at + 1) >= 0:            # nom écrit autrement, ou deux fois
        return (channel_by_name(name, text) or {}).get('url') or ''
    lines = text[at + len(mark):at + len(mark) + 8000].splitlines()
    return next((line.strip() for line in lines if line.strip() and not line.startswith('#')), '')


def check_channel(name, timeout=OPEN_PROBE_TIMEOUT):
    """(chaîne, résultat du test) : la box teste elle-même le flux d'une chaîne de la TV.
    (None, None) si la chaîne n'est pas dans la liste ou ne se teste pas (plugin://, rtmp…)."""
    try:
        channel = channel_by_name(name)
    except Exception as error:
        kodi.log('Chaîne %s : liste illisible (%s)' % (name, error), xbmc.LOGWARNING)
        return None, None
    if not channel or not iptv.testable(channel.get('url')):
        return None, None
    return channel, iptv.probe(channel, timeout=timeout)


def protected_channel(channel, favourites=None, starred=None):
    """Chaîne principale ★ ou d'un pays favori (Madagascar) : jamais retirée sur un seul échec,
    elle est retestée à chaque analyse (une chaîne locale peut avoir une panne passagère). Un direct
    officiel sur YouTube ne l'est pas non plus : la chaîne n'émet peut-être pas à cette heure-ci."""
    if iptv.official(channel):
        return True
    from . import tvfav
    if favourites is None or starred is None:
        favourites, _, starred = _order_prefs()
    countries = set(c.strip().lower() for c in favourites if c and c.strip())
    keys = set(tvfav.key(n) for n in starred or ())
    return tvfav.key(channel.get('name')) in keys or iptvorg.country_of(channel) in countries


SUSPECT_GAP = 600                     # deux échecs à 10 min d'écart au moins (une panne passagère passe)


def sure_dead(result):
    """Échec qui dit que la chaîne n'existe plus (404, 410, une page au lieu d'une vidéo), et pas
    seulement qu'elle a mis trop de temps à répondre."""
    error = str((result or {}).get('error') or '')
    return error in ('404', '410') or error in iptv.CONTENT_ERRORS


def second_failure(channel, now=None):
    """Délai dépassé : True au second échec seulement (à plus de 10 min du premier, en 3 jours)."""
    from .store import _write, locked
    now = now or time.time()
    path = kodi.profile_path('iptv', 'suspects.json')
    key = iptv.url_key(channel['url'])
    with locked(path):
        try:
            with open(path, encoding='utf-8') as handle:
                known = json.load(handle)
        except (IOError, OSError, ValueError):
            known = {}
        known = {k: t for k, t in known.items() if isinstance(t, (int, float)) and now - t < DEAD_MAX_AGE} \
            if isinstance(known, dict) else {}
        first = known.get(key)
        if first is None:
            known[key] = now
        elif now - first >= SUSPECT_GAP:
            known.pop(key)
        _write(path, known)
    return first is not None and now - first >= SUSPECT_GAP


def note_dead_here(channel, now=None):
    """La box vient de vérifier qu'une chaîne ne marche pas depuis sa connexion (bloquée hors de son
    pays, ou serveur en panne) : notée morte pour 3 jours et retirée de la TV. La prochaine mise à
    jour de la liste reprend une autre adresse de la même chaîne s'il y en a une. Les chaînes
    principales ★ et celles des pays favoris restent. True si la chaîne a été retirée."""
    if protected_channel(channel):
        return False
    now = now or time.time()
    from .store import _write, locked
    with locked(_dead_path()):
        dead = load_dead(now)
        dead[iptv.url_key(channel['url'])] = now
        _write(_dead_path(), {'time': int(now), 'dead': dead})
    report = _read_report()
    if report and report.get('raketa_version'):
        report['raketa_version'] = ''       # la liste GitHub sera reprise (sans cette adresse) au repos
        _write(_paths()[1], report)
    tvtools.publish()
    request_tv_reload('chaîne %s morte ici' % channel.get('name', '?'))
    kodi.log('Chaîne %s : ne marche pas depuis cette box, retirée pour 3 jours' % channel.get('name', '?'))
    return True


def dead_here_keys(now=None):
    """Empreintes des chaînes mortes sur cette box (moins de 3 jours)."""
    return set(load_dead(now))


def skip_known(channels, tested, dead, favourites=(), starred=()):
    """(chaînes à tester ou déjà prêtes, nombre de chaînes mortes écartées sans test).
    Mortes sur cette box il y a moins de 3 jours, ou mortes cette nuit chez GitHub : pas retestées.
    Celles qui marchent chez GitHub reprennent son résultat. Les chaînes principales ★ sont toujours
    testées, et celles des pays favoris (Madagascar) gardent leur test sur la box : une chaîne
    réservée au pays peut être bloquée chez GitHub et marcher ici."""
    def name_key(name):
        return iptv.channel_key((name or '').lstrip(u'\u2605 ').strip())
    starred_keys = set(name_key(name) for name in starred)
    countries = set(c.strip().lower() for c in favourites if c and c.strip())

    def mine(channel):
        return bool(starred_keys) and name_key(channel.get('name')) in starred_keys

    def local(channel):
        return mine(channel) or iptv.official(channel) or iptvorg.country_of(channel) in countries
    # Chaînes de la liste Raketa Flow : déjà jugées par GitHub, mais mortes depuis cette box (bloquées
    # ici) : écartées avant le choix entre adresses, pour qu'une autre adresse de la chaîne soit prise.
    before = len(channels)
    channels = [c for c in channels if not ((c.get('probe') or {}).get('checked')
                                            and iptv.url_key(c.get('url')) in dead and not local(c))]
    own_checked = before - len(channels)
    # Les chaînes ★ et celles des pays favoris (Madagascar) sont retestées à chaque analyse : un
    # seul échec (panne passagère) ne les retire pas 3 jours.
    channels, own = iptv.known_results(channels, dead=dead, protect=local)
    own += own_checked
    github = 0
    if tested:
        channels, github = iptv.known_results(channels, tested.get('dead') or (), tested.get('alive'),
                                              tested.get('date', ''), protect=local)
    if own or github:
        kodi.log('Analyse TV : %d chaînes mortes non retestées (%d sur cette box, %d chez GitHub)'
                 % (own + github, own, github))
    return channels, own + github


def raketa_source():
    """(nom, adresse) de la liste Raketa Flow choisie dans Réglages > TV, None si désactivée."""
    choice = kodi.setting_int('iptv_raketa', 0)
    if choice not in (0, 1):
        return None
    if choice == 1 and kodi.setting_bool('iptv_mg_empty', False):
        choice = 0                       # aucune chaîne gratuite de Madagascar en ce moment (note_mg_list)
    filename, label_id = RAKETA_LISTS[choice]
    return ('%s · %s' % (T(33185), T(label_id)), RAKETA_LIST_BASE + filename)


def note_mg_list(report):
    """« Madagascar seulement » alors que GitHub n'en trouve aucune qui marche : la TV serait vide et
    l'analyse recommencerait toutes les heures. La liste complète est prise en attendant, et la liste
    Madagascar revient d'elle-même dès qu'elle a une chaîne. True si le choix change."""
    if not report or 'madagascar' not in report:
        return False
    empty = not (report.get('madagascar') or {}).get('found')
    if kodi.setting_int('iptv_raketa', 0) != 1 or empty == kodi.setting_bool('iptv_mg_empty', False):
        return False
    kodi.set_setting('iptv_mg_empty', 'true' if empty else 'false')
    kodi.log('Liste Madagascar %s' % ('vide aujourd\'hui : liste complète en attendant' if empty else 'de nouveau remplie'))
    if empty:
        kodi.notify(T(33484), ms=9000)
    return True


def raketa_report(timeout=15):
    """Rapport de la liste Raketa Flow publiée par GitHub ({} s'il est illisible)."""
    try:
        report = json.loads(iptv.load_playlist(RAKETA_REPORT, timeout=timeout))
    except Exception as error:
        kodi.log('Rapport de la liste Raketa Flow illisible : %s' % error, xbmc.LOGWARNING)
        return {}
    return report if isinstance(report, dict) else {}


def covered_in(report):
    """Adresses des listes que GitHub a lues et testées (d'après son rapport)."""
    return set((s.get('url') or '').strip() for s in report.get('sources') or []
               if s.get('channels') and not s.get('error') and s.get('read_from') == 'url')


def raketa_covered(timeout=15):
    """Adresses des listes que GitHub a lues et testées cette nuit (rapport de la liste Raketa Flow)."""
    return covered_in(raketa_report(timeout))


def list_version(report):
    """Version de la liste GitHub : l'heure de sa construction (ou, pour les plus anciennes, le jour)."""
    return str(report.get('time') or report.get('date') or '')


def local_filter(favourites, starred):
    """Chaîne ★ ou d'un pays favori (Madagascar) : testée sur la box même si GitHub l'a jugée."""
    def name_key(name):
        return iptv.channel_key((name or '').lstrip(u'\u2605 ').strip())
    starred_keys = set(name_key(name) for name in starred)
    countries = set(c.strip().lower() for c in favourites if c and c.strip())

    def local(channel):
        return ((bool(starred_keys) and name_key(channel.get('name')) in starred_keys)
                or iptvorg.country_of(channel) in countries)
    return local


def previous_channels(names, sources=()):
    """Chaînes de ces listes dans la dernière analyse (fichier de toutes les chaînes qui marchaient).
    sources : listes réglées [(nom, adresse)] ; une liste renommée depuis est reconnue à son adresse."""
    text = _read_text(tvtools.all_path())
    if not text:
        return []
    now, urls = dict((url, name) for name, url in sources), dict(sources)
    wanted, found = dict((name, name) for name in names), []
    for old in _read_report().get('sources') or []:
        name = now.get(old.get('url'))
        if name in names and old.get('name') not in urls:
            wanted[old.get('name')] = name
    for channel in iptv.parse_m3u(text, ''):
        source = wanted.get((channel.get('attrs') or {}).get('raketa-source', ''))
        if source:
            channel.update(source=source, source_url=urls.get(source, ''))
            found.append(channel)
    return found


def plan_tests(channels, favourites, lang, limit, cap, starred=(), trust_old=True):
    """(chaînes gardées, laissées de côté). Les chaînes déjà testées par GitHub passent hors du
    plafond de tests (elles ne coûtent rien) mais sous un plafond plus large, pour une TV légère.
    trust_old : un vieux test de GitHub vaut mieux que rien (non si l'on a demandé de tout retester ici)."""
    pending, rest = iptvorg.test_order([c for c in channels if 'probe' not in c], favourites, lang,
                                       limit, favourite_names=starred)
    skipped, old = [], False
    for channel in rest:
        # Liste de GitHub pas refaite depuis une semaine : ce que la box n'a pas le temps de retester
        # garde son dernier résultat, au lieu de disparaître d'un coup (4 000 chaînes).
        stale = iptv.checked_probe(channel, any_age=True) if trust_old else None
        if stale:
            channel['probe'], old = stale, True
        else:
            skipped.append(channel)
    waiting = set(id(c) for c in pending)
    if old:                    # reprises en plus de celles que la box teste : le tout reste léger
        cap = max(1, cap - len(pending))
    ready, over = iptvorg.test_order([c for c in channels if 'probe' in c and id(c) not in waiting], favourites,
                                     lang, cap, favourite_names=starred)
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
    which = dialog.select(T(33182).split(' (')[0], [T(label_id) for _, label_id in RAKETA_LISTS])
    if which < 0:
        return
    added = add_raketa_list(which)
    if dialog.yesno(kodi.NAME, T(32630) % added):
        iptv_scan(background=True, interactive=True)


def iptv_apply():
    m3u_path, _ = _paths()
    if os.path.exists(m3u_path):
        epg = kodi.setting('iptv_epg').strip()
        try:
            guide = prepare_guide(epg, _read_text(m3u_path)) if epg else ''
        except (GuideFailed, InterruptedError):
            guide = _guide_or(epg)
        configure_pvr(m3u_path, guide)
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


def _repair_would_disturb():
    """Réparer la TV redémarre IPTV Simple. Jamais pendant une lecture ; sur une page TV seulement
    si elle est vide : il n'y a alors rien à faire défiler, la TV est justement cassée (c'est là
    que l'utilisateur attend la réparation)."""
    if xbmc.getCondVisibility('Player.HasMedia'):
        return True
    return bool(xbmc.getCondVisibility('PVR.HasTVChannels')) and tv_in_use()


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
        repair_modules()
        if (kodi.has_addon(PVR_ID) and not _pvr_uses(m3u_path) and not _repair_would_disturb()
                and not pvr_has_own_list() and not instance_switched_off()):
            kodi.log('IPTV Simple ne lisait pas la liste de Raketa Flow (éteint ou instance éteinte) : '
                     'TV réparée')
            configure_pvr(m3u_path, current_guide())
            from . import problems
            problems.note_fix(T(33410))
        return False
    if pvr_has_own_list():
        return False
    if xbmc.getCondVisibility('PVR.HasTVChannels') or not kodi.has_addon(PVR_ID):
        return False
    if not kodi.addon_enabled(PVR_ID):
        return False
    if _wait_tv_loaded(20) is None:      # (aucune liste à charger, mais peut-être un guide)
        return False
    if _tv_loading() and _load_limit() > TV_START_WAIT:
        return False                     # guide complet en ligne : l'éteindre maintenant arrêterait Kodi
    _switch_off_tv()
    kodi.log('IPTV Simple éteint : pas encore de chaîne prête (la TV démarrera avec les premières)')
    return True


TV_WINDOWS = ('TVChannels', 'TVGuide')
TV_WAITING = 'raketa.tv.waiting'


def _where():
    """Page affichée : fenêtre et rubrique de l'accueil."""
    return xbmcgui.getCurrentWindowId(), kodi.HOME.getProperty('raketa.section')


def _busy_screen():
    """Vidéo en cours, lancement en cours, dernier appui sur « TV »."""
    return (bool(xbmc.getCondVisibility('Player.HasMedia')), kodi.HOME.getProperty('raketa.loading.title'),
            kodi.HOME.getProperty(TV_WAITING))


def tv_wait(window='TVChannels', wait=20):
    """Menu TV ou Guide alors qu'IPTV Simple est éteint (aucune chaîne prête) : on dit où on en
    est au lieu du message de Kodi « Aucune extension enregistreur vidéo activée »."""
    window = window if window in TV_WINDOWS else TV_WINDOWS[0]
    if _scan_running() and not has_channels():
        xbmcgui.Dialog().ok(kodi.NAME, T(33180) % (kodi.HOME.getProperty(SCAN_TEXT) or T(32602)))
        return 'scanning'
    if has_channels():
        # (TV à réparer : une vingtaine de secondes, le message reste pendant ce temps)
        kodi.notify(T(33181), ms=4000 if _pvr_uses(_paths()[0]) else 20000)
        monitor = kodi.monitor()
        aborted = False
        kodi.HOME.setProperty(TV_WAITING, '%f' % time.time())
        where, busy_screen = _where(), _busy_screen()
        tv_gate()                        # liste prête : IPTV Simple est réglé et rallumé (ça peut attendre un peu)

        def moved_on():
            # Parti ailleurs, vidéo lancée, ou autre appui sur « TV » : la page TV ne s'ouvre plus toute
            # seule (elle arrivait jusqu'à 40 s après, et arrêtait le film commencé entre-temps).
            return _where() != where or _busy_screen() != busy_screen
        for attempt in range(2):
            for _ in range(wait * 2):
                if xbmc.getCondVisibility('PVR.HasTVChannels'):
                    break
                if moved_on():
                    return 'left'
                if monitor.waitForAbort(0.5):
                    aborted = True
                    break
            if xbmc.getCondVisibility('PVR.HasTVChannels') or aborted or attempt:
                break
            # Toujours aucune chaîne. IPTV Simple allumé sur la bonne liste : il charge encore (longue
            # liste, petite box), on attend sans le couper. Éteint ou sur une autre liste : relancé,
            # une fois toutes les 5 min au plus.
            if not _restart_allowed(m3u_ready=_paths()[0]):
                continue
            restart_tv('aucune chaîne après %d s' % wait)
        if moved_on():
            return 'left'
        xbmc.executebuiltin('ActivateWindow(%s)' % window)
        return 'opened'
    if pvr_has_own_list() and kodi.addon_enabled(PVR_ID):
        xbmc.executebuiltin('ActivateWindow(%s)' % window)   # sa propre liste : elle charge encore
        return 'opened'
    iptv_scan(background=True, interactive=True)    # pas de liste : en ajouter ; sinon analyser
    return 'scan'


TV_RESTARTED = 'raketa.tv.restarted'


def _restart_allowed(m3u_ready, now=None):
    """tv_wait : relancer IPTV Simple n'aide que s'il est éteint ou ne lit pas la liste."""
    now = time.time() if now is None else now
    started = kodi.HOME.getProperty(TV_STARTED)
    if kodi.addon_enabled(PVR_ID) and _pvr_uses(m3u_ready) and (
            not started or now - float(started) < (_on_limit() or (0, TV_START_WAIT))[1]):
        return False                     # elle charge encore ; toujours vide bien après sa relance : relancée
    last = kodi.HOME.getProperty(TV_RESTARTED)
    if last and now - float(last) < 300:
        return False
    kodi.HOME.setProperty(TV_RESTARTED, '%d' % now)
    return True


def pvr_has_own_list():
    """IPTV Simple réglé par l'utilisateur hors de Raketa Flow (liste de son fournisseur)."""
    folder = xbmcvfs.translatePath('special://profile/addon_data/%s/' % PVR_ID)
    paths = list(_instance_files(folder).values()) + [os.path.join(folder, 'settings.xml')]
    return iptv.own_list_in((_read_text(p) or '' for p in paths), INSTANCE_NAME)


def configure_pvr(m3u_path, epg_url):
    """Crée (ou met à jour) une instance « Raketa TV » d'IPTV Simple qui lit la liste filtrée."""
    if not kodi.has_addon(PVR_ID):
        from . import partners
        if not partners.install_addon(PVR_ID, timeout=180, own_progress=True):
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
    # Instance « Raketa TV » éteinte à la main : sa liste est mise à jour, mais elle reste éteinte et
    # la TV n'est pas relancée (Kodi n'éteint jamais une instance tout seul).
    own_text = next((texts[n] for n in files if files[n] == target), '')
    keep_off = '>%s<' % INSTANCE_NAME in own_text and '>false<' in _enabled_line(own_text)
    for number, path in files.items():
        # Une autre instance sans liste ne peut que faire échouer le démarrage de la TV : éteinte.
        text = texts[number]
        if path != target and not iptv.instance_has_list(text) and '>false<' not in _enabled_line(text):
            iptv.write_text(path, iptv.disable_instance(text))
            kodi.log('IPTV Simple : instance vide %d éteinte' % number)
    values = [
        ('kodi_addon_instance_name', INSTANCE_NAME),
        ('kodi_addon_instance_enabled', 'false' if keep_off else 'true'),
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
    iptv.write_text(target, '\n'.join(body) + '\n')    # d'un coup : jamais un réglage à moitié écrit
    if keep_off:
        kodi.log('IPTV Simple : instance « %s » éteinte à la main, laissée éteinte' % INSTANCE_NAME)
        return True
    # Redémarrer l'add-on pour qu'il relise ses instances (un seul démarrage s'il était éteint).
    # Une marque sur le disque pendant l'arrêt : si Kodi est coupé à ce moment-là, la TV est
    # rallumée au démarrage suivant (resume_pvr) au lieu de rester éteinte.
    if _being_restarted():
        # Déjà éteinte par un autre appel, qui va la rallumer : elle lira ce qui vient d'être écrit. (Deux
        # relances mêlées, et Kodi ferme IPTV Simple pendant qu'il démarre : il s'arrête net.)
        kodi.log('IPTV Simple configuré, sa relance est déjà en cours : %s' % target)
        return True
    running = kodi.addon_enabled(PVR_ID)
    if running:
        waited = _wait_tv_loaded()
        if waited is None or _being_restarted():              # (Kodi se ferme ; ou relancée par un autre appel)
            return True
        if waited and _tv_watched():
            # Pendant cette attente, une chaîne, un film ou la page TV a été ouvert : relue plus tard.
            from . import tvfav
            tvfav.reload_soon('liste changée pendant que la TV démarrait', 5)
            kodi.log('IPTV Simple configuré, relu dès que la TV ne sert plus : %s' % target)
            return True
    kodi.HOME.setProperty(TV_RESTARTING, '%.3f' % time.monotonic())
    _mark_restart(True)
    if running:
        seen = _tv_seen()
        kodi.jsonrpc('Addons.SetAddonEnabled', {'addonid': PVR_ID, 'enabled': False})
        gone = _wait_tv_stopped(seen)
    else:
        gone = _wait_since_off()
    if not gone:
        # Service arrêté (mise à jour) ou Kodi qui se ferme : la rallumer sans savoir si Kodi l'a lâchée pourrait
        # l'arrêter net. Les deux marques restent : la suite se fait au service suivant (tv_upkeep, resume_pvr).
        return True
    _note_tv_on()                                             # (avant l'ordre : elle charge dès qu'il est donné)
    kodi.HOME.clearProperty(TV_RESTARTING)                    # (avant aussi : ce qui s'écrit après demande sa relance)
    kodi.jsonrpc('Addons.SetAddonEnabled', {'addonid': PVR_ID, 'enabled': True})
    _mark_restart(False)
    kodi.HOME.setProperty(TV_STARTED, '%d' % time.time())     # le service vérifie que les chaînes arrivent
    kodi.log('IPTV Simple configuré : %s' % target)
    return True


# (Durées comptées à l'horloge de la box depuis son allumage : l'heure affichée saute quand elle se met à l'heure.)
TV_RESTARTING = 'raketa.tv.restarting'  # IPTV Simple est éteint, et sera rallumé : depuis quand
TV_STARTED = 'raketa.tv.started'       # heure de la dernière relance d'IPTV Simple (à vérifier)
TV_AGAIN = 'raketa.tv.again'           # heure de la seconde relance, quand la TV est restée vide
TV_ON = 'raketa.tv.on'                 # moment où IPTV Simple a été allumé (il charge sa liste et son guide)
TV_OFF = 'raketa.tv.off'               # moment où il a été éteint, sans être rallumé
TV_STOP_WAIT = 90                      # s laissées à Kodi pour commencer à arrêter la TV avant de la rallumer
TV_STOP_MORE = 4                       # s de plus, chaînes parties : Kodi finit de fermer la TV
TV_EMPTY_WAIT = 20                     # s quand la TV était vide : rien ne montre que Kodi a traité l'arrêt
TV_START_WAIT = 90                     # s laissées à la TV pour montrer ses chaînes
TV_ONLINE_GUIDE = 300                  # s quand elle doit télécharger elle-même un guide complet


def _restarting_for():
    """Depuis combien de secondes une relance d'IPTV Simple est en cours. -1 : aucune."""
    try:
        return max(0.0, time.monotonic() - float(kodi.HOME.getProperty(TV_RESTARTING)))
    except (TypeError, ValueError):
        return -1


def _load_limit():
    """Temps laissé à IPTV Simple pour charger sa liste et son guide."""
    online = str(current_guide() or '').lower().startswith(('http://', 'https://'))
    return TV_ONLINE_GUIDE if online or pvr_has_own_list() else TV_START_WAIT     # (sa liste à lui : guide inconnu)


def _note_tv_on():
    """Heure, et temps qu'il lui faut avec le guide lu à ce moment-là (il peut changer pendant qu'elle charge)."""
    kodi.HOME.setProperty(TV_ON, '%.3f@%d' % (time.monotonic(), _load_limit()))


def _has_a_list():
    """IPTV Simple a une liste à lire (sans liste, il ne charge rien et peut être éteint tout de suite)."""
    return _pvr_uses(_paths()[0]) or pvr_has_own_list()


def note_tv_at_start():
    """Démarrage de Kodi : il allume IPTV Simple lui-même, qui charge en ce moment."""
    if not kodi.HOME.getProperty(TV_ON) and kodi.has_addon(PVR_ID) and kodi.addon_enabled(PVR_ID) and _has_a_list():
        _note_tv_on()


def tv_busy():
    """IPTV Simple charge, ou est en train d'être relancé : rien ne doit toucher aux extensions TV de Kodi."""
    return _being_restarted() or _tv_loading()


def note_tv_reloaded():
    """Une autre extension TV vient d'être éteinte ou allumée : Kodi referme et rouvre alors toutes celles qui
    marchent, IPTV Simple compris, qui recharge tout. True s'il est concerné."""
    if not kodi.has_addon(PVR_ID) or not kodi.addon_enabled(PVR_ID) or not _has_a_list():
        return False
    _note_tv_on()
    return True


def _on_limit():
    """(secondes depuis qu'IPTV Simple a été allumé, temps qu'il lui faut), ou None."""
    try:
        since, _, limit = kodi.HOME.getProperty(TV_ON).partition('@')
        return max(0.0, time.monotonic() - float(since)), int(limit)
    except (TypeError, ValueError):
        return None


def _tv_loading():
    """IPTV Simple charge sa liste et son guide. L'éteindre à ce moment-là arrête Kodi net (défaut d'IPTV Simple,
    vérifié dans Kodi 21) : Kodi ne montre ses chaînes qu'une fois le chargement fini."""
    if not kodi.addon_enabled(PVR_ID):
        return False
    lit = _on_limit()
    if not lit or lit[0] >= lit[1]:
        return False
    if not xbmc.getCondVisibility('PVR.HasTVChannels'):
        return True
    # Chaînes d'une autre source (extension TV, liste de l'utilisateur) : elles ne disent pas que la nôtre a fini.
    return pvr_has_own_list() or any(addon != PVR_ID for addon in _tv_clients())


def _wait_tv_loaded(most=TV_ONLINE_GUIDE):
    """Attend qu'IPTV Simple ait fini de charger, `most` secondes au plus. Renvoie les tours attendus (0 : il ne
    chargeait pas), ou None si Kodi se ferme."""
    monitor = kodi.monitor()
    for turn in range(most * 2):
        if not _tv_loading():
            return turn
        if monitor.waitForAbort(0.5):
            return None
    return most * 2


def _tv_asked():
    """« TV » vient d'être appuyé : sa page s'ouvre dès que les chaînes arrivent."""
    try:
        return abs(time.time() - float(kodi.HOME.getProperty(TV_WAITING))) < TV_START_WAIT
    except (TypeError, ValueError):
        return False


def _tv_watched():
    """Une vidéo joue, ou une page TV est ouverte (ou va l'être) sur ses chaînes. Vide, elle peut être relancée."""
    return bool(xbmc.getCondVisibility('Player.HasMedia')) \
        or bool(xbmc.getCondVisibility('PVR.HasTVChannels') and (tv_in_use() or _tv_asked()))


def _tv_clients():
    """Extensions TV que Kodi a en main. [] quand il arrête la TV, ou qu'elle est arrêtée."""
    try:                                  # (en direct : TV arrêtée, Kodi répond une erreur, sans intérêt au journal)
        found = json.loads(xbmc.executeJSONRPC('{"jsonrpc": "2.0", "id": 1, "method": "PVR.GetClients"}'))
        return [client.get('addonid') for client in found['result']['clients']]
    except (KeyError, TypeError, ValueError, AttributeError):
        return []


def _tv_seen():
    """Kodi a IPTV Simple en main : on verra donc quand il l'aura arrêté. (Pas « a-t-il des chaînes ? » : elles
    peuvent venir d'une autre extension TV.)"""
    return PVR_ID in _tv_clients()


def _switch_off_tv():
    kodi.HOME.setProperty(TV_OFF, '%.3f' % time.monotonic())
    kodi.jsonrpc('Addons.SetAddonEnabled', {'addonid': PVR_ID, 'enabled': False})


def _wait_since_off():
    """Avant de rallumer IPTV Simple éteint il y a un instant (premières chaînes d'une analyse) : le temps que Kodi
    ait traité l'arrêt, sinon il fait les deux à la file. False : service arrêté."""
    try:
        rest = TV_EMPTY_WAIT - (time.monotonic() - float(kodi.HOME.getProperty(TV_OFF)))
    except (TypeError, ValueError):
        return True
    return rest <= 0 or not kodi.monitor().waitForAbort(rest)


def _being_restarted():
    return 0 <= _restarting_for() < TV_STOP_WAIT + TV_STOP_MORE + 15


def tv_work():
    """Le service a-t-il quelque chose à faire pour la TV (relecture demandée, relance à vérifier) ?"""
    from . import tvfav
    return any(kodi.HOME.getProperty(name)
               for name in (tvfav.RELOAD_PROPERTY, TV_RELOAD, TV_STARTED, TV_RESTARTING))


def tv_upkeep():
    """Ce travail, dans son propre fil : relancer la TV attend plusieurs secondes, et le service doit suivre
    tout de suite un film lancé à ce moment-là."""
    from . import tvfav
    if _being_restarted():
        return
    if _restarting_for() >= 0:
        kodi.HOME.clearProperty(TV_RESTARTING)       # l'appel qui la relançait a été tué : rallumée
        resume_pvr()
    for work in (tvfav.reload_if_due,                # favoris, choix ou analyse : relue hors des pages TV
                 reload_tv_if_due,                   # nouvelle liste ou guide du jour : TV relue au repos
                 check_tv_started):                  # relancée mais restée vide : une seconde relance
        try:
            work()
        except Exception as error:
            kodi.log('TV : %s' % error, xbmc.LOGWARNING)


def _wait_tv_stopped(seen):
    """Kodi arrête la TV en tâche de fond. Rallumée avant la fin de l'arrêt, elle reste vide jusqu'au
    prochain démarrage. Pire, sur une box occupée, Kodi fait l'arrêt et la relance à la file : IPTV Simple est
    fermé pendant qu'il démarre, et Kodi s'arrête net. On attend donc que Kodi n'ait plus la TV en main, puis
    qu'il ait fini de la fermer. seen : il l'avait en main avant l'ordre (sinon, rien à observer).
    False : service arrêté (ou Kodi qui se ferme) avant d'en être sûr."""
    monitor = kodi.monitor()
    if not seen:
        return not monitor.waitForAbort(TV_EMPTY_WAIT)
    for _ in range(TV_STOP_WAIT * 2):
        if monitor.waitForAbort(0.5):
            return False
        if not _tv_seen():
            break
    return not monitor.waitForAbort(TV_STOP_MORE)


def check_tv_started(now=None):
    """Service : la TV relancée a-t-elle ses chaînes ? Sinon, une seconde relance (une par 30 min)."""
    started = kodi.HOME.getProperty(TV_STARTED)
    if not started:
        return False
    now = time.time() if now is None else now
    if xbmc.getCondVisibility('PVR.HasTVChannels'):
        kodi.HOME.clearProperty(TV_STARTED)
        from . import tvfav
        tvfav._reload_home_row()         # la rangée TV de l'accueil suit la nouvelle liste
        return False
    if now - float(started) < (_on_limit() or (0, TV_START_WAIT))[1] or xbmc.getCondVisibility('Player.HasMedia') or _scan_running():
        return False
    kodi.HOME.clearProperty(TV_STARTED)
    again = kodi.HOME.getProperty(TV_AGAIN)
    if (again and now - float(again) < 1800) or not has_channels() or not kodi.addon_enabled(PVR_ID) \
            or pvr_has_own_list() or instance_switched_off():
        return False
    kodi.HOME.setProperty(TV_AGAIN, '%d' % now)
    kodi.log('TV toujours vide %d s après sa relance : relancée une seconde fois' % (now - float(started)),
             xbmc.LOGWARNING)
    return configure_pvr(_paths()[0], current_guide())


def _restart_mark():
    return kodi.profile_path('tv_restarting')


def _mark_restart(on):
    try:
        if on:
            with open(_restart_mark(), 'w') as handle:
                handle.write('%d' % time.time())
        elif os.path.exists(_restart_mark()):
            os.remove(_restart_mark())
    except OSError as error:
        kodi.log('TV, marque de relance : %s' % error, xbmc.LOGWARNING)


def resume_pvr():
    """Démarrage du service : Kodi a été coupé pendant une relance d'IPTV Simple (éteint puis pas
    rallumé). La TV est rallumée. Renvoie True si c'était le cas."""
    if not os.path.exists(_restart_mark()) or _being_restarted():
        return False                     # (relance commencée avant une mise à jour de Raketa Flow : tv_upkeep la finit)
    _mark_restart(False)
    if not kodi.has_addon(PVR_ID) or kodi.addon_enabled(PVR_ID):
        return False
    _note_tv_on()
    kodi.jsonrpc('Addons.SetAddonEnabled', {'addonid': PVR_ID, 'enabled': True})
    kodi.log('TV rallumée : Kodi avait été coupé pendant sa relance')
    return True
