# -*- coding: utf-8 -*-
"""Catalogues (2.24) : pages d'un titre, recherche, rangées vides ou coupées, box pleine."""
import errno
import os
import re
import sys
from urllib.parse import parse_qsl, unquote_plus

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
sys.path.insert(0, os.path.dirname(__file__))
from test_french_and_rows_222 import _Home  # noqa: E402

import gen_sections  # noqa: E402
from raketa import (catalog, direct, discover, homerows, kodi, listing, marks, network, platlists,  # noqa: E402
                    providers, router, stall, store, vstream)

BASE = 'plugin://plugin.video.raketaflow/?'
NOTHING = {'label': "[COLOR red]Aucun résultat n'a été trouvé.[/COLOR]", 'folder': True, 'art': {},
           'path': 'plugin://plugin.video.vstream/?site=themoviedb_org&function=DoNothing&title=x'}


@pytest.fixture
def box(monkeypatch, tmp_path):
    """Une box : son dossier, son accueil et un vStream dont on choisit les réponses."""
    def folder(*parts):
        os.makedirs(os.path.join(str(tmp_path), *parts[:-1]), exist_ok=True)
        return os.path.join(str(tmp_path), *parts)
    home = _Home()
    monkeypatch.setattr(kodi, 'HOME', home)
    monkeypatch.setattr(kodi, 'profile_path', folder)
    monkeypatch.setattr(kodi, 'log', lambda *a, **k: None)
    monkeypatch.setattr(kodi, 'setting', lambda key, default='': default)
    monkeypatch.setattr(kodi, 'setting_int', lambda key, default=0: default)
    monkeypatch.setattr(kodi, 'setting_bool', lambda key, default=False: default)
    monkeypatch.setattr(kodi, 'T', lambda number: 'T%d %%s' % number)
    monkeypatch.setattr(direct, 'read', lambda path, conf: None)
    monkeypatch.setattr(direct, 'kodi_config', lambda: None)
    monkeypatch.setattr(listing, '_FULL', {'told': False}, raising=False)
    monkeypatch.setattr(listing, 'failed', set())
    home.folder = folder
    return home


def _film(number):
    return {'kind': 'movie', 'mediatype': 'movie', 'label': 'Film %d' % number, 'title': 'Film %d' % number,
            'tmdb': str(number), 'path': BASE + 'a=play&k=movie&id=%d' % number, 'art': {}}


# --- Recherche -------------------------------------------------------------------------------------

@pytest.mark.parametrize('text,sent', [('Fast & Furious', 'Fast%20%26%20Furious'), ('#Alive', '%23Alive'),
                                       ('1+1', '1%2B1'), ('100% loup', '100%25%20loup')])
def test_the_whole_search_text_reaches_tmdb(text, sent):
    for name, key in (('movies', 'sSearch'), ('shows', 'sSearch'), ('sagas', 'searchtext')):
        query = discover.search_paths(text)[name].partition('?')[2]
        raw = dict(p.partition('=')[::2] for p in query.split('&'))[key]
        assert unquote_plus(raw) == sent               # ce que vStream colle dans l'adresse de TMDB


def _search(monkeypatch, box, answers):
    said = []
    bar = type('Bar', (), {'create': lambda *a: None, 'update': lambda *a: None, 'close': lambda *a: None})
    monkeypatch.setattr(sys.modules['xbmcgui'], 'DialogProgressBG', bar, raising=False)
    monkeypatch.setattr(sys.modules['xbmc'], 'getCondVisibility', lambda c: False, raising=False)
    monkeypatch.setattr(discover, 'show_rows', lambda *a: None)
    monkeypatch.setattr(kodi, 'notify', lambda text, **k: said.append(text))
    monkeypatch.setattr(kodi, 'list_directory', lambda path: [
        dict(i) for i in answers.get(vstream.params_of(path)['function'], [])])
    from raketa import profiles
    monkeypatch.setattr(profiles, 'is_kids', lambda: False)
    discover.search('Zzxxq')
    return said


