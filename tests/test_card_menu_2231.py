# -*- coding: utf-8 -*-
"""2.23.1 : menu d'une carte (appui long) : le titre, quelques choix rangés par groupes, rien en double."""
import importlib.util
import os
import re
import sys
import time

import pytest

sys.path.insert(0, os.path.dirname(__file__))
import test_sound_and_startup  # noqa: E402,F401  (modules de Kodi factices)
del test_sound_and_startup

from raketa import cardmenu as cm, kodi, marks, player, profiles, router, store, titlepage  # noqa: E402

ROOT = os.path.join(os.path.dirname(__file__), '..')
SKIN = os.path.join(ROOT, 'skin.raketaflow')

MOVIE = {'kind': 'movie', 'tmdb': '1101', 'title': 'Nuit blanche', 'year': '2024',
         'path': 'plugin://plugin.video.raketaflow/?a=play&k=movie&id=1101&t=Nuit+blanche&y=2024'}
SHOW = {'kind': 'show', 'tmdb': '2000', 'title': 'Orbite Noire', 'path': 'plugin://plugin.video.raketaflow/?a=browse'}
EPISODE = {'kind': 'episode', 'tmdb': '2000', 'title': 'Le retour', 'tvshowtitle': 'Orbite Noire', 'season': 1,
           'episode': 6, 'path': 'plugin://plugin.video.raketaflow/?a=play&k=episode&id=2000&t=Orbite+Noire&s=1&e=6'}


@pytest.fixture(autouse=True)
def french(monkeypatch):
    monkeypatch.setattr(kodi, 'T', lambda n: 'S%d · É%d' if n == 33242 else '<%d>' % n)
    monkeypatch.setattr(kodi, 'setting_bool', lambda key, default=False: default)
    monkeypatch.setattr(profiles, 'is_kids', lambda: False)


def _names(entries):
    return [e[0] for e in cm.ordered(entries)]


def test_a_movie_poster_says_what_to_watch_then_keep_then_tidy():
    entries = cm.title_entries(MOVIE)
    assert _names(entries) == [cm.PLAY, cm.SOURCE, cm.QUEUE, cm.LIST, cm.DOWNLOAD, cm.SEEN]
    actions = dict(entries)
    assert 'a=choose' in actions[cm.SOURCE] and 'a=seen' in actions[cm.SEEN] and actions[cm.SEEN].endswith('&v=1)')
    assert _names(cm.title_entries(MOVIE, seen=True))[-1] == cm.UNSEEN
    # « Continuer » (un clic lance la lecture) : la page à la place de « Lire », sans « À suivre ».
    assert _names(cm.title_entries(MOVIE, page=False, queue=False)) == [cm.PAGE, cm.SOURCE, cm.LIST, cm.DOWNLOAD, cm.SEEN]


def test_a_show_and_an_episode():
    assert _names(cm.title_entries(SHOW)) == [cm.QUEUE, cm.LIST]              # un clic ouvre déjà sa page
    assert _names(cm.title_entries(SHOW, page=False)) == [cm.SEASONS, cm.QUEUE, cm.LIST]
    entries = cm.title_entries(EPISODE)
    assert _names(entries) == [cm.SEASONS, cm.SOURCE, cm.QUEUE, cm.LIST, cm.DOWNLOAD, cm.SEEN]
    assert 'a=page' in dict(entries)[cm.SEASONS] and 'k=show' in dict(entries)[cm.SEASONS]
    # Titre gardé dans une liste : ni « À suivre » ni « Ajouter à une liste ».
    assert _names(cm.title_entries(EPISODE, saving=False)) == [cm.SEASONS, cm.SOURCE, cm.DOWNLOAD, cm.SEEN]
    # Sur la page de la série, elle est déjà ouverte.
    assert _names(cm.title_entries(EPISODE, on_page=True))[0] == cm.SOURCE
    # Un animé le reste quand on ouvre sa page d'ici (intro, « Mes séries » des Animés).
    anime = dict(EPISODE, path=EPISODE['path'] + '&an=1')
    assert 'an=1' in dict(cm.title_entries(anime))[cm.SEASONS] and 'an=1' not in dict(entries)[cm.SEASONS]


