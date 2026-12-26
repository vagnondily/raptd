# -*- coding: utf-8 -*-
"""2.25 : textes coupés, mauvais libellés et logos absents dans les fenêtres du skin."""
import glob
import os
import re
import sys
import xml.etree.ElementTree as ET

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKIN = os.path.join(ROOT, 'skin.raketaflow', '1080i')
LIB = os.path.join(ROOT, 'plugin.video.raketaflow', 'resources', 'lib', 'raketa')
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools'))

import test_french_and_rows_222 as rows222  # noqa: E402
import gen_sections  # noqa: E402
from raketa import episodes, iptvorg, kodi  # noqa: E402

# Textes de Kodi 21 (absents du dépôt) : anglais, français.
CORE = {19146: ('Groups', 'Groupes'), 19204: ('New channel', 'Nouvelle chaîne'),
        19024: ('Radio channels', 'Chaînes Radio'), 19023: ('TV channels', 'Chaînes TV'),
        19041: ('Refresh channel logos', 'Rafraîchir les icônes des chaînes'),
        19205: ('Group management', 'Gestion des groupes'), 222: ('Cancel', 'Annuler'),
        25001: ('Hide foreign', 'Masquer les langues étrangères'),
        24999: ('Hide incompatible', 'Masquer les éléments incompatibles'),
        24034: ('Check for updates', 'Vérifier les mises à jour'), 10004: ('Settings', 'Paramètres')}
LOGO = '$INFO[ListItem.Icon]'
HAS_LOGO = 'String.Contains(ListItem.Icon,%2f)'


def _text(name):
    with open(os.path.join(SKIN, name), encoding='utf-8') as handle:
        return handle.read()


def _root(name):
    return ET.fromstring(_text(name).encode('utf-8'))


def _control(root, cid):
    return next(c for c in root.iter('control') if c.get('id') == str(cid))


def _num(control, tag, default=0):
    return int(control.findtext(tag) or default)


def _strings(table):
    found = {}
    with open(os.path.join(ROOT, 'tools', 'i18n', table), encoding='utf-8') as handle:
        for line in handle:
            cols = line.rstrip('\n').split('\t')
            if cols[0].isdigit():
                found[int(cols[0])] = tuple(cols[1:3])
    return found


def _label(control):
    """Un libellé $LOCALIZE[n] : ses textes anglais et français."""
    number = int(re.match(r'\$LOCALIZE\[(\d+)\]$', control.findtext('label')).group(1))
    return CORE[number] if number in CORE else _strings('skin.tsv')[number]


def _width(font, text):
    """Largeur d'un texte dans Kodi 21 (CGUIFontTTF) : la somme des avances de ses caractères."""
    image_font = pytest.importorskip('PIL.ImageFont')
    name, size = re.search(r'<name>%s</name>\s*<filename>([^<]+)</filename>\s*<size>(\d+)</size>' % font,
                           _text('Font.xml')).groups()
    face = image_font.truetype(os.path.join(ROOT, 'skin.raketaflow', 'fonts', name), int(size),
                               layout_engine=image_font.Layout.BASIC)
    return sum(face.getlength(char) for char in text)


def _variable(name):
    found = next(v for v in _root('Includes.xml').iter('variable') if v.get('name') == name)
    return [(value.get('condition'), value.text) for value in found.findall('value')]


# --- Questions Oui / Non ----------------------------------------------------------------------------

def _confirm_buttons():
    group = _control(_root('DialogConfirm.xml'), 9000)
    widths = {}
    for child in group:
        if child.tag == 'control':
            widths[child.get('id')] = (_num(child, 'width'), _num(child, 'textoffsetx'))
        elif child.tag == 'include':
            params = {p.get('name'): p.get('value') for p in child.findall('param')}
            widths[params['id']] = (int(params.get('width', 260)), 10)          # include DialogButton
    return group, widths


