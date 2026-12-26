# -*- coding: utf-8 -*-
"""Tests 2.17.0 (sans Kodi) : un clic sur un film ou une série ouvre sa page.
Boutons « Lecture » / « Continuer S2 · É5 » / « Recommencer », colonnes saisons et épisodes
ouvertes à l'endroit à reprendre, départ choisi sans reposer la question « Reprendre ? ».
python3 -m pytest tests"""
import os
import re
import sys
from urllib.parse import parse_qsl, urlsplit

sys.path.insert(0, os.path.dirname(__file__))
import test_elementum  # noqa: E402,F401  (modules xbmc* factices)
del test_elementum
from raketa import player, router, titlepage  # noqa: E402

ROOT = os.path.join(os.path.dirname(__file__), '..')
SKIN = os.path.join(ROOT, 'skin.raketaflow', '1080i')


def _query(url):
    return dict(parse_qsl(urlsplit(url).query))


# --- Adresse de la page -----------------------------------------------------------------------------

def test_a_movie_or_a_show_gets_a_page_address():
    movie = {'kind': 'movie', 'tmdb': 603, 'title': 'Matrix, le film (1999)', 'year': 1999,
             'art': {'poster': 'https://img/p.jpg', 'fanart': 'https://img/f.jpg'},
             'path': 'plugin://plugin.video.raketaflow/?a=play&k=movie&id=603'}
    query = dict(parse_qsl(titlepage.page_query(movie)))
    assert query == {'k': 'movie', 'id': '603', 't': 'Matrix, le film (1999)', 'y': '1999',
                     'p': 'https://img/p.jpg', 'f': 'https://img/f.jpg'}
    # Virgules et parenthèses encodées : l'adresse passe telle quelle dans RunPlugin(…) du skin.
    assert not re.search(r'[,()&"]', titlepage.page_query(movie).replace('&', ''))
    show = {'kind': 'show', 'tmdb': '1429', 'title': 'Shingeki',
            'path': 'plugin://plugin.video.raketaflow/?a=browse&an=1&n=Shingeki'}
    assert dict(parse_qsl(titlepage.page_query(show)))['an'] == '1'
    assert titlepage.seasons_path(show) == show['path']
    assert titlepage.page_path(show).startswith('plugin://plugin.video.raketaflow/?a=page&k=show&id=1429')


def test_episodes_channels_and_unknown_titles_have_no_page():
    for entry in ({'kind': 'episode', 'tmdb': 1, 'title': 'É1'},
                  {'kind': 'movie', 'tmdb': '', 'title': 'Sans TMDB'},
                  {'kind': 'movie', 'tmdb': 5, 'title': ''},
                  {'kind': 'tv', 'tmdb': 5, 'title': 'France 24'}):
        assert titlepage.page_query(entry) == '' and titlepage.page_path(entry) == ''


# --- Boutons de lecture -----------------------------------------------------------------------------

MOVIE = {'k': 'movie', 'id': '1100', 't': 'Orbite Noire', 'y': '2020'}
SHOW = {'k': 'show', 'id': '2011', 't': 'Coeur de Vanille'}


def test_a_movie_never_started_has_one_play_button():
    buttons = titlepage.play_buttons(MOVIE, {})
    assert [b['role'] for b in buttons] == ['play']
    assert 'st' not in _query(buttons[0]['url'])


def test_a_movie_in_progress_offers_continue_and_start_over():
    saved = {'movie:tmdb1100:2020': {'position': 180, 'total': 900, 'watched': False}}
    resume, restart = titlepage.play_buttons(MOVIE, saved)
    assert (resume['role'], restart['role']) == ('resume', 'restart')
    assert _query(resume['url'])['st'] == 'resume' and resume['left'] == 12
    assert _query(restart['url'])['st'] == '0'
    # Film fini : de nouveau un seul bouton « Lecture ».
    saved['movie:tmdb1100:2020']['watched'] = True
    assert [b['role'] for b in titlepage.play_buttons(MOVIE, saved)] == ['play']


