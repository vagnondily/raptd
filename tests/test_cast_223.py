# -*- coding: utf-8 -*-
"""2.23 : distribution sur la page d'un titre, et tous les films d'un acteur."""
import os
import re
import sys
import xml.etree.ElementTree as ET

import pytest

sys.path.insert(0, os.path.dirname(__file__))
import test_sound_and_startup  # noqa: E402,F401  (modules de Kodi factices)
del test_sound_and_startup
from test_shows_and_badges_222 import _Home, _Item  # noqa: E402

from raketa import catalog, direct, kodi, people, profiles, router, store, titlepage  # noqa: E402

SKIN = os.path.join(os.path.dirname(__file__), '..', 'skin.raketaflow', '1080i')


def _person(pid, name, order=0, **more):
    return dict(more, id=pid, name=name, order=order)


def test_cast_in_order_then_the_director_once():
    found = people.cast_of({
        'cast': [_person(2, 'Bo', 1, character='Le Pilote (voice)'), _person(1, 'Ana', 0, character='Mia', profile_path='/a.jpg'),
                 _person(1, 'Ana', 5, character='Autre'), {'id': None, 'name': 'X'}, {'id': 9, 'name': ''}, 'x'],
        'crew': [_person(3, 'Réa', job='Writer'), _person(4, 'Lou', job='Director'), _person(1, 'Ana', job='Director')]})
    assert [(p['name'], p['role']) for p in found] == [('Ana', 'Mia'), ('Bo', 'Le Pilote'), ('Lou', None)]
    assert found[0]['photo'].endswith('/t/p/w185/a.jpg') and found[1]['photo'] == '' and found[2]['job'] == 'director'
    assert people.cast_of(None) == [] and len(people.cast_of({'cast': [_person(n, 'A%d' % n, n) for n in range(1, 60)]})) == 20


def test_cast_of_every_season_uses_the_main_role():
    found = people.cast_of({'cast': [_person(1, 'Ana', roles=[{'character': 'Passante', 'episode_count': 1},
                                                              {'character': 'Mia', 'episode_count': 9}])]})
    assert found[0]['role'] == 'Mia'


def _credit(mid, title, votes, kind='movie', **more):
    name = {'title': title} if kind == 'movie' else {'name': title}
    return dict(dict({'poster_path': '/p.jpg', 'character': 'Rôle'}, **name), id=mid, media_type=kind, vote_count=votes, **more)


def _names(credits):
    return [c.get('title') or c.get('name') for c in people.films_of(credits)]


def test_a_host_or_a_director_has_a_page_too():
    shows = [_credit(n, 'Émission %d' % n, n, 'tv', genre_ids=[10767], character='Self - Host') for n in (1, 2)]
    assert _names({'cast': shows + [_credit(3, 'Un rôle', 5)]}) == ['Un rôle', 'Émission 2', 'Émission 1']
    assert _names({'cast': [_credit(1, 'Nature', 9, character='Self', genre_ids=[99])]}) == ['Nature']
    crew = [_credit(1, 'Série réalisée', 50, 'tv', job='Director', episode_count=8),
            _credit(2, 'Un épisode', 900, 'tv', job='Director', episode_count=1)]
    assert _names({'crew': crew}) == ['Série réalisée', 'Un épisode']


def test_guest_roles_and_short_series_never_hide_the_films():
    cast = [_credit(n, 'Film %d' % n, 100 + n) for n in range(1, 7)]
    cast += [_credit(20, 'Invité', 20000, 'tv', episode_count=1), _credit(21, 'Mini', 20000, 'tv', episode_count=4)]
    names = _names({'cast': cast})
    assert names[0] == 'Mini' and names[-1] == 'Invité' and len(names) == 8
    cast[0]['vote_count'] = 900
    assert _names({'cast': cast})[0] == 'Film 1'


def test_films_most_known_first_without_talk_shows():
    found = people.films_of({
        'cast': [_credit(1, 'Petit', 10), _credit(2, 'Grand', 9000), _credit(2, 'Grand', 9000, character='Double'),
                 _credit(3, 'Le Soir', 99999, 'tv', genre_ids=[10767]), _credit(4, 'Gala', 99999, character='Lui-même'),
                 _credit(5, 'X', 99999, adult=True), _credit(6, 'Sans affiche', 99999, poster_path=None),
                 _credit(7, 'Série', 5000, 'tv', episode_count=1), _credit(8, 'Vraie série', 1000, 'tv', episode_count=30)],
        'crew': [_credit(9, 'Réalisé', 4000, job='Director'), _credit(10, 'Écrit', 99999, job='Writer')]})
    assert [c.get('title') or c.get('name') for c in found] == ['Grand', 'Réalisé', 'Vraie série', 'Petit', 'Série',
                                                                'Gala', 'Sans affiche']


