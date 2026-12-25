# -*- coding: utf-8 -*-
"""2.22 : rangée « Mes séries en cours » (un clic ouvre la page de la série) et pastilles sans texte."""
import os
import re
import sys

import pytest

sys.path.insert(0, os.path.dirname(__file__))
import test_sound_and_startup  # noqa: E402,F401  (modules de Kodi factices)
del test_sound_and_startup

from raketa import cardmenu, kodi, marks, player, profiles, router, store, suggest, titlepage  # noqa: E402

ROOT = os.path.join(os.path.dirname(__file__), '..')
SKIN = os.path.join(ROOT, 'skin.raketaflow')


class _Home(dict):
    def getProperty(self, name):
        return self.get(name, '')

    def setProperty(self, name, value):
        self[name] = value

    def clearProperty(self, name):
        self.pop(name, None)


class _Item(object):
    def __init__(self, label='', *a, **k):
        self.label, self.props, self.art, self.menu = label, {}, {}, []

    def setProperty(self, name, value):
        self.props[name] = value

    def setArt(self, art):
        self.art.update(art)

    def addContextMenuItems(self, items, *a):
        self.menu = items

    def setLabel2(self, *a):
        pass


def _episode(resume, tmdb, show, season, episode, at, **extra):
    key = 'ep:tmdb%s:%d:%d' % (tmdb, season, episode)
    resume.update(key, kind='episode', tmdb=tmdb, show=show, season=season, episode=episode, play_url='plugin://x', **extra)
    data = resume._all()
    data[key]['updated'] = at
    store._write(resume.path, data)


@pytest.fixture
def box(tmp_path, monkeypatch):
    resume = store.ResumeStore(str(tmp_path / 'resume.json'))
    home = _Home()
    monkeypatch.setattr(kodi, 'HOME', home)
    monkeypatch.setattr(kodi, 'log', lambda *a, **k: None)
    monkeypatch.setattr(kodi, 'set_info', lambda *a, **k: None)
    monkeypatch.setattr(player, 'resume_store', lambda: resume)
    monkeypatch.setattr(marks, 'saved_keys', lambda: {('show', '2010')})
    monkeypatch.setattr(marks, 'offline_keys', set)
    monkeypatch.setattr(player, 'T', lambda n: '<%d>' % n)
    monkeypatch.setattr(kodi, 'T', lambda n: 'S%d · É%d' if n == 33242 else '<%d>' % n)
    monkeypatch.setattr(router, 'T', lambda n: 'S%d · É%d' if n == 33242 else '<%d>' % n)
    _episode(resume, '2000', 'Orbite Noire', 1, 1, 100, watched=True)
    _episode(resume, '2000', 'Orbite Noire', 1, 2, 200, watched=True)
    _episode(resume, '2010', 'Lame de Brume', 2, 5, 300, position=60, total=1200, anime=True)
    resume.update('movie:tmdb1:2020', kind='movie', tmdb='1', title='Film', position=60, total=100)
    return resume, home


def test_started_series_are_listed_once_even_when_the_last_episode_is_finished(box):
    resume, _ = box
    assert [(e['show'], e['episode']) for e in resume.shows()] == [('Lame de Brume', 5), ('Orbite Noire', 2)]
    assert [e['show'] for e in resume.shows(anime=True)] == ['Lame de Brume']
    assert [e['show'] for e in resume.shows(anime=False)] == ['Orbite Noire']


def test_a_removed_series_comes_back_with_its_next_episode(box):
    resume, _ = box
    resume.take_show_off('2000')
    assert [e['show'] for e in resume.shows()] == ['Lame de Brume']
    assert resume.get('ep:tmdb2000:1:2')['watched'] is True          # on sait toujours où l'on en est
    _episode(resume, '2000', 'Orbite Noire', 1, 3, 4102444800, position=5, total=900)
    assert [e['show'] for e in resume.shows()] == ['Orbite Noire', 'Lame de Brume']