def test_an_episode_kept_without_its_show_still_offers_the_page():
    kept = dict(EPISODE, tvshowtitle=None, season=None, episode=None, title='Orbite Noire S01E06')
    entries = dict(cm.title_entries(kept))
    assert 't=Orbite+Noire)' in entries[cm.SEASONS] and 'S01E06' in entries[cm.QUEUE]
    assert cm.heading(kept) == ('Orbite Noire', 'S1 · É6')


def test_an_episode_not_out_yet_has_nothing_to_search():
    coming = dict(EPISODE, aired='2099-01-01')
    assert _names(cm.title_entries(coming)) == [cm.SEASONS, cm.QUEUE, cm.LIST]


def test_kids_only_get_the_page_and_the_queue(monkeypatch):
    monkeypatch.setattr(profiles, 'is_kids', lambda: True)
    assert _names(cm.title_entries(MOVIE)) == [cm.PLAY, cm.QUEUE]
    assert _names(cm.title_entries(EPISODE)) == [cm.SEASONS, cm.QUEUE]


def test_no_menu_for_a_channel_or_a_folder():
    assert cm.title_entries({'kind': 'channel', 'label': 'TVM', 'path': 'x'}) == []
    assert cm.title_entries({'kind': 'folder', 'title': 'Genres', 'path': 'x'}) == []
    assert cm.rows('Genres', '', [], kodi.T) == []


def test_the_heading_of_the_menu():
    assert cm.heading(MOVIE) == ('Nuit blanche', '2024') and cm.heading(SHOW) == ('Orbite Noire', '')
    assert cm.heading(EPISODE) == ('Orbite Noire', 'S1 · É6 · Le retour')
    assert cm.heading(dict(EPISODE, title='Orbite Noire S01E06')) == ('Orbite Noire', 'S1 · É6')


def test_the_skin_gets_a_plan_then_the_title_then_the_choices():
    entries = [(cm.OFF_ROW, 'off')] + cm.title_entries(MOVIE) + [(cm.OFF_ROW, 'off'), (cm.PAGE, '')]
    rows = cm.rows('Nuit blanche', '', entries, kodi.T)
    assert rows[0][0] == ('raketa_card 0.play; 1.source; 2.mylist; -2; 3.add; 4.download; 5.check; -5; 6.delete;')
    assert rows[1:3] == [('Nuit blanche', cm.NOTHING), (' ', cm.NOTHING)]
    assert [r[0] for r in rows[3:]] == ['<%d>' % n for n in (cm.PLAY, cm.SOURCE, cm.QUEUE, cm.LIST, cm.DOWNLOAD,
                                                             cm.SEEN, cm.OFF_ROW)]
    # Un autre skin ne sait pas lire le plan : il ne reçoit que les choix.
    assert cm.rows('Nuit blanche', '', entries, kodi.T, ours=False) == rows[3:]


def test_several_trakt_profiles_and_a_very_long_menu(monkeypatch):
    entries = [(cm.OFF_USER, 'RunPlugin(%d)' % n, 'moi%d' % n) for n in range(3)]
    rows = cm.rows('Trakt', '', entries, lambda n: 'Ne plus suivre %s')
    assert [r[0] for r in rows[3:]] == ['Ne plus suivre moi0', 'Ne plus suivre moi1', 'Ne plus suivre moi2']
    many = [(cm.OFF_USER, 'RunPlugin(%d)' % n, 'moi%d' % n) for n in range(cm.MAX + 1)]
    assert len(cm.rows('Trakt', '', many, lambda n: '%s')) == cm.MAX + 1      # menu simple de Kodi


def _skin(name):
    with open(os.path.join(SKIN, '1080i', name), encoding='utf-8') as handle:
        return handle.read()


def test_the_skin_file_matches_the_table():
    spec = importlib.util.spec_from_file_location('gen_cardmenu', os.path.join(ROOT, 'tools', 'gen_cardmenu.py'))
    gen = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gen)
    assert _skin('Includes_CardMenu.xml') == gen.build(), 'relancer tools/gen_cardmenu.py'
    for _text, icon, group in cm.TABLE:
        assert os.path.exists(os.path.join(SKIN, 'media', 'icons', icon + '.png')), icon
        assert group in (1, 2, 3)
    assert [row[2] for row in cm.TABLE] == sorted(row[2] for row in cm.TABLE)
    with open(os.path.join(ROOT, 'tools', 'i18n', 'plugin.tsv'), encoding='utf-8') as handle:
        known = set(line.split('\t')[0] for line in handle)
    assert all(str(row[0]) in known for row in cm.TABLE)


