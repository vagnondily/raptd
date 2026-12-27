"""Écrit, dans le style Raketa Flow, les fenêtres de Kodi dont le skin n'a pas besoin au quotidien
(musique, photos, jeux, profils, calibrage de l'écran, enregistrements…).

Pourquoi : quand un skin n'a pas le fichier d'une fenêtre, Kodi lui donne un numéro invalide pour
toute la session ; la deuxième ouverture de cette fenêtre peut alors faire planter Kodi. Chaque
fenêtre de Kodi 21 doit donc exister, même simple.

Les numéros de contrôle (ceux que le code de Kodi utilise) sont relevés dans les fichiers du skin
Estuary de Kodi 21 (même licence GPL-2.0), passés en argument :
    python3 tools/gen_fallback_windows.py <dossier xml d'Estuary>
"""
import os
import re
import sys
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, '..', 'skin.raketaflow', '1080i')

MEDIA = {  # fenêtres de navigation : liste 50 et en-tête
    'MyPics': '$LOCALIZE[1]', 'MyMusicNav': '$LOCALIZE[2]', 'MyPrograms': '$LOCALIZE[24001]',
    'MyGames': '$LOCALIZE[35049]', 'MyPlaylist': '$LOCALIZE[13350]', 'MyFavourites': '$LOCALIZE[1036]',
    'MyPVRRecordings': '$LOCALIZE[19017]', 'MyPVRTimers': '$LOCALIZE[19040]',
}
SKIP_TYPES = {'group', 'grouplist', 'scrollbar', 'image', 'multiimage', 'fadelabel', 'rss'}
LIST_TYPES = {'list', 'panel', 'fixedlist', 'wraplist'}


ESTUARY_STRINGS = {31019: 31300, 31020: 31301, 31028: 31302, 31029: 31303, 31032: 31304, 31033: 31305, 31041: 31306, 31042: 31307, 31043: 31308, 31056: 31309, 31057: 31310, 31058: 31311, 31065: 31312, 31066: 31313, 31072: 31314, 31073: 31315, 31074: 31315, 31098: 31316, 31103: 31317, 31117: 31318, 31154: 31319, 31155: 31320}


def clean(text):
    """Libellé utilisable ici : sans variables d'Estuary, et ses textes à lui remplacés par les nôtres."""
    text = text or ''
    text = re.sub(r'\$LOCALIZE\[(3[0-9]{4})\]',
                  lambda m: '$LOCALIZE[%d]' % ESTUARY_STRINGS[int(m.group(1))] if int(m.group(1)) in ESTUARY_STRINGS else '',
                  text)
    text = re.sub(r'\$VAR\[[^\]]*\]', '', text)
    text = re.sub(r'\$PARAM\[[^\]]*\]', '', text)
    return text.strip()


def controls_of(path):
    """Contrôles numérotés d'une fenêtre Estuary, dans l'ordre : (type, id, libellé, libellé bis)."""
    root = ET.parse(path).getroot()
    found, seen = [], set()

    def walk(node):
        for child in node:
            if child.tag == 'control':
                cid = child.get('id')
                kind = child.get('type')
                if cid and cid not in seen and kind not in SKIP_TYPES:
                    seen.add(cid)
                    found.append((kind, cid, clean(child.findtext('label')), clean(child.findtext('altlabel'))))
                walk(child)
            elif child.tag == 'include' and child.get('content'):
                params = {p.get('name'): p.get('value') for p in child.findall('param')}
                if params.get('list_id') and params['list_id'] not in seen:
                    seen.add(params['list_id'])
                    found.append(('list', params['list_id'], '', ''))
                if params.get('id') and params['id'] not in seen:
                    seen.add(params['id'])
                    found.append(('button', params['id'], clean(params.get('label')), ''))
            else:
                walk(child)
    walk(root)
    return found


def esc(text):
    return text.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')