def test_every_answer_of_raketa_fits_its_button():
    _group, widths = _confirm_buttons()
    assert set(widths) == {'10', '11', '12', '14'} and len(set(widths.values())) == 1
    width, offset = widths['11']
    numbers = set()
    for path in glob.glob(os.path.join(LIB, '*.py')):
        with open(path, encoding='utf-8') as handle:
            source = handle.read()
        numbers |= {int(n) for n in re.findall(r'(?:nolabel|yeslabel)=T\((\d+)\)', source)}
        numbers |= {int(n) for n in re.findall(r'yesnocustom\([^,]+, [^,]+, T\((\d+)\)', source)}
    assert {33324, 32336, 32974, 33219} <= numbers
    strings = _strings('plugin.tsv')
    for number in numbers:
        for text in strings[number]:
            assert _width('font13_semi', text) <= width - 2 * offset, (number, text)


def test_three_answers_still_fit_the_frame():
    group, widths = _confirm_buttons()
    assert 3 * widths['10'][0] + 2 * _num(group, 'itemgap') <= _num(group, 'width')


# --- Recherche dans le guide TV ---------------------------------------------------------------------

def test_guide_search_options_say_what_kodi_does_with_them():
    """GUIDialogPVRGuideSearch.cpp : 10 = chercher aussi dans la description, 30 = sans les programmes
    terminés, 19 = sans les rediffusions… Mêmes textes qu'Estuary."""
    root = _root('DialogPVRGuideSearch.xml')
    wanted = {10: 19134, 11: 19135, 12: 19130, 13: 19131, 14: 19128, 15: 19129, 16: 19126, 17: 19127, 18: 515,
              19: 19121, 20: 19132, 21: 19141, 22: 19123, 23: 19148, 24: 19124, 27: 19125, 30: 19339, 31: 19340}
    for cid, number in wanted.items():
        assert _control(root, cid).findtext('label') == '$LOCALIZE[%d]' % number, cid
    assert _control(root, 19).get('type') == 'radiobutton'       # Kodi lit une case cochée (IsRadioSelected)
    shown = {int(c.get('id')) for c in root.iter('control')
             if c.get('id') and 10 <= int(c.get('id')) <= 31 and c.findtext('visible') != 'false'}
    assert shown == {10, 18, 21, 23, 30, 25, 26, 28, 29}


def test_tools_write_the_published_windows(tmp_path, monkeypatch):
    """Relancer un outil doit redonner les mêmes fichiers (gen_pvr_dialogs perdait le bouton Fermer du
    mode tactile)."""
    import runpy
    monkeypatch.setattr(sys, 'argv', ['gen_pvr_dialogs.py', str(tmp_path)])
    runpy.run_path(os.path.join(ROOT, 'tools', 'gen_pvr_dialogs.py'))
    names = sorted(os.listdir(str(tmp_path)))
    assert 'DialogPVRGuideSearch.xml' in names and 'DialogPVRChannelManager.xml' in names
    for const, name in (('OUT', 'Includes_Sections.xml'), ('TIMERS', 'Timers.xml'),
                        ('TOUCH_MENU', 'Custom_1181_RaketaMenu.xml')):
        monkeypatch.setattr(gen_sections, const, str(tmp_path / name))
        names.append(name)
    gen_sections.main()
    for name in names:
        with open(str(tmp_path / name), encoding='utf-8') as handle:
            assert handle.read() == _text(name), name


# --- Titres longs -----------------------------------------------------------------------------------

@pytest.mark.parametrize('name, info', [('DialogVideoInfo.xml', '$INFO[ListItem.Title]'),
                                        ('VideoOSD.xml', '$INFO[VideoPlayer.Title]')])
def test_a_long_title_can_be_read_to_the_end(name, info):
    titles = [c for c in _root(name).iter('control') if c.findtext('label') == info
              and c.findtext('font') == 'font30_title']
    assert len(titles) == 1
    title = titles[0]
    assert _width('font30_title', 'Le Seigneur des anneaux : La Communauté de l’anneau') > _num(title, 'width')
    # « label » + <scroll> : arrêté pour toujours après trois tours (CGUILabelControl, SetScrollLoopCount(2)),
    # et ces deux fenêtres restent en mémoire. « fadelabel » : il repart à chaque titre.
    assert title.get('type') == 'fadelabel' and title.findtext('scrollout') == 'false'
    assert title.find('scroll') is None and int(title.findtext('pauseatend')) >= 1000