def test_the_menu_window_keeps_working_for_everything_else():
    text = _skin('DialogContextMenu.xml')
    assert 'id="996"' in text and 'id="1000"' in text and '<defaultcontrol>996</defaultcontrol>' in text
    assert '<onload condition="$EXP[RaketaCard]">SetFocus(9701)</onload>' in text
    row = re.search(r'<include name="CardMenuRow">.*?</include>\s*<include name="CardMenuLine">', _skin('Includes.xml'), re.S)
    assert 'SendClick(10106,$PARAM[button])' in row.group(0) and '<textwidth>490</textwidth>' in row.group(0)
    # Pointeur : tout l'écran répond, sinon la télécommande ne répond plus après un passage dans le vide.
    beside = re.search(r'<control type="button" id="9790">.*?</control>', text, re.S).group(0)
    assert '<width>1920</width><height>1080</height>' in beside
    for way in ('up', 'down', 'left', 'right'):
        assert ('<on{0} condition="$EXP[RaketaCard]">9701</on{0}><on{0} condition="$EXP[RaketaChannelMenu]">9800</on{0}>'
                '<on{0}>996</on{0}>'.format(way)) in beside


# --- Marquer comme vu / pas vu --------------------------------------------------------------------

@pytest.fixture
def resume(tmp_path, monkeypatch):
    kept = store.ResumeStore(str(tmp_path / 'resume.json'))
    monkeypatch.setattr(player, 'resume_store', lambda: kept)
    monkeypatch.setattr(player, 'T', lambda n: '%s %s')
    monkeypatch.setattr(player, 'bump_continue_row', lambda *a, **k: True)
    kept.told = []
    monkeypatch.setattr(kodi, 'notify', lambda text, heading='', ms=0, icon=None: kept.told.append((heading, text)))
    return kept


def _params(season, episode, v):
    return {'k': 'episode', 'id': '2000', 't': 'Orbite Noire', 's': str(season), 'e': str(episode), 'v': v}


def _mark(resume, **entry):
    return marks.lookup(marks.build(resume.all().values()), dict({'kind': 'episode', 'tmdb': '2000'}, **entry))


def test_mark_as_watched_and_back(resume):
    cm.mark_seen(_params(1, 1, '1'))
    assert resume.told == [('Orbite Noire S01E01', '<%d>' % cm.MARKED_SEEN)]          # dit tout de suite
    assert _mark(resume, season=1, episode=1)['state'] == marks.WATCHED
    assert [e['episode'] for e in resume.shows()] == [1] and resume.in_progress() == []
    resume.update('ep:tmdb2000:1:1', last_source='plugin://lien')
    cm.mark_seen(_params(1, 1, '0'))
    assert not _mark(resume, season=1, episode=1) and resume.shows() == [] and resume.in_progress() == []
    assert not marks.build(resume.all().values())                               # l'affiche de la série non plus
    assert titlepage.show_progress('2000', resume.all()) is None
    assert resume.get('ep:tmdb2000:1:1')['last_source'] == 'plugin://lien'      # le bon lien reste
    cm.mark_seen(_params(4, 4, '0'))                                            # jamais lancé : rien
    assert resume.get('ep:tmdb2000:4:4') is None


def test_marking_an_older_episode_does_not_move_the_series_back(resume):
    for episode in (4, 5):
        cm.mark_seen(_params(2, episode, '1'))
    cm.mark_seen(_params(1, 1, '1'))
    state = titlepage.show_progress('2000', resume.all())
    assert (state['season'], state['episode']) == (2, 5)
    cm.mark_seen(_params(2, 6, '1'))
    assert titlepage.show_progress('2000', resume.all())['episode'] == 6