def test_rows_are_published_and_their_address_changes_only_with_the_content(box):
    resume, home = box
    player.publish_shows()
    paths = dict((n, home['raketa.%s.path' % n]) for n, _ in player.SHOW_ROWS)
    assert all('a=shows' in p for p in paths.values()) and home['raketa.showsanime.label'] == '<33486>'
    player.publish_shows()
    assert home['raketa.shows.path'] == paths['shows']
    resume.update('ep:tmdb2010:2:5', touch=False, position=600)                  # avancé : même rangée, pas de rechargement
    player.publish_shows()
    assert home['raketa.shows.path'] == paths['shows']
    _episode(resume, '2010', 'Lame de Brume', 2, 6, 500, position=5, total=900, anime=True)
    player.publish_shows()
    assert home['raketa.shows.path'] != paths['shows'] and home['raketa.showstv.path'] == paths['showstv']
    resume.take_show_off('2010')
    player.publish_shows()
    assert home['raketa.showsanime.path'] == ''                       # rangée vide : cachée


def test_a_click_opens_the_page_of_the_series(box, monkeypatch):
    put = []
    monkeypatch.setattr(router.xbmcgui, 'ListItem', _Item, raising=False)
    monkeypatch.setattr(router, '_put', lambda handle, url, item, folder=False: put.append((url, item, folder)))
    monkeypatch.setattr(router, '_end', lambda *a, **k: None)
    monkeypatch.setattr(profiles, 'is_kids', lambda: False)
    monkeypatch.setattr(kodi, 'setting_bool', lambda key, default=False: default)
    monkeypatch.setattr(suggest, 'details_for', lambda kind, tmdb: {'art': {'poster': 'http://i/%s.jpg' % tmdb}})
    router.list_shows(1, 'shows', True)
    assert [item.label for _, item, _ in put] == ['Lame de Brume', 'Orbite Noire']
    url, item, folder = put[0]
    assert item.props[titlepage.PAGE] == 'true' and 'id=2010' in item.props[titlepage.QUERY]
    assert item.props['raketa.markline'] == 'S2 · É5' and item.art['poster'] == 'http://i/2010.jpg'
    assert item.props['raketa.saved'] == 'true' and 'raketa.saved' not in put[1][1].props
    assert 'a=browse' in url and 'an=1' in url and folder and 'IsPlayable' not in item.props
    menu = dict(item.menu)                                            # les rangées ont toutes le même texte
    assert 'a=show_off&id=2010' in menu['<33499>'] and item.menu[-1][0] == '<33499>'


def test_an_episode_offers_the_page_of_its_series(monkeypatch):
    monkeypatch.setattr(profiles, 'is_kids', lambda: True)
    menu = cardmenu.title_entries({'kind': 'episode', 'tmdb': '2000', 'tvshowtitle': 'Orbite Noire', 'season': 1,
                                   'episode': 2, 'title': 'x', 'path': 'plugin://x'})
    assert menu[0][0] == 33487 and 'a=page&k=show&id=2000' in menu[0][1] and [m[0] for m in menu] == [33487, 32436]


def _skin(name):
    with open(os.path.join(SKIN, '1080i', name), encoding='utf-8') as handle:
        return handle.read()


def test_badges_are_icons_without_text():
    text = _skin('Includes.xml')
    names = set(re.findall(r'badges/([a-z]+)\.png', text))
    assert names == {'seen', 'new', 'playing', 'ready', 'saved', 'offline', 'downloading'}
    assert names == {f[:-4] for f in os.listdir(os.path.join(SKIN, 'media', 'badges'))}
    for old in ('$LOCALIZE[31265]', '$LOCALIZE[31266]', '$LOCALIZE[31342]'):
        assert old not in text                                        # « Prêt », « Téléchargé », « Vu »


def test_every_special_row_of_the_skin_is_known_to_the_addon():
    sys.path.insert(0, os.path.join(ROOT, 'tools'))
    import gen_sections
    published = {'@' + name for name, _ in player.SHOW_ROWS}
    assert published <= set(gen_sections.SPECIAL)
    for sections in ([(k, r) for k, _, _, r in gen_sections.SECTIONS], gen_sections.KIDS_SECTIONS.items()):
        for key, rows in sections:
            assert len(rows) <= gen_sections.ROWS, key
            assert all(p in gen_sections.SPECIAL for _, p, _ in rows if p.startswith('@'))


