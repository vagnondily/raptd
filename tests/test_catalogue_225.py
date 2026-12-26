# -*- coding: utf-8 -*-
"""Catalogue (2.25) : profil Enfants, box pleine, noms des saisons, animés des listes, listes Trakt du compte."""
import errno
import os
import re
import sys
import threading
from urllib.parse import parse_qsl

import pytest

sys.path.insert(0, os.path.dirname(__file__))
import test_catalogues_224  # noqa: E402
from test_stall import _Session, _service  # noqa: E402

from raketa import (cardmenu, catalog, direct, discover, episodes, kodi, listing, lists, player,  # noqa: E402
                    problems, profiles, providers, router, store, suggest, sync, taste,
                    titlepage, vstream)

box = test_catalogues_224.box        # la même box d'essai (fixture)
REAL_READ = direct.read
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _params(path):
    return dict(parse_qsl(path.partition('?')[2]))


def _show(number, name, *genres):
    return {'id': number, 'name': name, 'genre_ids': list(genres), 'poster_path': '/a.jpg',
            'first_air_date': '2019-01-01'}


def _movie(number, title, *genres):
    return {'id': number, 'title': title, 'genre_ids': list(genres), 'poster_path': '/a.jpg',
            'release_date': '2019-01-01'}


SHOWS = [_show(1, 'The Kardashians', 10764), _show(2, 'Le Talk', 10767), _show(3, 'Sex Education', 35),
         _show(4, 'Big Mouth', 16, 35), _show(5, 'Bluey', 16, 10751), _show(6, 'Dahmer', 80, 18),
         _show(7, 'Paw Patrol', 16, 10762), _show(8, 'Le Feuilleton', 10766, 10751)]
MOVIES = [_movie(11, 'Le Roi lion', 16, 10751, 18), _movie(12, 'Ponyo', 16), _movie(13, 'Vaiana', 16, 10751)]


def _tmdb(url, headers=None):
    """TMDB : with_genres (« , » = et, « | » = ou) et without_genres (« , » ou « | » : aucun)."""
    asked = _params(url)

    def kept(title):
        genres = set(str(g) for g in title['genre_ids'])
        wanted = asked.get('with_genres', '')
        if genres & set(re.split(r'[|,]', asked.get('without_genres', ''))):
            return False
        if '|' in wanted:
            return bool(genres & set(wanted.split('|')))
        return not wanted or genres >= set(wanted.split(','))
    return {'results': [t for t in (SHOWS if '/tv' in url.partition('?')[0] else MOVIES) if kept(t)],
            'total_pages': 1}, {}


@pytest.fixture
def screen(box, monkeypatch):
    """Le vrai list_path avec un faux TMDB : ce qui arrive à l'écran, dans l'ordre."""
    shown = []
    monkeypatch.setattr(direct, 'kodi_config', lambda: direct.Config(api_key='K', get=_tmdb))
    monkeypatch.setattr(direct, 'read', REAL_READ)
    monkeypatch.setattr(kodi, 'user_path', lambda name: box.folder(name))
    monkeypatch.setattr(router, 'T', kodi.T)

    def put(handle, entries, more=False, **k):
        shown.extend(entries)
    monkeypatch.setattr(router, '_add', put)
    monkeypatch.setattr(router, '_end', lambda *a, **k: None)
    monkeypatch.setattr(sys.modules['xbmcgui'], 'ListItem', _Item, raising=False)
    monkeypatch.setattr(router, '_put', lambda *a, **k: None)
    monkeypatch.setattr(profiles, 'is_kids', lambda: True)

    def read(path, widget=True, **params):
        del shown[:]
        router.list_path(1, path, widget, dict(params, u=path))
        return [e['title'] for e in shown]
    read.shown = shown
    return read


class _Item(object):
    def __init__(self, label='', label2='', *more):
        self.label = label

    def __getattr__(self, name):
        return lambda *a, **k: None


# --- Profil Enfants : plateformes --------------------------------------------------------------------

def test_kids_platform_rows_hold_only_series_for_children(screen):
    rows = [_params(path)['u'] for _, path, _ in providers.rows_for('netflix')[1]]
    series = [screen(u) for u in rows if 'discover%2Ftv' in u]
    assert series and set(sum(series, [])) == {'Bluey', 'Paw Patrol'}
    assert series[0] == ['Bluey', 'Paw Patrol']            # la rangée « populaires » reste fournie
    assert all(series)                                     # et aucune rangée n'est demandée pour rester vide


