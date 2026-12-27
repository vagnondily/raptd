# -*- coding: utf-8 -*-
"""Tests 2.25.7 (sans Kodi) : réglages coupés en pleine écriture, liste de la nuit, chaînes de Madagascar que GitHub
ne lit pas, guide mal écrit, comptes d'abonnement, radios, qualité entre crochets, séries du même nom…"""
import importlib
import io
import json
import os
import re
import sys
import threading
import time
import types
import xml.etree.ElementTree as ET
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit

import pytest

sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'tools'))
import test_tv_225 as tv  # noqa: E402
from test_nextprep import _Home  # noqa: E402
from test_french_and_rows_222 import home, settings  # noqa: E402
from test_search_225 import FILM, launch  # noqa: E402
from test_stall import _Session, _service  # noqa: E402
from test_ytlive import VIVA_URL  # noqa: E402
from test_titles_2253 import EPISODE, _Conf, _item, _kept, _tv  # noqa: E402

import iptv_clean  # noqa: E402
from raketa import (crawler, epgslim, iptv, iptvkodi, keepset, kodi, later, netspeed, player, problems,  # noqa: E402
                    service, sources, store, textmatch, updater)

iptv_clean.PAUSE = 0              # (pas d'attente entre deux essais dans les tests)

box = tv.box
FIXTURES = (home, settings, launch, box)
ROOT = os.path.join(os.path.dirname(__file__), '..')
GOOD = b'<settings version="2">\n    <setting id="langs">0</setting>\n</settings>\n'
BETTER = GOOD.replace(b'>0<', b'>1<')


# --- Vitesse ------------------------------------------------------------------------------------

def test_loading_modules_is_not_counted_as_the_connection_opening(monkeypatch):
    """Comptée dans l'ouverture, cette seconde faisait croire à un envoi instantané : 2 Mo envoyés au lieu de 128 Ko."""
    now = [0.0]

    def spend(seconds, value=None):
        now[0] += seconds
        return value

    class _Reply(io.BytesIO):
        def read(self, size=-1):
            return spend(0.01, super().read(size))

    real = netspeed.Request
    monkeypatch.setattr(netspeed, 'Request', lambda *a, **k: spend(0.7, real(*a, **k)))
    monkeypatch.setattr(netspeed, 'tls', lambda: spend(0.4))
    speed, opening = netspeed.measure('https://speed.example/x', clock=lambda: now[0],
                                      opener=lambda request, timeout: spend(0.2, _Reply(b'x' * 600000)))
    assert speed and 200 <= opening <= 215


# --- Réglages abîmés -------------------------------------------------------------------------------

def _files(tmp_path, data=None, copy=None):
    for name, content in ((keepset.FILE, data), (keepset.COPY, copy)):
        if content is not None:
            (tmp_path / name).write_bytes(content)
    keepset._SEEN.clear()
    return str(tmp_path / keepset.FILE), str(tmp_path / keepset.COPY)


@pytest.mark.parametrize('data', [b'', b'  \n', b'<settings version="2">\n    <setting id="la', GOOD[:-3], b'\0' * 400])
def test_settings_cut_while_being_written_come_back(tmp_path, data):
    both = _files(tmp_path, data, GOOD)
    assert keepset.repair(*both, wait=lambda s: None) == 'restored'
    assert (tmp_path / keepset.FILE).read_bytes() == GOOD and (tmp_path / keepset.COPY).read_bytes() == GOOD
    # Sans copie saine : le fichier est retiré (Kodi en refait un ; abîmé, il n'enregistrait plus jamais rien).
    (tmp_path / keepset.FILE).write_bytes(data)
    (tmp_path / keepset.COPY).write_bytes(data)
    assert keepset.repair(*both, wait=lambda s: None) == 'cleared' and not (tmp_path / keepset.FILE).exists()


@pytest.mark.parametrize('data', [GOOD, b'<settings version="2" />', b'<?xml version="1.0"?>\n<settings/>\n', None])
def test_good_settings_are_never_touched(tmp_path, data):
    both = _files(tmp_path, data, BETTER)
    assert keepset.repair(*both, wait=lambda s: pytest.fail('fichier sain')) == ''
    assert data is None or (tmp_path / keepset.FILE).read_bytes() == data


def test_settings_being_written_right_now_are_left_alone(tmp_path):
    both = _files(tmp_path, b'', GOOD)
    assert keepset.repair(*both, wait=lambda s: (tmp_path / keepset.FILE).write_bytes(BETTER)) == ''
    assert (tmp_path / keepset.FILE).read_bytes() == BETTER


def test_the_copy_follows_the_settings_but_never_a_damaged_file(tmp_path):
    both = _files(tmp_path, GOOD)
    path = tmp_path / keepset.FILE
    now = os.stat(str(path)).st_mtime
    assert not keepset.keep(*both, now=now + 1)                    # Kodi en écrit peut-être d'autres
    assert keepset.keep(*both, now=now + 9) and not keepset.keep(*both, now=now + 20)
    path.write_bytes(GOOD[:20])
    os.utime(str(path), (now + 30, now + 30))
    assert not keepset.keep(*both, now=now + 60) and (tmp_path / keepset.COPY).read_bytes() == GOOD
    path.write_bytes(BETTER)
    os.utime(str(path), (now + 90, now + 90))
    assert keepset.keep(*both, now=now + 120) and (tmp_path / keepset.COPY).read_bytes() == BETTER
    assert sorted(os.listdir(str(tmp_path))) == sorted([keepset.FILE, keepset.COPY])


KODI_GOOD = b'<settings version="2">\n <setting id="lookandfeel.skin">skin.raketaflow</setting>\n</settings>\n'
KODI_NEW = b'<settings version="2">\n <setting id="lookandfeel.skin" default="true">skin.estuary</setting>\n</settings>\n'
LOST = ('2026-12-27 17:00:00.000 T:1    error <general>: CSettings: unable to load settings from '
        'special://profile/guisettings.xml, creating new default settings\n')


def _data(tmp_path, monkeypatch, copy=KODI_GOOD):
    """Dossier de données de Kodi : userdata/addon_data/plugin.video.raketaflow."""
    folder = tmp_path / 'addon_data' / kodi.ADDON_ID
    folder.mkdir(parents=True)
    monkeypatch.setattr(kodi, 'PROFILE', str(folder) + os.sep)
    monkeypatch.setattr(service, '_profile_folder', lambda: str(tmp_path) + os.sep)
    (tmp_path / keepset.KODI_FILE).write_bytes(KODI_NEW)
    if copy:
        (folder / keepset.KODI_COPY).write_bytes(copy)
    keepset._SEEN.clear()
    return folder


def test_other_addons_settings_are_kept_and_repaired(tmp_path, monkeypatch):
    folder = _data(tmp_path, monkeypatch)
    vstream = tmp_path / 'addon_data' / 'plugin.video.vstream'
    vstream.mkdir()
    (vstream / keepset.FILE).write_bytes(GOOD)
    os.utime(str(vstream / keepset.FILE), (time.time() - 60,) * 2)
    service._keep_settings()
    assert (folder / keepset.OTHERS / 'plugin.video.vstream.xml').read_bytes() == GOOD
    (vstream / keepset.FILE).write_bytes(b'')
    notes = []
    monkeypatch.setattr(problems, 'note_fix', notes.append)
    monkeypatch.setattr(service, 'T', lambda number: 'T%d' % number)
    monkeypatch.setattr(kodi, 'reload_settings', lambda: pytest.fail('réglages de Raketa Flow intacts'))
    monkeypatch.setattr(keepset.repair, '__defaults__', (lambda seconds: None,))
    service._repair_settings()
    assert (vstream / keepset.FILE).read_bytes() == GOOD and notes == ['plugin.video.vstream : T33567']
    assert not (tmp_path / 'addon_data' / 'script.trakt').exists()          # extension absente : rien n'est créé


