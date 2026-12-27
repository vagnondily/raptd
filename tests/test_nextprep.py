# -*- coding: utf-8 -*-
"""Tests 2.11 (sans Kodi) : « Suivant » pendant une vidéo. Elle continue pendant que la suite se
prépare (petite jauge ronde en haut à droite), puis la suite la remplace.
python3 -m pytest tests"""
import os
import sys
import time
import types

HERE = os.path.dirname(__file__)
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, '..', 'plugin.video.raketaflow', 'resources', 'lib'))
import test_elementum  # noqa: E402,F401  (modules xbmc* factices, xbmc.Player dérivable)
del test_elementum

from raketa import perf, player, service, store  # noqa: E402

NEXT_URL = 'plugin://plugin.video.raketaflow/?a=play&k=episode&id=123&t=Lanterns&s=1&e=6'
NEXT_KEY = store.work_key('episode', 'Lanterns', None, '123', 1, 6)
TEXTS = {33232: 'Préparation de l’épisode suivant', 33233: 'Préparation de la suite',
         33234: 'déjà en préparation', 33235: 'Vidéo arrêtée : %s', 33236: 'Aucun lien pour %s',
         32775: 'Saison %d · Épisode %d', 32322: 'Recherche de « %s »…', 32301: 'Lancement…',
         32307: 'vStream manque', 32305: 'S%02dE%02d', 33237: 'La suite est prête'}


class _Home(object):
    def __init__(self):
        self.props = {}

    def getProperty(self, key):
        return self.props.get(key, '')

    def setProperty(self, key, value):
        self.props[key] = value

    def clearProperty(self, key):
        self.props.pop(key, None)


class _Video(object):
    """Lecteur factice : l'épisode en cours, à 10 min sur 40."""

    def __init__(self):
        self.on, self.position, self.total, self.stops = True, 600.0, 2400.0, 0

    def isPlaying(self):
        return self.on

    def isPlayingVideo(self):
        return self.on

    def getTime(self):
        return self.position

    def getTotalTime(self):
        return self.total

    def stop(self):
        self.stops += 1
        self.on = False


class _Bar(object):
    made = []

    def __init__(self):
        self.closed = False
        _Bar.made.append(self)

    def create(self, heading, message=''):
        self.heading = heading

    def update(self, percent=0, heading=None, message=None):
        pass

    def close(self):
        self.closed = True


class _Monitor(object):
    def abortRequested(self):
        return False

    def waitForAbort(self, seconds=0):
        return False