def test_home_title_has_more_room_and_still_does_not_scroll():
    include = next(i for i in _root('Includes.xml').iter('include') if i.get('name') == 'HeroText')
    group = include.find('definition').find('control')
    title = next(c for c in group.iter('control') if c.findtext('label') == '$VAR[HeroTitle]')
    assert title.get('type') == 'label' and title.find('scroll') is None and title.find('animation') is None
    assert _num(group, 'left') + _num(title, 'width') <= 1920 - 60
    assert _width('font_hero', 'Moi, quand je me réincarne en Slime') <= _num(title, 'width')


# --- Réglages ---------------------------------------------------------------------------------------

def test_my_channels_help_describes_its_menu():
    assert ('Control.HasFocus(125)', '$LOCALIZE[31094]') in _variable('SettingsHelp')
    english, french = _strings('skin.tsv')[31094]
    assert 'XMLTV' not in english + french and 'guide' not in (english + french).lower()
    for word in ('main channels', 'hide', 'countries', 'lists'):
        assert word in english
    for word in ('chaînes principales', 'masquer', 'pays', 'listes'):
        assert word in french


def test_settings_explain_themselves():
    helps = ' '.join(condition or '' for condition, _ in _variable('SettingsHelp'))
    strings = _strings('skin.tsv')
    missing = {c.get('id') for c in _control(_root('SkinSettings.xml'), 100)
               if c.get('type') in ('button', 'radiobutton') and 'Control.HasFocus(%s)' % c.get('id') not in helps}
    assert missing <= {'135', '136'}                  # leur nom dit déjà tout
    for _condition, value in _variable('SettingsHelp'):
        number = int(re.match(r'\$LOCALIZE\[(\d+)\]$', value).group(1))
        assert all(strings[number]), number


# --- Page d'une série -------------------------------------------------------------------------------

def test_a_season_with_one_episode_is_not_plural():
    labels = [c.findtext('label') for c in _root('DialogVideoInfo.xml').iter('control')]
    assert '$VAR[SeasonHeading]' in labels and not any('31362' in (label or '') for label in labels)
    (one, single), (other, several) = _variable('SeasonHeading')
    assert one == 'Integer.IsEqual(Container(5020).NumItems,1)' and other is None
    assert single.replace('31371', '31362') == several
    strings = _strings('skin.tsv')
    assert strings[31371] == ('episode', 'épisode') and strings[31362] == ('episodes', 'épisodes')


# --- Épisode suivant --------------------------------------------------------------------------------

@pytest.mark.parametrize('language, wanted', [(0, 'S1 · E2'), (1, 'S1 · É2')])
def test_next_episode_label_follows_the_language(monkeypatch, language, wanted):
    strings = _strings('plugin.tsv')
    monkeypatch.setattr(kodi, 'T', lambda number: strings[number][language])
    rows222._season(monkeypatch, [{'kind': 'episode', 'season': 1, 'episode': 2, 'title': 'Deux',
                                   'aired': '2020-01-01'}])
    assert episodes.next_for(rows222.INFO)['label'] == wanted


def test_an_unreadable_text_does_not_lose_the_next_episode(monkeypatch):
    monkeypatch.setattr(kodi, 'T', lambda number: '')
    rows222._season(monkeypatch, [{'kind': 'episode', 'season': 1, 'episode': 2, 'title': 'Deux',
                                   'aired': '2020-01-01'}])
    found = episodes.next_for(rows222.INFO)
    assert (found['episode'], found['name']) == (2, 'Deux')


# --- Recherche de sous-titres -----------------------------------------------------------------------

def test_subtitle_results_stop_above_the_already_present_message():
    root = _root('DialogSubtitles.xml')
    rows, bar, message = _control(root, 120), _control(root, 73), _control(root, 130)
    row = int(rows.find('itemlayout').get('height'))
    assert _num(rows, 'top') + _num(rows, 'height') <= _num(message, 'top')
    assert _num(rows, 'height') == 7 * row                       # la page de Kodi : inchangée
    assert (_num(bar, 'top'), _num(bar, 'height')) == (_num(rows, 'top'), _num(rows, 'height'))


# --- Page TV, gestionnaire de chaînes, extensions ---------------------------------------------------