def test_only_kodis_settings_with_our_look_are_copied(tmp_path, monkeypatch):
    folder = _data(tmp_path, monkeypatch, copy=None)
    path, later_on = tmp_path / keepset.KODI_FILE, time.time() + 60
    assert not keepset.keep_kodi(str(folder), str(tmp_path), later_on)      # Kodi reparti de zéro : surtout pas
    path.write_bytes(KODI_GOOD)
    assert keepset.keep_kodi(str(folder), str(tmp_path), later_on)
    assert (folder / keepset.KODI_COPY).read_bytes() == KODI_GOOD
    path.write_bytes(KODI_GOOD[:-9])
    assert not keepset.keep_kodi(str(folder), str(tmp_path), later_on + 60)
    assert (folder / keepset.KODI_COPY).read_bytes() == KODI_GOOD


def test_kodi_that_lost_its_settings_gets_them_back_after_it_closes(tmp_path, monkeypatch):
    folder, path = _data(tmp_path, monkeypatch), tmp_path / keepset.KODI_FILE
    asks = lambda log, skin: keepset.kodi_reset(str(folder), str(tmp_path), log, skin)   # noqa: E731
    assert not asks('', 'skin.estuary') and path.read_bytes() == KODI_NEW   # une autre apparence choisie exprès
    assert asks(LOST, 'skin.estuary') and path.read_bytes() == KODI_GOOD    # tout de suite, s'il est coupé net
    path.write_bytes(KODI_NEW)                                              # … mais Kodi réécrit les siens en quittant
    assert not keepset.keep_kodi(str(folder), str(tmp_path), time.time() + 60)
    service._give_kodi_back()
    assert path.read_bytes() == KODI_GOOD
    path.write_bytes(KODI_NEW)
    assert asks('', 'skin.estuary')                                         # coupé net après un enregistrement : encore
    assert not asks('', 'skin.raketaflow') and not (folder / keepset.KODI_WAITS).exists()     # revenu : fini
    path.write_bytes(KODI_NEW)
    service._give_kodi_back()
    assert path.read_bytes() == KODI_NEW                                    # plus rien n'est remis ensuite


def test_kodi_lost_its_settings_and_there_is_no_copy(tmp_path, monkeypatch):
    folder = _data(tmp_path, monkeypatch, copy=None)
    assert not keepset.kodi_reset(str(folder), str(tmp_path), LOST, 'skin.estuary')
    (folder / keepset.KODI_COPY).write_bytes(KODI_NEW)                      # copie sans notre apparence : inutile
    assert not keepset.kodi_reset(str(folder), str(tmp_path), LOST, 'skin.estuary')
    assert (tmp_path / keepset.KODI_FILE).read_bytes() == KODI_NEW


@pytest.mark.parametrize('yes, done', [(True, ['Quit']), (False, ['service'])])
def test_the_service_offers_to_close_kodi(tmp_path, monkeypatch, yes, done):
    import xbmc
    import xbmcgui
    _data(tmp_path, monkeypatch)
    log = tmp_path / 'kodi.log'
    log.write_text(LOST, encoding='utf-8')
    order = []
    monkeypatch.setattr(problems, 'kodi_log_path', lambda old=False: str(log))
    monkeypatch.setattr(problems, 'note_fix', lambda text: None)
    monkeypatch.setattr(xbmc, 'getSkinDir', lambda: 'skin.estuary', raising=False)
    monkeypatch.setattr(xbmc, 'getCondVisibility', lambda condition: True, raising=False)
    monkeypatch.setattr(xbmc, 'executebuiltin', lambda command, *a: order.append(command), raising=False)
    monkeypatch.setattr(xbmcgui, 'Dialog', lambda: types.SimpleNamespace(yesno=lambda *a, **k: yes), raising=False)
    monkeypatch.setattr(kodi, 'monitor', lambda: types.SimpleNamespace(
        waitForAbort=lambda seconds: True, abortRequested=lambda: False))
    monkeypatch.setattr(service, 'Service', lambda: types.SimpleNamespace(run=lambda: order.append('service')))
    monkeypatch.setattr(kodi, 'text_in', lambda language: str)
    service.run()
    assert order == done and (tmp_path / keepset.KODI_FILE).read_bytes() == KODI_GOOD


class _Clock:
    """Horloge du service : waitForAbort avance le temps au lieu d'attendre."""
    def __init__(self, end):
        self.now, self.end = 0.0, end

    def abortRequested(self):
        return self.now >= self.end

    def waitForAbort(self, seconds):
        self.now += seconds
        return self.abortRequested()


@pytest.mark.parametrize('length', [2520, 2521, 2523])
def test_the_copy_still_follows_the_settings_after_a_video(monkeypatch, length):
    """La boucle avance de 1 s pendant une vidéo et de 5 s ensuite : le bon moment ne tombait plus jamais juste."""
    import xbmc
    svc = service.Service.__new__(service.Service)
    svc.restarted, svc.session, svc.setup_offered, svc.monitor = False, None, True, _Clock(5400)
    for name in ('_watch_freeze', '_watch_skin', 'tick', '_usual_voice', '_housekeeping', '_offer_setup', '_sync_if_due',
                 '_update_waiting'):
        setattr(svc, name, lambda *a, **k: False)
    svc.freeze_watching = lambda: 600 <= svc.monitor.now < 600 + length
    kept = []
    monkeypatch.setattr(service, '_keep_settings', lambda: kept.append(svc.monitor.now))
    for name in ('_spawn', '_publish_trakt', '_republish_on_language', '_drop_dead_loading'):
        monkeypatch.setattr(service, name, lambda *a, **k: '')
    monkeypatch.setattr(kodi, 'log', lambda *a, **k: None)
    monkeypatch.setattr(kodi, 'apply_pending', lambda *a, **k: False)
    monkeypatch.setattr(kodi, 'playing', lambda: False)
    monkeypatch.setattr(xbmc, 'getGlobalIdleTime', lambda: 0, raising=False)
    monkeypatch.setattr(service, 'threading', types.SimpleNamespace(Thread=lambda *a, **k: types.SimpleNamespace(
        start=lambda: None, is_alive=lambda: False)))
    svc._run_loop()
    after = [moment for moment in kept if moment >= 600 + length]
    assert len(after) >= (5400 - 600 - length) / 15 and svc.monitor.now >= 5400


def test_the_service_repairs_before_reading_anything(tmp_path, monkeypatch):
    tmp_path = _data(tmp_path, monkeypatch, copy=None)
    _files(tmp_path, b'', GOOD)
    order = []
    monkeypatch.setattr(kodi, 'reload_settings', lambda: order.append('relus'))
    monkeypatch.setattr(problems, 'note_fix', order.append)
    monkeypatch.setattr(service, 'T', lambda number: 'T%d' % number)
    monkeypatch.setattr(keepset.time, 'sleep', lambda seconds: None)
    monkeypatch.setattr(keepset.repair, '__defaults__', (lambda seconds: None,))
    monkeypatch.setattr(service, 'Service', lambda: order.append('service') or types.SimpleNamespace(run=lambda: None))
    service.run()
    assert order == ['relus', 'T33567', 'service'] and (tmp_path / keepset.FILE).read_bytes() == GOOD
    del order[:]
    service.run()                                                 # rien d'abîmé : rien de dit
    assert order == ['service']