def test_a_movie_marked_as_watched_leaves_continue(resume):
    params = {'k': 'movie', 'id': '1101', 't': 'Nuit blanche', 'y': '2024', 'v': '1'}
    key = player.work_from_params(params)[1]['key']
    resume.update(key, kind='movie', tmdb='1101', title='Nuit blanche', position=900, total=6000)
    assert [e['key'] for e in resume.in_progress()] == [key]
    cm.mark_seen(params)
    assert resume.in_progress() == [] and resume.resume_point(key) == 0
    assert titlepage.movie_progress('1101', resume.all())['watched']
    cm.mark_seen(dict(params, v='0'))
    assert titlepage.movie_progress('1101', resume.all()) is None


def test_the_list_items_carry_the_menu(resume, monkeypatch):
    class Item(object):
        def __init__(self, label='', *a):
            self.menus = []

        def addContextMenuItems(self, items, *a):
            self.menus.append(items)

        def __getattr__(self, name):
            return lambda *a, **k: None
    monkeypatch.setattr(router.xbmcgui, 'ListItem', Item, raising=False)
    monkeypatch.setattr(router, 'T', lambda n: '%d' if n == 32340 else kodi.T(n))
    monkeypatch.setattr(router, '_opens_page', lambda: True)
    monkeypatch.setattr(kodi, 'set_info', lambda *a, **k: None)
    monkeypatch.setitem(cm._STATE, 'ours', True)
    item = router._listitem(MOVIE, mark={'state': 'watched'})
    assert len(item.menus) == 1                         # un seul envoi : Kodi garde les restes du précédent
    assert item.menus[0][0][0].startswith(cm.PLAN) and item.menus[0][-1][0] == '<%d>' % cm.UNSEEN
    item = router._listitem(dict(MOVIE, key='k'), resume=(10, 100), page=False)
    assert [r[0] for r in item.menus[0][3:]] == ['<%d>' % n for n in (cm.PAGE, cm.SOURCE, cm.LIST, cm.DOWNLOAD,
                                                                      cm.SEEN, cm.OFF_ROW)]
    item = router._listitem(dict(MOVIE, list_key='k'), list_name='Soirée')
    assert [r[0] for r in item.menus[0][-2:]] == ['<%d>' % cm.TOP, '<%d>' % cm.OFF_LIST]
    assert router._listitem({'kind': 'channel', 'label': 'TVM', 'path': 'x'}).menus == []


def test_a_channel_has_its_own_short_menu():
    path = 'plugin://plugin.video.raketaflow/?a=tv&id=3&n=TVM'
    entries = cm.channel_entries('TVM', path, 'http://logo', False)
    assert _names(entries) == [cm.PLAY, cm.TV_ON]
    assert 'a=tv_fav' in dict(entries)[cm.TV_ON] and 'n=TVM' in dict(entries)[cm.TV_ON]
    # Chaîne lue directement dans la liste (TV pas encore prête) : son adresse n'est pas une commande.
    assert _names(cm.channel_entries('TVM', 'http://flux', '', True)) == [cm.TV_OFF]
    with open(os.path.join(ROOT, 'plugin.video.raketaflow', 'addon.xml'), encoding='utf-8') as handle:
        assert 'String.IsEmpty(ListItem.Property(%s))' % cm.OURS in handle.read()     # pas deux fois la même entrée


def test_the_open_page_reads_its_lists_again(monkeypatch):
    home, done = {}, []
    monkeypatch.setattr(kodi, 'HOME', type('Home', (), {'setProperty': lambda self, k, v: home.update({k: v}),
                                                        'getProperty': lambda self, k: home.get(k, ''),
                                                        'clearProperty': lambda self, k: home.pop(k, None)})())
    monkeypatch.setattr(cm, 'mark_seen', lambda params: done.append(params['e'] if 'e' in params else 'film'))
    monkeypatch.setattr(router.xbmc, 'executebuiltin', lambda *a: None, raising=False)
    monkeypatch.setattr(router.xbmc, 'getCondVisibility', lambda c: 'movieinformation' in c, raising=False)
    base = 'plugin://plugin.video.raketaflow/'
    router.run([base, '-1', '?a=seen&k=episode&id=2000&t=Orbite+Noire&s=1&e=2&v=1'])
    assert done == ['2'] and home.pop('raketa.infomarks') and 'raketa.infoposters' not in home
    router.run([base, '-1', '?a=seen&k=movie&id=1101&t=Nuit+blanche&v=1'])
    assert done == ['2', 'film'] and home.pop('raketa.infoposters') and home.pop('raketa.infomarks')
    # Marqué depuis l'accueil : la page, fermée, garde ses listes en mémoire ; elle devra les relire.
    monkeypatch.setattr(router.xbmc, 'getCondVisibility', lambda c: False, raising=False)
    router.run([base, '-1', '?a=seen&k=movie&id=1101&t=Nuit+blanche&v=1'])
    assert home.get('raketa.infoposters') and home.get('raketa.infomarks')
    page = _skin('DialogVideoInfo.xml')
    assert 'a=info_play&amp;$INFO[ListItem.Property(raketa.q)]$INFO[Window(Home).Property(raketa.infomarks)' in page
    assert page.count('Property(raketa.infoposters),&amp;mr=,]') == 2
    assert 'ClearProperty(raketa.infomarks' not in page and 'ClearProperty(raketa.infoposters' not in page