class _Flow(object):
    """Tout ce que la préparation touche, enregistré."""

    def __init__(self, monkeypatch, ranked=None):
        self.home = _Home()
        self.video = _Video()
        self.notes, self.started, self.searches, self.elementum, self.gauge_seen = [], [], [], [], []
        self.ranked = [{'path': 'http://host/ep6.mp4', 'host': 'uqload'}] if ranked is None else ranked
        self.on_search = self.after_check = None
        _Bar.made = []
        mp = monkeypatch
        mp.setattr(player.kodi, 'HOME', self.home)
        mp.setattr(player.kodi, 'log', lambda *a, **k: None)
        mp.setattr(player.kodi, 'notify', lambda text, *a, **k: self.notes.append(text))
        mp.setattr(player.kodi, 'has_addon', lambda addon_id: True)
        mp.setattr(player.kodi, 'setting_bool', lambda key, default=False: default)
        mp.setattr(player, 'T', lambda number: TEXTS.get(number, str(number)))
        mp.setattr(player.xbmcgui, 'DialogProgressBG', _Bar, raising=False)
        mp.setattr(player.xbmc, 'Monitor', _Monitor, raising=False)
        mp.setattr(player._Gauge, 'HEARTBEAT', False)
        for name in ('_gather_details', '_complete_details', '_find_imdb'):
            mp.setattr(player, name, lambda info: info)
        mp.setattr(player, '_instant_source', lambda key, pref=None: None)
        mp.setattr(player, 'criteria_text', lambda: 'MULTI › VF')
        mp.setattr(player, '_resume_position', lambda key, info=None: 0)
        mp.setattr(player, '_asks_resume', lambda key: False)
        mp.setattr(player, '_playing_info', lambda: {'key': 'episode:current'})
        mp.setattr(player, 'find_ranked', self.find_ranked)
        mp.setattr(player, 'play_candidates', self.play_candidates)
        mp.setattr(player, 'try_elementum', lambda handle, info, resume_at=0, **k: self.elementum.append(info) and False)
        mp.setattr(player, '_all_failed', lambda *a: self.notes.append('all failed'))
        # Torrents : None = Elementum trop ancien pour une liste (son propre écran, comme avant).
        self.torrents = None
        mp.setattr(player, 'find_torrents_quiet', lambda *a, **k: self.torrents)
        mp.setattr(player, 'show_pref', lambda info: {})
        mp.setattr(player, 'elementum_for_next', lambda *a: True)
        player.set_next({'url': NEXT_URL, 'name': 'Mauvaise image', 'label': 'S1E6'}, 'ready')

    def find_ranked(self, work, key, progress=lambda t, p: None, should_stop=lambda: False, **kwargs):
        self.searches.append({'key': key, 'video_on': self.video.on, 'state': self.home.getProperty('raketa.next.state')})
        progress('Analyse des sites : 2/4', 40)
        self.gauge_seen.append(dict((k, v) for k, v in self.home.props.items() if k.startswith('raketa.nextprep')))
        if self.on_search:
            self.on_search()
            should_stop()
        if self.after_check:
            self.after_check()
        return list(self.ranked), [], 0, False

    def play_candidates(self, handle, candidates, work_info, resume_at=0, stop_first=False, report=None):
        gauge_left = any(k.startswith('raketa.nextprep') for k in self.home.props)
        self.started.append({'paths': [c['path'] for c in candidates], 'stop_first': stop_first,
                             'gauge_left': gauge_left, 'video_on': self.video.on,
                             'loading': self.home.getProperty('raketa.loading.title')})
        return True

    def run(self, auto=False, sleep=None, go=False):
        params = dict(player.parse_qsl(player.urlsplit(NEXT_URL).query))
        player._play_behind(params, auto, player=self.video, sleep=sleep or (lambda s: False), go=go)


class _Card(object):
    """Carte « La suite est prête » factice : answer = 'play', 'cancel' ou None (pas de réponse)."""
    made = []
    answer = 'play'

    def __init__(self, **attrs):
        self.__dict__.update(attrs)
        self.closed, self.result, self.mode_seen = False, None, None
        _Card.made.append(self)

    @classmethod
    def create(cls, **attrs):
        return cls(**attrs)

    def show(self):
        self.mode_seen = player.kodi.HOME.getProperty(player.PREP_MODE)
        if self.answer:
            self.result, self.closed = self.answer, True

    def close(self):
        self.closed = True


def _cards(monkeypatch, answer):
    import types
    fake = types.ModuleType('raketa.windows')       # (les vraies fenêtres ont besoin de Kodi)
    fake.UpNextDialog = _Card
    _Card.made, _Card.answer = [], answer
    monkeypatch.setitem(sys.modules, 'raketa.windows', fake)


# --- La jauge ----------------------------------------------------------------------------------

def test_gauge_image_follows_the_percentage_by_steps_of_five():
    assert player.gauge_arc(0) == 'gauge/arc_00.png'
    assert player.gauge_arc(42) == 'gauge/arc_08.png'
    assert player.gauge_arc(100) == 'gauge/arc_20.png'
    assert player.gauge_arc(140) == 'gauge/arc_20.png' and player.gauge_arc(-5) == 'gauge/arc_00.png'
    for step in range(21):           # chaque image existe dans le skin
        assert os.path.isfile(os.path.join(HERE, '..', 'skin.raketaflow', 'media', 'gauge', 'arc_%02d.png' % step))


def test_preparing_next_needs_a_recent_sign_of_life(monkeypatch):
    home = _Home()
    monkeypatch.setattr(player.kodi, 'HOME', home)
    assert not player.preparing_next()
    home.setProperty(player.PREP, 'Saison 1 · Épisode 6')
    home.setProperty(player.PREP_TOKEN, '%s@%.3f' % (NEXT_KEY, time.time()))
    home.setProperty(player.PREP_BEAT, str(time.time()))
    assert player.preparing_next() and player.preparing_next(NEXT_KEY)
    assert not player.preparing_next('episode:other')
    home.setProperty(player.PREP_BEAT, str(time.time() - player.PREP_ALIVE - 1))
    assert not player.preparing_next()                      # plus de signe de vie : disparue