def test_the_default_button_of_a_page_cannot_erase_an_account():
    """Kodi remet à zéro tous les réglages de la page, même cachés : ceux-là ont leur propre page, jamais montrée."""
    tree = ET.parse(os.path.join(ROOT, 'plugin.video.raketaflow', 'resources', 'settings.xml'))
    precious = re.compile(r'(?:rd|ad|pm|tb|dl)_(?:token|refresh|user|pushed|client_id|client_secret|expires)$|setup_|'
                          r'ui_language$|profile_id$|sync_(?:token|gist|code|key|salt|user|box_name|client_id)$')
    found = 0
    for category in tree.getroot().iter('category'):
        rows = [row for row in category.iter('setting') if row.get('id')]
        kept = [row.get('id') for row in rows if precious.match(row.get('id'))]
        found += len(kept)
        if kept:
            assert all(row.get('visible') == 'false' for row in category.iter('setting')), kept
    assert found >= 28


# --- Textes : les chemins annoncés existent -----------------------------------------------------------

def test_the_paths_named_in_the_messages_exist():
    texts = {}
    for name in ('plugin', 'skin'):
        for line in io.open(os.path.join(ROOT, 'tools', 'i18n', name + '.tsv'), encoding='utf-8'):
            parts = line.rstrip('\n').split('\t')
            if parts[0].isdigit():
                texts[int(parts[0])] = parts[1:]
    skin = lambda name: io.open(os.path.join(ROOT, 'skin.raketaflow', '1080i', name), encoding='utf-8').read()  # noqa: E731
    settings = io.open(os.path.join(ROOT, 'plugin.video.raketaflow', 'resources', 'settings.xml'), encoding='utf-8').read()
    tiles = [int(n) for n in re.findall(r'<label>\$LOCALIZE\[(31\d+)\]</label>', skin('Settings.xml'))]
    inside = [int(n) for n in re.findall(r'LOCALIZE\[(31\d+)\]', skin('SkinSettings.xml'))]
    pages = [int(n) for n in re.findall(r'<category label="(\d+)"', settings)]
    for lang, word in ((0, 'Settings'), (1, 'Réglages')):
        first = [texts[n][lang] for n in tiles if n in texts]
        second = [texts[n][lang] for n in inside + pages if n in texts]
        checked = 0
        for number, both in texts.items():
            for path in re.findall(r'%s ›((?: [^›.:()]+ ›)* [^›.:()]+)' % word, both[lang]):
                steps = [step.strip(' “”«»…') for step in path.split('›')]
                assert any(steps[0].startswith(name) for name in first), (number, steps)
                assert len(steps) < 2 or any(steps[1].startswith(name.strip(' …')) for name in second), (number, steps)
                checked += 1
            assert '%s →' % word not in both[lang], number
        assert checked > 12


# --- Recherche des liens ---------------------------------------------------------------------------------

def _cand(name, **more):
    return dict({'label': name, 'lang': 'vf', 'host': 'uqload', 'height': 1080, 'order': 0}, **more)


@pytest.mark.parametrize('quality', [False, True])
def test_a_film_filmed_in_a_cinema_comes_after_a_clean_copy(quality):
    prefs = sources.Prefs(quality_first=quality)
    prefs.block_cam = False
    ranked, dropped = sources.rank([_cand('CAM', cam=True), _cand('propre', height=480, order=5)], prefs)
    assert [c['label'] for c in ranked] == ['propre', 'CAM'] and not dropped


def test_one_fake_among_refused_torrents_is_not_all_fakes(launch, monkeypatch):
    from raketa import perf, setup
    monkeypatch.setattr(perf, 'elementum_wake', lambda **k: True)
    monkeypatch.setattr(perf, 'elementum_settle', lambda **k: None)
    monkeypatch.setattr(setup, 'apply_elementum_rules', lambda: False)
    found = [{'name': 'Film.2020.1080p.exe', 'seeds': 90, 'size': 9e8},
             {'name': 'Film.2020.HDCAM.1080p.mkv', 'seeds': 90, 'size': 2e9}]
    for name, value in (
            ('elementum_url', lambda info: 'plugin://torrent/'), ('_known_torrent', lambda *a, **k: None),
            ('_prepared_torrents', lambda info: None), ('_torrent_search', lambda *a: found),
            ('prefs_from_settings', lambda *a: sources.Prefs())):
        monkeypatch.setattr(player, name, value)
    said = []
    monkeypatch.setattr(kodi, 'notify', lambda text, **k: said.append(text))
    monkeypatch.setattr(player, 'T', lambda number: 'T%d %%s' % number)
    state = {}
    assert not player.try_elementum(-1, FILM, state=state)
    assert not state.get('fakes') and not any(text.startswith('T33314') for text in said)


@pytest.mark.parametrize('label, height, lang', [
    ('Dune [BDRip 1080p] [VF]', 1080, 'vf'), ('Dune [Integrale 720p][VOSTFR]', 720, 'vostfr'),
    ('[COLOR coral]Dune[/COLOR] [B]1080p[/B] [MULTI]', 1080, 'multi'), ('[I]Dune[/I] [Bluray 2160p]', 2160, None)])
def test_quality_written_in_square_brackets_is_read(label, height, lang):
    flat = sources._without_title(label, 'Dune')
    assert textmatch.detect_quality(flat)[0] == height
    assert 'color' not in flat and 'coral' not in flat
    assert lang is None or textmatch.detect_lang(flat) == lang


def test_words_of_a_copy_are_not_words_of_the_title():
    for words in ('BDRip', 'x265', 'HEVC', 'h264', 'BRRip', 'HDRip'):
        assert textmatch.core_title('Dune %s' % words) == 'dune', words
    assert textmatch.core_title('X-Men') == 'x men' and textmatch.core_title('H2O') == 'h2o'


# --- Séries du même nom : le nombre de saisons tranche ------------------------------------------------------

OLD, NEW = (22, 22, 22, 22, 23, 23, 22, 22), (22, 19, 18, 13)


def _seasons(counts):
    return [{'season_number': 0, 'episode_count': 9}] + [
        {'season_number': i + 1, 'episode_count': n, 'air_date': '2000-01-01'} for i, n in enumerate(counts)]


def _charmed(year, season=1, episode=5, silent=False, anime=False):
    work = crawler.Work(EPISODE, 'Charmed', None, season, episode, '7', anime=anime)
    mine, twin = (OLD, NEW) if year == 1998 else (NEW, OLD)
    conf = _Conf(tv_7=dict(_tv('Charmed', year, 2000, ident=7), seasons=_seasons(mine)),
                 tv_99=None if silent else dict(_tv('Charmed', 0, 2000), seasons=_seasons(twin)),
                 search_tv={'results': [_tv('Charmed', year, 2000, ident=7), _tv('Charmed', 2016 - year + 2000, 2000)]})
    work.about = lambda: crawler.tmdb_facts(work, conf)
    return work