def list_xml(cid, kind, left, top, width, height, onleft='', onright=''):
    kind = 'list' if kind == 'fixedlist' else kind
    nav = (('<onleft>%s</onleft>' % onleft) if onleft else '') + (('<onright>%s</onright>' % onright) if onright else '')
    back = '''<control type="image"><left>0</left><top>2</top><width>{w}</width><height>76</height>
              <texture border="16">rounded.png</texture><colordiffuse>{bg}</colordiffuse>{vis}</control>
            <control type="image"><left>12</left><top>10</top><width>60</width><height>60</height>
              <aspectratio>keep</aspectratio><texture background="true">$INFO[ListItem.Icon]</texture></control>
            '''
    text = '''<control type="label"><left>88</left><top>2</top><width>{lw}</width><height>76</height><aligny>center</aligny>
              <font>font13_semi</font><label>$INFO[ListItem.Label]</label><textcolor>{tc}</textcolor>{sc}</control>
            <control type="label"><left>88</left><top>2</top><width>{lw}</width><height>76</height><aligny>center</aligny>
              <align>right</align><font>font12</font><label>$INFO[ListItem.Label2]</label><textcolor>{sub}</textcolor></control>'''
    w, lw = width, width - 110
    plain = text.format(lw=lw, tc='text', sc='', sub='dim')
    nf = back.format(w=w, bg='panel2', vis='') + plain
    # Texte sombre seulement quand la ligne est blanche : la ligne choisie d'une liste quittée est grise.
    f = (back.format(w=w, bg='focus', vis='<visible>Control.HasFocus(%s)</visible>' % cid)
         + '<control type="group"><visible>!Control.HasFocus(%s)</visible>%s</control>\n            ' % (cid, plain)
         + '<control type="group"><visible>Control.HasFocus(%s)</visible>%s</control>'
         % (cid, text.format(lw=lw, tc='focustext', sc='<scroll>true</scroll>', sub='FF3A4152')))
    f = ('<control type="image"><left>0</left><top>2</top><width>%d</width><height>76</height>'
         '<texture border="16">rounded.png</texture><colordiffuse>line</colordiffuse>'
         '<visible>!Control.HasFocus(%s)</visible></control>' % (w, cid)) + f
    orient = '<orientation>vertical</orientation>' if kind == 'panel' else ''
    return '''      <control type="%s" id="%s">
        <left>%d</left><top>%d</top><width>%d</width><height>%d</height>%s%s<scrolltime>150</scrolltime>
        <itemlayout height="82" width="%d">
            %s
        </itemlayout>
        <focusedlayout height="82" width="%d">
            %s
        </focusedlayout>
      </control>
''' % (kind, cid, left, top, width, height, nav, orient, width, nf, width, f)


NOT_PLUGIN = 'String.IsEmpty(Container.PluginName)'
# Boutons que Kodi ne remplit pas : fenêtre -> numéro -> (action, visible seulement si).
CLICKS = {
    'LoginScreen': {'20': ('ActivateWindow(ShutdownMenu)', '')},
    'MyMusicNav': {'619': ('UpdateLibrary(music)', '!Container.Content(addons) + ' + NOT_PLUGIN),
                   '612': ('ActivateWindow(musicplaylist)', 'Integer.IsGreater(Playlist.Length(music),0)')},
}
for _name, _kind in (('MyMusicNav', 'audio'), ('MyPics', 'image'), ('MyPrograms', 'executable'), ('MyGames', 'game')):
    CLICKS.setdefault(_name, {}).update({
        '621': ('ActivateWindow(addonbrowser,addons://more/%s/,return)' % _kind, 'Container.Content(addons)'),
        '624': ('Addon.OpenSettings($INFO[Container.PluginName])', '!' + NOT_PLUGIN)})
# Boutons d'Estuary sans rôle ici.
DROPPED = {'MyMusicNav': ('622',), 'MyWeather': ('20', '10000', '20000', '20001')}