def test_gauge_folds_into_a_thin_bar_after_a_few_seconds(monkeypatch):
    flow = _Flow(monkeypatch)
    now = [1000.0]
    gauge = player._Gauge('k@1', 'Préparation', 'Saison 1 · Épisode 6', clock=lambda: now[0])
    gauge.update(40, 'Analyse des sites : 2/4')
    assert flow.home.getProperty(player.PREP_MINI) == ''                  # d'abord la jauge entière
    assert flow.home.getProperty(player.PREP_BAR) == 'gauge/bar_08.png'
    now[0] += player.COLLAPSE_AFTER
    gauge.tick()                                                          # même sans nouvelle étape
    assert flow.home.getProperty(player.PREP_MINI) == '1'                 # repliée en fine barre
    gauge.update(60)
    assert flow.home.getProperty(player.PREP_MINI) == '1' and flow.home.getProperty(player.PREP_BAR) == 'gauge/bar_12.png'
    gauge.update(100, 'Lancement…', expand=True)                          # la suite part : jauge entière
    now[0] += 60
    gauge.tick()
    assert flow.home.getProperty(player.PREP_MINI) == ''
    gauge.close()
    assert not any(k.startswith('raketa.nextprep') for k in flow.home.props)
    for name in ['bar_track'] + ['bar_%02d' % step for step in range(21)]:
        assert os.path.isfile(os.path.join(HERE, '..', 'skin.raketaflow', 'media', 'gauge', name + '.png'))


def test_gauge_leaves_within_a_second_when_the_video_stops(monkeypatch):
    # vStream peut mettre une minute à répondre : la jauge n'attend pas la fin de la recherche.
    flow = _Flow(monkeypatch)
    stopped = [False]
    gauge = player._Gauge('%s@auto1' % NEXT_KEY, 'Préparation', 'Saison 1 · Épisode 6', mode='auto',
                          should_stop=lambda: stopped[0])
    gauge.update(30, 'Analyse des sites : 1/4')
    assert gauge.beat() and flow.home.getProperty(player.PREP) == 'Saison 1 · Épisode 6'
    stopped[0] = True
    assert not gauge.beat()                                               # le fil de la jauge s'arrête
    assert not any(k.startswith('raketa.nextprep') for k in flow.home.props)
    gauge.update(60, 'Analyse des sites : 3/4')                           # la recherche continue en silence
    assert not any(k.startswith('raketa.nextprep') for k in flow.home.props)
    gauge.close()                                                         # (fermée deux fois : sans erreur)


def test_service_search_stays_alive_after_next_took_its_gauge(monkeypatch):
    # « Suivant » suit la recherche du service : elle doit rester « en vie » même quand sa jauge a
    # cédé la place, sinon une seconde recherche partirait au bout de 30 s sur une petite box.
    flow = _Flow(monkeypatch)
    old = player._Gauge('%s@auto1' % NEXT_KEY, 'Préparation', 'S1E6', mode='auto')
    new = player._Gauge('%s@2' % NEXT_KEY, 'Préparation', 'S1E6')         # « Suivant » pressé
    flow.home.setProperty('raketa.next.beat', '0')
    assert old.beat() and new.beat()
    assert float(flow.home.getProperty('raketa.next.beat')) > time.time() - 5
    assert flow.home.getProperty(player.PREP_MODE) == 'play'              # la jauge reste celle de « Suivant »
    old.close()
    assert flow.home.getProperty(player.PREP) == 'S1E6'                   # (fermer l'ancienne n'efface rien)
    assert not old.beat()
    new.close()