# --- Relancer vite après Retour ------------------------------------------------------------------

def test_a_launch_replaced_by_another_title_leaves_its_video_alone(monkeypatch):
    home = _Home()
    calls = []

    class _Player(object):
        def isPlaying(self):
            return True

        def stop(self):
            calls.append('stop')

    class _Watcher(object):
        started = error = stopped = begun = False

        def play(self, path, item):
            # Pendant que cette source s'ouvre, l'utilisateur fait Retour et lance un autre titre.
            home[player.LOADING_LAUNCH] = 'nouveau'
            home[player.PLAYING_PROPERTY] = '{"title": "Nouveau"}'
            home['raketa.loading.title'] = 'Nouveau'

        def is_running(self):
            return True                                     # la vidéo du nouveau titre joue
    monkeypatch.setattr(kodi, 'HOME', home)
    monkeypatch.setattr(kodi, 'log', lambda *a, **k: None)
    monkeypatch.setattr(kodi, 'notify', lambda *a, **k: calls.append('notify'))
    monkeypatch.setattr(kodi, 'setting_int', lambda key, default=0: default)
    monkeypatch.setattr(kodi, 'wait_free', lambda *a, **k: True)
    monkeypatch.setattr(kodi, 'monitor', lambda: type('M', (), {'waitForAbort': lambda s, t: False,
                                                                'abortRequested': lambda s: False})())
    monkeypatch.setattr(player, 'T', lambda n: '%s %s %s' if n == 32302 else '%s')
    monkeypatch.setattr(player, '_Watcher', _Watcher)
    monkeypatch.setattr(player, '_listitem', lambda *a, **k: None)
    monkeypatch.setattr(player, 'own_skin', lambda: True)
    monkeypatch.setattr(player.sources, 'describe', lambda c: c['path'])
    monkeypatch.setattr(player.hoststats, 'load', lambda: {})
    monkeypatch.setattr(player.hoststats, 'record', lambda *a: calls.append('record'))
    monkeypatch.setattr(player, '_seek_to', lambda *a, **k: calls.append('seek'))
    monkeypatch.setattr(player.xbmc, 'Player', _Player, raising=False)
    home['raketa.loading.title'] = 'Ancien'
    report = {}
    assert not player.play_candidates(None, [{'path': 'a', 'host': 'a'}, {'path': 'b', 'host': 'b'}],
                                      {'title': 'Ancien', 'key': ''}, resume_at=600, report=report)
    assert calls == [] and report['cancelled']              # ni arrêt, ni saut, ni mauvaise note, ni message
    assert home[player.PLAYING_PROPERTY] == '{"title": "Nouveau"}' and home['raketa.loading.title'] == 'Nouveau'


def test_back_before_the_extension_starts_cancels_the_click(monkeypatch):
    home, calls = _Home(), []
    monkeypatch.setattr(kodi, 'HOME', home)
    monkeypatch.setattr(kodi, 'log', lambda *a, **k: None)
    monkeypatch.setattr(player, 'release_click', lambda: calls.append('release'))
    monkeypatch.setattr(player, '_play_work', lambda *a: calls.append('play'))
    home.update({player.CLICK: '1', 'raketa.loading.title': 'Dune', player.LOADING_CANCEL: '1'})
    player.play_work(-1, {})
    assert set(calls) == {'release'} and not home.getProperty('raketa.loading.title') and not home.getProperty(player.CLICK)
    # Un Retour qui date du lancement d'avant (sans clic en attente) n'annule rien.
    del calls[:]
    home[player.LOADING_CANCEL] = '1'
    player.play_work(-1, {})
    assert [c for c in calls if c != 'release'] == ['play'] and calls[-1] == 'release'