def test_a_show_never_started_plays_season_1_episode_1():
    (first,) = titlepage.play_buttons(SHOW, {'ep:tmdb9999:1:1': {'position': 50}})
    assert first['role'] == 'play' and (first['season'], first['episode']) == (1, 1)
    assert _query(first['url'])['k'] == 'episode'


def test_a_show_in_progress_continues_its_last_episode_and_can_start_over():
    saved = {'ep:tmdb2011:1:3': {'position': 0, 'total': 0, 'watched': True, 'updated': 10},
             'ep:tmdb2011:2:2': {'position': 280, 'total': 900, 'watched': False, 'updated': 20}}
    resume, restart = titlepage.play_buttons(SHOW, saved)
    assert (resume['season'], resume['episode']) == (2, 2)
    assert _query(resume['url'])['st'] == 'resume' and resume['left'] == 10
    assert (restart['season'], restart['episode']) == (1, 1) and _query(restart['url'])['st'] == '0'


def test_after_a_finished_episode_continue_goes_to_the_next_one():
    saved = {'ep:tmdb2011:1:6': {'position': 900, 'total': 900, 'watched': True, 'updated': 5}}
    asked = []

    def next_for(info, strict=False):
        asked.append((info['season'], info['episode']))
        return {'season': 2, 'episode': 1}
    resume, restart = titlepage.play_buttons(SHOW, saved, next_for)
    assert asked == [(1, 6)]
    assert (resume['role'], resume['season'], resume['episode']) == ('resume', 2, 1)
    assert 'st' not in _query(resume['url'])          # épisode jamais commencé : rien à reprendre
    assert restart['role'] == 'restart'


def test_a_finished_show_or_no_network_starts_again_from_the_first_episode():
    saved = {'ep:tmdb2011:3:8': {'position': 900, 'total': 900, 'watched': True, 'updated': 5}}
    # à jour (la suite n'est pas encore sortie) : « Recommencer », pas « Lecture S1 · É1 » comme si rien n'était vu
    (again,) = titlepage.play_buttons(SHOW, saved, lambda info, strict=False: None)
    assert (again['role'], again['season'], again['episode']) == ('restart', 1, 1)

    def offline(info, strict=False):
        raise IOError('pas de réseau')
    (first,) = titlepage.play_buttons(SHOW, saved, offline)
    assert (first['season'], first['episode']) == (1, 1)


def test_the_columns_open_where_the_first_button_plays():
    assert titlepage.open_at([{'season': 2, 'episode': 5}]) == {'season': 2, 'seasonpos': 1, 'epos': 4}
    assert titlepage.open_at([{'season': '3', 'episode': '1'}]) == {'season': 3, 'seasonpos': 2, 'epos': 0}
    # Spéciaux (saison 0, rangés à la fin) ou rien de connu : saison 1, épisode 1.
    assert titlepage.open_at([{'season': 0, 'episode': 2}]) == {'season': 1, 'seasonpos': 0, 'epos': 0}
    assert titlepage.open_at([]) == {'season': 1, 'seasonpos': 0, 'epos': 0}


# --- Liste des boutons lue par le skin --------------------------------------------------------------

class _Item(object):
    def __init__(self, label='', label2='', *more):
        self.label, self.label2, self.props = label, label2, {}

    def setProperty(self, key, value):
        self.props[key] = value


def _list_info_play(monkeypatch, argv, saved):
    added = []
    monkeypatch.setattr(router.xbmcgui, 'ListItem', _Item)
    monkeypatch.setattr(router.xbmcplugin, 'addDirectoryItem',
                        lambda handle, url, item, folder: added.append((url, item, folder)))
    monkeypatch.setattr(router, '_end', lambda *a, **k: None)

    class _Store(object):
        def all(self):
            return saved
    monkeypatch.setattr(player, 'resume_store', lambda: _Store())
    monkeypatch.setattr(router, 'T', _french)
    router.run(argv)
    return added