def test_the_tmdb_question_itself_is_for_children():
    """Filtrer après coup viderait la rangée : la question posée à TMDB est déjà étroite."""
    asked = [_params('?' + term) for _, _, kind, _, term in providers.plan('netflix', 'FR', kids=True)
             if kind == 'show']
    assert asked
    for term in asked:
        assert set(re.split('[|,]', term['with_genres'])) & {'10762', '10751'}
        assert {'10763', '10764', '10766', '10767', '80', '18'} <= set(term['without_genres'].split(','))
    # Un profil ordinaire : rien ne change.
    assert not any('10762' in term for _, _, _, _, term in providers.plan('netflix', 'FR'))


def test_kids_films_already_limited_by_age_are_not_thinned(screen):
    everyone = ['Le Roi lion', 'Ponyo', 'Vaiana']
    assert screen(catalog.ROWS['kids_animation']) == everyone
    assert screen(vstream.changed(catalog.ROWS['kids_animation'], {'page': '2'})) == everyone
    films = [_params(path)['u'] for _, path, _ in providers.rows_for('netflix')[1] if 'discover%252Fmovie' in path]
    assert screen(films[0]) == everyone


def test_a_trakt_list_added_in_the_kids_profile_is_filtered_too(screen, monkeypatch):
    titles = [dict(catalog.convert(direct._show_item(direct.Config(api_key='K'), s), True)) for s in SHOWS]
    folder = {'kind': 'folder', 'label': 'Dossier', 'title': 'Dossier', 'path': 'x', 'art': {}}
    episode = {'kind': 'episode', 'label': 'É1', 'title': 'É1', 'path': 'x', 'art': {}}
    monkeypatch.setattr(listing, 'fetch_pages', lambda *a, **k: ([folder, episode] + [dict(t) for t in titles], [], ''))
    path = vstream.url(site='cTrakt', function='getTrakt', siteUrl='lists/1/items/show', sCat='2')
    # Les séries sont triées ; les épisodes et les dossiers (sans genre) restent.
    assert screen(path) == ['Dossier', 'É1', 'Bluey', 'Paw Patrol']
    assert screen(path, max='3') == ['Dossier', 'É1', 'Bluey']            # compté après le tri
    monkeypatch.setattr(profiles, 'is_kids', lambda: False)
    assert len(screen(path)) == 2 + len(SHOWS)


# --- Profil Enfants : recherche, suggestions, « Pour toi » ---------------------------------------------

def _entry(kind, title, *genres):
    return {'kind': kind, 'title': title, 'genre': list(genres)}


ADULT_CARTOONS = [_entry('show', 'South Park', 'Animation', 'Comédie'), _entry('show', 'Big Mouth', 'Animation', 'Comédie'),
                  _entry('movie', 'Sausage Party', 'Animation', 'Comédie'),
                  _entry('show', "L'Attaque des Titans", 'Animation', 'Action & Adventure')]
FOR_CHILDREN = [_entry('movie', 'Vaiana', 'Animation', 'Familial'), _entry('show', 'Bluey', 'Animation', 'Kids'),
                _entry('movie', 'Paddington', 'Comédie', 'Familial'), _entry('show', 'Mercredi 14 h', 'Kids')]


def test_an_adult_cartoon_is_not_for_children():
    assert profiles.kid_filter(ADULT_CARTOONS + FOR_CHILDREN) == FOR_CHILDREN
    # Les noms que donne TMDB en français (direct.GENRES) comptent aussi.
    for genre in (10764, 10766):
        assert not profiles.kid_friendly(_entry('show', 'x', 'Familial', direct.GENRES[genre]))


def test_a_cartoon_from_a_list_limited_by_age_stays():
    film, serie = _entry('movie', 'Ponyo', 'Animation', 'Fantastique'), _entry('show', 'Archer', 'Animation')
    assert profiles.kid_filter([film, serie], rated=True) == [film]
    assert profiles.kid_filter([film, serie]) == []
    assert profiles.kid_filter([_entry('movie', 'Perfect Blue', 'Animation', 'Thriller')], rated=True) == []