def test_threads_reporting_progress_together_make_a_single_gauge(monkeypatch):
    import threading
    flow = _Flow(monkeypatch)
    made = []
    real = player._Gauge

    class SlowGauge(real):
        def __init__(self, *args, **kwargs):
            made.append(self)
            time.sleep(0.05)                     # (DialogProgressBG met du temps à s'ouvrir)
            real.__init__(self, *args, **kwargs)
    monkeypatch.setattr(player, '_Gauge', SlowGauge)

    def find_ranked(work, key, progress=lambda t, p: None, should_stop=lambda: False, **kwargs):
        workers = [threading.Thread(target=progress, args=('Analyse', 20 + n)) for n in range(4)]
        for worker in workers:
            worker.start()
        for worker in workers:
            worker.join()
        return [{'path': 'http://host/ep6.mp4'}], [], 0, False
    monkeypatch.setattr(player, 'find_ranked', find_ranked)
    monkeypatch.setattr(player, 'elementum_for_next', lambda *a: False)
    player.prepare_sources({'key': 'episode:current'}, {'url': NEXT_URL, 'name': 'Mauvaise image'},
                           sleep=lambda s: None)
    assert len(made) == 1 and all(bar.closed for bar in _Bar.made)
    assert not any(k.startswith('raketa.nextprep') for k in flow.home.props)


def test_automatic_gauge_does_not_count_as_next_pressed(monkeypatch):
    flow = _Flow(monkeypatch)
    gauge = player._Gauge('%s@auto1' % NEXT_KEY, 'Préparation', 'Saison 1 · Épisode 6', mode='auto')
    assert not player.preparing_next() and not player.preparing_next(NEXT_KEY)
    played = []
    monkeypatch.setattr(player, 'play_url', lambda url, **k: played.append(k))
    player.play_next()                           # « Suivant » pressé : il prend la main tout de suite
    assert played == [{'behind': True, 'auto': False, 'go': False}] and flow.notes == []
    gauge.close()


# --- Préparation automatique, à la moitié de la vidéo -------------------------------------------

UPCOMING = {'url': NEXT_URL, 'name': 'Mauvaise image', 'label': 'S1E6'}


def test_next_button_lights_up_before_any_link_search(monkeypatch):
    flow = _Flow(monkeypatch)
    flow.home.props.clear()
    from raketa import episodes
    monkeypatch.setattr(player, '_queued_upcoming', lambda: None)
    monkeypatch.setattr(episodes, 'next_for', lambda info: dict(UPCOMING))
    upcoming = player.find_upcoming({'kind': 'episode', 'tmdb': '123', 'season': 1, 'episode': 5})
    assert upcoming['url'] == NEXT_URL
    assert flow.home.getProperty('raketa.next.url') == NEXT_URL           # bouton « Suivant » allumé
    assert flow.home.getProperty('raketa.next.state') == 'waiting'
    assert flow.searches == [] and _Bar.made == []                       # aucune recherche, aucune jauge


def test_links_of_the_next_episode_are_searched_from_half_way():
    class _Session(object):
        position, total = 1199.0, 2400.0
    session = _Session()
    assert not service.half_way(session)
    session.position = 1200.0
    assert service.half_way(session)
    session.total = 0
    assert not service.half_way(session)                                 # durée inconnue : on attend


def test_automatic_preparation_shows_the_gauge_then_a_thin_bar_then_nothing(monkeypatch):
    flow = _Flow(monkeypatch)
    pauses = []
    upcoming = dict(UPCOMING)
    player.prepare_sources({'kind': 'episode'}, upcoming, sleep=pauses.append)
    seen = flow.gauge_seen[0]
    assert seen[player.PREP_MODE] == 'auto' and seen[player.PREP_HEAD] == TEXTS[33232]
    assert seen[player.PREP] == 'Saison 1 · Épisode 6  ·  Mauvaise image'
    assert seen[player.PREP_BAR].startswith('gauge/bar_')
    assert flow.searches[0]['state'] == 'searching'
    assert flow.home.getProperty('raketa.next.state') == 'ready' and upcoming['sources'] == 1
    assert pauses == [1.5]                                               # barre pleine un instant
    assert not any(k.startswith('raketa.nextprep') for k in flow.home.props)
    assert _Bar.made and all(bar.closed for bar in _Bar.made)


def test_links_already_known_show_no_gauge_at_all(monkeypatch):
    flow = _Flow(monkeypatch)
    monkeypatch.setattr(player, 'find_ranked', lambda work, key, **k: (list(flow.ranked), [], 0, True))
    pauses = []
    player.prepare_sources({'kind': 'episode'}, dict(UPCOMING), sleep=pauses.append)
    assert _Bar.made == [] and pauses == []
    assert flow.home.getProperty('raketa.next.state') == 'ready'