def _french(string_id):
    with open(os.path.join(ROOT, 'tools', 'i18n', 'plugin.tsv'), encoding='utf-8') as tsv:
        for line in tsv:
            parts = line.rstrip('\n').split('\t')
            if parts[0] == str(string_id):
                return parts[2]
    raise KeyError(string_id)


def test_the_skin_gets_labels_addresses_and_where_to_open(monkeypatch):
    saved = {'ep:tmdb2011:2:2': {'position': 280, 'total': 900, 'watched': False, 'updated': 20}}
    query = 'k=show&id=2011&t=Coeur+de+Vanille&y=2021'
    added = _list_info_play(monkeypatch, ['plugin://plugin.video.raketaflow/', '7', '?a=info_play&' + query], saved)
    (url1, first, folder1), (url2, second, folder2) = added
    assert first.label == 'Continuer  S2 · É2' and first.label2 == 'Il reste 10 min'
    assert (second.label, second.label2) == ('Recommencer', "Depuis l'épisode 1")
    assert second.props['raketa.role'] == 'restart'
    assert not folder1 and not folder2 and first.props['IsPlayable'] == 'true'
    # Le skin compare raketa.for à l'adresse de la page ouverte : c'est l'adresse reçue, telle quelle.
    assert first.props['raketa.for'] == query and second.props['raketa.for'] == query
    assert (first.props['raketa.season'], first.props['raketa.seasonpos'], first.props['raketa.epos']) == ('2', '1', '1')
    assert _query(url1)['st'] == 'resume' and _query(url2)['st'] == '0'


def test_a_movie_has_no_columns_to_open(monkeypatch):
    added = _list_info_play(monkeypatch, ['plugin://plugin.video.raketaflow/', '7', '?a=info_play&k=movie&id=1100&t=X'], {})
    ((url, item, folder),) = added
    assert 'raketa.seasonpos' not in item.props and item.props['raketa.role'] == 'play'


# --- Listes de la fenêtre Vidéos : un clic mène à la page ---------------------------------------------

def test_folders_lead_to_the_page_only_when_asked(monkeypatch):
    added = []
    monkeypatch.setattr(router.xbmcplugin, 'addDirectoryItem',
                        lambda handle, url, item, folder: added.append((url, folder, dict(item.props))))
    entry = {'kind': 'movie', 'tmdb': 7, 'title': 'Film', 'path': 'plugin://plugin.video.raketaflow/?a=play&k=movie&id=7'}
    router._add_item(1, entry, _Item(), pages=True)
    router._add_item(1, entry, _Item(), pages=False)
    episode = {'kind': 'episode', 'tmdb': 7, 'title': 'É1', 'path': 'plugin://x/?a=play&k=episode'}
    router._add_item(1, episode, _Item(), pages=True)
    (page_url, page_folder, page_props), (play_url, _, _), (ep_url, _, _) = added
    assert '?a=page&' in page_url and page_folder is False and page_props['IsPlayable'] == 'false'
    assert play_url == entry['path']
    assert ep_url == episode['path']                  # un épisode se lance d'un clic, sans page


def test_the_router_opens_pages_and_lists_buttons(monkeypatch):
    called = []
    monkeypatch.setattr(router, 'open_page', lambda params: called.append(('page', params.get('id'))))
    monkeypatch.setattr(router, 'list_info_play', lambda h, p, q='': called.append(('buttons', q)))
    router.run(['plugin://plugin.video.raketaflow/', '-1', '?a=page&k=movie&id=5&t=A'])
    router.run(['plugin://plugin.video.raketaflow/', '3', '?a=info_play&k=movie&id=5&t=A'])
    assert called == [('page', '5'), ('buttons', 'k=movie&id=5&t=A')]


# --- Départ choisi sur la page ------------------------------------------------------------------------

