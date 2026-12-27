# -*- coding: utf-8 -*-
"""Tests 2.9 (sans Kodi) : bande-annonce pendant la recherche des liens.
python3 -m pytest tests"""
import os
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(__file__))
import test_sound_and_startup  # noqa: E402,F401  (xbmc.Player factice pour player.py)
del test_sound_and_startup

from raketa import kodi, suggest, trailer  # noqa: E402

YT = 'plugin://plugin.video.youtube/play/?video_id=%s'


class _Home(object):
    def __init__(self):
        self.props = {}

    def getProperty(self, key):
        return self.props.get(key, '')

    def setProperty(self, key, value):
        self.props[key] = value

    def clearProperty(self, key):
        self.props.pop(key, None)


# --- Quelle bande-annonce ----------------------------------------------------------------------

def _video(key, lang='en', kind='Trailer', official=True, size=1080, site='YouTube'):
    return {'key': key, 'iso_639_1': lang, 'type': kind, 'official': official, 'size': size, 'site': site}


def test_pick_trailer_prefers_the_kodi_language_then_english():
    videos = {'results': [_video('en1'), _video('fr1', 'fr', size=720), _video('de1', 'de')]}
    assert suggest.pick_trailer(videos, 'fr') == 'fr1'
    assert suggest.pick_trailer(videos, 'es') == 'en1'


def test_pick_trailer_prefers_trailers_official_and_sharp():
    videos = {'results': [_video('teaser', kind='Teaser'), _video('fan', official=False),
                          _video('small', size=480), _video('best', size=2160)]}
    assert suggest.pick_trailer(videos, 'en') == 'best'


def test_pick_trailer_ignores_other_sites_and_clips():
    videos = {'results': [_video('v1', site='Vimeo'), _video('c1', kind='Clip'), _video('', kind='Trailer')]}
    assert suggest.pick_trailer(videos, 'fr') == ''
    assert suggest.pick_trailer(None, 'fr') == ''


def test_parse_details_keeps_the_trailer():
    data = {'id': 1, 'videos': {'results': [_video('abcDEF12345', 'fr')]}}
    assert suggest.parse_details(data, 'fr')['trailer'] == 'abcDEF12345'


# --- Adresse lisible par Kodi --------------------------------------------------------------------

def test_address_turns_youtube_keys_into_youtube_addon_links():
    assert trailer.address('abcDEF12345') == YT % 'abcDEF12345'
    assert trailer.address('abcDEF12345', has_youtube=False) == ''       # sans YouTube : l'affiche reste
    assert trailer.address(YT % 'x1y2z3w4') == YT % 'x1y2z3w4'
    assert trailer.address('dQw4w9WgXcQ') == YT % 'dQw4w9WgXcQ'
    assert trailer.address('https://cdn.example/t.mp4') == 'https://cdn.example/t.mp4'


def test_address_refuses_what_kodi_cannot_play():
    assert trailer.address('plugin') == ''                                # vStream sans bande-annonce
    assert trailer.address('plugin://plugin.video.other/?x=1') == ''
    assert trailer.address('short1') == '' and trailer.address('a b c d e f') == '' and trailer.address('') == '' and trailer.address(None) == ''


def test_playing_is_false_once_a_real_video_started(monkeypatch):
    home = _Home()
    monkeypatch.setattr(kodi, 'HOME', home)
    assert not trailer.playing()
    home.setProperty(trailer.PROPERTY, 'http://x/t.mp4')
    home.setProperty(trailer.BEAT, str(time.time()))
    assert trailer.playing()
    home.setProperty(trailer.PLAYING_PROPERTY, '{"key": "movie:1"}')
    assert not trailer.playing()                                           # le service suit la vraie vidéo


def test_a_trailer_whose_search_vanished_is_not_playing(monkeypatch):
    # Recherche coupée net (Kodi a arrêté l'extension) : plus de signe de vie, ce n'est plus une
    # bande-annonce (sinon le service ignorerait toute vraie lecture : plus de reprise, plus de suite).
    home = _Home()
    monkeypatch.setattr(kodi, 'HOME', home)
    home.setProperty(trailer.PROPERTY, 'http://x/t.mp4')
    assert not trailer.playing()                                           # jamais de signe de vie
    home.setProperty(trailer.BEAT, str(time.time() - trailer.STALE - 1))
    assert not trailer.playing()
    home.setProperty(trailer.BEAT, 'abc')
    assert not trailer.playing()