def test_tv_page_header_fits_before_the_buttons():
    page = _root('MyPVRChannels.xml')
    header = next(c for c in page.iter('control') if c.findtext('label') == '$VAR[TVHeading]')
    assert _num(header, 'left') + _num(header, 'width') <= _num(_control(page, 7005), 'left')
    (other, with_group), (first, count_only) = _variable('TVHeading')
    assert other == 'Integer.IsGreater(Container(11).CurrentItem,1)' and first is None
    assert 'Container(11).ListItem.Label' in with_group and 'Container(11)' not in count_only
    channels = _strings('skin.tsv')[31019]
    for _code, french, english in iptvorg.CATEGORIES:
        for word, group in ((channels[1], french), (channels[0], english)):
            text = '9999 %s · %s' % (word, group)
            assert _width('font12', text) <= _num(header, 'width'), text


def test_channel_manager_side_buttons_fit():
    root = _root('DialogPVRChannelManager.xml')
    for cid in (35, 31, 30, 34):
        button = _control(root, cid)
        room = _num(button, 'width') - 2 * _num(button, 'textoffsetx', 30)
        texts = list(_label(button))
        if button.findtext('altlabel'):
            texts += CORE[int(re.search(r'\d+', button.findtext('altlabel')).group(0))]
        for text in texts:
            assert _width('font13_semi', text) <= room, (cid, text)


def test_add_on_filters_stop_before_their_switch():
    root = _root('AddonBrowser.xml')
    group = _control(root, 9000)
    for cid in (7, 8):
        button = _control(root, cid)
        # interrupteur de 56, à 8 du bord (CGUIRadioButtonControl::SetPosition), et un peu d'air avant lui
        room = _num(button, 'width') - 30 - 56 - 8 - 16
        for text in _label(button):
            assert _width('font13_semi', text) <= room, (cid, text)
    widths = [_num(c, 'width') for c in group if c.get('type') in ('button', 'radiobutton')]
    assert sum(widths) + _num(group, 'itemgap') * (len(widths) - 1) <= _num(group, 'width')


# --- Accueil sans vStream ---------------------------------------------------------------------------

def test_up_from_the_first_row_returns_to_the_assistant_button():
    for text in ('\n'.join(gen_sections.home_rows()), _text('Includes_Sections.xml')):
        root = ET.fromstring(('<x>%s</x>' % re.sub(r'<\?xml[^>]*\?>', '', text)).encode('utf-8'))
        ups = _control(root, 5011).findall('onup')
        assert [(up.get('condition'), up.text) for up in ups] == [('!System.HasAddon(plugin.video.vstream)', '7000')]
        assert [(up.get('condition'), up.text) for up in _control(root, 5021).findall('onup')] == [(None, '5011')]
    button = _control(_root('Home.xml'), 7000)
    assert button.findtext('ondown') == '5000'


# --- Logos des chaînes ------------------------------------------------------------------------------

def test_channel_logos_use_a_label_that_kodi_knows():
    """ListItem.ChannelLogo n'existe pas dans Kodi 21 (GUIInfoManager.cpp) : image vide, partout."""
    for path in glob.glob(os.path.join(SKIN, '*.xml')):
        assert 'channellogo' not in _text(os.path.basename(path)).lower(), path
    for name, count in (('DialogPVRChannelsOSD.xml', 2), ('DialogPVRInfo.xml', 1), ('MyPVRGuide.xml', 1)):
        logos = [c for c in _root(name).iter('control') if c.find('texture') is not None
                 and c.findtext('texture') == LOGO and c.find('texture').get('fallback') == 'channel_fallback.png']
        assert len(logos) == count, name
        if name != 'DialogPVRChannelsOSD.xml':       # liste sur l'image : le nom est écrit à côté du logo
            assert logos[0].findtext('visible') == HAS_LOGO
    assert os.path.exists(os.path.join(ROOT, 'skin.raketaflow', 'media', 'channel_fallback.png'))


def test_guide_header_shows_the_name_only_without_a_logo():
    names = [c for c in _root('MyPVRGuide.xml').iter('control')
             if c.findtext('label') == '$INFO[ListItem.ChannelName]' and c.findtext('font') == 'font20_title']
    assert [c.findtext('visible') for c in names] == ['!' + HAS_LOGO]