def test_kids_search_hides_adult_cartoons(box, monkeypatch):
    monkeypatch.setattr(profiles, 'is_kids', lambda: True)
    monkeypatch.setattr(listing, 'fetch', lambda *a, **k: ([dict(e, path='p%d' % i, tmdb=str(i), art={'poster': 'p'})
                                                            for i, e in enumerate(ADULT_CARTOONS + FOR_CHILDREN)],
                                                           [], ''))
    names = set(e['title'] for cat in ('movies', 'shows', 'anime') for e in discover.results('a', cat))
    assert names == set(e['title'] for e in FOR_CHILDREN)


def test_kids_rows_for_you_ask_for_children_only(monkeypatch):
    term = _params('?' + taste.discover_query({'p': 'anime'}, kids=True)[2])
    assert term['with_genres'] == '16,10762' and term['vote_count.gte'] == '5'
    comedy = _params('?' + taste.discover_query({'p': 'genre', 'k': 'show', 'g': 'comedy'}, kids=True)[2])
    assert comedy['with_genres'] == '35,10762' and '10764' in comedy['without_genres'].split(',')
    family = _params('?' + taste.discover_query({'p': 'genre', 'k': 'show', 'g': 'family'}, kids=True)[2])
    assert '10751' in family['with_genres'] and '10762' not in family['with_genres']
    # Profil ordinaire : les mêmes questions qu'avant.
    assert taste.discover_query({'p': 'anime'})[2] == (
        'with_original_language=ja&with_genres=16&sort_by=popularity.desc&vote_count.gte=50')
    assert '10762' not in taste.discover_query({'p': 'genre', 'k': 'show', 'g': 'comedy'})[2]


def test_kids_for_you_keeps_films_already_limited_by_age(box, monkeypatch):
    ponyo = _entry('movie', 'Ponyo', 'Animation', 'Fantastique')
    monkeypatch.setattr(profiles, 'is_kids', lambda: True)
    monkeypatch.setattr(taste, 'current_profile', lambda: {'seen': set()})
    monkeypatch.setattr(taste, '_fetch', lambda *a: [ponyo] + ADULT_CARTOONS[:2] + [FOR_CHILDREN[1]])
    assert [e['title'] for e in taste.entries({'p': 'genre', 'k': 'movie', 'g': 'animation'})] == ['Ponyo', 'Bluey']


# --- Box pleine --------------------------------------------------------------------------------------

@pytest.fixture
def full(box, monkeypatch):
    """full() : plus de place. .said : messages à l'écran ; .errors : « Raketa Flow error »."""
    def fill(code=errno.ENOSPC):
        def write(path, data):
            raise OSError(code, 'non')
        monkeypatch.setattr(store, '_write', write)
    fill.said, fill.errors, fill.home = [], [], box
    monkeypatch.setattr(kodi, 'user_path', lambda name: box.folder(name))
    monkeypatch.setattr(kodi, 'notify', lambda text, **k: fill.said.append(text))
    monkeypatch.setattr(problems, 'report', lambda *a: fill.errors.append(repr(sys.exc_info()[1])))
    return fill


def _told(full):
    return [text for text in full.said if text.startswith('T33537')]


def test_the_search_starts_on_a_full_box(full, monkeypatch):
    done = []
    monkeypatch.setattr(discover, 'search', done.append)
    router.run(['plugin://x/', '-1', '?a=search&q=Vaiana'])
    assert done == ['Vaiana'] and not full.said
    assert suggest._history_store().get('items') == ['Vaiana']
    full()
    router.run(['plugin://x/', '-1', '?a=search&q=Dune'])
    router.run(['plugin://x/', '-1', '?a=search&q=Alien'])
    assert done == ['Vaiana', 'Dune', 'Alien'] and full.errors == []
    assert len(_told(full)) == 1                           # dit une fois, clairement


def test_another_write_error_does_not_speak_of_space(full, monkeypatch):
    done = []
    monkeypatch.setattr(discover, 'search', done.append)
    full(errno.EACCES)
    router.run(['plugin://x/', '-1', '?a=search&q=Dune'])
    assert done == ['Dune'] and full.errors == [] and full.said == []