def test_start_over_and_continue_never_ask_again(monkeypatch):
    class _Store(object):
        def resume_point(self, key):
            return {'ep:tmdb2011:2:2': 280}.get(key, 0)
    monkeypatch.setattr(player, 'resume_store', lambda: _Store())
    assert player.chosen_start({'st': '0'}, 'ep:tmdb2011:2:2') == 0
    assert player.chosen_start({'st': 'resume'}, 'ep:tmdb2011:2:2') == 280
    assert player.chosen_start({'st': 'resume'}, 'ep:tmdb2011:9:9') == 0
    assert player.chosen_start({}, 'ep:tmdb2011:2:2') is None        # rien de choisi : on demande


# --- Skin -------------------------------------------------------------------------------------------

def test_home_rows_and_touch_grid_open_the_page_unless_direct_play_is_on():
    sections = open(os.path.join(SKIN, 'Includes_Sections.xml'), encoding='utf-8').read()
    clicks = re.findall(r'<onclick condition="([^"]*)">Action\(Info\)</onclick>', sections)
    assert len(clicks) >= 2
    for condition in clicks:
        assert 'ListItem.Property(raketa.page)' in condition and '!Skin.HasSetting(raketa_click_play)' in condition
    settings = open(os.path.join(SKIN, 'SkinSettings.xml'), encoding='utf-8').read()
    assert 'Skin.ToggleSetting(raketa_click_play)' in settings


def test_series_pages_open_on_the_season_and_episode_to_resume():
    timers = open(os.path.join(SKIN, 'Timers.xml'), encoding='utf-8').read()
    for name, target in (('raketa_info_season', '5010'), ('raketa_info_episode', '5020')):
        block = re.search(r'<name>%s</name>(.*?)</timer>' % name, timers, re.S).group(1)
        start = re.search(r'<start[^>]*>(.*?)</start>', block, re.S).group(1)
        # Seulement les boutons de cette page, sur le bouton de lecture, peu après l'ouverture, une fois.
        assert 'String.IsEqual(Container(5005).ListItemAbsolute(0).Property(raketa.for),ListItem.Property(raketa.q))' in start
        assert 'Control.HasFocus(21)' in start and 'Skin.TimerElapsedSecs(raketa_info_open)' in start
        actions = re.findall(r'<onstart>(.*?)</onstart>', block)
        assert actions[0].startswith('SetProperty(raketa.info')
        assert actions[1].startswith('SetFocus(%s,$INFO[Container(5005).ListItemAbsolute(0).Property(raketa.' % target)
        assert actions[1].endswith(',absolute)') and actions[-1] == 'SetFocus(21)'
    dialog = open(os.path.join(SKIN, 'DialogVideoInfo.xml'), encoding='utf-8').read()
    assert 'ClearProperty(raketa.infoseason,home)' in dialog and 'ClearProperty(raketa.infoep,home)' in dialog


# --- Bouton « Bande-annonce » de la page (2.18.3) --------------------------------------------------

def _info_trailer(monkeypatch, address):
    added = []
    monkeypatch.setattr(router.xbmcgui, 'ListItem', _Item)
    monkeypatch.setattr(router.xbmcplugin, 'addDirectoryItem',
                        lambda handle, url, item, folder: added.append((url, item, folder)))
    monkeypatch.setattr(router, '_end', lambda *a, **k: None)
    monkeypatch.setattr(router, 'T', _french)
    asked = []
    monkeypatch.setattr(router.trailer, 'for_page', lambda kind, tmdb: asked.append((kind, tmdb)) or address)
    query = 'k=tvshow&id=1429&t=Shingeki&y=2013'
    router.run(['plugin://plugin.video.raketaflow/', '4', '?a=info_trailer&' + query])
    return added, asked, query


