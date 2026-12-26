# -*- coding: utf-8 -*-
"""Tests 2.11.2 (sans Kodi) : commandes du lecteur. « Épisode suivant » en haut à droite ;
« Passer l'intro » n'est plus dans la rangée du bas mais un bouton flottant réservé aux épisodes
(séries, animés), au début de l'épisode.  python3 -m pytest tests"""
import os
import sys
import types
import xml.etree.ElementTree as ET

sys.path.insert(0, os.path.dirname(__file__))
import test_elementum  # noqa: E402,F401  (modules xbmc* factices, xbmc.Player dérivable)
del test_elementum
from raketa import kodi, nextup, router, service  # noqa: E402
from test_tv_update import _Home  # noqa: E402

OSD = os.path.join(os.path.dirname(__file__), '..', 'skin.raketaflow', '1080i', 'VideoOSD.xml')


def _osd():
    return ET.parse(OSD).getroot()


def _control(root, control_id):
    found = [c for c in root.iter('control') if c.get('id') == str(control_id)]
    assert len(found) == 1, control_id
    return found[0]


def _texts(element, tag):
    return [e.text or '' for e in element.iter(tag)]


# --- Disposition des commandes -----------------------------------------------------------------

def test_bottom_row_has_neither_intro_nor_next():
    row = _control(_osd(), 100)
    actions = ' '.join(_texts(row, 'onclick'))
    assert 'a=skipintro' not in actions and 'a=next' not in actions and 'PlayerControl(Next)' not in actions
    assert 'icons/skip.png' not in _texts(row, 'icon')


def test_next_episode_button_sits_at_the_top_right():
    root = _osd()
    button = _control(root, 120)
    group = next(g for g in root.iter('control') if button in list(g))
    left, top = int(group.find('left').text), int(group.find('top').text)
    assert left + int(button.find('width').text) >= 1780 and top + int(button.find('top').text) < 220
    actions = _texts(button, 'onclick')
    assert any('a=next' in a for a in actions) and any('PlayerControl(Next)' in a for a in actions)
    # pas de suite trouvée : grisé et sauté par la télécommande ; ni film sans suite ni TV
    assert 'raketa.next.state),none' in button.find('enable').text
    visible = group.find('visible').text
    assert '!VideoPlayer.Content(livetv)' in visible and 'raketa.next.url' in visible and 'Playlist.Length(video)' in visible
    # aperçu de la suite quand ce bouton est sélectionné
    preview = [c for c in root.iter('control') if c.find('visible') is not None
               and 'Control.HasFocus(120)' in (c.find('visible').text or '') and c.get('type') == 'group']
    assert preview


def test_skip_intro_is_a_floating_button_for_episodes_only():
    button = _control(_osd(), 130)
    visible = button.find('visible').text
    assert 'VideoPlayer.Content(episodes)' in visible and 'raketa.intro.offer' in visible
    assert any('a=skipintro' in a for a in _texts(button, 'onclick'))
    assert int(button.find('top').text) < 820            # au-dessus de la barre de lecture


def test_remote_reaches_every_button_from_the_timeline():
    root = _osd()
    timeline = _control(root, 87)
    ups = {(e.get('condition') or '', e.text) for e in timeline.findall('onup')}
    assert ('Control.IsVisible(130)', '130') in ups and ('!Control.IsVisible(130)', '120') in ups
    assert _control(root, 130).find('onup').text == '120'
    downs = [e.text for e in _control(root, 120).findall('ondown')]
    assert downs == ['130', '87', '100']
    row_ups = [e.text for e in _control(root, 100).findall('onup')]
    assert row_ups[0] == '87' and set(row_ups) == {'87', '130', '120'}


# --- Quand proposer « Passer l'intro » -----------------------------------------------------------