def clicks(name, text):
    """Donne leur action aux boutons que Kodi ne remplit pas, et retire ceux qui ne servent à rien."""
    for cid in DROPPED.get(name, ()):
        text = re.sub(r' *<control type="button" id="%s">.*?</control>\n' % cid, '', text)
    for cid, (action, visible) in CLICKS.get(name, {}).items():
        extra = '<onclick>%s</onclick>' % action + ('<visible>%s</visible>' % visible if visible else '')
        text = re.sub(r'(<control type="(?:toggle)?button" id="%s">.*?)</control>' % cid,
                      lambda m: m.group(1) + extra + '</control>', text, count=1)
    return text


def item_xml(kind, cid, label, altlabel, width):
    if kind == 'label':
        return ('        <control type="label" id="%s"><width>%d</width><height>50</height><font>font12</font>'
                '<textcolor>dim</textcolor><label>%s</label></control>\n' % (cid, width, esc(label)))
    if kind == 'textbox':
        return ('        <control type="textbox" id="%s"><width>%d</width><height>200</height><font>font12</font>'
                '<textcolor>dim</textcolor><label>%s</label></control>\n' % (cid, width, esc(label)))
    if kind in ('slider', 'sliderex', 'spincontrol', 'spincontrolex', 'button', 'radiobutton',
                'togglebutton', 'edit', 'colorbutton'):
        if kind == 'slider':
            kind = 'sliderex'
        if kind == 'spincontrol':
            kind = 'spincontrolex'
        if kind == 'colorbutton':
            kind = 'button'
        alt = '<altlabel>%s</altlabel>' % esc(altlabel) if altlabel and kind == 'togglebutton' else ''
        return ('        <control type="%s" id="%s"><width>%d</width><height>72</height><label>%s</label>%s</control>\n'
                % (kind, cid, width, esc(label), alt))
    return ''


def action_xml(cid, label, action, visible, width, window):
    """Bouton dont le skin déclare lui-même l'action : la fenêtre se ferme, puis l'action se voit derrière."""
    return ('        <control type="button" id="%s"><width>%d</width><height>72</height><label>%s</label>\n'
            '          <pulseonselect>false</pulseonselect><onclick>Dialog.Close(%s,true)</onclick>'
            '<onclick>%s</onclick>%s</control>\n'
            % (cid, width, esc(label), window, esc(action),
               '\n          <visible>%s</visible>' % visible if visible else ''))


def dialog(name, controls, title=''):
    window, actions = ACTIONS.get(name, ('', {}))
    lists = [c for c in controls if c[0] in LIST_TYPES]
    others = [c for c in controls if c[0] not in LIST_TYPES]
    has_list = bool(lists)
    width = 1500 if has_list else 1000
    left = (1920 - width) // 2
    first = (lists[0][1] if lists else (next((c[1] for c in others if c[0] not in ('label', 'textbox')), '9001')))
    if name == 'VideoOSDBookmarks':
        first = '9001'           # sans aucun signet, la liste ne prend pas la main : les flèches ne faisaient rien
    out = ['''<?xml version="1.0" encoding="UTF-8"?>
<!-- %s : fenêtre de Kodi peu utilisée dans Raketa Flow, présente pour que Kodi puisse toujours l'ouvrir.
     Écrite par tools/gen_fallback_windows.py (numéros de contrôle de Kodi 21). -->
<window>
  <defaultcontrol always="true">%s</defaultcontrol>
  <depth>0.52</depth>
  <controls>
    <control type="group">
      <left>%d</left><top>70</top>
      <include content="DialogFrame">
        <param name="width" value="%d" />
        <param name="height" value="940" />
      </include>
      <control type="label">
        <left>44</left><top>26</top><width>%d</width><height>60</height>
        <font>font20_title</font><textcolor>text</textcolor><label>%s</label>
      </control>
''' % (name, first, left, width, width - 88, title)]
    if has_list:
        lw = 840
        top, height = 110, 800 // max(1, len(lists))
        for i, (kind, cid, _, _) in enumerate(lists):
            out.append(list_xml(cid, kind, 40, top + i * height, lw, height - 10, onright=9001))
        gl, gw = 40 + lw + 30, width - lw - 110
    else:
        gl, gw = 40, width - 80
    out.append('''      <control type="grouplist" id="9001">
        <left>%d</left><top>110</top><width>%d</width><height>800</height>
        <itemgap>10</itemgap><orientation>vertical</orientation>%s
''' % (gl, gw, ('<onleft>%s</onleft>' % lists[0][1]) if has_list else ''))
    for kind, cid, label, alt in others:
        out.append(action_xml(cid, *(actions[cid] + (gw, window))) if cid in actions
                   else item_xml(kind, cid, label, alt, gw))
    out.append('      </control>\n    </control>\n  </controls>\n</window>\n')
    return ''.join(out)


