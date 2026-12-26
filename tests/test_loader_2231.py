# -*- coding: utf-8 -*-
"""Chargement « atome » (2.23.1) : le logo Raketa, trois électrons autour, et le mot « Chargement… »."""
import glob
import os
import re
import sys
import xml.etree.ElementTree as ET

ROOT = os.path.join(os.path.dirname(__file__), '..')
SKIN = os.path.join(ROOT, 'skin.raketaflow')
XML = os.path.join(SKIN, '1080i')
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import make_loader  # noqa: E402


def _orbits():
    """(fichier, left, top, zoom, jeu) de chaque chargement affiché."""
    found = []
    for path in sorted(glob.glob(os.path.join(XML, '*.xml'))):
        for include in ET.parse(path).iter('include'):
            if include.get('content') == 'RaketaOrbit':
                params = {p.get('name'): p.text or p.get('value') or '' for p in include.iter('param')}
                found.append((os.path.basename(path), int(params['left']), int(params['top']), int(params['zoom']),
                              params.get('set', '')))
    return found


def _label(root, number):
    for control in root.iter('control'):
        if control.get('type') == 'label' and control.findtext('label') == '$LOCALIZE[%d]' % number:
            return {name: int(control.findtext(name)) for name in ('left', 'top', 'width', 'height')}


def test_the_generated_file_is_up_to_date(tmp_path, monkeypatch):
    target = tmp_path / 'loader.xml'
    monkeypatch.setattr(make_loader, 'XML', str(target))
    make_loader.skin()
    with open(os.path.join(XML, 'Includes_Loader.xml'), encoding='utf-8') as handle:
        assert handle.read() == target.read_text(encoding='utf-8')


def test_every_picture_of_the_loader_exists():
    with open(os.path.join(XML, 'Includes_Loader.xml'), encoding='utf-8') as handle:
        names = set(re.findall(r'loader/([\w$.\[\]]+\.png)', handle.read()))
    assert names
    for prefix in {one[4] for one in _orbits()} | {''}:
        for name in names:
            assert os.path.exists(os.path.join(SKIN, 'media', 'loader', name.replace('$PARAM[set]', prefix))), name
    assert 'Includes_Loader.xml' in open(os.path.join(XML, 'Includes.xml'), encoding='utf-8').read()


def test_all_electrons_turn_together():
    """Une boucle de Kodi repart quand son animation finit : toutes doivent durer un tour exactement."""
    root = ET.parse(os.path.join(XML, 'Includes_Loader.xml')).getroot()
    loops = [one for one in root.iter('animation') if one.get('loop') == 'true']
    assert len(loops) == 15                          # 3 électrons, traînées comprises, derrière et devant ; 3 fondus
    for loop in loops:
        ends = [int(e.get('delay', 0)) + int(e.get('time')) for e in loop.iter('effect')]
        assert max(ends) == make_loader.PERIOD


def test_the_loader_over_the_video_is_in_the_middle_with_its_word():
    left, top, zoom = [one[1:4] for one in _orbits() if one[0] == 'Custom_1180_RaketaStall.xml'][0]
    side = make_loader.SIZE * zoom / 100.0
    assert (left + side / 2, top + side / 2) == (960, 540)
    root = ET.parse(os.path.join(XML, 'Custom_1180_RaketaStall.xml')).getroot()
    for number in (31281, 31282):                    # « Chargement… », « Connexion perdue »
        word = _label(root, number)
        assert word['left'] + word['width'] / 2 == 960 and top + side <= word['top'] + 10 < top + side + 60


def test_the_waiting_dialog_says_loading_too():
    left, top, zoom = [one[1:4] for one in _orbits() if one[0] == 'DialogBusy.xml'][0]
    side = make_loader.SIZE * zoom / 100.0
    word = _label(ET.parse(os.path.join(XML, 'DialogBusy.xml')).getroot(), 31001)
    assert left + side / 2 == word['left'] + word['width'] / 2 == 960 and word['top'] >= top + side


def test_no_loader_is_cut_by_its_list():
    """Kodi coupe les images d'un grouplist à leur taille d'avant le zoom : la zone doit être plus haute."""
    root = ET.parse(os.path.join(XML, 'Startup.xml')).getroot()
    lists = [one for one in root.iter('control') if one.get('type') == 'grouplist'
             and any(i.get('content') == 'RaketaOrbit' for i in one.iter('include'))]
    assert len(lists) == 1
    top = int([p for p in lists[0].iter('param') if p.get('name') == 'top'][0].text)
    assert top + make_loader.SIZE <= int(lists[0].findtext('height'))


def test_the_skip_button_stays_above_the_time_bar():
    bar = min(int(one.findtext('top')) for one in ET.parse(os.path.join(XML, 'DialogSeekBar.xml')).getroot().iter('control'))
    skip = os.path.join(ROOT, 'plugin.video.raketaflow', 'resources', 'skins', 'default', '1080i', 'raketa-skip.xml')
    for control in ET.parse(skip).getroot().iter('control'):
        if control.findtext('top'):
            assert int(control.findtext('top')) + int(control.findtext('height')) < bar


def test_no_selected_button_blinks():
    """Kodi fait varier sans arrêt la transparence d'un bouton sélectionné (« pulseonselect », oui par
    défaut) : sur une vidéo, « Passer l'intro » avait l'air de clignoter."""
    folder = os.path.join(ROOT, 'plugin.video.raketaflow', 'resources', 'skins', 'default', '1080i')
    for path in glob.glob(os.path.join(folder, '*.xml')):
        for control in ET.parse(path).getroot().iter('control'):
            if control.get('type') in ('button', 'togglebutton', 'radiobutton') and control.findtext('texturefocus'):
                assert control.findtext('pulseonselect') == 'false', (os.path.basename(path), control.get('id'))
    defaults = {one.get('type'): one for one in ET.parse(os.path.join(XML, 'Includes.xml')).getroot().iter('default')}
    for kind in ('button', 'togglebutton', 'radiobutton', 'edit', 'spincontrolex', 'sliderex'):
        assert defaults[kind].findtext('pulseonselect') == 'false', kind


def test_the_search_steps_leave_with_their_texts():
    """La vidéo est prête : les textes sont effacés, puis la fenêtre s'efface en 0,25 s. Les étapes
    restaient, revenues à « Recherche du titre » avec une barre vide."""
    root = ET.parse(os.path.join(XML, 'Custom_1182_RaketaLoading.xml')).getroot()
    steps = [one for one in root.iter('control') if one.get('type') == 'group'
             and any(label.findtext('label') == '$VAR[LoadingStep1]' for label in one.findall('control/control'))]
    assert len(steps) == 1
    assert steps[0].findtext('visible') == ('!String.IsEmpty(Window(Home).Property(raketa.loading.title)) + '
                                            'String.IsEmpty(Window(Home).Property(raketa.loading.simple))')


def test_rounded_pictures_stay_rounded():
    """Une affiche recadrée dans une carte large perdait ses coins ronds : Kodi recadrait aussi le masque."""
    places = glob.glob(os.path.join(XML, '*.xml'))
    places += glob.glob(os.path.join(ROOT, 'plugin.video.raketaflow', 'resources', 'skins', '**', '*.xml'), recursive=True)
    seen = 0
    for path in places:
        for control in ET.parse(path).iter('control'):
            texture, aspect = control.find('texture'), control.find('aspectratio')
            if texture is None or not texture.get('diffuse') or aspect is None or aspect.text != 'scale':
                continue
            seen += 1
            assert aspect.get('scalediffuse') == 'false', (os.path.basename(path), texture.text)
    assert seen >= 9