def _pages(count, site='wiflix', **more):
    return [_item('[COLOR coral]S%02d[/COLOR] Charmed' % n, site, sSeason=str(n), **more) for n in range(1, count + 1)]


def test_as_many_seasons_as_only_one_of_the_two_series():
    assert _kept(_charmed(2018), *_pages(8)) == []                       # celle de 1998
    assert [doubt for _, doubt in _kept(_charmed(1998), *_pages(8))] == [False]
    assert [doubt for _, doubt in _kept(_charmed(2018), *_pages(4))] == [True]        # l'une ou l'autre
    assert [doubt for _, doubt in _kept(_charmed(1998), *_pages(4))] == [True]
    assert [doubt for _, doubt in _kept(_charmed(1998, 6), _item('Charmed', 's'))] == [False]   # que 1998 a une saison 6
    both = _pages(8) + [dict(item, path=item['path'] + '-b') for item in _pages(4)]
    assert set(doubt for _, doubt in _kept(_charmed(2018), *both)) == {True}
    assert set(doubt for _, doubt in _kept(_charmed(2018, silent=True), *_pages(8))) == {True}


def test_a_brand_new_season_is_not_the_other_series():
    # Saison 5 de celle de 2018, chez un site qui l'a avant TMDB : la série voulue n'est pas écartée.
    assert [doubt for _, doubt in _kept(_charmed(2018, 1), *_pages(5))] == [True]


def _find(work, tree):
    def lister(path):
        for start, children in tree.items():
            if path.startswith(start):
                return [dict(c) for c in children]
        return []
    work.last_resort = True
    return crawler.find_sources(work, lister, sources.Prefs(), parallel=1, sleep=lambda s: None)[0]


def _site(seasons, episodes):
    link = {'label': 'uqload [VF]', 'path': 'plugin://x/link', 'folder': True,
            'params': {'site': 'cHosterGui', 'function': 'play', 'sHosterIdentifier': 'uqload',
                       'sMediaUrl': 'https://uqload.io/e', 'sourceName': 's'}}
    return {'plugin://plugin.video.vstream': [_item('Charmed', 's')], 'plugin://x/s/Charmed': [
                {'label': 'Charmed S%d' % n, 'path': 'plugin://x/season%d' % n, 'folder': True,
                 'params': {'sSeason': str(n), 'site': 's'}} for n in range(1, seasons + 1)],
            'plugin://x/season': [{'label': 'Charmed E%d' % n, 'path': 'plugin://x/episode%d' % n, 'folder': True,
                                   'params': {'sEpisode': str(n), 'site': 's'}} for n in range(1, episodes + 1)],
            'plugin://x/episode': [link]}


def test_the_pages_of_the_site_decide_too():
    assert _find(_charmed(2018), _site(8, 22)) == []
    assert [c.get('unsure') for c in _find(_charmed(1998), _site(8, 22))] == [None]
    assert [c.get('unsure') for c in _find(_charmed(2018), _site(4, 22))] == ['Charmed']
    assert _find(_charmed(2018, 3), _site(4, 22)) == []                  # sa saison 3 n'a que 18 épisodes
    assert [c.get('unsure') for c in _find(_charmed(1998, 3), _site(4, 22))] == [None]


def test_a_series_on_air_with_more_episodes_than_tmdb_counted_is_not_the_other_one():
    """« Matlock » de 2024 : 8 épisodes comptés par TMDB il y a un mois, 11 chez le site. Celle de 1986 en avait 24."""
    def matlock(year, season, episode):
        mine, twin = ((24, 24, 20), (19, 8)) if year == 1986 else ((19, 8), (24, 24, 20))
        work = crawler.Work(EPISODE, 'Charmed', None, season, episode, '7')
        conf = _Conf(tv_7=dict(_tv('Charmed', year, 2000, ident=7), seasons=_seasons(mine)),
                     tv_99=dict(_tv('Charmed', 0, 2000), seasons=_seasons(twin)),
                     search_tv={'results': [_tv('Charmed', year, 2000, ident=7),
                                            _tv('Charmed', 2024 if year == 1986 else 1986, 2000)]})
        work.about = lambda: crawler.tmdb_facts(work, conf)
        return work
    for episode in (3, 8, 11):
        assert [c.get('unsure') for c in _find(matlock(2024, 2, episode), _site(2, 11))] == ['Charmed'], episode
        assert [c.get('unsure') for c in _find(matlock(2024, 3, episode), _site(3, 16))] == ['Charmed']   # sortie depuis
    assert [c.get('unsure') for c in _find(matlock(1986, 2, 5), _site(2, 11))] == ['Charmed']   # jamais « sûr »
    assert _find(matlock(2024, 2, 3), _site(2, 23)) == []


def test_the_numbers_of_an_anime_prove_nothing():
    assert [doubt for _, doubt in _kept(_charmed(1998, 6), _item('Charmed', 's'))] == [False]
    work = _charmed(1998, 6, anime=True)
    assert [doubt for _, doubt in _kept(work, _item('Charmed', 's'))] == [True]


def test_what_tmdb_did_not_say_in_time_is_asked_again_the_next_day_only(monkeypatch):
    kept, asked = {}, []

    class Cache(object):
        def get(self, name, age):
            return kept.get(name)

        def put(self, name, value):
            kept[name] = json.loads(json.dumps(value))

    def conf(twin):
        made = _Conf(tv_7=dict(_tv('Charmed', 2018, 2000, ident=7), seasons=_seasons(NEW)), tv_99=twin,
                     search_tv={'results': [_tv('Charmed', 1998, 2000)]})
        real = made.get
        made.get = lambda url, *more: asked.append(url) or real(url, *more)
        made.cache = Cache()
        return made
    work, now = crawler.Work(EPISODE, 'Charmed', None, 1, 5, '7'), [time.time()]
    monkeypatch.setattr(crawler.time, 'time', lambda: now[0])
    first = crawler.tmdb_facts(work, conf(None))
    count = len(asked)
    assert first['runs'] == [1998] and not all(first['sizes']) and first['again']
    assert crawler.tmdb_facts(work, conf(None))['runs'] == [1998] and len(asked) == count
    now[0] += 90000
    down = conf(None)
    down.get = lambda url, *more: None
    assert crawler.tmdb_facts(work, down)['runs'] == [1998]          # TMDB en panne : ce qu'on savait sert encore
    full = dict(_tv('Charmed', 0, 2000), seasons=_seasons(OLD))
    assert crawler.tmdb_facts(work, conf(full))['runs'] == [1998]    # rendu tout de suite, redemandé à côté
    for _ in range(500):
        if 'again' not in list(kept.values())[0]:
            break
        time.sleep(0.01)
    assert all(crawler.tmdb_facts(work, conf(full))['sizes']) and 'again' not in list(kept.values())[0]
    kept.clear()                                                     # TMDB répond, mais sans aucune saison
    assert crawler.tmdb_facts(work, conf(_tv('Charmed', 0, 2000)))['runs'] == [1998]
    assert 'again' not in list(kept.values())[0]


@pytest.mark.parametrize('label', ['Dune [WEBRIP MD] (TrueFrench)', 'Dune [4K LIGHT] (VF)', 'Dune [HDTV] (VF)', 'Dune [ULTRA HD]'])
def test_a_quality_in_brackets_does_not_hide_the_french_copy(label):
    film = crawler.Work(crawler.FILM if hasattr(crawler, 'FILM') else 'movie', 'Dune', 2021, None, None, None)
    film.about = lambda: None
    picked = crawler.pick_results(film, [_item(label, 'wiflix'), _item('Dune', 'movix')])
    assert sorted(textmatch.strip_tags(item['label']) for item in picked) == sorted([label, 'Dune'])
    other = crawler.pick_results(film, [_item('Dune [REC]', 'wiflix'), _item('Dune', 'movix')])
    assert [item['label'] for item in other] == ['Dune']