@pytest.mark.parametrize('skin,file,ours', [('skin.raketaflow', True, True), ('skin.raketaflow', False, False),
                                            ('skin.estuary', True, False)])
def test_the_plan_is_only_sent_to_a_skin_that_reads_it(monkeypatch, skin, file, ours):
    monkeypatch.setattr(cm, '_STATE', {})
    monkeypatch.setattr(sys.modules['xbmc'], 'getSkinDir', lambda: skin, raising=False)
    monkeypatch.setattr(sys.modules['xbmcvfs'], 'exists', lambda path: file and path == cm.SKIN_FILE, raising=False)
    sent, props = [], {}
    item = type('Item', (), {'addContextMenuItems': lambda self, rows: sent.extend(rows),
                             'setProperty': lambda self, k, v: props.update({k: v})})()
    cm.put(item, 'Nuit blanche', '2024', cm.title_entries(MOVIE))
    assert sent[0][0].startswith(cm.PLAN) == ours and sent[-1][0] == '<%d>' % cm.SEEN
    assert ('hide_add_remove_favourite' in props) == ours


def test_a_download_says_what_can_be_done_with_it(monkeypatch, tmp_path):
    from raketa import downloads
    assert downloads.actions({'state': downloads.DONE}) == [(cm.PLAY, 'play'), (cm.ERASE, 'remove')]
    assert downloads.actions({'state': downloads.RUNNING})[0] == (cm.PAUSE, 'pause')
    assert downloads.actions({'state': downloads.PAUSED})[0] == (cm.RESUME, 'resume')
    assert downloads.actions({'state': downloads.FAILED})[0] == (cm.RETRY, 'retry')
    # Un clic sur un téléchargement en cours ouvre le même menu, avec le titre.
    shown, answer, done = [], [None], []
    dialog = type('Dialog', (), {'contextmenu': lambda self, labels: shown.append(labels) or answer[0]})
    monkeypatch.setattr(sys.modules['xbmcgui'], 'Dialog', dialog, raising=False)
    monkeypatch.setitem(cm._STATE, 'ours', True)
    entry = {'key': 'k', 'title': 'Nuit blanche', 'state': downloads.RUNNING}
    monkeypatch.setattr(downloads, 'store', lambda: type('S', (), {'get': lambda self, k: entry})())
    monkeypatch.setattr(downloads, 'state_label', lambda e: '12 %')
    monkeypatch.setattr(downloads, 'toggle_pause', lambda k: done.append('pause'))
    monkeypatch.setattr(downloads, 'remove', lambda k: done.append('remove'))
    monkeypatch.setattr(kodi, 'log', lambda *a, **k: None)
    for answer[0] in (None, -1, 1):                      # rien choisi (ou une ligne cachée) : rien
        downloads.manage('k')
    assert done == [] and shown[0][:3] == ['raketa_card 0.pause; 1.delete; -1;', 'Nuit blanche', '12 %']
    for answer[0] in (3, 4):
        downloads.manage('k')
    monkeypatch.setitem(cm._STATE, 'ours', False)        # autre skin : deux lignes, sans plan
    answer[0] = 1
    downloads.manage('k')
    assert done == ['pause', 'remove', 'remove'] and shown[-1] == ['<%d>' % cm.PAUSE, '<%d>' % cm.ERASE]
    downloads.manage('k', 'pause')                       # depuis le menu de la carte : sans rien demander
    assert done[-1] == 'pause' and len(shown) == 6