def test_intro_offer_never_for_movies_or_late_in_an_episode():
    intro = {'type': nextup.INTRO, 'start': 60, 'end': 150}
    assert nextup.intro_offer(False, 90, intro) == ('', '')                # film
    assert nextup.intro_offer(True, 90, None) == ('1', '')                  # épisode, intro inconnue
    assert nextup.intro_offer(True, 90, intro) == ('1', '150')              # intro connue : sa fin
    assert nextup.intro_offer(True, 90, {'type': nextup.OUTRO, 'start': 80, 'end': 99}) == ('1', '')
    assert nextup.intro_offer(True, nextup.INTRO_OFFER_UNTIL, None) == ('', '')
    assert nextup.intro_offer(True, 90, intro, enabled=False) == ('', '')
    # intro passée (bouton pressé, ou intro connue terminée) : le bouton s'en va
    assert nextup.intro_offer(True, 200, None, intro_over=True) == ('', '')
    assert nextup.intro_is_over([intro], 160) and not nextup.intro_is_over([intro], 100)
    assert not nextup.intro_is_over([{'type': nextup.RECAP, 'start': 0, 'end': 50}], 60)


class _Player(object):
    def __init__(self, position):
        self.position, self.seeks = position, []

    def getTime(self):
        return self.position

    def seekTime(self, value):
        self.seeks.append(value)


class _Memory(object):
    def __init__(self):
        self.marks = []

    def remember(self, show_key, start, end):
        self.marks.append((show_key, start, end))


def _skip_setup(monkeypatch, position, known_end=''):
    home, fake, memory = _Home(), _Player(position), _Memory()
    home.props[nextup.INTRO_END] = known_end
    monkeypatch.setattr(kodi, 'HOME', home)
    monkeypatch.setattr(router.xbmc, 'Player', lambda: fake)
    monkeypatch.setattr(router.player, 'intro_memory', lambda: memory)
    monkeypatch.setattr(router.player, '_playing_info', lambda: {'show_key': 'serie'})
    return fake, memory


def test_skip_button_jumps_to_the_end_of_a_known_intro(monkeypatch):
    fake, memory = _skip_setup(monkeypatch, 70, '150')
    router.skip_forward()
    assert fake.seeks == [150.0] and memory.marks == []
    assert kodi.HOME.getProperty(nextup.INTRO_SKIPPED) == '1'


def test_skip_button_without_known_intro_jumps_85s_and_learns_it(monkeypatch):
    fake, memory = _skip_setup(monkeypatch, 40)
    router.skip_forward()
    assert fake.seeks == [125] and memory.marks == [('serie', 40, 125)]


def test_a_quick_second_press_does_not_skip_again(monkeypatch):
    # Audit 2.20.1 : 2e appui (touche jaune de la TV LG, Python lent à démarrer) : 85 s de plus
    # et une fausse intro retenue.
    fake, memory = _skip_setup(monkeypatch, 40)
    clock = [1000.0]
    monkeypatch.setattr(router.time, 'time', lambda: clock[0])
    router.skip_forward()
    clock[0] += 2
    fake.position = 125
    router.skip_forward()
    assert fake.seeks == [125] and memory.marks == [('serie', 40, 125)]
    clock[0] += 60                                       # bien plus tard : le bouton remarche
    router.skip_forward()
    assert fake.seeks == [125, 210]


# --- Bouton flottant automatique (intro connue) -------------------------------------------------

class _Session(object):
    def __init__(self, position, segments, kind='episode'):
        self.position, self.segments, self.handled = position, segments, set()
        self.is_episode = kind == 'episode'
        self.intro_done = False


class _Tracker(object):
    skip_dialog = None
    intro_offer = ('', '')
    _publish_intro = service.Service._publish_intro
    _skip = service.Service._skip

    def _seek(self, value):
        raise AssertionError('pas de saut automatique ici')