class _Conf(direct.Config):
    def __init__(self, answers, cache=None):
        direct.Config.__init__(self, 'k', cache=cache)
        self.asked = []
        self.get = lambda url, headers=None: (self.asked.append(url.split('/3/')[1].split('?')[0]),
                                              answers.get(self.asked[-1]))[1]


def test_titles_open_like_everywhere_else():
    conf = _Conf({})
    entries = people.entries_of([_credit(1, 'Grand', 9, release_date='2020-01-01'),
                                 _credit(2, 'Animé', 9, 'tv', genre_ids=[16], original_language='ja')], conf)
    assert [(e['kind'], e['title'], str(e['tmdb'])) for e in entries] == [('movie', 'Grand', '1'), ('show', 'Animé', '2')]
    assert 'plugin.video.vstream' in entries[0]['path'] or 'raketaflow' in entries[0]['path']
    assert titlepage.page_query(entries[0]) and 'an=1' in entries[1]['path'] and 'an=1' not in entries[0]['path']


def test_answers_are_kept_and_survive_a_cut(tmp_path):
    cache = store.Cache(str(tmp_path))
    credits = {'cast': [_person(n, 'A%d' % n, n) for n in range(1, 9)]}
    conf = _Conf({'tv/5/credits': (credits, {})}, cache)
    assert len(people.cast(conf, 'show', '5')) == 8 and len(people.cast(conf, 'show', 5)) == 8
    assert conf.asked == ['tv/5/credits']                                # une seule lecture, la plus légère
    offline = _Conf({}, cache)
    assert len(people.cast(offline, 'show', '5')) == 8 and offline.asked == []
    assert people.cast(offline, 'movie', '6') is None and people.cast(None, 'movie', '6') == []
    assert people.cast(offline, 'movie', 'abc') == [] and people.person(offline, '7') is None


def test_a_short_last_season_asks_for_every_season(tmp_path):
    many = {'cast': [_person(n, 'A%d' % n, n) for n in range(1, 9)]}
    conf = _Conf({'tv/5/credits': ({'cast': [_person(1, 'Ana')]}, {}), 'tv/5/aggregate_credits': (many, {})},
                 store.Cache(str(tmp_path)))
    assert len(people.cast(conf, 'show', '5')) == 8
    conf = _Conf({'tv/6/credits': ({'cast': [_person(1, 'Ana')]}, {})}, store.Cache(str(tmp_path)))
    assert [p['name'] for p in people.cast(conf, 'show', '6')] == ['Ana']


# --- Écrans -----------------------------------------------------------------------------------------

@pytest.fixture
def screen(monkeypatch):
    out = {'put': [], 'props': {}, 'end': [], 'added': []}
    monkeypatch.setattr(kodi, 'HOME', _Home())
    monkeypatch.setattr(kodi, 'log', lambda *a, **k: None)
    monkeypatch.setattr(kodi, 'set_info', lambda *a, **k: None)
    monkeypatch.setattr(router, 'T', lambda n: '%s' % {33495: 'Rien pour %s'}.get(n, '<%d>' % n))
    monkeypatch.setattr(router.xbmcgui, 'ListItem', _Item, raising=False)
    monkeypatch.setattr(_Item, 'setLabel2', lambda self, text: setattr(self, 'label2', text))
    monkeypatch.setattr(router, '_put', lambda handle, url, item, folder=False: out['put'].append((url, item, folder)))
    monkeypatch.setattr(router, '_end', lambda handle, content, widget: out['end'].append((content, widget)))
    monkeypatch.setattr(router, '_add', lambda handle, entries, **k: out['added'].append((entries, k)))
    monkeypatch.setattr(router.xbmcplugin, 'setProperty', lambda handle, key, value: out['props'].update({key: value}),
                        raising=False)
    monkeypatch.setattr(router.xbmcplugin, 'setPluginCategory', lambda handle, text: out['props'].update(title=text),
                        raising=False)
    monkeypatch.setattr(profiles, 'is_kids', lambda: False)
    monkeypatch.setattr(direct, 'kodi_config', lambda: _Conf({}))
    return out