# --- Démarrer, arrêter ---------------------------------------------------------------------------

class _Events(object):
    made = []

    def __init__(self, player=None, closing=None, owner=None, left=None):
        self.started = threading.Event()
        self.shown = threading.Event()
        self.over = threading.Event()
        self.played = []
        _Events.made.append(self)

    def play(self, url, item, windowed):
        self.played.append((url, windowed))
        if not _Events.fail:
            self.started.set()
            self.shown.set()

    def stop(self):
        _Player.stops.append(True)
        self.over.set()

    def poll(self):
        pass


_Events.fail = False


class _Player(object):
    stops = []
    playing = ''

    def isPlaying(self):
        return bool(_Player.playing)

    def getPlayingFile(self):
        return _Player.playing

    def stop(self):
        _Player.stops.append(True)
        for events in _Events.made:
            events.over.set()


def _flow(monkeypatch):
    home = _Home()
    _Events.made, _Player.stops, _Player.playing, _Events.fail = [], [], '', False
    monkeypatch.setattr(kodi, 'HOME', home)
    monkeypatch.setattr(kodi, 'log', lambda *a, **k: None)
    monkeypatch.setattr(kodi, 'has_addon', lambda addon_id: False)
    monkeypatch.setattr(trailer, '_Events', _Events)
    monkeypatch.setattr(trailer.xbmc, 'Player', _Player)
    monkeypatch.setattr(trailer, 'mode', lambda: trailer.SOUND)
    monkeypatch.setattr(trailer, 'restore_sound', lambda: None)
    monkeypatch.setattr(trailer, 'close_failure', lambda: False)
    return home


def _wait(condition, seconds=3):
    end = time.time() + seconds
    while time.time() < end and not condition():
        time.sleep(0.02)
    return condition()


def test_trailer_plays_in_the_frame_then_stops_before_the_real_video(monkeypatch):
    home = _flow(monkeypatch)
    preview = trailer.Trailer({'trailer': 'http://x/t.mp4', 'title': 'T', 'tmdb': '1'})
    preview.start()
    assert _wait(lambda: _Events.made and _Events.made[0].played)
    assert _Events.made[0].played == [('http://x/t.mp4', True)]           # dans le cadre, pas en plein écran
    assert home.props[trailer.PROPERTY] == 'http://x/t.mp4'
    begin = time.time()
    preview.stop()
    assert time.time() - begin < 2                                         # pas d'attente inutile
    assert _Player.stops == [True] and trailer.PROPERTY not in home.props and preview.done.is_set()


def test_stop_never_touches_a_real_video(monkeypatch):
    home = _flow(monkeypatch)
    preview = trailer.Trailer({'trailer': 'http://x/t.mp4', 'title': 'T', 'tmdb': '1'})
    preview.start()
    assert _wait(lambda: _Events.made and _Events.made[0].played)
    home.setProperty(trailer.PLAYING_PROPERTY, '{"key": "movie:1"}')      # la vraie vidéo est déjà lancée
    preview.stop()
    assert _Player.stops == []


def test_stop_during_the_tmdb_lookup_means_no_trailer_at_all(monkeypatch):
    home = _flow(monkeypatch)
    release = threading.Event()

    def slow_finder(work_info):
        release.wait(3)
        return 'http://x/late.mp4'
    preview = trailer.Trailer({'title': 'T', 'tmdb': '1'}, finder=slow_finder)
    preview.start()
    preview.stop()                                                         # recherche finie avant TMDB
    release.set()
    time.sleep(0.2)
    assert _Events.made == [] and trailer.PROPERTY not in home.props


def test_no_trailer_when_turned_off_or_nothing_to_show(monkeypatch):
    _flow(monkeypatch)
    monkeypatch.setattr(trailer, 'mode', lambda: trailer.OFF)
    assert not trailer.Trailer({'trailer': 'http://x/t.mp4', 'tmdb': '1'}).wanted()
    monkeypatch.setattr(trailer, 'mode', lambda: trailer.SOUND)
    assert not trailer.Trailer({'title': 'Sans fiche'}).wanted()
    assert trailer.Trailer({'tmdb': '42'}).wanted()