def media(name, header, controls):
    extra = [c for c in controls if c[0] not in LIST_TYPES and c[0] not in ('label', 'textbox')
             and c[1] not in ('50',)]
    out = ['''<?xml version="1.0" encoding="UTF-8"?>
<!-- %s : fenêtre de navigation de Kodi peu utilisée dans Raketa Flow (liste 50).
     Écrite par tools/gen_fallback_windows.py. -->
<window>
  <defaultcontrol always="true">50</defaultcontrol>
  <views>50</views>
  <controls>
    <include>Background</include>
    <control type="image">
      <left>0</left><top>0</top><width>1920</width><height>1080</height>
      <texture>white.png</texture><colordiffuse>E6080B16</colordiffuse>
    </control>
    <control type="label">
      <left>120</left><top>36</top><width>1200</width><height>60</height>
      <font>font20_title</font><textcolor>text</textcolor><label>%s</label>
    </control>
    <control type="label">
      <left>120</left><top>92</top><width>1500</width><height>36</height>
      <font>font12</font><textcolor>mute</textcolor>
      <label>$INFO[Container.FolderName]$INFO[Container.NumItems,  ·  ]</label>
    </control>
    <control type="label" id="29"><visible>false</visible></control>
    <control type="label" id="30"><visible>false</visible></control>
''' % (name, header)]
    out.append(list_xml('50', 'list', 120, 160, 1180, 880, onright=9001 if extra else ''))
    if extra:
        out.append('''    <control type="grouplist" id="9001">
      <left>1360</left><top>160</top><width>440</width><height>880</height>
      <itemgap>10</itemgap><orientation>vertical</orientation><onleft>50</onleft>
''')
        for kind, cid, label, alt in extra:
            out.append(item_xml(kind, cid, label, alt, 440))
        out.append('    </control>\n')
    out.append('  </controls>\n</window>\n')
    return ''.join(out)


def now_playing(name, extra=''):
    return '''<?xml version="1.0" encoding="UTF-8"?>
<!-- %s : écran de lecture audio / jeu, simple. Écrit par tools/gen_fallback_windows.py. -->
<window>
  <controls>
%s    <control type="image">
      <left>0</left><top>760</top><width>1920</width><height>320</height>
      <texture>white.png</texture><colordiffuse>CC080B16</colordiffuse>
    </control>
    <control type="image">
      <left>80</left><top>800</top><width>220</width><height>220</height>
      <aspectratio>keep</aspectratio><texture background="true">$INFO[Player.Art(thumb)]</texture>
    </control>
    <control type="label">
      <left>340</left><top>820</top><width>1500</width><height>60</height>
      <font>font20_title</font><textcolor>text</textcolor><label>$VAR[NowPlayingTitle]</label>
    </control>
    <control type="label">
      <left>340</left><top>880</top><width>1500</width><height>40</height>
      <font>font13</font><textcolor>dim</textcolor><label>$VAR[NowPlayingDetail]</label>
    </control>
    <control type="progress">
      <left>340</left><top>950</top><width>1300</width><height>10</height>
      <info>Player.Progress</info>
    </control>
    <control type="label">
      <left>1660</left><top>935</top><width>200</width><height>40</height><align>right</align>
      <font>font12</font><textcolor>dim</textcolor><label>$INFO[Player.Time]$INFO[Player.Duration, / ]</label>
    </control>
  </controls>
</window>
''' % (name, extra)