def _tracker_setup(monkeypatch, osd_open):
    home, shown = _Home(), []
    monkeypatch.setattr(kodi, 'HOME', home)
    monkeypatch.setattr(kodi, 'setting_bool', lambda key, default=False: {'skip_button': True}.get(key, False))
    monkeypatch.setattr(service.xbmc, 'getCondVisibility', lambda condition: osd_open[0])

    class _Dialog(object):
        closed = False

        @classmethod
        def create(cls, **kwargs):
            dialog = cls()
            dialog.label = kwargs.get('label')
            return dialog

        def show(self):
            shown.append(self)

        def settle(self):
            pass

        def close(self):
            self.closed = True

    windows = types.ModuleType('raketa.windows')       # vraies fenêtres : Kodi seulement
    windows.SkipDialog = _Dialog
    monkeypatch.setitem(sys.modules, 'raketa.windows', windows)
    monkeypatch.setattr(service, 'T', lambda number: str(number))
    return home, shown


def test_known_intro_is_offered_once_the_player_controls_close(monkeypatch):
    osd_open = [True]
    home, shown = _tracker_setup(monkeypatch, osd_open)
    tracker, session = _Tracker(), _Session(70, [{'type': nextup.INTRO, 'start': 60, 'end': 150}])
    tracker._skip(session)
    assert shown == [] and home.props[nextup.INTRO_OFFER] == '1' and home.props[nextup.INTRO_END] == '150'
    osd_open[0] = False                                   # commandes refermées, toujours dans l'intro
    session.position = 75
    tracker._skip(session)
    assert len(shown) == 1


def test_movies_get_no_skip_button(monkeypatch):
    home, shown = _tracker_setup(monkeypatch, [False])
    _Tracker()._skip(_Session(70, [], kind='movie'))
    assert shown == [] and home.props.get(nextup.INTRO_OFFER, '') == ''


def test_skip_button_goes_away_once_the_intro_was_skipped(monkeypatch):
    home, shown = _tracker_setup(monkeypatch, [True])
    tracker, session = _Tracker(), _Session(40, [])
    tracker._skip(session)
    assert home.props[nextup.INTRO_OFFER] == '1'
    home.props[nextup.INTRO_SKIPPED] = '1'                 # « Passer l'intro » pressé (+85 s)
    session.position = 125
    tracker._skip(session)
    assert home.props[nextup.INTRO_OFFER] == '' and session.intro_done
    assert nextup.INTRO_SKIPPED not in home.props


# --- Y a-t-il un épisode suivant ? Vérifié dès le début de la vidéo ------------------------------

class _Stop(object):
    def __init__(self):
        self.flag = False

    def is_set(self):
        return self.flag

    def wait(self, seconds):
        self.flag = True


class _Episode(object):
    def __init__(self, position):
        self.info = {'kind': 'episode', 'tmdb': '7', 'season': 1, 'episode': 2}
        self.position, self.total, self.upcoming = position, 1500, None
        self.prepare_started, self.is_episode, self.stop = False, True, _Stop()


def test_next_episode_is_looked_up_right_after_the_start(monkeypatch):
    started = []

    class _Thread(object):
        def __init__(self, target, args=()):
            self.target = target

        def start(self):
            started.append(self.target)

    class _Playing(object):
        def isPlayingVideo(self):
            return True

        def getTime(self):
            return service.PREPARE_AFTER + 1

        def getTotalTime(self):
            return 1500

    class _Self(object):
        player = _Playing()

        def __init__(self, session):
            self.session = session
            self.freeze = service.stall.FreezeWatch()
            self._prepare_next = lambda session: None

        def __getattr__(self, name):            # _skip, _upnext, _adaptive… : rien ici
            return lambda *args, **kwargs: None

    monkeypatch.setattr(service.threading, 'Thread', _Thread)
    monkeypatch.setattr(kodi, 'setting_bool', lambda key, default=False: False)   # même sans préparation
    monkeypatch.setattr(service, '_queue_waiting', lambda: False)
    session = _Episode(0)
    session.saved_at = service.time.time()
    session.recos_started = True
    service.Service.tick(_Self(session))
    assert session.prepare_started and len(started) == 1 and service.PREPARE_AFTER <= 10