# --- 2.10.1 : jamais de lecture pendant que Kodi attend la réponse du film ----------------------

def test_kodi_gets_its_answer_before_the_trailer_plays(monkeypatch):
    # Le titre est « jouable » : Kodi attend la réponse de Raketa Flow. Une bande-annonce lancée
    # pendant cette attente s'imbrique dans la lecture de Kodi, qui peut planter (vu sur Kodi 21).
    _flow(monkeypatch)
    order = []

    def release():
        order.append('kodi answered')
        return True
    original = _Events.play

    def play(self, url, item, windowed):
        order.append('trailer')
        original(self, url, item, windowed)
    monkeypatch.setattr(_Events, 'play', play)
    preview = trailer.Trailer({'trailer': 'http://x/t.mp4', 'tmdb': '1'}, before_play=release)
    preview.start()
    assert _wait(lambda: 'trailer' in order)
    preview.stop()
    assert order == ['kodi answered', 'trailer']


def test_no_trailer_when_kodi_could_not_be_answered(monkeypatch):
    home = _flow(monkeypatch)
    preview = trailer.Trailer({'trailer': 'http://x/t.mp4', 'tmdb': '1'}, before_play=lambda: False)
    preview.start()
    time.sleep(0.3)
    preview.stop()
    assert _Events.made == [] and trailer.PROPERTY not in home.props


def test_frame_appears_only_with_the_first_picture(monkeypatch):
    home = _flow(monkeypatch)
    _Events.fail = True                              # YouTube prépare encore : rien à l'écran
    preview = trailer.Trailer({'trailer': 'http://x/t.mp4', 'tmdb': '1'})
    preview.start()
    assert _wait(lambda: _Events.made and _Events.made[0].played)
    time.sleep(0.3)
    assert trailer.SHOWN not in home.props           # pas de cadre noir
    _Events.made[0].started.set()
    _Events.made[0].shown.set()
    assert _wait(lambda: home.props.get(trailer.SHOWN) == '1')
    preview.stop()
    assert trailer.SHOWN not in home.props and trailer.BEAT not in home.props


def test_a_trailer_that_never_starts_does_not_hold_the_film(monkeypatch):
    home = _flow(monkeypatch)
    monkeypatch.setattr(trailer, 'START_WAIT', 0.5)
    _Events.fail = True
    preview = trailer.Trailer({'trailer': 'http://x/t.mp4', 'tmdb': '1'})
    preview.start()
    assert _wait(lambda: _Events.made and _Events.made[0].over.is_set())   # abandonnée
    begin = time.time()
    preview.stop()
    assert time.time() - begin < 1 and _Player.stops == [] and trailer.PROPERTY not in home.props
    # Kodi ne dit pas quand YouTube échoue : on ne le fait pas attendre à chaque film.
    assert not trailer.Trailer({'trailer': 'http://x/t.mp4', 'tmdb': '1'}).wanted()
    home.setProperty(trailer.OFF_UNTIL, str(time.time() - 1))           # 6 h plus tard
    assert trailer.Trailer({'trailer': 'http://x/t.mp4', 'tmdb': '1'}).wanted()


def test_kodi_failure_message_is_closed_and_the_film_goes_on(monkeypatch):
    _flow(monkeypatch)
    closed = []
    monkeypatch.setattr(trailer, 'close_failure', lambda: (closed.append(1), True)[1])
    _Events.fail = True
    preview = trailer.Trailer({'trailer': 'http://x/t.mp4', 'tmdb': '1'})
    preview.start()
    assert _wait(lambda: _Events.made and _Events.made[0].over.is_set())
    preview.stop()
    assert closed and _Player.stops == []