def player_controls(name, wid):
    buttons = (('$LOCALIZE[31321]', 'PlayerControl(Previous)'), ('$LOCALIZE[31322]', 'PlayerControl(Play)'),
               ('$LOCALIZE[31053]', 'PlayerControl(Stop)'), ('$LOCALIZE[31087]', 'PlayerControl(Next)'),
               ('$LOCALIZE[31323]', 'PlayerControl(Random)'), ('$LOCALIZE[31324]', 'PlayerControl(Repeat)'))
    # (sans numéro, un bouton n'est pas accessible avec les flèches)
    items = ''.join('        <control type="button" id="%d"><width>240</width><height>72</height><label>%s</label>'
                    '<align>center</align><textoffsetx>0</textoffsetx><onclick>%s</onclick></control>\n' % ((9001 + n,) + b)
                    for n, b in enumerate(buttons))
    return '''<?xml version="1.0" encoding="UTF-8"?>
<!-- %s : commandes de lecture simples. Écrit par tools/gen_fallback_windows.py. -->
<window>
  <defaultcontrol always="true">%s</defaultcontrol>
  <depth>0.52</depth>
  <controls>
    <control type="group">
      <left>160</left><top>820</top>
      <control type="image">
        <left>0</left><top>0</top><width>1600</width><height>140</height>
        <texture border="16">rounded.png</texture><colordiffuse>panel</colordiffuse>
      </control>
      <control type="grouplist" id="%s">
        <left>30</left><top>34</top><width>1540</width><height>72</height>
        <itemgap>16</itemgap><orientation>horizontal</orientation><align>center</align>
%s      </control>
    </control>
  </controls>
</window>
''' % (name, wid, wid, items)


SPECIAL = {
    'MusicVisualisation': lambda c: now_playing('MusicVisualisation', '''    <control type="visualisation" id="2">
      <left>0</left><top>0</top><width>1920</width><height>1080</height>
    </control>
'''),
    'SlideShow': lambda c: '''<?xml version="1.0" encoding="UTF-8"?>
<!-- SlideShow : Kodi affiche lui-même les photos. -->
<window>
  <controls />
</window>
''',
    'GameOSD': lambda c: player_controls('GameOSD', 9000),
    'MusicOSD': lambda c: player_controls('MusicOSD', 9000),
    'PlayerControls': lambda c: player_controls('PlayerControls', 9000),
    'SettingsScreenCalibration': lambda c: '''<?xml version="1.0" encoding="UTF-8"?>
<!-- Calibrage de l'écran (Réglages → Affichage). Kodi déplace lui-même les repères 8 9 10 11 12. -->
<window>
  <defaultcontrol>8</defaultcontrol>
  <controls>
    <control type="mover" id="8"><left>0</left><top>0</top><width>100</width><height>100</height>
      <texturefocus colordiffuse="accent">pill.png</texturefocus><texturenofocus colordiffuse="dim">pill.png</texturenofocus></control>
    <control type="mover" id="9"><left>1820</left><top>980</top><width>100</width><height>100</height>
      <texturefocus colordiffuse="accent">pill.png</texturefocus><texturenofocus colordiffuse="dim">pill.png</texturenofocus></control>
    <control type="resize" id="11"><left>910</left><top>490</top><width>100</width><height>100</height>
      <texturefocus colordiffuse="accent">pill.png</texturefocus><texturenofocus colordiffuse="dim">pill.png</texturenofocus></control>
    <control type="mover" id="10"><left>760</left><top>950</top><width>400</width><height>40</height>
      <texturefocus colordiffuse="accent">white.png</texturefocus><texturenofocus colordiffuse="dim">white.png</texturenofocus></control>
    <control type="mover" id="12"><left>910</left><top>330</top><width>100</width><height>40</height>
      <texturefocus colordiffuse="accent">rounded.png</texturefocus><texturenofocus colordiffuse="line">rounded.png</texturenofocus></control>
    <control type="label"><left>300</left><top>120</top><width>1320</width><height>50</height><align>center</align>
      <font>font14_bold</font><textcolor>text</textcolor><label>$LOCALIZE[214]</label></control>
    <control type="label" id="2"><left>300</left><top>180</top><width>1320</width><height>40</height><align>center</align>
      <font>font13</font><textcolor>text</textcolor></control>
    <control type="label" id="3"><left>300</left><top>220</top><width>1320</width><height>40</height><align>center</align>
      <font>font12</font><textcolor>dim</textcolor></control>
    <control type="label" id="4"><left>300</left><top>260</top><width>1320</width><height>40</height><align>center</align>
      <font>font12</font><textcolor>dim</textcolor></control>
  </controls>
</window>
''',
}

