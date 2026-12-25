# -*- coding: utf-8 -*-
"""Tests 2.17.1 (sans Kodi) : défauts trouvés en relisant la 2.17.0.
Page d'un titre (boutons d'une autre page, année du film commencé, saisons d'une série de liste),
Retour qui remettait la sélection du menu ailleurs, TV (chaîne au nom ambigu, mortes chez GitHub,
fichier des chaînes mortes partagé), Elementum (épisode suivant, recherche en fond, mode bibliothèque).
python3 -m pytest tests"""
import os
import re
import sys
import time
import xml.etree.ElementTree as ET
from urllib.parse import parse_qsl, urlsplit

sys.path.insert(0, os.path.dirname(__file__))
import test_elementum  # noqa: E402,F401  (modules xbmc* factices)
del test_elementum
import test_tv_update  # noqa: E402
from raketa import iptv, iptvkodi, kodi, player, router, setup, titlepage  # noqa: E402

ROOT = os.path.join(os.path.dirname(__file__), '..')
SKIN = os.path.join(ROOT, 'skin.raketaflow', '1080i')


def _query(url):
    return dict(parse_qsl(urlsplit(url).query))


def _skin(name):
    with open(os.path.join(SKIN, name), encoding='utf-8') as handle:
        return handle.read()


# --- Page d'un titre ---------------------------------------------------------------------------------

def test_a_movie_started_under_another_year_resumes_that_entry():
    # Commencé depuis une rangée qui donnait 2019, page ouverte avec 2020 : « Continuer » reprend
    # bien la position notée sous 2019 (sinon il repartait de zéro).
    saved = {'movie:tmdb1100:2019': {'position': 300, 'total': 900, 'watched': False, 'updated': 5}}
    resume, restart = titlepage.play_buttons({'k': 'movie', 'id': '1100', 't': 'Orbite', 'y': '2020'}, saved)
    assert resume['role'] == 'resume' and _query(resume['url'])['y'] == '2019'
    assert _query(restart['url'])['y'] == '2019'
    # Plusieurs années notées : la plus récente compte.
    saved['movie:tmdb1100:2020'] = {'position': 60, 'total': 900, 'watched': False, 'updated': 9}
    assert titlepage.movie_progress('1100', saved)['year'] == '2020'


def test_a_show_from_a_list_or_the_queue_gets_its_own_seasons():
    show = {'kind': 'show', 'tmdb': '2011', 'title': 'Coeur de Vanille',
            'path': 'plugin://plugin.video.raketaflow/?a=play&k=show&id=2011'}
    path = titlepage.seasons_path(show)
    query = _query(path)
    assert query['a'] == 'browse' and query['n'] == 'Coeur de Vanille' and '2011' in query['u']
    assert titlepage.seasons_path(dict(show, anime=True)) != path        # animé : sa propre liste
    assert _query(titlepage.seasons_path(dict(show, anime=True))).get('an') == '1'
    assert titlepage.seasons_path(dict(show, tmdb='')) == ''              # rien pour deviner
    assert titlepage.seasons_path({'kind': 'movie', 'tmdb': 5, 'title': 'F'}) == ''


def test_the_columns_open_on_the_real_place_of_a_season_already_loaded(monkeypatch):
    # Animé sans saison 1 sur TMDB (saisons 2 et 3), épisodes de la saison 2 numérotés 62 à 77.
    seasons = 'plugin://plugin.video.raketaflow/?a=browse&u=SEASONS&n=X'
    known = {'SEASONS': [{'kind': 'season', 'season': 0, 'path': 'plugin://x/?a=browse&u=S0'},
                         {'kind': 'season', 'season': 2, 'path': 'plugin://x/?a=browse&u=S2'},
                         {'kind': 'season', 'season': 3, 'path': 'plugin://x/?a=browse&u=S3'}],
             'S2': [{'kind': 'episode', 'episode': n} for n in range(62, 78)]}
    monkeypatch.setattr(titlepage, '_known_listing', lambda path, anime=False: known.get(path))
    assert titlepage.open_at([{'season': 2, 'episode': 65}], seasons) == {'season': 2, 'seasonpos': 0, 'epos': 3}
    # Saisons pas encore chargées sur la box : place N-1 et E-1, comme avant.
    monkeypatch.setattr(titlepage, '_known_listing', lambda path, anime=False: None)
    assert titlepage.open_at([{'season': 2, 'episode': 5}], seasons) == {'season': 2, 'seasonpos': 1, 'epos': 4}