def test_continue_watching_is_whole_on_a_full_box(full, monkeypatch):
    resumes = store.ResumeStore(full.home.folder('resume.json'))
    for number, art in (('1', {'fanart': 'a.jpg'}), ('2', {})):
        resumes.update('movie:tmdb%s:2020' % number, kind='movie', title='Film', tmdb=number, position=600,
                       total=6000, play_url='plugin://x/?a=play&id=' + number, art=art)
    monkeypatch.setattr(player, 'resume_store', lambda: resumes)
    monkeypatch.setattr(player, 'publish_continue_flag', lambda b: None)
    monkeypatch.setattr(suggest, 'details_for', lambda kind, tmdb: {'art': {'poster': 'p.jpg'}})
    arts, ended = [], []
    monkeypatch.setattr(router, 'T', kodi.T)
    monkeypatch.setattr(router, '_listitem', lambda entry, *a, **k: arts.append(entry.get('art')) or _Item())
    monkeypatch.setattr(router, '_put', lambda *a: None)
    monkeypatch.setattr(router, '_end', lambda *a, **k: ended.append(a))
    full()
    router.run(['plugin://x/', '5', '?a=continue&w=1'])
    assert len(arts) == 2 and {'poster': 'p.jpg'} in [dict(a) for a in arts]       # l'image réparée sert
    assert len(ended) == 1 and full.errors == []


def test_the_idle_round_goes_on_when_a_row_cannot_leave_the_queue(full, monkeypatch):
    asked = []
    monkeypatch.setattr(listing, 'fetch', lambda *a, **k: asked.append(a) or ([], [], ''))
    listing.refresh_queue().set('w:x', {'path': catalog.ROWS['movies_popular'], 'time': 1})
    full()
    assert listing.refresh_one() is False
    assert asked == [] and full.said == []                 # rien relu pour rien, aucun message au repos


def test_a_video_that_started_is_resumed_on_a_full_box(full, monkeypatch):
    class Watcher(object):
        def play(self, path, item):
            pass
    calls = []
    monkeypatch.setattr(player, '_Watcher', Watcher)
    monkeypatch.setattr(player, '_listitem', lambda info, path, at=0, resolved=False: (path, at))
    monkeypatch.setattr(player, '_wait_for_start', lambda *a, **k: True)
    monkeypatch.setattr(player, '_offline', lambda: False)
    monkeypatch.setattr(player, '_still_mine', lambda: True)
    monkeypatch.setattr(player, 'set_progress', lambda *a, **k: 0)
    monkeypatch.setattr(player, 'sources', type('S', (), {'describe': staticmethod(lambda c: c['path'])}))
    monkeypatch.setattr(player, 'resume_store', lambda: store.ResumeStore(full.home.folder('resume.json')))
    monkeypatch.setattr(player, '_entry_fields', lambda info: {'title': 'T'})
    monkeypatch.setattr(player, 'note_pref', lambda *a: calls.append('pref'))
    monkeypatch.setattr(player, '_show_picture', lambda *a: calls.append('picture'))
    monkeypatch.setattr(player, '_seek_to', lambda at: calls.append(at))
    monkeypatch.setattr(player, 'T', lambda n: '%s %s %s' if n == 32302 else '%s' if n in (33321, 32922) else 'T')
    monkeypatch.setattr(player.hoststats, 'load', lambda: {})
    monkeypatch.setattr(player.hoststats, 'record', lambda *a: None)
    monkeypatch.setattr(player.relay, 'through', lambda *a, **k: '')
    monkeypatch.setattr(sync, 'note_link', lambda *a: calls.append('link'))
    monkeypatch.setattr(kodi, 'wait_free', lambda *a, **k: True)
    monkeypatch.setattr(player.xbmc, 'Player', lambda: type('P', (), {
        'isPlaying': lambda s: False, 'getTotalTime': lambda s: 5400})(), raising=False)
    player._LAUNCH.update({'id': '', 'held': 0.0})

    def play():
        del calls[:]
        done = player.play_candidates(None, [{'path': 'a', 'host': 'a'}], {'title': 'T', 'key': 'movie:tmdb1:2020'},
                                      resume_at=600)
        return done, list(calls)
    usual = play()
    assert usual[0] and {'pref', 'link', 600} <= set(usual[1])
    full()
    assert play() == usual
    assert len(_told(full)) == 1