def test_back_returns_at_once_and_a_late_trailer_is_stopped(monkeypatch):
    home = _flow(monkeypatch)
    _Events.fail = True                              # YouTube encore en préparation
    preview = trailer.Trailer({'trailer': 'http://x/t.mp4', 'tmdb': '1'})
    preview.start()
    assert _wait(lambda: _Events.made and _Events.made[0].played)
    begin = time.time()
    preview.stop(wait=False)                         # Retour : la recherche passe en arrière-plan
    assert time.time() - begin < 0.2
    events = _Events.made[0]
    events.started.set()                             # la bande-annonce part quand même, en retard
    assert _wait(lambda: events.over.is_set())       # … et elle est arrêtée aussitôt
    assert _Player.stops == [True]
    preview.stop()
    assert trailer.PROPERTY not in home.props


def test_service_cleans_a_trailer_left_behind(monkeypatch):
    home = _flow(monkeypatch)
    monkeypatch.setattr(kodi, 'stop_player', lambda: _Player().stop())
    home.setProperty(trailer.PROPERTY, 'http://x/t.mp4')
    home.setProperty(trailer.SHOWN, '1')
    home.setProperty(trailer.BEAT, str(time.time()))
    assert not trailer.cleanup_stale(_Player())      # recherche vivante : on n'y touche pas
    home.setProperty(trailer.BEAT, str(time.time() - trailer.STALE - 1))
    _Player.playing = 'http://x/t.mp4'
    assert trailer.cleanup_stale(_Player())
    assert _Player.stops == [True]
    assert not {trailer.PROPERTY, trailer.SHOWN, trailer.BEAT} & set(home.props)
    assert not trailer.cleanup_stale(_Player())      # rien de plus à faire


def test_service_cleanup_never_stops_a_real_video(monkeypatch):
    home = _flow(monkeypatch)
    home.setProperty(trailer.PROPERTY, 'http://x/t.mp4')
    _Player.playing = 'http://host/film.mkv'         # autre chose joue : pas la bande-annonce
    assert trailer.cleanup_stale(_Player())
    assert _Player.stops == []
    home.setProperty(trailer.PROPERTY, 'http://x/t.mp4')
    home.setProperty(trailer.PLAYING_PROPERTY, '{"key": "movie:1"}')
    _Player.playing = 'http://x/t.mp4'
    trailer.cleanup_stale(_Player())
    assert _Player.stops == []


def test_trailer_follows_kodi_without_a_player_object(monkeypatch):
    # Un xbmc.Player (ou xbmc.Monitor) créé dans le fil de la bande-annonce reçoit encore des
    # événements de Kodi après la fin du fil : Kodi 21 plantait au lancement du film.
    state = {'media': False, 'video': False, 'caching': False, 'time': ''}
    sent = []

    def cond(text):
        if text == 'Player.HasMedia':
            return state['media']
        if text == 'Player.HasVideo + !Player.Caching':
            return state['video'] and not state['caching']
        return False
    monkeypatch.setattr(trailer.xbmc, 'getCondVisibility', cond, raising=False)
    monkeypatch.setattr(trailer.xbmc, 'getInfoLabel', lambda label: state['time'], raising=False)

    class Player(object):
        def play(self, url, item, windowed):
            sent.append(('play', url, windowed))

    monkeypatch.setattr(kodi, 'HOME', _Home())
    monkeypatch.setattr(kodi, 'jsonrpc', lambda *a, **k: {'volume': 100, 'muted': True})
    monkeypatch.setattr(kodi, 'stop_player', lambda: sent.append('stop'))
    events = trailer._Events(Player())
    events.play('plugin://plugin.video.youtube/play/?video_id=AbCdEfGhIjK', None, True)
    assert sent == [('play', 'plugin://plugin.video.youtube/play/?video_id=AbCdEfGhIjK', True)]
    events.poll()
    assert not events.started.is_set() and not events.over.is_set()     # YouTube prépare encore
    state.update(media=True, video=True, caching=True, time='00:00')
    events.poll()
    assert events.started.is_set() and not events.shown.is_set()        # ouverte, pas encore d'image
    state.update(caching=False, time='00:01')
    events.poll()
    assert events.shown.is_set() and not events.over.is_set()
    events.stop()
    assert sent[-1] == 'stop'
    state.update(media=False)
    events.poll()
    assert events.over.is_set()