def test_a_slow_tmdb_does_not_make_the_search_wait_for_the_seasons(monkeypatch):
    monkeypatch.setattr(crawler, 'FACTS_WAIT', 0.7)
    work = _charmed(2018)
    conf = _Conf(tv_7=dict(_tv('Charmed', 2018, 2000, ident=7), seasons=_seasons(NEW)),
                 search_tv={'results': [_tv('Charmed', 1998, 2000)]})
    real = conf.get

    def slow(url, *more):
        if '/tv/99' in url:
            time.sleep(3)
        return real(url, *more)
    conf.get = slow
    begin = time.time()
    facts = crawler.tmdb_facts(work, conf)
    assert time.time() - begin < 0.7 and facts['runs'] == [1998]


# --- Fin d'un épisode dont la suite n'a encore aucun lien ------------------------------------------------------

@pytest.mark.parametrize('state, shown', [('none', True), ('', False)])
def test_the_end_screen_comes_when_the_next_episode_has_no_link(monkeypatch, state, shown):
    svc = _service(monkeypatch, _Session(2995, 3000))
    screens = []
    svc._end_screen = screens.append
    svc.session.upcoming, svc.session.upnext_done = {'title': 'Suite', 'season': 1, 'episode': 4}, True
    monkeypatch.setattr(kodi, 'HOME', _Home())
    monkeypatch.setattr(player, 'preparing_next', lambda: False)
    kodi.HOME.setProperty(player.NEXT_PREFIX + 'state', state)
    svc.ended(True)
    for _ in range(25):
        if screens:
            break
        threading.Event().wait(0.02)
    assert bool(screens) == shown


# --- Film lancé depuis les menus d'Elementum ---------------------------------------------------------------------

MAGNET = 'magnet:?xt=urn:btih:' + 'a' * 40 + '&dn=Dune.2021'
BY_LIST = ('plugin://plugin.video.elementum/play?tmdb=438631&type=movie&uri=magnet%3A%3Fxt%3Durn%3Abtih%3A'
           + 'a' * 40 + '%26dn%3DDune.2021')


class _Text(str):
    def __mod__(self, values):
        return '%s %r' % (str(self), values)


class _Tag(object):
    def __init__(self, show=''):
        self.show = show

    def getMediaType(self):
        return 'episode' if self.show else 'movie'

    def getTVShowTitle(self):
        return self.show

    def getTitle(self):
        return 'Secrets' if self.show else 'Dune'

    def getSeason(self):
        return 1 if self.show else -1
    getEpisode = getSeason

    def getYear(self):
        return 2021

    def getUniqueID(self, kind):
        return ''


@pytest.mark.parametrize('address, again', [
    (BY_LIST, MAGNET), ('plugin://plugin.video.elementum/movie/438631/play', ''),
    ('plugin://plugin.video.elementum/movie/438631/play/Dune%20%282021%29', ''),
    ('plugin://plugin.video.elementum/show/70523/season/1/episode/1/play/Dark%20S01E01', ''),
    ('plugin://plugin.video.elementum/movie/438631/links/Dune%20%282021%29', None),       # choisi à la main
    # Un fichier de la box, une reprise ou rien du tout : une autre version partirait.
    ('plugin://plugin.video.elementum/play?tmdb=438631&type=movie&uri=%2Fstorage%2Fdune.torrent', None),
    ('plugin://plugin.video.elementum/play?resume=abcdef&tmdb=438631', None),
    ('plugin://plugin.video.elementum/context/media/movie/438631/play', None), ('', None)])
def test_a_film_from_elementum_menus_starts_again_with_the_same_torrent(monkeypatch, address, again):
    svc = _service(monkeypatch, None, stalled_ago=5)
    monkeypatch.setattr(kodi, 'has_addon', lambda key: True)
    monkeypatch.setattr(kodi, 'label', lambda name: address)
    monkeypatch.setattr('raketa.lgtorrent.torrents_ok', lambda: True)
    monkeypatch.setattr(player, 'T', lambda number: _Text(number))
    svc.playing_file, svc.media_since = 'http://127.0.0.1:65220/files/Dune.mkv', 1.0
    svc.player = types.SimpleNamespace(getVideoInfoTag=lambda: _Tag('Dark' if '/show/' in address else ''))
    svc._leave_queue = svc._begin_session = lambda: None
    svc._adopt_elementum(svc.playing_file, 1.0)
    if not svc.session:
        assert again is None                          # rien ne dit quel film c'est : pas suivi du tout
        return
    svc.session.position, svc.session.total = 1800, 9000
    jobs = []
    svc._run_job = lambda do, info, position=0: jobs.append((do, info, position))
    svc.ended(True)                                   # le torrent s'arrête à 30 min sur 2 h 30
    for later_job, _ in svc.reconnects[:1]:
        later_job()
    if again is None:
        assert not jobs
        return
    (do, info, position), = jobs
    play = info['torrent']['play']
    assert do == 'reconnect' and position == 1800
    assert parse_qs(urlsplit(play).query).get('uri', ['']) == [again] and 'doresume=never' in play


# --- TV : la liste de la nuit -----------------------------------------------------------------------------------------

SRC = '''#EXTM3U
#EXTINF:-1 tvg-id="TVM.mg" tvg-country="MG" group-title="Madagascar",TVM
http://tvm.example/live.m3u8
#EXTINF:-1 tvg-id="KoloTV.mg" tvg-country="MG",Kolo TV
http://gone.example/kolo.m3u8
#EXTINF:-1 tvg-country="FR",Arte
http://fr.example/arte.m3u8
#EXTINF:-1 tvg-country="FR",Refusee
http://be.example/refusee.m3u8
'''
TVM = 'http://tvm.example/live.m3u8'


def _github(tmp_path, error, second=None):
    asked = []

    def test(channel, timeout=8):
        asked.append(channel['url'])
        if 'arte' in channel['url'] or second and channel['url'] == TVM and asked.count(TVM) == 2:
            return {'ok': True, 'height': 720, 'bandwidth': 0, 'speed': None, 'latency': .1, 'error': ''}
        return {'ok': False, 'height': None, 'error': '404' if 'kolo' in channel['url'] else error}
    config = {'favourite_countries': ['mg'], 'lang': 'fr', 'sources': [{'name': 'x', 'url': 'u'}]}
    out = str(tmp_path / 'out')
    report = iptv_clean.build(config, [], [{'name': 'TVM', 'category': '', 'network': ''}], out, workers=1, today=tv.TODAY,
                              read=lambda source: (SRC, 'url', ''), test=test, log=lambda *a: None, homonyms=set(),
                              live=lambda i: 'no', worked=set())
    texts = dict((n, io.open(os.path.join(out, n), encoding='utf-8').read())
                 for n in ('raketa-clean.m3u', 'raketa-mg.m3u', 'raketa-tested.json'))
    return report, texts