def test_an_unreadable_cache_never_blocks_the_page(monkeypatch):
    from raketa import listing

    def broken():
        raise IOError('cache illisible')
    monkeypatch.setattr(listing, 'cache', broken)
    assert titlepage._known_listing('SEASONS') is None
    assert titlepage.open_at([{'season': 3, 'episode': 2}], 'plugin://x/?a=browse&u=SEASONS')['seasonpos'] == 2


def test_the_queue_plays_its_episode_without_a_page(monkeypatch):
    added = []

    class _Lists(object):
        def items(self, name):
            return [{'kind': 'episode', 'tmdb': 7, 'title': 'É3', 'label': 'É3',
                     'path': 'plugin://plugin.video.raketaflow/?a=play&k=episode&id=7&s=1&e=3'},
                    {'kind': 'show', 'tmdb': 8, 'title': 'Série', 'label': 'Série',
                     'path': 'plugin://plugin.video.raketaflow/?a=play&k=show&id=8'}]
    from raketa import lists, marks
    monkeypatch.setattr(lists, 'lists', lambda: _Lists())
    monkeypatch.setattr(marks, 'current', lambda: {})
    monkeypatch.setattr(router, '_opens_page', lambda: True)
    monkeypatch.setattr(router, '_listitem', lambda entry, **k: (entry, k))
    monkeypatch.setattr(router, '_add_item', lambda handle, entry, item, pages: added.append((entry['kind'], item[1], pages)))
    monkeypatch.setattr(router, '_end', lambda *a, **k: None)
    router.list_list(3, lists.QUEUE, False)
    assert [(kind, opts['page'], pages) for kind, opts, pages in added] == [('episode', False, False), ('show', False, False)]
    added[:] = []
    router.list_list(3, 'Ma liste', False)
    assert [pages for _, _, pages in added] == [True, True]


def test_a_page_address_read_as_a_row_ends_empty(monkeypatch):
    ended, opened = [], []
    monkeypatch.setattr(router, '_end', lambda *a, **k: ended.append(k.get('succeeded')))
    monkeypatch.setattr(router, 'open_page', lambda params: opened.append(params.get('id')))
    router.run(['plugin://plugin.video.raketaflow/', '4', '?a=page&k=movie&id=5&t=A&w=1'])
    assert ended == [False] and opened == []
    router.run(['plugin://plugin.video.raketaflow/', '-1', '?a=page&k=movie&id=5&t=A'])
    assert opened == ['5']


def test_buttons_of_the_previous_page_never_play_on_a_new_one():
    includes = _skin('Includes.xml')
    ready = re.search(r'<expression name="RaketaPageReady">(.*?)</expression>', includes).group(1)
    assert 'String.IsEqual(Container(5005).ListItemAbsolute(0).Property(raketa.for),ListItem.Property(raketa.q))' in ready
    assert '!String.IsEmpty(ListItem.Property(raketa.q))' in ready
    dialog = ET.fromstring(_skin('DialogVideoInfo.xml'))
    controls = {c.get('id'): c for c in dialog.iter('control') if c.get('id')}
    for button in ('21', '22'):
        launch = controls[button].find('include')
        assert launch.get('content') == 'RaketaLaunch' and not controls[button].findall('onclick')
        assert launch.find("param[@name='when']").get('value') == '$EXP[RaketaPageReady]'
    assert '$EXP[RaketaPageReady]' in controls['22'].findtext('visible')
    assert dialog.findtext('onunload') == 'ClearProperty(raketa.infobrowsed,home)' or \
        'ClearProperty(raketa.infobrowsed,home)' in [e.text for e in dialog.findall('onunload')]


def test_columns_are_set_once_the_page_is_loaded_and_never_after_browsing():
    timers = _skin('Timers.xml')
    season = re.search(r'<name>raketa_info_season</name>(.*?)</timer>', timers, re.S).group(1)
    start = re.search(r'<start[^>]*>(.*?)</start>', season, re.S).group(1)
    assert '!Container(5010).IsUpdating' in start
    assert '!String.IsEqual(Window(Home).Property(raketa.infobrowsed),ListItem.Property(raketa.q))' in start
    episode = re.search(r'<name>raketa_info_episode</name>(.*?)</timer>', timers, re.S).group(1)
    assert '!Container(5020).IsUpdating' in re.search(r'<start[^>]*>(.*?)</start>', episode, re.S).group(1)