PAGE = 'k=movie&id=1001&t=Vent%20d%27Ouest&y=2020'


def test_the_cast_row_says_which_page_it_belongs_to(screen, monkeypatch):
    monkeypatch.setattr(people, 'cast', lambda conf, kind, tmdb: [
        {'id': '7', 'name': 'Ana', 'role': 'Mia', 'photo': 'http://i/a.jpg'},
        {'id': '8', 'name': 'Lou', 'role': None, 'job': 'director', 'photo': ''}])
    router.list_info_cast(1, {'k': 'movie', 'id': '1001'}, PAGE)
    url, item, folder = screen['put'][0]
    assert folder and 'a=person' in url and 'id=7' in url and 'b=' not in url and item.label2 == 'Mia'
    assert item.props['raketa.for'] == PAGE and item.art['thumb'] == 'http://i/a.jpg'
    # La page à rouvrir au Retour voyage dans l'adresse, encodée une fois de plus.
    back = re.search(r'&b=([^&]*)&z=\d+$', item.props['raketa.person']).group(1)
    from urllib.parse import unquote
    assert unquote(back) == PAGE and '&' not in back
    assert screen['put'][1][1].label2 == '<33494>' and 'thumb' not in screen['put'][1][1].art
    assert screen['end'] == [('videos', True)]


def test_a_silent_tmdb_is_asked_again_when_the_page_opens_again(screen, monkeypatch):
    home = _Home()
    monkeypatch.setattr(kodi, 'HOME', home)
    monkeypatch.setattr(people, 'cast', lambda conf, kind, tmdb: None)
    router.list_info_cast(1, {'k': 'movie', 'id': '1001'}, PAGE)
    assert home['raketa.castfail'] == '1' and screen['put'][0][1].props['raketa.for'] == PAGE
    router.list_info_cast(1, {'k': 'movie', 'id': '1001', 'x': '10:20:30'}, PAGE + '&x=10:20:30')
    assert screen['put'][1][1].props['raketa.for'] == PAGE               # la page compare sans ce numéro
    root = ET.parse(os.path.join(SKIN, 'DialogVideoInfo.xml')).getroot()
    lines = [(o.get('condition') or '', o.text) for o in root.findall('onunload')]
    retry = [n for n, (cond, text) in enumerate(lines) if 'raketa.castretry' in text and 'castfail' in cond]
    clear = [n for n, (cond, text) in enumerate(lines) if text == 'ClearProperty(raketa.castfail,home)']
    assert retry and clear and retry[0] < clear[0]


def test_a_title_without_cast_hides_the_row(screen, monkeypatch):
    monkeypatch.setattr(people, 'cast', lambda conf, kind, tmdb: [])
    router.list_info_cast(1, {'k': 'movie', 'id': '1001'}, PAGE)
    (url, item, folder), = screen['put']
    assert item.props == {'raketa.for': PAGE, 'raketa.none': '1'} and not folder


def test_the_films_of_an_actor(screen, monkeypatch):
    monkeypatch.setattr(people, 'person', lambda conf, pid: {'name': 'Ana', 'films': [
        _credit(1, 'Grand', 9), _credit(2, 'Autre', 3)]})
    router.list_person(1, {'id': '7', 'n': 'x', 'b': PAGE})
    assert screen['props'] == {'raketa.back': PAGE, 'title': 'Ana'}
    (entries, options), = screen['added']
    assert [e['title'] for e in entries] == ['Grand', 'Autre'] and options == {'page': True}
    assert screen['end'] == [('movies', False)] and not screen['put']
    # Profil Enfants : seulement ce qui est pour eux.
    monkeypatch.setattr(profiles, 'is_kids', lambda: True)
    monkeypatch.setattr(profiles, 'kid_filter', lambda entries: [])
    router.list_person(1, {'id': '7'})
    assert screen['put'][0][1].label == 'Rien pour Ana' and screen['end'][-1] == ('files', False)


def test_no_connection_offers_to_try_again(screen, monkeypatch):
    router.list_person(1, {'id': '7', 'n': 'Ana'})
    (url, item, folder), = screen['put']
    assert item.label == '<33400>' and 'a=refresh' in url and screen['props'] == {'title': 'Ana'}