def _online(box, report, texts, version):
    box.online[tv.CLEAN] = texts['raketa-clean.m3u']
    box.online[iptvkodi.RAKETA_REPORT] = json.dumps(dict(report, time=version))
    box.online[iptvkodi.RAKETA_TESTED] = texts['raketa-tested.json']


def test_a_malagasy_channel_has_a_second_chance_the_same_night(tmp_path):
    report, texts = _github(tmp_path, 'timed out', second=True)
    channels = dict((c['name'], c) for c in iptv.parse_m3u(texts['raketa-clean.m3u'], 'x'))
    assert sorted(channels) == ['Arte', 'TVM'] and channels['TVM']['attrs'].get('raketa-checked')
    assert report['stats']['kept'] == 2


@pytest.mark.parametrize('error', ['403', '451', 'timed out'])
def test_a_channel_refused_to_github_is_tried_by_the_box(box, tmp_path, error):
    report, texts = _github(tmp_path, error)
    assert 'TVM' in texts['raketa-mg.m3u'] and 'Kolo' not in texts['raketa-clean.m3u'] + texts['raketa-mg.m3u']
    assert 'Refusee' not in texts['raketa-clean.m3u'] and report['stats']['kept'] == 1
    _online(box, report, texts, 1000)
    assert box.scan() is True and sorted(box.names()) == ['Arte', 'TVM'] and box.probed == [TVM]
    _online(box, report, texts, 2000)
    iptvkodi.quick_update()
    assert sorted(box.names()) == ['Arte', 'TVM']              # la mise à jour rapide du lendemain la garde
    box.dead.add(TVM)                                          # muette ici aussi : jamais montrée
    _online(box, report, texts, 3000)
    iptvkodi.quick_update()
    assert box.names() == ['Arte']


def _old(texts, days=8):
    """La même liste, publiée il y a `days` jours (tâche de GitHub arrêtée)."""
    day = time.strftime('%Y-%m-%d', time.localtime(time.time() - days * 86400))
    return dict((name, re.sub(r'raketa-checked="[^"]*"', 'raketa-checked="%s"' % day, text)) for name, text in texts.items())


def test_an_old_list_and_one_malagasy_channel_never_replace_the_whole_tv(box, tmp_path):
    report, texts = _github(tmp_path, '403')
    _online(box, report, texts, 1000)
    assert box.scan() is True
    before = box.names()
    _online(box, report, _old(texts), 2000)
    assert iptvkodi.quick_update() is None and box.names() == before and sorted(before) == ['Arte', 'TVM']


@pytest.mark.parametrize('back', [True, False])
def test_a_malagasy_channel_silent_for_a_minute_is_tried_again_a_few_times(box, tmp_path, monkeypatch, back):
    report, texts = _github(tmp_path, '403')
    _online(box, report, texts, 1000)
    box.scan()
    real = box.probe
    monkeypatch.setattr(iptv, 'probe', lambda channel, timeout=8: dict(
        real(channel), **({'error': 'timed out'} if channel['url'] in box.dead else {})))
    box.dead.add(TVM)
    _online(box, report, texts, 2000)
    del box.probed[:]
    assert iptvkodi.quick_update() is True and box.names() == ['Arte']
    if back:
        box.dead.clear()
    results = [iptvkodi.quick_update() for _hour in range(8)]
    assert ('TVM' in box.names()) is back and results == [back] + [False] * 7
    assert len(box.probed) == (2 if back else 1 + iptvkodi.UNSURE_AGAIN)


MBS = 'http://mbs.example/mbs.m3u8'


@pytest.mark.parametrize('silent, tests', [
    ('403', 1), ('timed out', 1 + iptvkodi.UNSURE_AGAIN), ('503', 1 + iptvkodi.UNSURE_AGAIN)])
def test_a_malagasy_channel_that_answered_stays_while_the_others_are_tried_again(box, tmp_path, monkeypatch, silent, tests):
    """MBS lue ce matin, TVM muette : TVM était réessayée toutes les heures, MBS avec elle, et une minute lente la retirait."""
    report, texts = _github(tmp_path, '403')
    texts['raketa-clean.m3u'] += '#EXTINF:-1 tvg-id="MBS.mg" tvg-country="MG",MBS TV\n%s\n' % MBS
    asked, answers, reloads = [], [True], []

    def probe(channel, timeout=8):
        asked.append(channel['url'])
        good = channel['url'] != TVM and (channel['url'] != MBS or answers[0])
        return {'ok': good, 'height': 576 if good else None, 'error': '' if good else silent}
    monkeypatch.setattr(iptv, 'probe', probe)
    _online(box, report, texts, 1000)
    box.scan()
    _online(box, report, texts, 2000)
    del asked[:]
    iptvkodi.quick_update()
    monkeypatch.setattr(iptvkodi, 'request_tv_reload', lambda reason='': reloads.append(reason))
    answers[0] = False
    for hour in range(8):
        assert iptvkodi.quick_update() is False and sorted(box.names()) == ['Arte', 'MBS TV'], hour
    iptvkodi.quick_update(force=True)                              # (un réglage changé : même liste)
    assert sorted(box.names()) == ['Arte', 'MBS TV'] and asked.count(MBS) == 1 and not reloads
    assert asked.count(TVM) == tests + 1                           # (dont l'essai demandé par le réglage)


def test_madagascar_only_with_a_channel_dead_everywhere(box, tmp_path):
    """Rien que des directs officiels et TVM, morte partout : la mise à jour se faisait « impossible » toutes les heures."""
    report, texts = _github(tmp_path, '403')
    live = ('#EXTM3U\n#EXTINF:-1 tvg-country="MG" raketa-live="viva",Viva Madagascar\n'
            '%s\n' % VIVA_URL)
    assert iptv.official(iptv.parse_m3u(live, 'x')[0])
    texts['raketa-clean.m3u'] = live + '#EXTINF:-1 tvg-country="MG",TVM\n%s\n' % TVM
    _online(box, report, texts, 1000)
    box.scan()
    box.dead.add(TVM)
    _online(box, report, texts, 2000)
    assert iptvkodi.quick_update() is not None and box.names() == ['Viva Madagascar']


def test_the_quick_update_gives_way_to_a_video(box, tmp_path):
    report, texts = _github(tmp_path, '403')
    _online(box, report, texts, 1000)
    box.scan()
    before = box.names()
    _online(box, report, texts, 2000)
    assert iptvkodi.quick_update(should_stop=lambda: True) is None and box.names() == before


def _http(code):
    return HTTPError('http://x', code, 'x', {}, None)


def test_a_source_down_for_a_minute_is_read_again(monkeypatch):
    waits = []
    monkeypatch.setattr(iptv_clean.time, 'sleep', waits.append)
    answers = [_http(503), '<html>maintenance #EXTINF</html>', SRC]

    def load(url, timeout=30):
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer
    assert iptv_clean.read_source({'name': 'fr', 'url': 'http://x'}, load=load) == (SRC, 'url', '') and len(waits) == 2
    answers[:] = [_http(404)]
    text, how, error = iptv_clean.read_source({'name': 'fr', 'url': 'http://x'}, load=load)
    assert (text, how) == ('', '') and '404' in error and len(waits) == 2           # une vraie réponse : pas redemandée