def test_the_remote_is_held_while_a_link_opens(monkeypatch):
    # Lien déjà connu : aucune fenêtre de Kodi pendant 10 s ; Retour ouvrait le menu de l'accueil.
    home, done, modal = _Home(), [], [False]
    monkeypatch.setattr(kodi, 'HOME', home)
    monkeypatch.setattr(player, 'own_skin', lambda: True)
    monkeypatch.setattr(player.xbmc, 'getCondVisibility', lambda c: modal[0] if 'Modal' in c else False)
    monkeypatch.setattr(player.xbmc, 'executebuiltin', lambda c, *a: done.append(c))
    player.hold_remote()
    assert not done                                             # pas d'écran de chargement : rien
    home['raketa.loading.title'] = 'Dune'
    modal[0] = True
    player.hold_remote()
    assert not done                                             # une fenêtre de Kodi reçoit déjà Retour
    modal[0] = False
    player.hold_remote()
    player.hold_remote()
    assert done == ['ActivateWindow(1183)']                     # demandée une fois
    player.clear_loading()                                      # pas encore ouverte par Kodi : fermée quand même
    assert done[-1] == 'Dialog.Close(1183,true)' and player._LAUNCH['held'] == 0.0
    home.update({'raketa.loading.title': 'Dune', player.LOADING_CANCEL: '1'})
    del done[:]
    player.hold_remote()
    assert not done                                             # Retour déjà pressé


def test_a_click_replaces_the_launch_before_even_starting(monkeypatch):
    home = _Home()
    monkeypatch.setattr(kodi, 'HOME', home)
    player.new_launch()
    assert player._still_mine()
    home[player.CLICK] = '1'                                 # un autre titre vient d'être cliqué
    home['raketa.loading.title'] = 'Nouveau'
    player.clear_loading()
    assert not player._still_mine() and home['raketa.loading.title'] == 'Nouveau'


def test_the_screen_of_a_click_is_removed_if_the_extension_never_starts(monkeypatch):
    from raketa import service
    home, closed = _Home(), []
    monkeypatch.setattr(kodi, 'HOME', home)
    monkeypatch.setattr(kodi, 'log', lambda *a, **k: None)
    monkeypatch.setattr(player, 'release_click', lambda: closed.append(1))
    home.update({player.CLICK: '1', 'raketa.loading.title': 'Dune'})
    assert not service._drop_dead_loading()                  # affiché à l'instant : on laisse le temps
    beat = float(home[player.LOADING_BEAT])
    assert not service._drop_dead_loading(now=beat + 20)
    assert service._drop_dead_loading(now=beat + 60) and closed
    assert not home.getProperty('raketa.loading.title') and not home.getProperty(player.CLICK)


def test_kodi_can_read_every_condition_of_the_skin():
    """Un « ! » seul comme valeur (…,!) est pris pour une négation : la condition entière est perdue."""
    import glob
    import re
    folder = os.path.join(os.path.dirname(__file__), '..', 'skin.raketaflow', '1080i')
    for path in glob.glob(os.path.join(folder, '*.xml')):
        text = re.sub(r'<!--.*?-->', '', open(path, encoding='utf-8').read(), flags=re.S)
        assert not re.search(r',\s*!\s*\)', text), os.path.basename(path)


def test_the_picture_of_the_click_stays_until_a_better_one(monkeypatch):
    home = _Home()
    monkeypatch.setattr(kodi, 'HOME', home)
    monkeypatch.setattr(player, 'criteria_text', lambda: '')
    monkeypatch.setattr(player.netspeed, 'loading_values', lambda: {})
    home.update({'raketa.loading.title': 'Dune', 'raketa.loading.fanart': 'clic.jpg'})
    player.set_loading({'title': 'Dune', 'art': {}})
    assert home['raketa.loading.fanart'] == 'clic.jpg'
    player.set_loading({'title': 'Dune', 'art': {'fanart': 'tmdb.jpg'}})
    assert home['raketa.loading.fanart'] == 'tmdb.jpg'
    player.set_loading({'title': 'Ambre', 'art': {}})        # un autre titre : pas l'image du premier
    assert home['raketa.loading.fanart'] == ''