# --- Retour : la sélection du menu suit la rubrique affichée -----------------------------------------

def test_back_selects_the_menu_entry_of_the_section_shown():
    sections = _skin('Includes_Sections.xml')
    variable = re.search(r'<variable name="RaketaMenuPos">(.*?)</variable>', sections, re.S).group(1)
    values = dict((c, v) for c, v in re.findall(r'<value condition="String.IsEqual\(Window\(Home\)\.Property\(raketa\.section\),(\w+)\)">(\d+)</value>', variable))
    assert values['movies'] == '3' and values['series'] == '4' and values['search'] == '1'
    assert values['guide'] == values['livetv'] and values['platform'] == values['lists']   # guide → TV
    assert 'foryou' not in values and re.search(r'<value>2</value>', variable)   # Explorer : Accueil (défaut)
    assert 'SetFocus(9000,$VAR[RaketaMenuPos],absolute)' in sections
    assert 'SetFocus(9000,2,absolute)</onback>' not in sections
    # Retour sur le menu, hors de l'Accueil : retour à l'Accueil.
    assert '<onback condition="!String.IsEqual(Window(Home).Property(raketa.section),home)">SetFocus(9099)</onback>' in sections
    assert 'SetFocus(9000,$VAR[RaketaMenuPos],absolute)' in _skin('Includes.xml')


# --- TV ----------------------------------------------------------------------------------------------

TWO_TVM = u'''#EXTM3U
#EXTINF:-1 tvg-id="TVM.mg@SD",TVM
http://mg.example/tvm.m3u8
#EXTINF:-1 tvg-id="TVM.mt@SD",TVM (Malte)
http://mt.example/tvm.m3u8
#EXTINF:-1,TVM HD
http://mg.example/tvm-hd.m3u8
#EXTINF:-1,France 24 (720p)
http://f24.example/720.m3u8
#EXTINF:-1,France 24 (1080p)
http://f24.example/1080.m3u8
'''


def test_a_channel_name_shared_by_two_channels_is_never_guessed():
    assert iptvkodi.channel_by_name(u'TVM', text=TWO_TVM)['url'] == 'http://mg.example/tvm.m3u8'   # nom exact
    assert iptvkodi.channel_by_name(u'TVM (Malte)', text=TWO_TVM)['url'] == 'http://mt.example/tvm.m3u8'
    assert iptvkodi.channel_by_name(u'★ TVM', text=TWO_TVM)['url'] == 'http://mg.example/tvm.m3u8'
    # « France 24 » : deux chaînes de même nom simplifié et aucune au nom exact → rien n'est deviné.
    assert iptvkodi.channel_by_name(u'France 24', text=TWO_TVM) is None


def test_channels_dead_here_skip_their_github_result(monkeypatch):
    monkeypatch.setattr(kodi, 'log', lambda *a, **k: None)
    checked = {'ok': True, 'height': 720, 'checked': test_tv_update.TODAY}
    channels = [dict(name='Bloquée ici', url='http://blocked', probe=dict(checked)),
                dict(name='Marche', url='http://fine', probe=dict(checked)),
                dict(name='TVM', url='http://mg', probe=dict(checked), group='Madagascar', tvg_country='MG')]
    dead = {iptv.url_key('http://blocked'): time.time(), iptv.url_key('http://mg'): time.time()}
    kept, dropped = iptvkodi.skip_known(channels, {}, dead, favourites=['mg'])
    names = [c['name'] for c in kept]
    assert 'Bloquée ici' not in names and 'Marche' in names and dropped >= 1