def test_an_unreadable_published_report_publishes_nothing(monkeypatch, capsys):
    monkeypatch.setattr(iptv_clean.time, 'sleep', lambda s: None)

    def load(url, timeout=30):
        raise _http(code)
    monkeypatch.setattr(iptv, 'load_playlist', load)
    code = 404
    assert iptv_clean.previous_report() == {}                   # la toute première liste
    code = 429
    assert iptv_clean.previous_report() is None
    monkeypatch.setattr(iptv_clean, 'build', lambda *a, **k: {'stats': {'kept': 9, 'total': 9, 'working': 9}, 'date': tv.TODAY})
    assert iptv_clean.main([]) == 1 and 'illisible' in capsys.readouterr().out


# --- TV : abonnement à une connexion, radios, guide, comptes ----------------------------------------------------------

def _panel(count, allowed, hold, scale, lasts=0.5):
    busy, lock = [], threading.Lock()

    def test(channel, timeout):
        with lock:
            now = time.time()
            busy[:] = [end for end in busy if end > now]
            no = len(busy) >= allowed
            if not no:
                busy.append(float('inf'))
        time.sleep((0.1 if no else lasts) / scale)
        if no:
            return {'ok': False, 'error': '403'}
        with lock:
            busy.remove(float('inf'))
            busy.append(time.time() + hold / scale)
        return {'ok': True, 'height': 720}
    return [{'name': str(n), 'url': 'http://panel.test/%d' % n} for n in range(count)], test


def test_a_subscription_that_keeps_its_only_place_for_eight_seconds(monkeypatch):
    scale = 60.0
    monkeypatch.setattr(iptv, 'ALONE_PAUSE', iptv.ALONE_PAUSE / scale)
    channels, test = _panel(20, 1, 8, scale)
    iptv.probe_all(channels, workers=6, test=test, sleep=lambda s: time.sleep(s / scale / 4))
    assert [c['name'] for c in channels if not c['probe']['ok']] == []


@pytest.mark.parametrize('allowed, good', [(4, True), (99, True), (99, False)])
def test_a_server_that_counts_its_places_and_forbids_some_channels(monkeypatch, allowed, good):
    """Quatre connexions permises, une chaîne sur trois interdite : 34 bonnes chaînes sur 80 disparaissaient."""
    scale, asked = 60.0, []
    monkeypatch.setattr(iptv, 'ALONE_PAUSE', iptv.ALONE_PAUSE / scale)
    channels, real = _panel(120, allowed, 0, scale)

    def test(channel, timeout):
        asked.append(channel['name'])
        if int(channel['name']) % 3 == 0 or not good and int(channel['name']) > 3:
            time.sleep(0.1 / scale)
            return {'ok': False, 'error': '403'}
        return real(channel, timeout)
    iptv.probe_all(channels, workers=6, test=test, sleep=lambda s: time.sleep(s / scale / 4))
    lost = [c['name'] for c in channels if not c['probe']['ok'] and int(c['name']) % 3]
    assert lost == [] if good else len(lost) == 78
    assert len(asked) <= 2.5 * len(channels) and not any(key.startswith('_') for c in channels for key in c)