def test_the_page_offers_a_trailer_only_when_there_is_one(monkeypatch):
    added, asked, query = _info_trailer(monkeypatch, 'plugin://plugin.video.youtube/play/?video_id=abc')
    ((url, item, folder),) = added
    assert asked == [('show', '1429')]
    assert item.label == 'Bande-annonce' and item.props['raketa.for'] == query and folder is False
    assert _query(url) == {'a': 'page_trailer', 'k': 'tvshow', 'id': '1429', 't': 'Shingeki', 'y': '2013'}
    added, _, _ = _info_trailer(monkeypatch, '')
    assert added == []                                  # pas de bande-annonce : pas de bouton


class _Monitor(object):
    def abortRequested(self):
        return False

    def waitForAbort(self, seconds):
        return False


def _page_trailer(monkeypatch, address, played=True, has_media=False):
    events = []
    monkeypatch.setattr(router.player, '_stop_current', lambda settle=False: events.append(('stop', settle)))
    monkeypatch.setattr(router, 'T', _french)
    monkeypatch.setattr(router.trailer, 'for_page', lambda kind, tmdb: address)
    monkeypatch.setattr(router.trailer, 'play_full', lambda url: events.append(('play', url)) or played)
    monkeypatch.setattr(router.xbmc, 'executebuiltin', lambda cmd, *a: events.append(('cmd', cmd)))
    monkeypatch.setattr(router.xbmc, 'getCondVisibility', lambda cond: has_media and cond == 'Player.HasMedia',
                        raising=False)
    monkeypatch.setattr(router.kodi, 'notify', lambda text, *a, **k: events.append(('notify', text)))
    monkeypatch.setattr(router.kodi, 'log', lambda *a, **k: None)
    monkeypatch.setattr(router.kodi, 'monitor', lambda: _Monitor())
    monkeypatch.setattr(router, 'open_page', lambda params: events.append(('page', params.get('id'))))
    router.run(['plugin://plugin.video.raketaflow/', '-1', '?a=page_trailer&k=movie&id=603&t=Matrix'])
    return events


def test_the_trailer_button_closes_the_page_plays_then_brings_it_back(monkeypatch):
    url = 'plugin://plugin.video.youtube/play/?video_id=abc'
    events = _page_trailer(monkeypatch, url)
    assert events == [('cmd', 'Dialog.Close(movieinformation,true)'), ('play', url), ('page', '603')]
    events = _page_trailer(monkeypatch, url, played=False)          # YouTube n'a rien donné
    assert events[-2:] == [('notify', 'Pas de bande-annonce pour ce titre pour le moment'), ('page', '603')]
    events = _page_trailer(monkeypatch, '')                          # plus de bande-annonce : la page reste
    assert events == [('notify', 'Pas de bande-annonce pour ce titre pour le moment')]
    # 2.18.4 : une vidéo continue derrière (« Retour garde la lecture ») : arrêtée normalement d'abord
    # (sa position gardée par le service), au lieu d'être remplacée par la bande-annonce.
    events = _page_trailer(monkeypatch, url, has_media=True)
    assert events == [('cmd', 'Dialog.Close(movieinformation,true)'), ('stop', True), ('play', url), ('page', '603')]


def test_the_skin_shows_the_trailer_button_only_for_this_page():
    info = open(os.path.join(SKIN, 'DialogVideoInfo.xml'), encoding='utf-8').read()
    includes = open(os.path.join(SKIN, 'Includes.xml'), encoding='utf-8').read()
    assert 'a=info_trailer&amp;$INFO[ListItem.Property(raketa.q)]' in info
    button = info[info.index('<control type="button" id="23">'):]
    button = button[:button.index('</control>')]
    assert 'RunPlugin($ESCINFO[Container(5006).ListItemAbsolute(0).FolderPath])' in button
    assert '$EXP[RaketaTrailerReady]' in button and '$LOCALIZE[31012]' in button
    ready = includes[includes.index('<expression name="RaketaTrailerReady">'):]
    ready = ready[:ready.index('</expression>')]
    # Kodi garde un moment les éléments de la page d'avant : seul celui de cette page compte.
    assert 'String.IsEqual(Container(5006).ListItemAbsolute(0).Property(raketa.for),ListItem.Property(raketa.q))' in ready