def test_a_title_nobody_knows_is_not_called_a_slow_network(box, monkeypatch):
    page2 = {'label': 'Page 2 >>>', 'folder': True, 'art': {'icon': 'next.png'},
             'path': 'plugin://plugin.video.vstream/?site=themoviedb_org&function=showMovies&page=2&sSearch=Zzxxq'}
    assert _search(monkeypatch, box, {'showMovies': [page2]}) == ['T32371 Zzxxq']


def test_a_search_with_no_answer_still_says_the_network_is_slow(box, monkeypatch):
    assert _search(monkeypatch, box, {'showMovies': [NOTHING]})[0].startswith('T33401')


# --- Rangées : panne de TMDB, box pleine ------------------------------------------------------------

def test_an_error_page_of_tmdb_does_not_replace_a_good_row(box, monkeypatch):
    path = catalog.ROWS['movies_popular']
    listing.cache().put('w:' + path, {'entries': [_film(1)], 'next': None})
    monkeypatch.setattr(kodi, 'list_directory', lambda p: [dict(NOTHING)])
    assert [e['label'] for e in listing.fetch(path, True, force=True)[0]] == ['Film 1']
    assert [e['label'] for e in listing.fetch(path, True)[0]] == ['Film 1']


def test_a_message_of_vstream_is_never_kept_as_a_row(box, monkeypatch):
    path = catalog.ROWS['movies_popular']
    monkeypatch.setattr(kodi, 'list_directory', lambda p: [dict(NOTHING)])
    assert listing.fetch(path, True)[0] == [] and path in listing.failed
    assert listing.row_state(path) == 'missing'
    # Dossier ouvert à la main (recherche sur un site) : le message se lit, sans être gardé.
    assert len(listing.fetch(path, False)[0]) == 1
    assert listing.cache().get_with_age('b:' + path) == (None, None)


def test_a_full_box_still_shows_its_rows(box, monkeypatch):
    fresh, stale = catalog.ROWS['movies_popular'], catalog.ROWS['series_popular']
    listing.cache().put('w:' + stale, {'entries': [_film(1)], 'next': None})
    monkeypatch.setattr(listing, 'cache_seconds', lambda: -1)          # toutes les copies sont périmées
    monkeypatch.setattr(direct, 'read', lambda path, conf: ([{
        'label': 'Film 2', 'art': {}, 'path': vstream.url(
            site='globalSearch', function='showSearch', siteUrl='http://tmdb/2', sMovieTitle='Film 2',
            sTmdbId='2', sCat='1')}], None))

    def full(path, data):
        raise OSError(errno.ENOSPC, 'No space left on device')
    monkeypatch.setattr(store, '_write', full)
    assert [e['title'] for e in listing.fetch(stale, True)[0]] == ['Film 1']
    assert [e['title'] for e in listing.fetch(fresh, True)[0]] == ['Film 2']
    with pytest.raises(OSError):                       # les listes de l'utilisateur, elles, le disent
        store.JsonDict(box.folder('x', 'lists.json')).set('a', 1)


# --- Retour de la connexion -------------------------------------------------------------------------

