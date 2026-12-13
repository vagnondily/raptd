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
    assert trailer.playing()
    home.setProperty(trailer.PLAYING_PROPERTY, '{"key": "movie:1"}')
    assert not trailer.playing()                                           # le service suit la vraie vidéo


# --- Démarrer, arrêter ---------------------------------------------------------------------------

class _Events(object):
    made = []

    def __init__(self):
        self.started = threading.Event()
        self.over = threading.Event()
        self.played = []
        _Events.made.append(self)

    def play(self, url, item, windowed):
        self.played.append((url, windowed))
        self.started.set()


class _Player(object):
    stops = []

    def isPlaying(self):
        return False

    def stop(self):
        _Player.stops.append(True)
        for events in _Events.made:
            events.over.set()


def _flow(monkeypatch):
    home = _Home()
    _Events.made, _Player.stops = [], []
    monkeypatch.setattr(kodi, 'HOME', home)
    monkeypatch.setattr(kodi, 'log', lambda *a, **k: None)
    monkeypatch.setattr(kodi, 'has_addon', lambda addon_id: False)
    monkeypatch.setattr(trailer, '_Events', _Events)
    monkeypatch.setattr(trailer.xbmc, 'Player', _Player)
    monkeypatch.setattr(trailer, 'mode', lambda: trailer.SOUND)
    monkeypatch.setattr(trailer, 'restore_sound', lambda: None)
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