def test_trailer_thread_creates_no_kodi_player_or_monitor(monkeypatch):
    home = _flow(monkeypatch)
    monkeypatch.setattr(trailer, '_Events', trailer._Events)            # la vraie, cette fois
    main = threading.current_thread()
    made = []

    state = {'media': False}

    class Watch(object):
        def __init__(self):
            made.append(threading.current_thread() is main)

        def abortRequested(self):
            return False

        def play(self, url, item, windowed):
            state['media'] = True

        def stop(self):
            state['media'] = False
    monkeypatch.setattr(trailer.xbmc, 'Player', Watch)
    monkeypatch.setattr(trailer.xbmc, 'Monitor', Watch)
    monkeypatch.setattr(trailer.xbmc, 'getCondVisibility', lambda text: state['media'] if 'HasMedia' in text else False, raising=False)
    monkeypatch.setattr(trailer.xbmc, 'getInfoLabel', lambda label: '', raising=False)
    monkeypatch.setattr(trailer.xbmc, 'executebuiltin', lambda text: None, raising=False)
    preview = trailer.Trailer({'trailer': 'http://x/t.mp4', 'tmdb': '1'})
    preview.start()
    assert _wait(lambda: home.props.get(trailer.PROPERTY))
    time.sleep(0.3)
    preview.stop()
    assert made and all(made)                        # seulement dans le fil de l'extension
    assert not state['media']                        # arrêtée


# --- 2.11.1 : seul le réglage décide, sur chaque box ---------------------------------------------

def test_trailer_plays_on_a_small_box_too(monkeypatch):
    # La 2.11.0 la coupait sur toute box de moins de 2,6 Go : les deux Mi Box (2 Go) n'avaient plus
    # de bande-annonce du tout.
    from raketa import perf
    _flow(monkeypatch)
    monkeypatch.setattr(perf, 'light_mode', lambda: True)
    monkeypatch.setattr(perf, 'small_box', lambda: True)
    assert trailer.Trailer({'trailer': 'http://x/t.mp4', 'tmdb': '1'}).wanted()
    monkeypatch.setattr(trailer, 'mode', lambda: trailer.OFF)          # « Désactivée » dans les réglages
    assert not trailer.Trailer({'trailer': 'http://x/t.mp4', 'tmdb': '1'}).wanted()


def test_stop_is_not_held_while_the_trailer_waits_for_a_busy_kodi(monkeypatch):
    # Kodi attend encore une autre extension : la bande-annonce attend hors du verrou, et stop()
    # (la vraie vidéo trouvée) n'attend pas derrière elle.
    _flow(monkeypatch)
    release = threading.Event()
    monkeypatch.setattr(kodi, 'wait_free', lambda limit=60, should_stop=lambda: False: (
        release.wait(5) and not should_stop()))
    preview = trailer.Trailer({'trailer': 'http://x/t.mp4', 'tmdb': '1'})
    preview.start()
    time.sleep(0.2)
    begin = time.time()
    preview.stop()
    assert time.time() - begin < 1
    release.set()
    time.sleep(0.2)
    assert _Events.made == []                        # arrêtée avant de partir : jamais lancée


def test_stop_waits_for_a_late_trailer_from_its_request_not_from_now(monkeypatch):
    _flow(monkeypatch)
    monkeypatch.setattr(trailer, 'START_WAIT', 1.0)
    _Events.fail = True                              # YouTube prépare encore
    preview = trailer.Trailer({'trailer': 'http://x/t.mp4', 'tmdb': '1'})
    preview.start()
    assert _wait(lambda: _Events.made and _Events.made[0].played)
    _Events.made[0].asked_at = time.time() - 2.9     # demandée il y a presque 3 s
    begin = time.time()
    preview.stop()
    assert time.time() - begin < 0.6                 # plus besoin d'attendre START_WAIT entier


# --- 2.18.2 : la barre de volume de Kodi ne reste plus affichée pendant la recherche --------

