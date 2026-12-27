# -*- coding: utf-8 -*-
"""2.25.5 : l'apparence ne fait plus travailler Kodi pour rien, et n'emploie que ce que Kodi 21 connaît."""
import glob
import os
import re
import xml.etree.ElementTree as ET

ROOT = os.path.join(os.path.dirname(__file__), '..')
SKIN = os.path.join(ROOT, 'skin.raketaflow', '1080i')
WINDOWS = os.path.join(ROOT, 'plugin.video.raketaflow', 'resources', 'skins', 'default', '1080i')
FILES = sorted(glob.glob(SKIN + '/*.xml') + glob.glob(WINDOWS + '/*.xml'))


def _read(path):
    with open(path, encoding='utf-8') as handle:
        return re.sub(r'<!--.*?-->', '', handle.read(), flags=re.S)


def test_an_empty_progress_bar_keeps_a_width():
    """Barre à 0 % sans bord : sa largeur passe de 0 à celle de l'image à chaque image affichée, et Kodi redessine
    tout l'écran sans arrêt (l'accueil au repos prenait 2,5 cœurs avec un téléchargement en attente)."""
    seen = 0
    for path in FILES:
        for tag in re.findall(r'<midtexture\b[^>]*>', _read(path)):
            seen += 1
            border = re.search(r'border="([^"]+)"', tag)
            assert border and int(border.group(1).split(',')[0]) >= 1, (os.path.basename(path), tag)
    assert seen >= 9


def test_the_guide_shows_whole_channel_lines_only():
    """Une ligne coupée en bas du guide : Kodi la jette et la refait à chaque image, logo compris."""
    text = _read(os.path.join(SKIN, 'MyPVRGuide.xml'))
    grid = re.search(r'<control type="epggrid" id="50">.*?</control>\s*<include>', text, re.S).group(0)
    height = int(re.search(r'<height>(\d+)</height>', grid).group(1))
    ruler = int(re.search(r'<rulerlayout height="(\d+)"', grid).group(1))
    line = int(re.search(r'<channellayout height="(\d+)"', grid).group(1))
    assert (height - ruler) % line == 0 and (height - ruler) // line >= 7


def test_no_condition_that_kodi_21_removed():
    gone = re.compile(r'Player\.(DisplayAfterSeek|ShowCodec|HasMusic)\b', re.I)
    for path in FILES:
        assert not gone.search(_read(path)), os.path.basename(path)


def test_the_picture_format_message_is_shown():
    """Touche « format » de la télécommande : Kodi remplit les lignes 10 à 12 et montre le groupe 0."""
    text = _read(os.path.join(SKIN, 'VideoFullScreen.xml'))
    group = re.search(r'<control type="group" id="0">(.*)</control>\s*</controls>', text, re.S).group(1)
    assert all('<control type="label" id="%d">' % n in group for n in (10, 11, 12))
    assert '<visible>' not in group


def test_home_is_laid_out_again_when_the_language_changes():
    text = _read(os.path.join(SKIN, 'Includes_Sections.xml'))
    block = re.search(r'<include name="HomeDefaultSection">(.*?)</include>', text, re.S).group(1)
    lines = re.findall(r'<onload[^>]*>.*?</onload>', block)
    marks = [line for line in lines if 'raketa.lang,' in line or 'raketa.layout,' in line]
    assert lines[-2:] == marks and 'SetProperty(raketa.lang,$INFO[System.Language],home)' in marks[0]
    assert all('!String.IsEqual(Window(Home).Property(raketa.lang),System.Language)' in line for line in lines[:-2])


def test_the_keyboard_keeps_the_margin_of_the_screen():
    """Touches de droite à 10 px du bord : coupées sur une TV qui rogne l'image."""
    keyboard = ET.parse(os.path.join(SKIN, 'DialogKeyboard.xml'))
    keys = [c for c in keyboard.iter('control') if c.get('type') == 'button' and c.find('left') is not None]
    ends = [int(c.findtext('left')) + int(c.findtext('width')) for c in keys]
    assert len(ends) == 8 and max(ends) == 1870
    assert min(int(c.findtext('left')) for c in keys) > 50 + 13 * 110 - 8      # rangée de 13 touches à gauche