def test_every_row_from_the_internet_is_read_again_when_it_returns(box, monkeypatch):
    online = [False]
    monkeypatch.setattr(stall, 'online', lambda *a, **k: online[0])
    paths = {'raketa.r1.path': BASE + 'a=browse&u=x%3Fsite%3DcTrakt&w=1&pages=5',
             'raketa.r2.path': BASE + 'a=plat&id=netflix&k=show&w=1',
             'raketa.foryou.path': BASE + 'a=foryou&w=1',
             'raketa.saga.path': BASE + 'a=saga_row&id=3&x=4&w=1',
             'raketa.r5.path': BASE + 'a=row&id=movies_top&w=1',
             'raketa.r6.path': BASE + 'a=browse&u=y&w=1',
             'raketa.r7.path': BASE + 'a=continue&w=1'}
    box.update(paths)
    box.update({'raketa.r3.path': '@foryou', 'raketa.r4.path': '@saga'})
    homerows.served(paths['raketa.r1.path'], 0)
    assert box.getProperty(network.NONET)              # la page d'une plateforme le dit aussi
    for name in ('raketa.r2.path', 'raketa.foryou.path', 'raketa.saga.path', 'raketa.r5.path', 'raketa.r7.path'):
        homerows.served(paths[name], 0)
    homerows.served(paths['raketa.r6.path'], 12)
    online[0] = True
    assert network.came_back()
    changed = set(name for name, path in paths.items() if box[name] != path)
    # (r5 : catalogue, relu par perf.revive_rows ; r6 : a des titres ; r7 : pas d'Internet là-dedans)
    assert changed == {'raketa.r1.path', 'raketa.r2.path', 'raketa.foryou.path', 'raketa.saga.path'}
    for name in changed:
        assert box[name].startswith(paths[name] + '&raketa_new=')
    assert box['raketa.r3.path'] == '@foryou'
    homerows.reread_empty()                            # le numéro est remplacé, pas ajouté
    assert box['raketa.r1.path'].count('raketa_new=') == 1


# --- Listes de plus de 40 titres --------------------------------------------------------------------

class _Item(object):
    def __init__(self, label='', *args):
        self.label, self.props = label, {}

    def setProperty(self, name, value):
        self.props[name] = value

    def __getattr__(self, name):
        return lambda *a, **k: None


@pytest.fixture
def shown(box, monkeypatch):
    """Ce que l'extension donne à Kodi pour une liste Trakt de 250 films (10 par page)."""
    out, props = [], {}
    monkeypatch.setattr(router.xbmcgui, 'ListItem', _Item)
    for name, action in (('addDirectoryItem', lambda h, url, item, folder=False: out.append((url, item, folder))),
                         ('setProperty', lambda h, name, value: props.__setitem__(name, value)),
                         ('setContent', lambda *a: None), ('endOfDirectory', lambda *a, **k: None)):
        monkeypatch.setattr(router.xbmcplugin, name, action, raising=False)
    monkeypatch.setattr(router.xbmc, 'getSkinDir', lambda: 'skin.raketaflow', raising=False)
    monkeypatch.setattr(router.xbmc, 'getCondVisibility', lambda c: False, raising=False)
    monkeypatch.setattr(kodi, 'set_info', lambda *a: None)
    monkeypatch.setattr(router, 'T', lambda number: 'T%d %%s' % number)
    monkeypatch.setattr(marks, 'current', lambda: {})
    monkeypatch.setitem(router._ROW, 'path', '')

    def fetch(path, widget, anime=False, **more):
        page = int(re.search(r'\d+$', path).group(0))
        films = [_film(n) for n in range(page * 10 - 9, page * 10 + 1)]
        return films, [], 'liste%d' % (page + 1) if page < 25 else None
    monkeypatch.setattr(listing, 'fetch', fetch)
    return out, props


def test_the_more_tile_opens_the_list_as_a_folder():
    """w=0 à la fin l'emporte sur le w=1 de la rangée ; $ESCINFO garde l'adresse entière entre guillemets."""
    text = '\n'.join(gen_sections.home_rows())
    touch = '\n'.join(gen_sections.touch_home())
    click = re.search(r'<onclick condition="([^"]*target_folder[^"]*)">([^<]*)</onclick>', text)
    assert click and 'StartsWith(ListItem.FolderPath,plugin://plugin.video.raketaflow/)' in click.group(1)
    assert click.group(2) == 'ActivateWindow(Videos,$ESCINFO[ListItem.FolderPath,,&amp;w=0],return)'
    assert text.count(click.group(0)) == gen_sections.ROWS and touch.count(click.group(0)) == 1
    made = open(os.path.join(ROOT, 'skin.raketaflow', '1080i', 'Includes_Sections.xml'), encoding='utf-8').read()
    assert made.count(click.group(0)) == gen_sections.ROWS + 1
    assert dict(parse_qsl('a=plat&id=netflix&w=1&w=0'))['w'] == '0'