def test_without_background_preparation_the_button_still_shows(monkeypatch):
    found, searched = {'url': 'plugin://next', 'name': 'Épisode 3'}, []
    monkeypatch.setattr(service.player, 'find_upcoming', lambda info, should_stop=None: found)
    monkeypatch.setattr(service.player, 'prepare_sources', lambda *a, **k: searched.append(a))
    monkeypatch.setattr(kodi, 'setting_bool', lambda key, default=False: False)
    session = _Episode(10)
    service.Service._prepare_next(service.Service.__new__(service.Service), session)
    assert session.upcoming == found and searched == []    # bouton affiché, liens au premier appui


def test_no_next_episode_no_button_during_raketa_playback():
    button = _control(_osd(), 120)
    visible = button.find('visible').text
    # Player.HasNext n'existe pas dans Kodi 21 : le bouton ne se montrait jamais hors de Raketa Flow.
    assert 'Player.HasNext' not in visible
    assert ('[Integer.IsGreater(Playlist.Position(video),0) + '       # (liste arrêtée, mais pas vidée par Kodi)
            'Integer.IsLess(Playlist.Position(video),Playlist.Length(video)) + '
            'String.IsEmpty(Window(Home).Property(raketa.playing)) + '
            'String.IsEmpty(Window(Home).Property(raketa.dl.resolving))]') in visible


def test_bottom_row_labels_fit_their_button_in_english_and_french():
    # « Synchro son » était coupé en « Synchro s... » dans des cases de 140.
    ImageFont = __import__('pytest').importorskip('PIL.ImageFont')
    import re
    base = os.path.join(os.path.dirname(__file__), '..')
    fonts = open(os.path.join(base, 'skin.raketaflow', '1080i', 'Font.xml'), encoding='utf-8').read()
    name, size = re.search(r'<name>font12</name>\s*<filename>([^<]+)</filename>\s*<size>(\d+)</size>',
                           fonts).groups()
    font = ImageFont.truetype(os.path.join(base, 'skin.raketaflow', 'fonts', name), int(size))
    strings = {}
    for line in open(os.path.join(base, 'tools', 'i18n', 'skin.tsv'), encoding='utf-8'):
        parts = line.rstrip('\n').split('\t')
        if len(parts) >= 3 and parts[0].isdigit():
            strings[parts[0]] = parts[1:3]
    row = _control(_osd(), 100)
    width = int(row.find('itemlayout').get('width'))
    label = [c for c in row.find('itemlayout').iter('control') if c.get('type') == 'label'][0]
    assert int(label.find('width').text) == width
    ids = re.findall(r'\$LOCALIZE\[(\d+)\]', ' '.join(_texts(row.find('content'), 'label')))
    assert len(ids) >= 12
    for string_id in ids:
        for text in strings[string_id]:
            assert font.getlength(text) <= width - 4, (string_id, text)
    # Centrage : le décalage suit la largeur des cases.
    for anim in row.findall('animation'):
        count = int(re.search(r'NumItems,(\d+)\)', anim.get('condition')).group(1))
        assert anim.get('end') == '%d,0' % ((1680 - count * width) // 2)


def test_automatic_intro_skip_works_with_the_button_hidden(monkeypatch):
    # « Passer les intros automatiquement » ne faisait rien quand le bouton était masqué.
    home, shown = _tracker_setup(monkeypatch, [False])
    monkeypatch.setattr(kodi, 'setting_bool', lambda key, default=False: {'skip_button': False,
                                                                          'skip_auto': True}.get(key, False))
    monkeypatch.setattr(kodi, 'notify', lambda text, ms=0: None)
    seeks = []
    tracker = _Tracker()
    tracker._seek = seeks.append
    tracker._skip(_Session(70, [{'type': nextup.INTRO, 'start': 60, 'end': 150}]))
    assert seeks == [150] and shown == []