def test_the_end_of_an_episode_is_handled_on_a_full_box(full, monkeypatch):
    svc = _service(monkeypatch, _Session(2995, 3000))
    del svc._save                                          # le vrai enregistrement de la position
    svc.monitor = type('M', (), {'abortRequested': staticmethod(lambda: True)})
    monkeypatch.setattr(player, 'resume_store', lambda: store.ResumeStore(full.home.folder('resume.json')))
    monkeypatch.setattr(player, 'bump_continue_row', lambda: None)
    screens = []
    svc._end_screen = screens.append
    svc.session.upcoming = None
    full()
    svc.ended(True)
    for _ in range(50):                                    # (l'écran de fin a son propre fil)
        if screens:
            break
        threading.Event().wait(0.02)
    assert screens and len(_told(full)) == 1               # l'écran de fin arrive, et la raison est dite


# --- Noms des saisons --------------------------------------------------------------------------------

def _seasons(monkeypatch, texts):
    def get(url, headers=None):
        return {'name': 'Dark', 'poster_path': '/p.jpg', 'genres': [{'id': 18}], 'seasons': [
            {'season_number': 0, 'episode_count': 12, 'name': 'Specials', 'air_date': '2017-01-01'},
            {'season_number': 1, 'episode_count': 10, 'name': 'Season 1', 'air_date': '2017-12-01'}]}, {}
    monkeypatch.setattr(direct, 'kodi_config', lambda: direct.Config(api_key='K', lang='en-US', get=get))
    monkeypatch.setattr(profiles, 'is_kids', lambda: False)
    monkeypatch.setattr(router, 'T', lambda n: texts.get(n, 'T%d' % n))


def test_seasons_have_their_name_in_the_language_of_kodi(screen, monkeypatch):
    _seasons(monkeypatch, {33320: 'Specials', 33536: 'Season %d'})
    path = episodes.seasons_path('70523', 'Dark')
    for _ in range(2):                                     # deuxième lecture : la liste gardée (en français)
        assert screen(path) == ['Season 1 (10)', 'Specials (12)']
        assert [router.card_label(e) for e in screen.shown] == ['Season 1 (10)', 'Specials (12)']    # ce qu'on voit
        folders = [_params(e['path']) for e in screen.shown]
        assert [f['n'] for f in folders] == ['Dark · Season 1 (10)', 'Dark · Specials (12)']
        assert [_params(f['u'])['sSeason'] for f in folders] == ['1', '0'] and folders[0]['a'] == 'browse'


def test_seasons_keep_their_name_until_kodi_knows_the_new_text(screen, monkeypatch):
    _seasons(monkeypatch, {33320: '', 33536: ''})
    assert screen(episodes.seasons_path('70523', 'Dark')) == ['Saison 1 (10)', 'Saison 0 (12)']
    assert _params(screen.shown[0]['path'])['n'] == 'Dark · Saison 1 (10)'


def test_seasons_in_french_are_unchanged(screen, monkeypatch):
    _seasons(monkeypatch, {33320: 'Épisodes spéciaux', 33536: 'Saison %d'})
    assert screen(episodes.seasons_path('70523', 'Dark')) == ['Saison 1 (10)', 'Épisodes spéciaux (12)']
    assert _params(screen.shown[0]['path'])['n'] == 'Dark · Saison 1 (10)'


# --- Un animé rangé dans une liste ----------------------------------------------------------------------

def _listed(box, monkeypatch, anime):
    monkeypatch.setattr(kodi, 'user_path', lambda name: box.folder(name))
    monkeypatch.setattr(kodi, 'notify', lambda *a, **k: None)
    monkeypatch.setattr(kodi, 'T', lambda n: {32420: '%d'}.get(n, '%s %s'))
    monkeypatch.setattr(player, 'T', kodi.T)
    monkeypatch.setattr(profiles, 'is_kids', lambda: False)
    monkeypatch.setattr(lists, '_focused_art', lambda: {'poster': 'p'})
    monkeypatch.setattr(player, 'resume_store', lambda: store.ResumeStore(box.folder('resume.json')))
    item = direct._show_item(direct.Config(api_key='K'), _show(37854, 'One Piece', 16, 10759))
    card = catalog.convert(item, True, anime)
    command = [entry for entry in cardmenu.title_entries(card) if entry[0] == cardmenu.LIST][0][1]
    return card, _params(command[len('RunPlugin('):-1])