def test_automatic_preparation_steps_aside_when_next_was_pressed(monkeypatch):
    flow = _Flow(monkeypatch)
    flow.home.setProperty(player.PREP, 'Saison 1 · Épisode 6')
    flow.home.setProperty(player.PREP_TOKEN, '%s@%.3f' % (NEXT_KEY, time.time()))
    flow.home.setProperty(player.PREP_BEAT, str(time.time()))
    flow.home.setProperty(player.PREP_MODE, 'play')
    player.prepare_sources({'kind': 'episode'}, dict(UPCOMING), sleep=lambda s: None)
    assert flow.searches == []                   # « Suivant » pressé : sa préparation s'en charge


def test_pressing_next_takes_over_the_automatic_gauge(monkeypatch):
    flow = _Flow(monkeypatch)
    _cards(monkeypatch, 'play')                  # « La suite est prête » : Lire maintenant
    player.set_next(dict(UPCOMING), 'searching')
    player._service_progress('Analyse des sites : 1/4', 30)
    auto = player._Gauge('%s@auto1' % NEXT_KEY, 'Préparation', 'S1E6', mode='auto')
    flow.home.setProperty(player.PREP_MINI, '1')                         # déjà repliée
    seen = []

    def sleep(seconds):
        seen.append((flow.home.getProperty(player.PREP_MODE), flow.home.getProperty(player.PREP_MINI)))
        flow.home.setProperty('raketa.next.state', 'ready')
        return False
    params = dict(player.parse_qsl(player.urlsplit(NEXT_URL).query))
    player._play_behind(params, False, player=flow.video, sleep=sleep)
    assert seen == [('play', '')]               # jauge entière à nouveau, celle de « Suivant »
    assert not auto.mine() and flow.started
    auto.close()


# --- « Suivant » : la suite prête après un moment, on demande avant de couper -------------------

def test_switching_shows_the_next_episode_loading_screen_not_the_home(monkeypatch):
    # L'épisode en cours s'arrête pour la suite : pendant l'essai des liens, l'écran de chargement
    # de la suite (image, résumé, étape) et pas l'accueil avec une simple barre.
    flow = _Flow(monkeypatch)
    _cards(monkeypatch, 'play')                  # « La suite est prête » : Lire maintenant
    flow.run()
    assert flow.started and flow.started[0]['stop_first'] and flow.started[0]['loading']


def test_next_ready_at_once_still_asks_before_cutting_the_episode(monkeypatch):
    # « Suivant » pendant l'épisode : même prête tout de suite, la suite ne coupe jamais
    # l'épisode en cours sans demander.
    flow = _Flow(monkeypatch)
    _cards(monkeypatch, 'stay')
    flow.run()                                   # liens trouvés tout de suite
    assert len(_Card.made) == 1 and not flow.started


def test_already_answered_play_now_is_not_asked_a_second_time(monkeypatch):
    # « Lire maintenant » sur la carte du générique (ou « Tu regardes toujours ? » → oui) : avant,
    # une seconde carte « La suite est prête » redemandait la même chose.
    flow = _Flow(monkeypatch)
    _cards(monkeypatch, 'stay')
    flow.run(go=True)
    assert _Card.made == [] and flow.started


def test_next_that_took_a_while_asks_before_switching(monkeypatch):
    flow = _Flow(monkeypatch)
    _cards(monkeypatch, 'play')
    flow.run()
    card = _Card.made[0]
    assert card.ready and card.upcoming['name'] == 'Mauvaise image'
    assert card.mode_seen == 'ask'               # jauge effacée derrière la carte
    assert flow.started and flow.started[0]['stop_first']


def test_play_now_brings_the_gauge_back_for_the_launch(monkeypatch):
    flow = _Flow(monkeypatch)
    _cards(monkeypatch, 'play')
    seen = []
    monkeypatch.setattr(player, '_resume_position', lambda key, info=None: seen.append(
        (flow.home.getProperty(player.PREP_MODE), flow.home.getProperty(player.PREP_STEP))) or 0)
    flow.run()
    assert seen == [('play', 'Lancement…')]     # « Lancement… » visible après « Lire maintenant »