def test_a_channel_noted_dead_during_a_scan_is_not_lost(tmp_path, monkeypatch):
    test_tv_update._Box(tmp_path, monkeypatch)
    monkeypatch.setattr(iptvkodi, 'protected_channel', lambda channel, *a: False)
    monkeypatch.setattr(iptvkodi.tvtools, 'publish', lambda *a, **k: None)
    monkeypatch.setattr(iptvkodi, 'request_tv_reload', lambda *a, **k: None)
    now = time.time()
    previous = iptvkodi.load_dead(now)                    # lu au début de l'analyse
    # Pendant l'analyse, une chaîne ouverte à la main a été arrêtée par la box et notée morte.
    assert iptvkodi.note_dead_here({'url': 'http://opened', 'name': 'Ouverte'}, now=now + 5)
    tested = [dict(name='Morte', url='http://dead', probe={'ok': False, 'error': '404'})]
    tested += [dict(name='Ok %d' % i, url='http://ok/%d' % i, probe={'ok': True}) for i in range(3)]
    iptvkodi.save_dead(tested, previous, now=now + 20)    # fin de l'analyse
    after = iptvkodi.load_dead(now=now + 30)
    assert iptv.url_key('http://dead') in after and iptv.url_key('http://opened') in after


# --- Elementum ---------------------------------------------------------------------------------------

def test_next_episode_by_elementum_falls_back_to_vstream_without_asking_again(monkeypatch):
    url = 'plugin://plugin.video.raketaflow/?a=play&k=episode&id=7&t=S&s=1&e=4'
    props = {player.NEXT_PREFIX + 'url': url, player.NEXT_PREFIX + 'via': 'elementum'}

    class _Home(object):
        def getProperty(self, key):
            return props.get(key, '')

        def setProperty(self, key, value):
            props[key] = value
    monkeypatch.setattr(kodi, 'HOME', _Home())
    monkeypatch.setattr(player, 'T', lambda number: 'S%sE%s' if number == 32305 else '<%d>' % number)
    monkeypatch.setattr(player, 'preparing_next', lambda key: False)
    monkeypatch.setattr(player, '_resume_position', lambda key, info: 120)
    monkeypatch.setattr(player.xbmc, 'Player', lambda: type('P', (), {'isPlayingVideo': lambda self: False})())
    calls = []

    def no_torrent(handle, info, resume_at, asked=False, state=None):
        calls.append(('elementum', resume_at, state is not None))
        return False
    monkeypatch.setattr(player, 'try_elementum', no_torrent)
    monkeypatch.setattr(player, 'play_work', lambda handle, params, **k: calls.append(('vstream', params.get('e'), k.get('resume_at'))))
    player.play_next()
    assert calls == [('elementum', 120, True), ('vstream', '4', 120)]
    # Retour pendant le chargement du torrent : rien d'autre ne se lance.
    calls[:] = []

    def back(handle, info, resume_at, asked=False, state=None):
        state['told'] = True
        return False
    monkeypatch.setattr(player, 'try_elementum', back)
    player.play_next()
    assert calls == []


def test_background_search_never_starts_elementum_over_a_video():
    source = open(os.path.join(ROOT, 'plugin.video.raketaflow', 'resources', 'lib', 'raketa', 'player.py'),
                  encoding='utf-8').read()
    block = source[source.index("    if bg['on']:"):source.index("        kodi.notify(T(32445) % work_info['title'])")]
    # Le test « une vidéo joue / un autre titre demandé » passe avant Elementum.
    assert block.index('isPlayingVideo()') < block.index('try_elementum(')
    assert 'state={}' in source[source.index('def _all_failed'):source.index('# --- Elementum quand vStream')]


def test_library_mode_rules_wait_for_the_end_of_a_video(monkeypatch):
    from test_channel_check import DENIED
    values, written = {}, []
    monkeypatch.setattr(setup.kodi, 'setting_bool',
                        lambda key, default=False: values[key] == 'true' if key in values else default)
    monkeypatch.setattr(setup.kodi, 'set_setting', lambda key, value: values.__setitem__(key, value))
    monkeypatch.setattr(setup.kodi, 'log', lambda *a, **k: None)
    monkeypatch.setattr(setup, 'apply_elementum_rules', lambda: written.append(1))
    monkeypatch.setattr(setup.kodi, 'playing', lambda: True)       # un torrent joue
    assert setup.elementum_library_if_needed([DENIED]) is True
    assert values['elementum_library'] == 'true' and written == []  # pas de réglage écrit sous la vidéo
    # (l'entretien de la box réécrit les règles toutes les 10 min, une fois la vidéo finie)


def test_a4k_can_import_requests_from_raketa():
    addon = ET.parse(os.path.join(ROOT, 'plugin.video.raketaflow', 'addon.xml')).getroot()
    imports = {i.get('addon'): i.get('optional') for i in addon.iter('import')}
    assert imports.get('script.module.requests') == 'true'