def test_whole_packages_forbidden_in_a_row(monkeypatch):
    """Bouquets interdits de 30 chaînes qui se suivent, dès le début de la liste : 20 refus d'affilée faisaient abandonner toutes les autres."""
    scale = 200.0
    monkeypatch.setattr(iptv, 'ALONE_PAUSE', iptv.ALONE_PAUSE / scale)
    channels, real = _panel(300, 4, 0, scale, lasts=3)

    def test(channel, timeout):
        if not int(channel['name']) // 30 % 2:
            time.sleep(0.15 / scale)
            return {'ok': False, 'error': '403'}
        return real(channel, timeout)
    iptv.probe_all(channels, workers=6, test=test, sleep=lambda s: time.sleep(s / scale / 4))
    lost = [c['name'] for c in channels if not c['probe']['ok'] and int(c['name']) // 30 % 2]
    assert len(lost) <= 40                                         # (sur 150 ; avant : 90 à 130)


def test_a_server_that_falls_silent_is_not_waited_for_one_by_one(monkeypatch):
    scale, asked = 200.0, []
    monkeypatch.setattr(iptv, 'ALONE_PAUSE', iptv.ALONE_PAUSE / scale)
    channels = [{'name': str(n), 'url': 'http://panel.test/%d' % n} for n in range(200)]

    def test(channel, timeout):
        asked.append(channel['name'])
        if len(asked) > 200:                             # pare-feu : plus aucune réponse
            time.sleep(8 / scale)
            return {'ok': False, 'error': 'timed out'}
        time.sleep(0.5 / scale)
        return {'ok': False, 'error': '403'} if int(channel['name']) % 2 else {'ok': True, 'height': 720}
    begin = time.time()
    iptv.probe_all(channels, workers=6, test=test, sleep=lambda s: time.sleep(s / scale / 4))
    assert (time.time() - begin) * scale < 8 * (iptv.FOR_NOTHING + 100 / 6.0 + 15)       # (sinon 8 s × 100)


NOISE = bytes((n * 73 + n * n * 11 + 128) % 256 for n in range(3000))


@pytest.mark.parametrize('data, ctype, kind', [
    (b'\xff\xfb\x90\x64' + NOISE, 'audio/mpeg', 'audio'), (NOISE, 'audio/mpeg', 'audio'), (NOISE, 'audio/aacp', 'audio'),
    (b'OggS\0\2' + NOISE, 'application/ogg', 'audio'), (NOISE, 'application/ogg', 'audio'), (NOISE, 'text/plain', None),
    (b'Stream offline. ' * 200, 'audio/mpeg', None), (b'<html>' + b'x' * 2000, 'audio/mpeg', None),
    ('<html>été</html>'.encode('utf-16') + b'\0' * 900, 'text/html', None), (b'\xff\xd8\xff\xe0' + NOISE, 'image/jpeg', None),
    (b'court', 'audio/mpeg', None)])
def test_web_radios_are_sound(data, ctype, kind):
    assert iptv._looks_like_media(data, ctype) == kind


def test_an_old_radio_server_is_kept(monkeypatch):
    def fetch(*args, **kwargs):
        raise ValueError('ICY 200 OK\r\n')
    monkeypatch.setattr(iptv, 'fetch', fetch)
    result = iptv.probe({'name': 'Radio', 'url': 'http://radio.example:8000/'})
    assert result['ok'] and result['kind'] == 'audio'


def _guide(body, declared='UTF-8'):
    stamp = time.strftime('%Y%m%d%H%M%S', time.gmtime(time.time() + 3600))
    end = time.strftime('%Y%m%d%H%M%S', time.gmtime(time.time() + 7200))
    return ('<?xml version="1.0" encoding="%s"?>\n<tv><channel id="TF1.fr"><display-name>TF1</display-name></channel>'
            '<programme start="%s +0000" stop="%s +0000" channel="TF1.fr"><title>%s</title></programme></tv>'
            % (declared, stamp, end, body))


@pytest.fixture
def guide(tmp_path, monkeypatch):
    path, logs = str(tmp_path / 'guide.xml'), []
    monkeypatch.setattr(iptvkodi, '_guide_path', lambda: path)
    monkeypatch.setattr(iptvkodi, 'T', lambda number: '%s')
    monkeypatch.setattr(kodi, 'set_activity', lambda text: None)
    monkeypatch.setattr(kodi, 'log', lambda text, *more: logs.append(text))
    opened = []

    def run(data):
        monkeypatch.setattr(epgslim, 'open_source', lambda epg, timeout=60: opened.append(epg) or io.BufferedReader(io.BytesIO(data)))
        del opened[:]
        iptvkodi.prepare_guide('http://panel.example:8080/xmltv.php?username=famille&password=MOTDEPASSE',
                               '#EXTM3U\n#EXTINF:-1 tvg-id="TF1.fr",TF1\nhttp://x/tf1.m3u8\n')
        return ET.parse(path).getroot().find('programme/title').text
    run.opened, run.logs, run.path = opened, logs, path
    return run


@pytest.mark.parametrize('data, title', [
    (_guide('Tom & Jerry').encode('utf-8'), 'Tom & Jerry'), (_guide('A&nbsp;B &eacute;t&eacute;').encode('utf-8'), 'A\xa0B été'),
    (_guide('A\x0bB').encode('utf-8'), 'AB'), (_guide('A&#31;B').encode('utf-8'), 'AB'),
    (_guide('été & hiver', 'ISO-8859-1').encode('iso-8859-1'), 'été & hiver'), (_guide('A&machin;B').encode('utf-8'), 'A&machin;B'),
    (_guide('XX').encode('utf-8').replace(b'XX', b'\xe9t\xe9'), '�t�'),
    (b' \r\n' + _guide('été').encode('utf-8'), 'été'),                         # ligne vide avant « <?xml »
    (_guide('été', 'utf-16').encode('utf-8'), 'été'),                          # annoncé, mais écrit en UTF-8
    (_guide('A &LT; B &GT; C').encode('utf-8'), 'A < B > C'),
    (_guide('Paris', 'gb2312').encode('utf-8'), 'Paris')])                     # codage que son lecteur refuse
def test_a_badly_written_guide_is_mended(guide, data, title):
    assert guide(data) == title and len(guide.opened) == 2


def test_a_good_guide_is_read_once_and_a_cut_one_is_not_asked_twice(guide):
    assert guide(_guide('Tom &amp; Jerry').encode('utf-8')) == 'Tom & Jerry' and len(guide.opened) == 1
    kept = io.open(guide.path, 'rb').read()
    for data in (b'', _guide('Long')[:-40].encode('utf-8')):
        with pytest.raises(iptvkodi.GuideFailed):
            guide(data)
        assert len(guide.opened) == 1 and io.open(guide.path, 'rb').read() == kept
    assert not any('famille' in line or 'MOTDEPASSE' in line for line in guide.logs)
    assert any('panel.example:8080' in line for line in guide.logs)


def test_a_reference_cut_between_two_pieces_is_whole():
    text = 'x' * 65534 + '&amp;' + 'y' * 65531 + '& z'
    mended = epgslim.Mended(io.BytesIO(text.encode('utf-8')))
    out = b''.join(iter(mended.read, b''))
    assert out.decode('utf-8') == 'x' * 65534 + '&amp;' + 'y' * 65531 + '&amp; z'


@pytest.mark.parametrize('line', [
    'error <general>: CCurlFile::Open - <http://panel.example:8080/live/famille42/MOTDEPASSE/123.ts> Failed',
    'error <general>: open http://panel.example/famille42/MOTDEPASSE/123',
    "error <general>: Unable to load EPG file 'http://panel.example/xmltv.php?username=famille42&password=MOTDEPASSE'"])
def test_the_account_of_a_subscription_is_never_shown_in_the_journal(line):
    shown = problems.raw_lines([line])[0]
    assert 'famille42' not in shown and 'MOTDEPASSE' not in shown and 'panel.example' in shown


@pytest.mark.parametrize('address, shown', [
    ('http://famille42:MOTDEPASSE@panel.example:8080/xmltv.php?username=famille42', 'panel.example:8080'),
    ('panel.example/xmltv.php?username=famille42&password=MOTDEPASSE', 'panel.example'),
    ('http://panel.example?username=famille42&password=MOTDEPASSE', 'panel.example'),
    ('http://famille42:MOT?DEPASSE@panel.example/x', 'panel.example'), ('panel.example/epg/famille42/MOTDEPASSE', 'panel.example'),
    ('/storage/emulated/0/guide.xml', 'guide.xml'), ('special://profile/guide.xml', 'guide.xml'),
    ('smb://192.168.1.4/tv/guide.xml', 'guide.xml'), ('', ''), (None, '')])
def test_the_report_names_the_guide_without_the_account(address, shown):
    assert iptvkodi._site(address) == shown


def test_ordinary_addresses_stay_readable_in_the_journal():
    for line in ('error <general>: http://127.0.0.1:65220/torrents/add/3', 'error <general>: https://api.themoviedb.org/3/movie/12',
                 'error <general>: https://image.tmdb.org/t/p/w342/abc.jpg'):
        assert problems.raw_lines([line]) == [line]


# --- Mise à jour que Kodi n'arrive pas à installer --------------------------------------------------------------------------

def test_a_waiting_update_is_announced_even_on_a_box_closed_every_night(monkeypatch, tmp_path):
    monkeypatch.setattr(kodi, 'profile_path', lambda *names: str(tmp_path / names[-1]))
    monkeypatch.setattr(kodi, 'HOME', _Home())
    assert updater._waiting_since('2.26.0', 1000.0) == 0.0 and updater._waiting_since('2.26.0', 4600.0) == 3600.0
    monkeypatch.setattr(kodi, 'HOME', _Home())                     # le lendemain
    day = 1000.0 + 86400
    assert updater._waiting_since('2.26.0', day) == 0.0            # Kodi va peut-être l'installer tout seul
    assert updater._waiting_since('2.26.0', day + 1800) > updater.TELL_AFTER
    assert updater._waiting_since('2.27.0', day + 3600) == 0.0     # une autre version : le compte repart


# --- Historique : anciennes clés ------------------------------------------------------------------------------------------------

def test_old_keys_of_the_history_are_read_with_today_s_names(tmp_path):
    path = str(tmp_path / 'resume.json')
    now = store.work_key('movie', 'Le Cœur des hommes', 2003, None)
    old = 'movie:le-cur-des-hommes:2003'
    assert now != old
    rest = {'movie:tmdb5:2003': {'title': 'Cœur', 'tmdb': '5', 'updated': 1}, 'movie:dune:2021': {'title': 'Dune', 'updated': 3},
            'bizarre': {'title': 'z'}, 'movie::': {'title': '日本', 'updated': 4}}
    with io.open(path, 'w', encoding='utf-8') as handle:
        json.dump(dict(rest, **{old: {'key': old, 'title': 'Le Cœur des hommes', 'position': 1200, 'total': 6000, 'updated': 2,
                                      'kind': 'movie'}}), handle)
    entries = store.ResumeStore(path).all()
    assert old not in entries and entries[now]['position'] == 1200 and entries[now]['key'] == now
    assert dict((key, entries[key]) for key in rest) == rest


# --- Vitesse : ce qui est chargé plus tard se comporte comme avant ------------------------------------------------------------------

def test_every_late_module_answers_like_the_real_one():
    for name in player.LATE + ('trailer', 'debrid'):
        real = importlib.import_module('raketa.' + name)
        stand_in = later.modules(name)[0]
        for attribute in dir(real):
            if not attribute.startswith('__'):
                assert getattr(stand_in, attribute) is getattr(real, attribute), (name, attribute)


def test_the_connection_context_is_made_once_and_checks_certificates():
    import ssl
    context = later.tls()
    assert context is later.tls() and context.verify_mode == ssl.CERT_REQUIRED and context.check_hostname