def test_resume_question_keeps_the_next_episode_in_preparation(monkeypatch):
    # Pendant « Reprendre ou recommencer ? », l'épisode en cours joue encore : s'il se finit, le
    # service ne doit ni enchaîner une seconde fois ni montrer sa carte « À suivre ».
    flow = _Flow(monkeypatch)
    _cards(monkeypatch, 'play')                  # « La suite est prête » : Lire maintenant
    monkeypatch.setattr(player, '_asks_resume', lambda key: True)
    during = []

    def resume(key, info=None):
        during.append((player.preparing_next(), player.preparing_next(NEXT_KEY),
                       flow.home.getProperty(player.PREP_MODE)))
        return 125
    monkeypatch.setattr(player, '_resume_position', resume)
    flow.run()
    assert during == [(True, True, 'ask')]       # jauge cachée derrière la question, suite « en cours »
    assert flow.started and not flow.started[0]['gauge_left']
    assert not player.preparing_next()


def test_no_resume_question_no_hidden_gauge(monkeypatch):
    flow = _Flow(monkeypatch)
    _cards(monkeypatch, 'play')                  # « La suite est prête » : Lire maintenant
    monkeypatch.setattr(player, '_asks_resume', lambda key: False)
    seen = []
    monkeypatch.setattr(player, '_resume_position', lambda key, info=None: seen.append(
        flow.home.getProperty(player.PREP_MODE)) or 0)
    flow.run()
    assert seen == ['play']                      # pas de clignotement de la jauge


def test_keep_watching_leaves_the_episode_and_keeps_the_next_ready(monkeypatch):
    flow = _Flow(monkeypatch)
    _cards(monkeypatch, 'cancel')
    player.set_next(dict(UPCOMING), 'waiting')
    flow.run()
    assert flow.started == [] and flow.video.stops == 0 and flow.video.on
    assert flow.home.getProperty('raketa.next.state') == 'ready'          # « Suivant » : tout de suite
    assert not any(k.startswith('raketa.nextprep') for k in flow.home.props)


def test_no_answer_keeps_watching(monkeypatch):
    flow = _Flow(monkeypatch)
    _cards(monkeypatch, None)
    monkeypatch.setattr(player, 'ASK_FOR', -1)
    flow.run()
    assert flow.started == [] and _Card.made[0].closed and flow.video.on


def test_episode_ending_while_asked_starts_the_next(monkeypatch):
    flow = _Flow(monkeypatch)
    _cards(monkeypatch, None)

    def sleep(seconds):
        if flow.video.position < flow.video.total - 5:
            flow.video.position = flow.video.total - 5       # générique pendant la question…
        else:
            flow.video.on = False                            # … puis fin de l'épisode
        return False
    flow.run(sleep=sleep)
    assert flow.started and flow.notes == []


def test_automatic_next_never_asks(monkeypatch):
    flow = _Flow(monkeypatch)
    _cards(monkeypatch, 'cancel')
    flow.run(auto=True)                          # fin de l'épisode ou compte à rebours de la carte
    assert _Card.made == [] and flow.started


def test_question_open_still_counts_as_preparing(monkeypatch):
    home = _Home()
    monkeypatch.setattr(player.kodi, 'HOME', home)
    home.setProperty(player.PREP, 'Saison 1 · Épisode 6')
    home.setProperty(player.PREP_BEAT, str(time.time()))
    home.setProperty(player.PREP_MODE, 'ask')
    assert player.preparing_next()               # le service n'enchaîne rien de son côté


# --- La vidéo continue pendant la recherche ------------------------------------------------------

def test_next_searches_while_the_video_keeps_playing_then_switches(monkeypatch):
    flow = _Flow(monkeypatch)
    _cards(monkeypatch, 'play')                  # « La suite est prête » : Lire maintenant
    flow.run()
    assert flow.searches and flow.searches[0]['video_on']            # recherche faite pendant la vidéo
    assert flow.video.stops == 0                                     # jamais arrêtée par la préparation
    gauge = flow.gauge_seen[0]
    assert gauge[player.PREP] == 'Saison 1 · Épisode 6  ·  Mauvaise image'
    assert gauge[player.PREP_HEAD] == TEXTS[33232]
    assert int(gauge[player.PREP_PCT]) >= 40 * 100 // (player.SEARCH_SHARE + 5)
    assert gauge[player.PREP_ARC].startswith('gauge/arc_')
    assert flow.started == [{'paths': ['http://host/ep6.mp4'], 'stop_first': True, 'gauge_left': False,
                             'video_on': True, 'loading': 'Lanterns'}]   # la suite remplace la vidéo
    assert _Bar.made and all(bar.closed for bar in _Bar.made)