def test_play_pressed_before_the_page_is_ready_still_starts_the_right_episode(monkeypatch):
    """Petite box : le bouton « Lecture » met quelques secondes à savoir quoi lancer ; OK n'est pas perdu."""
    played = []
    monkeypatch.setattr(kodi, 'HOME', _Home())
    monkeypatch.setattr(player, 'resume_store', lambda: _Saved({
        'ep:tmdb7:2:5': {'position': 300, 'total': 1400, 'updated': 9, 'show': 'Ambre'}}))
    monkeypatch.setattr(player, '_play_work', lambda handle, params, *rest: played.append(params))
    player.play_work(-1, {'a': 'page_play', 'k': 'show', 'id': '7', 't': 'Ambre'})
    assert (played[0]['a'], played[0]['s'], played[0]['e'], played[0]['st']) == ('play', '2', '5', 'resume')
    player.play_work(-1, {'a': 'page_play', 'k': 'movie', 'id': '8', 't': 'Dune', 'y': '2021'})
    assert (played[1]['k'], played[1]['id'], played[1].get('st')) == ('movie', '8', None)


class _Saved(object):
    def __init__(self, entries):
        self.entries = entries

    def all(self):
        return self.entries


def test_every_symbol_on_screen_exists_in_the_fonts():
    """« ✕ » s'affichait en petit carré : absent de la police du skin."""
    ttlib = pytest.importorskip('fontTools.ttLib')
    import glob
    import re
    root = os.path.join(os.path.dirname(__file__), '..')
    fonts = [set(ttlib.TTFont(f).getBestCmap()) for f in glob.glob(os.path.join(root, 'skin.raketaflow/fonts/*.ttf'))]
    known = set.intersection(*fonts)
    paths = glob.glob(os.path.join(root, 'skin.raketaflow/1080i/*.xml')) + glob.glob(os.path.join(root, 'tools/i18n/*.tsv'))
    for path in paths:
        text = re.sub(r'<!--.*?-->', '', open(path, encoding='utf-8').read(), flags=re.S)
        missing = {c for c in text if ord(c) > 126 and ord(c) not in known}
        assert not missing, (os.path.basename(path), missing)


def test_the_search_bar_keeps_moving_and_never_goes_back():
    """Une recherche de 20 s sans nouvelle laissait la barre à 4 % : on croyait que ça plantait."""
    now = [0.0]
    pct = player.SearchPct(clock=lambda: now[0])
    assert pct.drift() is None                        # rien n'est encore affiché
    assert pct.told('Recherche…', 4) == 4
    seen = [4]
    for now[0] in range(1, 60):
        moved = pct.drift()
        if moved is not None:
            seen.append(moved)
    assert seen == sorted(seen) and 14 <= seen[-1] < 24 and pct.step() == 1
    assert pct.told('Analyse : 0/5', 8) == seen[-1] and pct.step() == 2       # ne recule pas
    assert pct.told('Analyse : 2/5', 35) == 35
    now[0] += 300
    assert 35 < pct.drift() <= 47                     # jamais plus loin que l'étape en cours


def test_every_pill_is_round_at_its_height():
    """« EN DIRECT » avait les bouts pointus : la bordure doit être la moitié de la hauteur de l'image."""
    folder = os.path.join(ROOT, 'skin.raketaflow', '1080i')
    for name in sorted(os.listdir(folder)):
        text = open(os.path.join(folder, name), encoding='utf-8').read()
        for block in re.findall(r'<control type="image"[^>]*>(.*?)</control>', text, re.S):
            sized = re.search(r'border="(\d+)">pill(?:_(\d+))?\.png', block)
            if not sized:
                continue
            border, image = int(sized.group(1)), int(sized.group(2) or 64)
            height = int(re.search(r'<height>(\d+)</height>', block).group(1))
            assert border * 2 == image, (name, block[:120])
            assert height >= image, (name, block[:120])