def test_the_page_comes_back_only_if_home_is_free(monkeypatch):
    state = {'home': True, 'menu': False}
    monkeypatch.setattr(kodi, 'HOME', _Home())
    monkeypatch.setattr(kodi, 'playing', lambda: False)
    monkeypatch.setattr(router.xbmc, 'sleep', lambda ms: None, raising=False)
    monkeypatch.setattr(router.xbmc, 'getCondVisibility',
                        lambda cond: state['menu'] if '9000' in cond else state['home'], raising=False)
    monkeypatch.setattr(router, 'REOPEN_WAIT', 0.05)
    assert router._page_may_reopen() is True
    state['menu'] = True
    assert router._page_may_reopen() is False
    state.update(menu=False, home=False)
    assert router._page_may_reopen() is False
    state['home'] = True
    kodi.HOME.setProperty('raketa.loading.title', 'Film')
    assert router._page_may_reopen() is False


def test_the_skin_loads_the_cast_after_the_buttons_and_never_shows_the_wrong_one():
    root = ET.parse(os.path.join(SKIN, 'DialogVideoInfo.xml')).getroot()
    controls = dict((c.get('id'), c) for c in root.iter('control') if c.get('id'))
    cast = controls['5060']
    assert cast.findtext('content') == '$VAR[InfoCastPath]' and cast.find('visible') is None
    assert cast.find('animation').get('condition') == '![$EXP[RaketaCastReady]]'
    assert cast.findtext('enable') == '$EXP[RaketaCastReady]'            # invisible : pas cliquable non plus
    assert controls['65'].findtext('visible') == '$EXP[RaketaCastRow]'
    includes = ET.parse(os.path.join(SKIN, 'Includes.xml')).getroot()
    path = includes.find("variable[@name='InfoCastPath']/value")
    assert path.get('condition') == '$EXP[RaketaPageReady]' and 'a=info_cast&$INFO[' in path.text
    clicks = includes.find("include[@name='InfoPersonClick']").findall('onclick')
    assert clicks[0].text == 'Dialog.Close(movieinformation)' and not any('PlayMedia' in c.text for c in clicks)


def test_back_reopens_the_page_from_every_view_the_menu_and_the_phone_rail():
    views = ET.parse(os.path.join(SKIN, 'MyVideoNav.xml')).getroot()
    for view in ('50', '51', '52'):
        control = [c for c in views.iter('control') if c.get('id') == view][0]
        assert 'RaketaPersonBack' in [i.text for i in control.findall('include')], view
    text = open(os.path.join(SKIN, 'Includes_Sections.xml'), encoding='utf-8').read()
    menu = text[text.index('<include name="SidebarVideos">'):text.index('<include name="SidebarTV">')]
    assert 'a=page&amp;r=1&amp;$INFO[Container.Property(raketa.back)]' in menu
    includes = open(os.path.join(SKIN, 'Includes.xml'), encoding='utf-8').read()
    back = re.search(r'<include name="RaketaPersonBack">(.*?)</include>', includes, re.S).group(1)
    assert 'ActivateWindow' not in back                                  # Kodi fait aussi son propre Retour


def test_catalog_import_is_used():
    assert catalog.plugin_url(a='person', id='7', n='É').startswith('plugin://plugin.video.raketaflow/?a=person')


def test_music_or_a_video_left_behind_does_not_keep_the_page_closed(monkeypatch):
    monkeypatch.setattr(kodi, 'HOME', _Home())
    monkeypatch.setattr(kodi, 'playing', lambda: True)
    monkeypatch.setattr(router.xbmc, 'getCondVisibility', lambda cond: '9000' not in cond, raising=False)
    assert router._page_may_reopen() is True


def test_down_waits_until_the_cast_row_can_take_the_focus():
    for name in ('Includes.xml', 'DialogVideoInfo.xml'):
        text = open(os.path.join(SKIN, name), encoding='utf-8').read()
        for cond in re.findall(r'<ondown condition="([^"]*)">SetFocus\(5060', text):
            assert cond.endswith('Control.IsEnabled(5060)'), name


def test_a_section_chosen_right_after_an_update_is_kept():
    text = open(os.path.join(SKIN, 'Includes_Sections.xml'), encoding='utf-8').read()
    block = re.search(r'<include name="HomeDefaultSection">(.*?)</include>', text, re.S).group(1)
    stale = re.findall(r'condition="([^"]*)"', block)
    assert stale and all('+ String.IsEmpty(Window(Home).Property(raketa.jump))]]' in cond for cond in stale)