def test_not_seen_reaches_the_same_film_noted_with_another_year(tmp_path):
    resume = store.ResumeStore(str(tmp_path / 'r.json'))
    for year in (2020, 2021):
        resume.mark_seen(store.work_key('movie', 'Nuit blanche', year, 1101), kind='movie', tmdb='1101', year=year)
    resume.mark_seen(store.work_key('movie', 'Autre', 2020, 11010), kind='movie', tmdb='11010')
    resume.forget_watching(store.work_key('movie', 'Nuit blanche', 2020, 1101))
    left = dict((k, e.get('watched')) for k, e in resume._all().items())
    assert left == {'movie:tmdb1101:2020': None, 'movie:tmdb1101:2021': None, 'movie:tmdb11010:2020': True}


# --- Défauts trouvés à la relecture ---------------------------------------------------------------

def _seed(resume, *episodes):
    """(saison, épisode, il y a combien de jours, vu, position)"""
    now = int(time.time())
    data = resume._all()
    for season, episode, days, watched, position in episodes:
        key = store.work_key('episode', 'Orbite Noire', None, 2000, season, episode)
        data[key] = {'key': key, 'kind': 'episode', 'tmdb': '2000', 'show': 'Orbite Noire', 'season': season,
                     'episode': episode, 'show_key': 'movie:tmdb2000:', 'play_url': 'plugin://x', 'watched': watched,
                     'position': position, 'total': 2400, 'updated': now - int(days * 86400)}
    store._write(resume.path, data)


@pytest.mark.parametrize('others', [
    ((1, 5, 7, False, 90), (1, 1, 3, True, 0), (1, 2, 2, True, 0), (1, 3, 1, False, 900)),        # É5 ouvert par erreur
    tuple((1, n, 300, True, 0) for n in range(3, 11)) + ((1, 1, 2, True, 0), (1, 2, 1, True, 0)),  # revue du début
])
def test_marking_where_you_are_moves_the_series_on(resume, others):
    _seed(resume, *others)
    cm.mark_seen(_params(1, 3, '1'))
    state = titlepage.show_progress('2000', resume.all())
    assert (state['episode'], state['watched']) == (3, True)            # la suite : É4
    assert resume.in_progress() == []                                   # et pas le vieil É5 à la place


def test_catching_up_keeps_the_episode_in_progress(resume):
    _seed(resume, (1, 5, 0, False, 900), (0, 1, 0.5, True, 0))
    for episode in (1, 2):
        cm.mark_seen(_params(1, episode, '1'))
    assert [e['episode'] for e in resume.in_progress()] == [5]
    cm.mark_seen(_params(1, 5, '1'))
    assert resume.in_progress() == []


def test_a_special_watched_last_hides_nothing(resume):
    _seed(resume, (2, 5, 2, False, 900), (0, 1, 1, True, 0))
    assert [e['episode'] for e in resume.in_progress()] == [5]
    cm.mark_seen(_params(1, 1, '1'))
    assert titlepage.show_progress('2000', resume.all())['season'] == 2


def test_taken_off_continue_but_not_forgotten(resume):
    _seed(resume, (1, 3, 5, False, 900), (1, 5, 1, False, 700))
    key = 'ep:tmdb2000:1:5'
    resume.take_off(key)
    assert resume.in_progress() == [] and resume.resume_point(key) == 700      # ni É3 à sa place
    assert titlepage.show_progress('2000', resume.all())['episode'] == 5
    resume.update(key, touch=False, instant=5)                                  # travail de fond : pas relancé
    assert resume.in_progress() == []
    resume.save_position(key, 1200, 2400)                                       # relancé : il revient
    assert [e['key'] for e in resume.in_progress()] == [key]
    # Même quand il a été lu avec une box en avance de quelques jours.
    data = resume._all()
    data[key]['updated'] += 5 * 86400
    store._write(resume.path, data)
    resume.take_off(key)
    assert resume.in_progress() == []