def test_sound_comes_back_without_showing_kodis_volume_bar(monkeypatch, tmp_path):
    home = _Home()
    monkeypatch.setattr(kodi, 'HOME', home)
    monkeypatch.setattr(kodi, 'profile_path', lambda *parts: str(tmp_path.joinpath(*parts)))
    seen = []

    def set_mute(on):
        # au moment où Kodi rend le son (et ouvre sa barre de volume), le skin doit la cacher
        seen.append((on, home.getProperty(trailer.MUTED), home.getProperty(trailer.UNMUTING)))

    monkeypatch.setattr(trailer, '_set_mute', set_mute)
    muted = {'on': True}
    monkeypatch.setattr(trailer.xbmc, 'getCondVisibility', lambda cond: muted['on'] if cond == 'Player.Muted' else False,
                        raising=False)
    home.setProperty(trailer.MUTED, '1')
    trailer.restore_sound()
    assert len(seen) == 1 and seen[0][:2] == (False, '1') and seen[0][2]
    assert home.getProperty(trailer.MUTED) == '' and home.getProperty(trailer.UNMUTING)
    trailer.restore_sound()                                  # son pas coupé par Raketa : rien
    assert len(seen) == 1
    # 2.18.4 : son déjà rendu à la main pendant la bande-annonce : pas de barre de volume à venir,
    # donc UNMUTING n'est pas posé (il restait et cachait la barre de volume pour de bon).
    home.clearProperty(trailer.UNMUTING)
    home.setProperty(trailer.MUTED, '1')
    muted['on'] = False
    trailer.restore_sound()
    assert len(seen) == 1 and home.getProperty(trailer.MUTED) == '' and home.getProperty(trailer.UNMUTING) == ''
    source = open(trailer.__file__, encoding='utf-8').read()
    muting = source[source.index('if mode() == SILENT'):source.index('self.events = _Events(self.player,')]
    assert muting.index('setProperty(MUTED') < muting.index('_set_mute(True)')
    assert muting.index('_note_muted(True)') < muting.index('_set_mute(True)')     # noté avant de couper
    assert 'clearProperty(UNMUTING)' in muting


def test_sound_given_back_at_start_when_kodi_stopped_during_a_silent_trailer(monkeypatch, tmp_path):
    # 2.18.3 : Kodi arrêté net pendant une bande-annonce sans le son restait muet au démarrage.
    home = _Home()
    monkeypatch.setattr(kodi, 'HOME', home)
    monkeypatch.setattr(kodi, 'profile_path', lambda *parts: str(tmp_path.joinpath(*parts)))
    monkeypatch.setattr(kodi, 'log', lambda *a, **k: None)
    calls = []
    monkeypatch.setattr(trailer, '_set_mute', calls.append)
    muted = {'on': True}
    monkeypatch.setattr(trailer.xbmc, 'getCondVisibility', lambda cond: muted['on'] if cond == 'Player.Muted' else False,
                        raising=False)
    assert not trailer.restore_after_crash()                 # rien de noté : on ne touche à rien
    trailer._note_muted(True)
    home.setProperty(trailer.MUTED, '1')                    # une recherche en cours (même Kodi)
    assert not trailer.restore_after_crash() and calls == []
    home.clearProperty(trailer.MUTED)                       # Kodi relancé : propriété perdue, fichier là
    assert trailer.restore_after_crash() and calls == [False]
    assert home.getProperty(trailer.UNMUTING) and not tmp_path.joinpath(trailer.MUTED_FILE).exists()
    assert not trailer.restore_after_crash()                 # une seule fois
    trailer._note_muted(True)
    muted['on'] = False                                     # Kodi pas muet : fichier oublié, rien d'autre
    assert not trailer.restore_after_crash() and calls == [False]
    assert not tmp_path.joinpath(trailer.MUTED_FILE).exists()
    # rendu normalement : le fichier disparaît aussi
    trailer._note_muted(True)
    home.setProperty(trailer.MUTED, '1')
    trailer.restore_sound()
    assert not tmp_path.joinpath(trailer.MUTED_FILE).exists()


# --- Bande-annonce de la page d'un titre (2.18.3) --------------------------------------------------

class _PagePlayer(object):
    def __init__(self, frames, files=None):
        self.frames, self.played, self.stops = list(frames), [], 0
        self.files = list(files or [])
        self.file = ''

    def play(self, url, item):
        self.played.append(url)

    def isPlayingVideo(self):
        playing = self.frames.pop(0) if self.frames else False
        if playing and self.files:
            self.file = self.files.pop(0)
        return playing

    def getPlayingFile(self):
        return self.file

    def stop(self):
        self.stops += 1
        self.frames = []