# Touche N dans le guide TV : Kodi ne remplit pas ces boutons, c'est au skin de dire quoi faire
# (fenêtre : numéro -> texte de Kodi, action, condition).
ACTIONS = {
    'DialogPVRGuideControls': ('PVRGuideControls', {
        '600': ('$LOCALIZE[19063]', 'PVR.EpgGridControl(FirstProgramme)', ''),
        '601': ('$LOCALIZE[19317]', 'PVR.EpgGridControl(-12)', ''),
        '602': ('$LOCALIZE[19070]', 'PVR.EpgGridControl(CurrentProgramme)', ''),
        '603': ('$LOCALIZE[19318]', 'PVR.EpgGridControl(+12)', ''),
        '604': ('$LOCALIZE[19064]', 'PVR.EpgGridControl(LastProgramme)', ''),
        '605': ('$LOCALIZE[19288]', 'PVR.EpgGridControl(SelectDate)', ''),
        '70040': ('$LOCALIZE[19322]', 'PVR.EpgGridControl(FirstChannel)', ''),
        '70041': ('$LOCALIZE[19323]', 'PVR.EpgGridControl(PlayingChannel)',
                  'PVR.IsPlayingTV | PVR.IsPlayingRadio | PVR.IsPlayingEpgTag'),
        '70042': ('$LOCALIZE[19324]', 'PVR.EpgGridControl(LastChannel)', ''),
        '70043': ('$LOCALIZE[19319]', 'PVR.EpgGridControl(PreviousGroup)', ''),
        '70044': ('$LOCALIZE[19320]', 'PVR.EpgGridControl(NextGroup)', ''),
        '70045': ('$LOCALIZE[19321]', 'PVR.EpgGridControl(SelectGroup)', ''),
    }),
}

TITLES = {
    'DialogMusicInfo': '$INFO[ListItem.Label]', 'DialogPictureInfo': '$LOCALIZE[13406]',
    'DialogVideoManager': '$INFO[ListItem.Label]', 'DialogPVRGuideControls': '$LOCALIZE[19222]',
    'DialogPVRRadioRDSInfo': '$LOCALIZE[29987]', 'DialogGameControllers': '$LOCALIZE[35000]',
    'LoginScreen': '$LOCALIZE[9]', 'SettingsProfile': '$LOCALIZE[13200]',
    'SmartPlaylistEditor': '$LOCALIZE[21432]', 'SmartPlaylistRule': '$LOCALIZE[21420]',
    'VideoOSDBookmarks': '$LOCALIZE[298]', 'MyWeather': '$LOCALIZE[8]',
    'MyMusicPlaylistEditor': '$LOCALIZE[136]',
}
# L'éditeur de liste de lecture montre deux listes côte à côte (fichiers 50, liste 100).


def main(estuary):
    names = sorted(set(MEDIA) | set(SPECIAL) | set(TITLES))
    for name in names:
        src = os.path.join(estuary, name + '.xml')
        controls = controls_of(src) if os.path.exists(src) else []
        if name in SPECIAL:
            text = SPECIAL[name](controls)
        elif name in MEDIA:
            text = media(name, MEDIA[name], controls)
        else:
            text = dialog(name, controls, TITLES[name])
        text = clicks(name, text)
        with open(os.path.join(OUT, name + '.xml'), 'w', encoding='utf-8') as f:
            f.write(text)
        ET.fromstring(text.encode('utf-8'))
        print('%-28s %2d contrôles' % (name, len(controls)))


if __name__ == '__main__':
    main(sys.argv[1])