def test_a_list_row_leads_to_the_rest_of_the_list(shown):
    out, props = shown
    router.list_path(1, 'liste1', True, {'pages': str(providers.LIST_PAGES)})
    url, item, folder = out[-1]
    assert len(out) == 51 and folder and item.label.startswith('T32344')
    params = dict(parse_qsl(url.partition('?')[2]))
    assert params['a'] == 'browse' and params['u'] == 'liste1' and 'w' not in params
    assert 'raketa.more' not in props
    del out[:]
    router.list_path(1, 'liste1', True, {})            # rangée d'une seule page (TMDB) : rien de plus
    assert len(out) == 10


def test_a_platform_list_opens_whole_from_its_row(shown, monkeypatch):
    out, props = shown
    monkeypatch.setattr(platlists, 'lists_of', lambda key: [{'path': 'x'}])
    monkeypatch.setattr(platlists, 'for_kind', lambda key, lists, kind: lists)
    monkeypatch.setattr(vstream, 'url', lambda **params: 'liste1')
    router.list_platform(1, {'id': 'netflix', 'k': 'movie'}, True)
    assert len(out) == 31 and out[-1][2] and 'raketa.more' not in props
    del out[:]
    router.list_platform(1, {'id': 'netflix', 'k': 'movie'}, False)
    assert len(out) == 30 and 'pages=5' in props['raketa.more']        # la suite se charge en défilant


# --- Page d'un titre --------------------------------------------------------------------------------

def _page():
    import xml.etree.ElementTree as ET
    return ET.parse(os.path.join(ROOT, 'skin.raketaflow', '1080i', 'DialogVideoInfo.xml')).getroot()


def _control(root, number):
    found = [c for c in root.iter('control') if c.get('id') == number]
    assert len(found) == 1
    return found[0]


def test_the_page_never_shows_nor_opens_the_lists_of_the_title_before():
    root = _page()
    for number in ('5010', '5020', '5030', '5040'):
        control = _control(root, number)
        assert control.find('visible') is None         # cachée, Kodi ne la remplirait plus
        fade = [a for a in control.findall('animation') if a.text == 'Conditional']
        assert len(fade) == 1 and fade[0].get('end') == '0' and fade[0].get('time') == '0'
        assert 'Container(%s).IsUpdating' % number in fade[0].get('condition')
    episodes = _control(root, '5020')
    assert 'Container(5010).IsUpdating |' in episodes.find("animation").get('condition')
    # « Marquer comme vu » : la même saison relue ne clignote pas.
    assert '.Season,Container(5010).ListItem.Season)' in episodes.find("animation").get('condition')
    idle = '!Container(5010).IsUpdating + !Container(5020).IsUpdating'
    launch = [p.get('value') for p in episodes.iter('param') if p.get('name') == 'when']
    folders = [c.get('condition') for c in episodes.findall('onclick') if 'ListItem.IsFolder' in c.get('condition')]
    assert len(launch) == 1 and len(folders) == 2 and all(c.endswith(idle) for c in launch + folders)
    for number in ('5030', '5040'):
        control = _control(root, number)
        stale = control.find('animation').get('condition')
        assert control.find('enable').text == '![%s]' % stale and '!Control.HasFocus(%s)' % number in stale
        assert 'raketa.infoposters),Window(Home).Property(raketa.pageposters)' in stale
    loads = [(o.get('condition'), o.text) for o in root.findall('onload')]
    assert [t.split('(')[0] for _c, t in loads] == ['ClearProperty', 'SetProperty']


def test_the_page_of_a_series_from_elsewhere_always_has_a_button():
    buttons = _control(_page(), '100')
    close = [c for c in buttons.findall('control') if c.get('id') == '24'][0]
    assert close.find('onclick').text == 'Dialog.Close(movieinformation)'
    assert close.find('pulseonselect').text == 'false' and close.find('label').text == '$LOCALIZE[31336]'
    for kind in ('tvshow', 'season'):
        assert 'String.IsEqual(ListItem.DBType,%s)' % kind in close.find('visible').text
    assert 'String.IsEmpty(ListItem.Property(raketa.q)) + [' in close.find('visible').text