class _PageMonitor(object):
    def __init__(self, clock):
        self.clock = clock

    def abortRequested(self):
        return False

    def waitForAbort(self, seconds):
        self.clock['t'] += seconds
        return False


def test_page_trailer_plays_until_it_ends_and_the_service_leaves_it_alone(monkeypatch):
    home = _Home()
    monkeypatch.setattr(kodi, 'HOME', home)
    monkeypatch.setattr(trailer, 'close_failure', lambda: False)
    clock = {'t': 0.0}
    seen = []

    class _Seeing(_PagePlayer):
        def isPlayingVideo(self):
            seen.append((trailer.page_playing(), trailer.playing()))
            return _PagePlayer.isPlayingVideo(self)

    player = _Seeing([False, True, True, True, False])
    assert trailer.play_full(YT % 'abc', player=player, monitor=_PageMonitor(clock), clock=lambda: clock['t'])
    assert player.played == [YT % 'abc']
    # Pendant qu'elle joue : bande-annonce pour le service (pas de sous-titres, pas de reprise…)
    assert seen and all(page and any_trailer for page, any_trailer in seen)
    assert home.getProperty(trailer.PAGE) == '' and home.getProperty(trailer.PAGE_BEAT) == ''
    assert not trailer.page_playing() and not trailer.playing()


def test_page_trailer_that_never_starts_gives_up(monkeypatch):
    home = _Home()
    monkeypatch.setattr(kodi, 'HOME', home)
    monkeypatch.setattr(trailer, 'close_failure', lambda: False)
    clock = {'t': 0.0}
    assert not trailer.play_full(YT % 'x', player=_PagePlayer([]), monitor=_PageMonitor(clock),
                                 clock=lambda: clock['t'], start_wait=3)
    assert 3 <= clock['t'] < 5 and home.getProperty(trailer.PAGE) == ''


def test_a_page_trailer_left_behind_or_a_real_video_is_not_a_trailer(monkeypatch):
    home = _Home()
    monkeypatch.setattr(kodi, 'HOME', home)
    home.setProperty(trailer.PAGE, YT % 'abc')
    home.setProperty(trailer.PAGE_BEAT, '1000')
    assert trailer.page_playing(now=1005) and not trailer.page_playing(now=1016)   # appel coupé net
    home.setProperty(trailer.PLAYING_PROPERTY, '{"k": "movie"}')                   # vraie lecture lancée
    assert not trailer.page_playing(now=1005)
    home.clearProperty(trailer.PLAYING_PROPERTY)
    home.setProperty(trailer.PAGE_BEAT, 'abîmé')
    assert not trailer.page_playing(now=1005)


def test_page_trailer_needs_youtube_and_a_tmdb_number(monkeypatch):
    key = 'dQw4w9WgXcQ'                                     # clé YouTube : 11 caractères
    monkeypatch.setattr(trailer, '_from_tmdb', lambda info: key if info == {'kind': 'show', 'tmdb': '42'} else '')
    assert trailer.for_page('show', 42, has_youtube=True) == YT % key
    assert trailer.for_page('show', '42', has_youtube=False) == ''
    assert trailer.for_page('show', 'x42', has_youtube=True) == ''
    assert trailer.for_page('movie', 7, has_youtube=True) == ''


def test_unmuting_flag_expires_even_if_kodis_volume_bar_never_opened(monkeypatch):
    # 2.18.4 : sans barre de volume ouverte (pas de onunload), UNMUTING restait posé et la barre
    # de volume de Kodi ne s'affichait plus jamais. Le service l'efface au bout de 5 s.
    home = _Home()
    monkeypatch.setattr(kodi, 'HOME', home)
    assert not trailer.expire_unmuting(now=100.0)
    home.setProperty(trailer.UNMUTING, '100.0')
    assert not trailer.expire_unmuting(now=102.0) and home.getProperty(trailer.UNMUTING)
    assert trailer.expire_unmuting(now=100.0 + trailer.UNMUTING_FOR) and not home.getProperty(trailer.UNMUTING)
    home.setProperty(trailer.UNMUTING, '1')                     # ancienne valeur (2.18.3)
    assert trailer.expire_unmuting(now=1000.0) and not home.getProperty(trailer.UNMUTING)
    source = open(os.path.join(os.path.dirname(trailer.__file__), 'service.py'), encoding='utf-8').read()
    loop = source[source.index('trailer.cleanup_stale()'):source.index('self._guarded(self._watch_freeze)')]
    assert 'trailer.expire_unmuting()' in loop