@pytest.mark.parametrize('episodes,shown', [
    ([(1, 1, 0, True, 0), (1, 2, 9, True, 0), (1, 3, 8, True, 0), (1, 4, 7, True, 0), (1, 5, 1, False, 900)], 5),
    ([(1, 5, 0, True, 0), (1, 6, 1, False, 900)], 6),
    ([(1, 10, 0, True, 0), (2, 1, 1, False, 900)], 1),        # saison suivante
    ([(1, 2, 0, True, 0), (1, 5, 1, False, 900)], None),      # É5 ouvert par erreur : É3 et É4 pas vus
    ([(1, 5, 0, True, 0), (1, 3, 1, False, 900)], None),      # vieil épisode d'avant
])
def test_watching_an_old_episode_again_keeps_the_one_in_progress(resume, episodes, shown):
    _seed(resume, *episodes)
    assert [e['episode'] for e in resume.in_progress()] == ([shown] if shown else [])


@pytest.mark.parametrize('first', ['', '2010'])
def test_a_film_started_under_another_year_leaves_continue(resume, first):
    old = 'movie:tmdb1101:' + first
    resume.update(old, kind='movie', tmdb='1101', title='Nuit blanche', position=900, total=6000, play_url='plugin://x')
    resume.update('movie:tmdb11010:2010', kind='movie', tmdb='11010', title='Autre', position=900, total=6000)
    cm.mark_seen({'k': 'movie', 'id': '1101', 't': 'Nuit blanche', 'y': '2024', 'v': '1'})
    assert [e['tmdb'] for e in resume.in_progress()] == ['11010']
    assert marks.build(resume.all().values())[('movie', '1101')]['state'] == marks.WATCHED


def test_not_seen_stays_not_seen_when_its_link_is_checked(resume):
    _seed(resume, (1, 7, 1, False, 900), (1, 3, 9, True, 0))
    resume.update('ep:tmdb2000:1:3', touch=False, last_source='plugin://lien')
    cm.mark_seen(_params(1, 3, '0'))
    resume.update('ep:tmdb2000:1:3', touch=False, instant=5)                    # lecture instantanée préparée
    assert titlepage.show_progress('2000', resume.all())['episode'] == 7


def test_a_menu_left_open_never_undoes_a_finished_download(monkeypatch, tmp_path):
    from raketa import downloads
    entry = {'key': 'k', 'title': 'Nuit blanche', 'state': downloads.DONE, 'play_url': 'plugin://x'}
    kept = type('S', (), {'get': lambda self, k: entry, 'update': lambda self, k, **f: entry.update(f)})()
    asked, removed = [], []
    monkeypatch.setattr(downloads, 'store', lambda: kept)
    monkeypatch.setattr(downloads, 'state_label', lambda e: '')
    monkeypatch.setattr(downloads, 'remove', removed.append)
    monkeypatch.setattr(kodi, 'log', lambda *a, **k: None)
    monkeypatch.setattr(cm, 'ask', lambda title, sub, entries: asked.append(entries) or None)
    downloads.manage('k', 'pause')                      # « Mettre en pause » lu avant la fin
    assert entry['state'] == downloads.DONE and asked == [downloads.actions(entry)]
    downloads.toggle_pause('k')
    assert entry['state'] == downloads.DONE and removed == []


def test_a_channel_found_by_the_search_has_the_channel_menu(monkeypatch):
    from raketa import ctxmenu, discover, tvfav
    items = []
    monkeypatch.setattr(discover, 'results', lambda query, cat: [
        {'kind': 'channel', 'label': u'\u2605 TVM', 'title': 'TVM', 'art': {'thumb': 'http://logo'},
         'path': 'plugin://plugin.video.raketaflow/?a=tv&id=3&n=TVM'}])
    monkeypatch.setattr(tvfav, 'favourites', lambda: type('F', (), {'has': lambda self, name: name == 'TVM'})())
    monkeypatch.setattr(router, '_listitem', lambda entry, **k: type('Item', (), dict(
        props={}, setProperty=lambda self, k, v: self.props.update({k: v})))())
    monkeypatch.setattr(router, '_add_item', lambda handle, entry, item, pages: items.append(item))
    monkeypatch.setattr(router, '_end', lambda *a, **k: None)
    menus = []
    monkeypatch.setattr(cm, 'put', lambda item, title, sub, entries: menus.append((title, _names(entries))))
    router.list_found(1, 'tv', 'tvm', True)
    assert menus == [('TVM', [cm.PLAY, cm.TV_OFF])]
    assert items[0].props == {tvfav.NAME_PROPERTY: 'TVM', ctxmenu.HIDE_PROPERTY: 'true'}     # sur tous les skins
    # Favori changé : les chaînes d'une recherche se relisent aussi.
    paths = {'raketa.r1.path': 'plugin://plugin.video.raketaflow/?a=found&c=tv&q=tvm&w=1',
             'raketa.r2.path': 'plugin://plugin.video.raketaflow/?a=found&c=movies&q=tvm&w=1'}
    home = type('Home', (), {'getProperty': lambda self, k: paths.get(k, ''),
                             'setProperty': lambda self, k, v: paths.update({k: v})})()
    monkeypatch.setattr(sys.modules['xbmcgui'], 'Window', lambda n: home, raising=False)
    tvfav._reload_home_row()
    assert '&v=' in paths['raketa.r1.path'] and '&v=' not in paths['raketa.r2.path']