def test_a_resumed_episode_is_not_numbered_twice():
    """« Dark S01E02 » au-dessus de « Saison 1 · Épisode 2 » : le même numéro écrit deux fois."""
    entry = {'kind': 'episode', 'tvshowtitle': 'Dark', 'season': 1, 'episode': 2, 'title': 'Dark S01E02'}
    assert router.card_label(entry) == 'Dark'
    assert router.card_label(dict(entry, label='S01E02 - Mensonges')) == 'S01E02 - Mensonges'
    assert router.card_label({'kind': 'movie', 'title': 'Dune'}) == 'Dune'


def test_a_new_page_starts_at_the_first_title(monkeypatch):
    # « Accueil », 5e affiche, puis « Films » : la première rangée s'ouvrait au 5e titre.
    import xml.etree.ElementTree as ET
    from raketa import homerows
    skin = os.path.join(os.path.dirname(__file__), '..', 'skin.raketaflow', '1080i')
    lists = dict((c.get('id'), c) for c in ET.parse(os.path.join(skin, 'Includes_Sections.xml')).getroot().iter('control')
                 if c.get('id'))
    for n in range(1, homerows.SKIN_ROWS + 1):
        row = lists[str(5001 + 10 * n)]
        # Jamais de SetFocus dans l'onfocus d'une rangée : elle se redonne la main sans fin, Kodi se fige.
        assert not [f.text for f in row.findall('onfocus') if 'SetFocus' in f.text]
        assert [f for f in row.findall('onfocus') if f.text.startswith('SetProperty(raketa.rowof.%d,' % n)]
        down = [(d.get('condition'), d.text) for d in row.findall('ondown')]
        if n < homerows.SKIN_ROWS:
            assert [text for _c, text in down] == ['SetFocus(%d,0,absolute)' % (5011 + 10 * n), str(5011 + 10 * n)]
            assert down[1][0] == '![%s]' % down[0][0] and 'raketa.rowof.%d)' % (n + 1) in down[0][0]
    jump = [t for t in ET.parse(os.path.join(skin, 'Timers.xml')).getroot().iter('timer')
            if t.findtext('name') == 'raketa_section_jump'][0]
    assert 'SetFocus(5011,0,absolute)' in [a.text for a in jump.findall('onstart')]
    assert 'SetProperty(raketa.fresh,1,home)' in [a.text for a in jump.findall('onstart')]
    fresh = [t for t in ET.parse(os.path.join(skin, 'Timers.xml')).getroot().iter('timer')
             if t.findtext('name') == 'raketa_fresh_row'][0]
    assert '!Container(5011).IsUpdating' in fresh.findtext('start')     # jamais avant la fin du chargement
    assert fresh.findall('onstart')[-1].text == 'ClearProperty(raketa.fresh,home)'      # une seule fois

    home = _Home()
    home.update({'raketa.rowof.1': 'platform', 'raketa.rowof.16': 'platform'})
    monkeypatch.setattr(kodi, 'HOME', home)
    homerows.from_the_start()                                   # Netflix puis Prime Video
    assert not home.getProperty('raketa.rowof.1') and not home.getProperty('raketa.rowof.16')


def test_continue_cards_show_where_you_are():
    # La barre et « Il reste 10 min » manquaient pour les épisodes : la carte ne lisait que Kodi.
    path = os.path.join(os.path.dirname(__file__), '..', 'skin.raketaflow', '1080i', 'Includes.xml')
    with open(path, encoding='utf-8') as handle:
        text = handle.read()
    tile = text[text.index('<include name="WideTile">'):]
    tile = tile[:tile.index('</definition>')]
    assert 'Integer.IsGreater(ListItem.Property(raketa.progress),0)' in tile
    line = text[text.index('<variable name="TileSubLine">'):]
    line = line[:line.index('</variable>')]
    assert 'raketa.progress' in line and '$INFO[ListItem.Label2,  ·  ]' in line
    assert line.count('!String.IsEmpty(ListItem.Season)') == 2       # téléchargement : pas de saison