@pytest.mark.parametrize('anime', [True, False])
def test_an_anime_of_a_list_is_played_like_from_its_page(box, monkeypatch, anime):
    card, params = _listed(box, monkeypatch, anime)
    page = titlepage.play_buttons(_params('?' + titlepage.page_query(card)), {})[0]['url']
    entry = lists.entry_from_params(params)
    lists.lists().add('Ma liste', entry)
    played = []
    monkeypatch.setattr(player, 'play_url', played.append)
    lists.play_all('Ma liste')
    lists.play_after(params)
    for url in (played[0], lists.lists().queue()[0]['url']):
        assert _params(url) == _params(page)
        work, info = player.work_from_params(_params(url))
        assert info['anime'] is anime and work.search_cats()[0] == ('3' if anime else '2')
    assert ('anime' in entry) is anime                     # une série ordinaire : la même entrée qu'avant


def test_a_list_saved_before_this_version_is_repaired(box, monkeypatch):
    _, params = _listed(box, monkeypatch, True)
    new = lists.entry_from_params(params)
    old = dict((k, v) for k, v in new.items() if k != 'anime')
    assert old['key'] == lists.play_key(old['url'])        # la clé ne change pas : marques, listes partagées
    assert _params(lists.playable_url(old, (1, 4, True))) == {
        'a': 'play', 'k': 'episode', 'id': '37854', 't': 'One Piece', 's': '1', 'e': '5', 'an': '1'}
    asked = []
    monkeypatch.setattr(lists, '_last_episode', lambda entry: (1, 4, True), raising=False)
    monkeypatch.setattr(episodes, 'next_for', lambda info, **k: asked.append(info) or {'url': 'suite'})
    resumes = player.resume_store()
    resumes.save_position('ep:37854:1:4', 1400, 1400, kind='episode', tmdb='37854', show='One Piece', season=1,
                          episode=4, title='É4', play_url='plugin://x/?a=play&k=episode&id=37854&s=1&e=4')
    assert lists.next_url(old) == 'suite' and asked[0]['anime'] is True


# --- Listes du compte Trakt ------------------------------------------------------------------------------

def test_account_lists_offer_films_and_series(box, monkeypatch):
    texts = {}
    for line in open(os.path.join(ROOT, 'tools', 'i18n', 'plugin.tsv'), encoding='utf-8'):
        number, _, rest = line.rstrip('\n').partition('\t')
        if number.isdigit():
            texts[int(number)] = rest.split('\t')
    tiles = []
    xbmcplugin = sys.modules['xbmcplugin']
    monkeypatch.setattr(sys.modules['xbmcgui'], 'ListItem', _Item, raising=False)
    monkeypatch.setattr(xbmcplugin, 'addDirectoryItem', lambda h, url, item, folder=False: tiles.append(
        (item.label, _params(url), folder)), raising=False)
    for name in ('setContent', 'endOfDirectory'):
        monkeypatch.setattr(xbmcplugin, name, lambda *a, **k: None, raising=False)
    monkeypatch.setattr(providers, 'trakt_lists', lambda: [])
    monkeypatch.setattr(providers, '_account_linked', lambda: True)
    monkeypatch.setattr(profiles, 'is_kids', lambda: False)

    def account(text):
        del tiles[:]
        monkeypatch.setattr(kodi, 'T', text)
        providers.trakt_row(1, True)
        return [(label, _params(query['u'])['siteUrl'], _params(query['u'])['sCat'])
                for label, query, folder in tiles if folder and query.get('a') == 'browse']
    for lang in (0, 1):
        found = account(lambda n: texts[n][lang])
        assert [(site, cat) for _, site, cat in found] == [
            ('users/me/lists', '1'), ('users/me/lists', '2'), ('users/likes/lists', '1'), ('users/likes/lists', '2')]
        assert len(set(label for label, _, _ in found)) == 4      # quatre noms différents
        words = ('movies', 'series') if lang == 0 else ('films', 'séries')
        assert [words[int(cat) - 1] in label for label, _, cat in found] == [True] * 4
    # Juste après la mise à jour, Kodi ne connaît pas encore les nouveaux noms : jamais de tuile sans nom.
    assert all(label for label, _, _ in account(lambda n: texts[n][1] if n not in (33526, 33527, 33528, 33529) else ''))
    monkeypatch.setattr(profiles, 'is_kids', lambda: True)
    assert account(lambda n: texts[n][1]) == []