def test_the_loading_screen_is_not_hidden_by_the_page(monkeypatch):
    done = []
    monkeypatch.setattr(player, '_still_mine', lambda: True)
    monkeypatch.setattr(player, 'own_skin', lambda: True)
    monkeypatch.setattr(player.xbmc, 'getCondVisibility', lambda c: c == 'Window.IsActive(movieinformation)', raising=False)
    monkeypatch.setattr(player.xbmc, 'executebuiltin', done.append, raising=False)
    monkeypatch.setattr(player, 'criteria_text', lambda: '')
    monkeypatch.setattr(player, 'loading_beat', lambda: None)
    monkeypatch.setattr(player.netspeed, 'loading_values', dict)
    monkeypatch.setattr(kodi, 'HOME', type('Home', (), {'setProperty': lambda *a: None, 'clearProperty': lambda *a: None,
                                                        'getProperty': lambda *a: ''})())
    monkeypatch.setitem(player._LAUNCH, 'id', '')                 # le service relance une vidéo coupée
    player.set_loading({'title': 'Nuit blanche'})
    assert done == []                                             # la page que l'on lit reste
    monkeypatch.setitem(player._LAUNCH, 'id', '12.5')             # titre lancé par l'utilisateur
    player.set_loading({'title': 'Nuit blanche'})
    assert done == ['Dialog.Close(movieinformation,true)']


def test_direct_play_setting_refreshes_the_menus():
    text = _skin('SkinSettings.xml')
    at = text.index('<onclick>Skin.ToggleSetting(raketa_click_play)</onclick>')
    assert 'SetProperty(raketa.marks,$INFO[System.Time(hh:mm:ss)],home)' in text[at:at + 400]


def test_the_open_downloads_list_is_only_read_again_when_something_changed(monkeypatch):
    """Rechargée à chaque tour (10 s), même pendant que Kodi attendait : deux attentes le font quitter."""
    from raketa import downloads
    state = {'round': 0}
    changed, refreshed = [False, True, False, False, False, False], []
    xbmc = sys.modules['xbmc']
    monkeypatch.setattr(kodi, 'wait_free', lambda limit=60: state['round'] >= 3)       # Kodi attend jusque-là
    monkeypatch.setattr(kodi, 'HOME', type('Home', (), {'clearProperty': lambda *a: None})())
    monkeypatch.setattr(xbmc, 'getCondVisibility', lambda c: 'a=dl_row' in c, raising=False)
    monkeypatch.setattr(xbmc, 'getGlobalIdleTime', lambda: 9, raising=False)
    monkeypatch.setattr(xbmc, 'executebuiltin', lambda b: refreshed.append((b, state['round'])), raising=False)
    monkeypatch.setattr(downloads, 'publish', lambda: changed.pop(0))
    monkeypatch.setattr(downloads, 'folder', lambda: '')
    monkeypatch.setattr(downloads, 'store', lambda: type('S', (), {'next_job': lambda self, last=(): {'key': 'k'}, 'all': lambda self: []})())

    class Monitor(object):
        def waitForAbort(self, _seconds):
            state['round'] += 1
            return state['round'] > 5
    worker = downloads.Worker(Monitor())
    monkeypatch.setattr(worker, '_paused', lambda: False)
    monkeypatch.setattr(worker, 'download', lambda job: None)
    worker.run()
    assert refreshed == [('Container.Refresh', 3)]        # une seule fois, et pas pendant l'attente