def test_next_follows_the_service_preparation_instead_of_searching_twice(monkeypatch):
    flow = _Flow(monkeypatch)
    _cards(monkeypatch, 'play')                  # « La suite est prête » : Lire maintenant
    player.set_next({'url': NEXT_URL, 'name': 'Mauvaise image'}, 'searching')
    player._service_progress('Analyse des sites : 1/4', 30)
    waits = []

    def sleep(seconds):
        waits.append(flow.home.getProperty(player.PREP_PCT))
        flow.home.setProperty('raketa.next.state', 'ready')          # le service a fini (sources en cache)
        return False
    params = dict(player.parse_qsl(player.urlsplit(NEXT_URL).query))
    player._play_behind(params, False, player=flow.video, sleep=sleep)
    assert waits and int(waits[0]) >= 30 * 100 // (player.SEARCH_SHARE + 5)   # sa progression est montrée
    assert [s['state'] for s in flow.searches] == ['ready']                    # cache relu, pas de 2e recherche
    assert flow.started


def test_stopping_the_video_cancels_the_next_episode(monkeypatch):
    flow = _Flow(monkeypatch)

    def user_stops():
        flow.video.on = False                    # Retour à 10 min sur 40
    flow.on_search = user_stops
    flow.run()
    assert flow.started == []
    assert flow.notes == ['Vidéo arrêtée : Saison 1 · Épisode 6  ·  Mauvaise image']
    assert not any(k.startswith('raketa.nextprep') for k in flow.home.props)   # jauge retirée


def test_video_ending_by_itself_still_starts_the_next_episode(monkeypatch):
    flow = _Flow(monkeypatch)
    flow.on_search = lambda: setattr(flow.video, 'position', flow.video.total - 20)   # générique
    flow.after_check = lambda: setattr(flow.video, 'on', False)                       # fin de l'épisode
    flow.run()
    assert flow.notes == []
    assert flow.started and flow.started[0]['paths'] == ['http://host/ep6.mp4']


def test_no_link_keeps_the_video_and_says_so(monkeypatch):
    flow = _Flow(monkeypatch, ranked=[])
    flow.run()
    assert flow.started == [] and flow.video.stops == 0
    # Pendant l'épisode, jamais l'écran d'Elementum par-dessus (il coupait la vidéo sans demander).
    assert flow.elementum == []
    assert flow.notes == ['Aucun lien pour Saison 1 · Épisode 6  ·  Mauvaise image']
    # Bouton « Suivant » grisé, suite gardée : pas de carte « À suivre » qui ne lancerait rien au
    # générique (le service voit l'état « none »).
    assert flow.home.getProperty('raketa.next.url') == NEXT_URL
    assert flow.home.getProperty('raketa.next.state') == 'none'


def test_no_link_for_another_episode_leaves_the_next_button_alone(monkeypatch):
    flow = _Flow(monkeypatch, ranked=[])
    other = NEXT_URL.replace('e=6', 'e=9')                       # épisode choisi dans la liste
    player.set_next({'url': other, 'name': 'Autre'}, 'ready')
    flow.run()
    assert flow.home.getProperty('raketa.next.url') == other
    assert flow.home.getProperty('raketa.next.state') == 'ready'


def test_another_title_asked_meanwhile_wins(monkeypatch):
    flow = _Flow(monkeypatch)
    flow.on_search = lambda: flow.home.setProperty(player.LAST_REQUEST, '%.3f' % (time.time() + 1))
    flow.run()
    assert flow.started == [] and flow.notes == []


def test_second_press_does_not_start_a_second_preparation(monkeypatch):
    flow = _Flow(monkeypatch)
    flow.home.setProperty(player.PREP, 'Saison 1 · Épisode 6')
    flow.home.setProperty(player.PREP_TOKEN, '%s@%.3f' % (NEXT_KEY, time.time()))
    flow.home.setProperty(player.PREP_BEAT, str(time.time()))
    played = []
    monkeypatch.setattr(player, 'play_url', lambda *a, **k: played.append(a))
    player.play_next(auto=True)                  # fin de l'épisode pendant la préparation
    player.play_next(auto=False)                 # bouton pressé une 2e fois
    assert played == [] and flow.notes == [TEXTS[33234]]
    flow.run()
    assert flow.searches == [] and flow.started == []