# --- 2.18.4 : bande-annonce de la page lente à partir, Retour, vidéo lancée à sa place ----------

def test_page_trailer_waits_while_youtube_prepares_and_stops_one_that_starts_too_late(monkeypatch):
    home = _Home()
    monkeypatch.setattr(kodi, 'HOME', home)
    monkeypatch.setattr(kodi, 'log', lambda *a, **k: None)
    monkeypatch.setattr(trailer, 'close_failure', lambda: False)
    clock = {'t': 0.0}
    # YouTube met 20 s à préparer la vidéo (Kodi affiche « Patiente… ») : elle part, elle est suivie.
    player = _PagePlayer([False] * 70 + [True, True, False])
    waiting = lambda: clock['t'] < 20                      # noqa: E731
    assert trailer.play_full(YT % 'a', player=player, monitor=_PageMonitor(clock), clock=lambda: clock['t'],
                             waiting=waiting, fullscreen=lambda: True)
    assert player.stops == 0
    # Kodi attend encore au-delà de START_CAP : abandon ; elle part juste après, elle est arrêtée
    # (avant 2.18.4, elle jouait comme une vraie vidéo derrière la page revenue).
    clock['t'] = 0.0
    player = _PagePlayer([False] * 400)
    monkeypatch.setattr(kodi, 'stop_player', player.stop)

    def late_waiting():
        if clock['t'] >= trailer.START_CAP + 2:
            player.frames = [True] * 5                     # la vidéo démarre enfin
            return False
        return True

    assert not trailer.play_full(YT % 'b', player=player, monitor=_PageMonitor(clock), clock=lambda: clock['t'],
                                 waiting=late_waiting, fullscreen=lambda: True)
    assert player.stops == 1 and home.getProperty(trailer.PAGE) == ''
    assert clock['t'] < trailer.START_CAP + trailer.LATE_WAIT + 3


def test_page_trailer_stops_on_back_and_lets_go_of_a_video_that_replaces_it(monkeypatch):
    home = _Home()
    monkeypatch.setattr(kodi, 'HOME', home)
    monkeypatch.setattr(trailer, 'close_failure', lambda: False)
    clock = {'t': 0.0}
    # Retour avec « Retour garde la lecture » : le plein écran se ferme mais la vidéo continue ;
    # la bande-annonce est arrêtée au lieu de jouer derrière la page.
    full = iter([True, True, False])
    player = _PagePlayer([True] * 10, files=['https://yt/a.mp4'] * 10)
    monkeypatch.setattr(kodi, 'stop_player', lambda: player.stop())
    assert trailer.play_full(YT % 'a', player=player, monitor=_PageMonitor(clock), clock=lambda: clock['t'],
                             waiting=lambda: False, fullscreen=lambda: next(full, False))
    assert player.stops == 1 and clock['t'] < 2
    # Une vraie vidéo lancée à sa place : n'est plus suivie (PAGE effacé, le service la reprend en main)
    player = _PagePlayer([True] * 400, files=['https://yt/a.mp4', 'https://yt/a.mp4', 'http://host/film.mkv'] + ['http://host/film.mkv'] * 400)
    seen = []

    class _Seeing(object):
        def abortRequested(self):
            return False

        def waitForAbort(self, seconds):
            clock['t'] += seconds
            seen.append(trailer.page_playing())
            return False

    assert trailer.play_full(YT % 'a', player=player, monitor=_Seeing(), clock=lambda: clock['t'],
                             waiting=lambda: False, fullscreen=lambda: True)
    assert player.stops == 0 and len(seen) == 2 and not trailer.page_playing()