def test_next_uses_the_quiet_mode_only_while_a_video_plays(monkeypatch):
    flow = _Flow(monkeypatch)
    calls = []
    monkeypatch.setattr(player, 'play_behind', lambda params, auto=False, go=False: calls.append('behind'))
    monkeypatch.setattr(player, 'play_work', lambda handle, params, *a, **k: calls.append('screen'))

    class _Idle(object):
        def isPlayingVideo(self):
            return False
    monkeypatch.setattr(player.xbmc, 'Player', lambda: flow.video)
    player.play_url(NEXT_URL, behind=True)
    monkeypatch.setattr(player.xbmc, 'Player', _Idle)
    player.play_url(NEXT_URL, behind=True)
    player.play_url(NEXT_URL)
    assert calls == ['behind', 'screen', 'screen']


# --- vStream ne pose plus sa propre question -----------------------------------------------------

def test_vstream_next_episode_question_is_turned_off(monkeypatch):
    stored = {'upnext': 'true'}

    class _Addon(object):
        def __init__(self, addon_id):
            assert addon_id == 'plugin.video.vstream'

        def getSetting(self, key):
            return stored.get(key, '')

        def setSetting(self, key, value):
            stored[key] = value
    monkeypatch.setattr(perf.kodi, 'has_addon', lambda addon_id: True)
    monkeypatch.setattr(perf.kodi, 'log', lambda *a, **k: None)
    monkeypatch.setattr(perf.xbmcaddon, 'Addon', _Addon, raising=False)
    assert perf.vstream_no_upnext() and stored['upnext'] == 'false'
    assert not perf.vstream_no_upnext()          # déjà coupée : rien à refaire


def test_gauge_title_skips_generic_episode_names(monkeypatch):
    monkeypatch.setattr(player, 'T', lambda number: TEXTS.get(number, str(number)))
    base = {'kind': 'episode', 'season': 1, 'episode': 3, 'title': 'Phare S01E03'}
    assert player._prep_label(dict(base, name='Épisode 3')) == 'Saison 1 · Épisode 3'
    assert player._prep_label(dict(base, name='Mauvaise image')) == 'Saison 1 · Épisode 3  ·  Mauvaise image'
    assert player._prep_label({'kind': 'movie', 'title': 'Dune'}) == 'Dune'


def test_countdown_card_leaves_when_next_is_pressed(monkeypatch):
    # Carte « À suivre » en compte à rebours, puis « Suivant » pressé : une seule chose à l'écran.
    _Flow(monkeypatch)

    class Countdown(object):
        closed, result, deadline = False, None, time.time() + 8

        def tick(self, left):
            pass

        def close(self):
            self.closed = True
    card = Countdown()
    svc = service.Service.__new__(service.Service)
    svc.upnext_dialog, svc.auto_chain = card, 0
    started = []
    monkeypatch.setattr(svc, '_play_next', lambda auto: started.append(auto), raising=False)
    monkeypatch.setattr(svc, '_credits_start', lambda session: 1400, raising=False)
    session = types.SimpleNamespace(position=1405)
    svc._upnext(session)
    assert not card.closed                                     # compte à rebours normal
    gauge = player._Gauge('%s@2' % NEXT_KEY, 'Préparation', 'S1E6')   # « Suivant » pressé
    svc._upnext(session)
    assert card.closed and svc.upnext_dialog is None and started == []
    gauge.close()


def test_change_source_search_is_not_taken_for_a_pressed_next(monkeypatch):
    # Avant : pendant « Changer de source », la fin de l'épisode n'enchaînait plus rien et la carte
    # « À suivre » se fermait, comme si « Suivant » avait été pressé.
    home = _Home()
    monkeypatch.setattr(player.kodi, 'HOME', home)
    home.props.update({player.PREP: 'Épisode 5', player.PREP_BEAT: str(time.time()),
                       player.PREP_MODE: 'play', player.PREP_TOKEN: 'show|1|5@src1000.000'})
    assert not player.preparing_next() and not player.preparing_next('show|1|5')
    home.props[player.PREP_TOKEN] = 'show|1|6@1000.000'                  # vrai « Suivant »
    assert player.preparing_next() and player.preparing_next('show|1|6')
