"""Écrit les fenêtres TV de Kodi qui manquaient au skin (gestion des chaînes et des groupes,
guide d'une chaîne, recherche dans le guide). Les numéros de contrôle sont ceux que Kodi 21 attend."""
import os, sys
OUT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "skin.raketaflow", "1080i")

def lst(cid, left, top, width, height, label, sub=None, icon=None, extra_nf='', extra_f='',
        onleft=None, onright=None, onup=None, ondown=None, kind='list', h=72):
    nav = ''.join('<%s>%s</%s>' % (k, v, k) for k, v in
                  (('onleft', onleft), ('onright', onright), ('onup', onup), ('ondown', ondown)) if v)
    tx = 28
    ic = ''
    icf = ''
    if icon:
        tx = 100
        ic = ('<control type="image"><left>14</left><top>8</top><width>72</width><height>%d</height>'
              '<aspectratio>keep</aspectratio><texture background="true">%s</texture></control>' % (h - 16, icon))
        icf = ic
    def labels(color, focus):
        out = '<control type="label"><left>%d</left><top>%d</top><width>%d</width><height>%d</height>' \
              '<aligny>center</aligny><font>font13_semi</font><label>%s</label><textcolor>%s</textcolor>%s</control>' % (
                  tx, 2 if not sub else 4, width - tx - 24, (h - 4) if not sub else 38, label, color,
                  '<scroll>true</scroll>' if focus else '')
        if sub:
            out += '<control type="label"><left>%d</left><top>38</top><width>%d</width><height>30</height>' \
                   '<font>font12</font><label>%s</label><textcolor>%s</textcolor></control>' % (
                       tx, width - tx - 24, sub, 'FF3A4152' if focus else 'dim')
        return out
    return '''      <control type="%(kind)s" id="%(cid)s">
        <left>%(left)s</left><top>%(top)s</top><width>%(width)s</width><height>%(height)s</height>
        %(nav)s<scrolltime>150</scrolltime>
        <itemlayout height="%(hh)s" width="%(width)s">
          <control type="image"><left>0</left><top>2</top><width>%(width)s</width><height>%(ih)s</height>
            <texture border="16">rounded.png</texture><colordiffuse>panel2</colordiffuse></control>
          %(extra_nf)s%(ic)s%(lab)s
        </itemlayout>
        <focusedlayout height="%(hh)s" width="%(width)s">
          <control type="image"><left>0</left><top>2</top><width>%(width)s</width><height>%(ih)s</height>
            <texture border="16">rounded.png</texture><colordiffuse>line</colordiffuse>
            <visible>!Control.HasFocus(%(cid)s)</visible></control>
          <control type="image"><left>0</left><top>2</top><width>%(width)s</width><height>%(ih)s</height>
            <texture border="16">rounded.png</texture><colordiffuse>focus</colordiffuse>
            <visible>Control.HasFocus(%(cid)s)</visible></control>
          %(extra_f)s%(icf)s
          <control type="group"><visible>!Control.HasFocus(%(cid)s)</visible>%(lab)s</control>
          <control type="group"><visible>Control.HasFocus(%(cid)s)</visible>%(labf)s</control>
        </focusedlayout>
      </control>
''' % dict(kind=kind, cid=cid, left=left, top=top, width=width, height=height, nav=nav, hh=h + 6, ih=h,
           extra_nf=extra_nf, extra_f=extra_f, ic=ic, icf=icf, lab=labels('text', False),
           labf=labels('focustext', True))

def head(title, width, height, left, top, default):
    return '''<?xml version="1.0" encoding="UTF-8"?>
<!-- %s -->
<window>
  <defaultcontrol always="true">%s</defaultcontrol>
  <depth>0.52</depth>
  <controls>
    <control type="group">
      <left>%s</left><top>%s</top>
      <include content="DialogFrame">
        <param name="width" value="%s" />
        <param name="height" value="%s" />
      </include>
''' % (title, default, left, top, width, height)

TAIL = '''    </control>
  </controls>
</window>
'''
# Avec le gros bouton « Fermer » du mode tactile (téléphone).
TAIL_TOUCH = TAIL.replace('  </controls>', '    <include content="TouchClose" />\n  </controls>')

def title(label, width, sublabel=''):
    s = '''      <control type="label">
        <left>44</left><top>26</top><width>%d</width><height>60</height>
        <font>font20_title</font><textcolor>text</textcolor><label>%s</label>
      </control>
''' % (width - 88, label)
    if sublabel:
        s += '''      <control type="label">
        <left>44</left><top>34</top><width>%d</width><height>50</height>
        <font>font12</font><align>right</align><textcolor>dim</textcolor><label>%s</label>
      </control>
''' % (width - 88, sublabel)
    return s

def caption(left, top, width, label):
    return '''      <control type="label">
        <left>%d</left><top>%d</top><width>%d</width><height>40</height>
        <font>font12</font><textcolor>dim</textcolor><label>%s</label>
      </control>
''' % (left, top, width, label)

def ctl(kind, cid, label, width, extra=''):
    return '        <control type="%s" id="%s"><width>%d</width><height>72</height><label>%s</label>%s</control>\n' % (
        kind, cid, width, label, extra)

def write(name, text):
    with open(os.path.join(OUT, name), 'w', encoding='utf-8') as f:
        f.write(text)

# Kodi garde ces fenêtres en mémoire : sans ce choix fixe, la flèche revenait au dernier bouton
# pressé (« Annuler », « Par défaut »), et le clic suivant perdait les choix.
FIRST = '''        <!-- Kodi garde cette fenêtre en mémoire : sans ce choix fixe, la flèche revenait au dernier bouton pressé
             (« Annuler », « Par défaut »), et le clic suivant perdait les choix. -->
        <defaultcontrol always="true">%d</defaultcontrol>
'''

# ---------------------------------------------------------------- gestionnaire de chaînes
W, H = 1760, 980
s = head('Gestionnaire de chaînes de Kodi (menu contextuel d\'une chaîne → Gérer…). '
         'Liste 20, réglages 7 8 9 12 13 14, actions 30 31 34 35, OK 4, Appliquer 5, Annuler 6.',
         W, H, 80, 50, 4)
s += title('$LOCALIZE[19199]', W, '$INFO[Container(20).NumItems,, $LOCALIZE[19019]]')
s += caption(44, 100, 700, '$LOCALIZE[19019]')
s += lst(20, 40, 140, 700, 700, '$INFO[ListItem.Property(Number),,  ]$INFO[ListItem.Property(Name)]',
         sub='$INFO[ListItem.Property(ClientName)]', icon='$INFO[ListItem.Property(Icon)]',
         onright=9002, onup=20, ondown=9000,
         extra_nf='<control type="image"><left>660</left><top>27</top><width>20</width><height>20</height>'
                  '<texture>pill.png</texture><colordiffuse>accent</colordiffuse>'
                  '<visible>ListItem.Property(Changed)</visible></control>'
                  '<control type="image"><left>0</left><top>2</top><width>700</width><height>72</height>'
                  '<texture border="16">rounded.png</texture><colordiffuse>B3111523</colordiffuse>'
                  '<visible>!ListItem.Property(ActiveChannel)</visible></control>')
s += caption(790, 100, 560, '$INFO[Container(20).ListItem.Property(Name)]')
s += '''      <control type="grouplist" id="9002">
        <left>786</left><top>140</top><width>560</width><height>700</height>
        <itemgap>10</itemgap><orientation>vertical</orientation>
        <onleft>20</onleft><onright>9003</onright><ondown>9000</ondown>
'''
s += ctl('radiobutton', 7, '$LOCALIZE[19074]', 560)
s += ctl('edit', 8, '$LOCALIZE[19201]', 560)
s += ctl('button', 9, '$LOCALIZE[19202]', 560)
s += ctl('radiobutton', 12, '$LOCALIZE[19206]', 560)
s += ctl('spincontrolex', 13, '$LOCALIZE[19200]', 560)
s += ctl('radiobutton', 14, '$LOCALIZE[19267]', 560)
s += '      </control>\n'
s += '''      <control type="image">
        <left>1400</left><top>140</top><width>310</width><height>180</height>
        <texture border="16">rounded.png</texture><colordiffuse>panel2</colordiffuse>
      </control>
      <control type="image" id="10">
        <left>1420</left><top>155</top><width>270</width><height>150</height>
        <aspectratio>keep</aspectratio><texture background="true">$INFO[Container(20).ListItem.Property(Icon)]</texture>
      </control>
      <control type="grouplist" id="9003">
        <left>1400</left><top>350</top><width>310</width><height>500</height>
        <itemgap>10</itemgap><orientation>vertical</orientation>
        <onleft>9002</onleft><ondown>9000</ondown>
'''
# « Refresh channel logos » (19041) et « Group management » (19205) ne tiennent pas dans 310 px : textes courts.
SIDE = '<textoffsetx>16</textoffsetx>'
s += ctl('button', 35, '$LOCALIZE[31372]', 310, SIDE)
s += ctl('button', 31, '$LOCALIZE[19204]', 310, SIDE)
s += ctl('button', 30, '$LOCALIZE[19146]', 310, SIDE)
s += ctl('togglebutton', 34, '$LOCALIZE[19024]', 310, '<altlabel>$LOCALIZE[19023]</altlabel>' + SIDE)
s += '      </control>\n'
s += '''      <control type="grouplist" id="9000">
''' + FIRST % 4 + '''        <left>40</left><top>870</top><width>1680</width><height>80</height>
        <itemgap>16</itemgap><orientation>horizontal</orientation><align>right</align>
        <onup>20</onup><onleft>20</onleft>
'''
for cid, lab in ((4, '$LOCALIZE[186]'), (5, '$LOCALIZE[14070]'), (6, '$LOCALIZE[222]')):
    s += '        <control type="button" id="%d"><width>300</width><height>72</height><label>%s</label><align>center</align><textoffsetx>0</textoffsetx></control>\n' % (cid, lab)
s += '      </control>\n' + TAIL_TOUCH
write('DialogPVRChannelManager.xml', s)

# ---------------------------------------------------------------- gestionnaire de groupes
s = head('Gestionnaire de groupes de Kodi. Groupes 13, chaînes hors du groupe 11, '
         'dans le groupe 12, libellés 20 21 22, boutons 25 26 27 28 29 34 35.', W, H, 80, 50, 29)
s += title('$LOCALIZE[19205]', W, '$INFO[Container(13).NumItems,, $LOCALIZE[31325]]')
s += caption(44, 100, 520, '$LOCALIZE[31325]')
s += lst(13, 40, 140, 520, 520, '$INFO[ListItem.Label]', sub='$INFO[ListItem.Property(ClientName)]',
         onright=11, onup=13, ondown=9000)
s += '''      <control type="label" id="21">
        <left>604</left><top>100</top><width>540</width><height>40</height>
        <font>font12</font><textcolor>dim</textcolor>
      </control>
'''
s += lst(11, 600, 140, 540, 520, '$INFO[ListItem.ChannelNumberLabel,,  ]$INFO[ListItem.Label]',
         icon='$INFO[ListItem.Icon]', onleft=13, onright=12, onup=11, ondown=9000, h=64)
s += '''      <control type="label" id="22">
        <left>1184</left><top>100</top><width>540</width><height>40</height>
        <font>font12</font><textcolor>dim</textcolor>
      </control>
'''
s += lst(12, 1180, 140, 540, 520, '$INFO[ListItem.ChannelNumberLabel,,  ]$INFO[ListItem.Label]',
         icon='$INFO[ListItem.Icon]', onleft=11, onup=12, ondown=9000, h=64)
s += '''      <control type="label" id="20">
        <left>44</left><top>676</top><width>1680</width><height>50</height>
        <font>font13_semi</font><textcolor>accent</textcolor>
      </control>
'''
# Deux rangées de boutons : en français les libellés sont trop longs pour une seule.
# Numéros de textes propres à Raketa (31325-31328) : ceux d'Estuary (31044-31046,
# 31089) désignent d'autres textes dans ce skin.
ROWS = ((9000, 740, (('button', 29, '$LOCALIZE[186]', 220, ''),
                     ('button', 26, '$LOCALIZE[31326]', 400, ''),
                     ('button', 27, '$LOCALIZE[31327]', 420, ''),
                     ('radiobutton', 25, '$LOCALIZE[19289]', 420, ''))),
        (9001, 826, (('button', 28, '$LOCALIZE[31328]', 420, ''),
                     ('button', 35, '$LOCALIZE[13315]', 460, ''),
                     ('togglebutton', 34, '$LOCALIZE[19174]', 460, '<altlabel>$LOCALIZE[19173]</altlabel>'))))
for gid, top, buttons in ROWS:
    s += '''      <control type="grouplist" id="%d">
%s        <left>40</left><top>%d</top><width>1680</width><height>80</height>
        <itemgap>12</itemgap><orientation>horizontal</orientation>
        <onup>%s</onup><ondown>%s</ondown>
''' % (gid, FIRST % 29 if gid == 9000 else '', top, '13' if gid == 9000 else '9000', '9001' if gid == 9000 else '13')
    for kind, cid, lab, w, extra in buttons:
        s += ('        <control type="%s" id="%d"><width>%d</width><height>72</height><font>font12</font>'
              '<textoffsetx>22</textoffsetx><label>%s</label>%s</control>\n') % (kind, cid, w, lab, extra)
    s += '      </control>\n'
s += TAIL_TOUCH
write('DialogPVRGroupManager.xml', s)

# ---------------------------------------------------------------- guide d'une chaîne
W2, H2 = 1240, 940
s = head('Guide d\'une chaîne (programmes à venir). Liste 11.', W2, H2, 340, 70, 11)
s += title('$LOCALIZE[19069]', W2, '$INFO[Container(11).ListItem.ChannelName]')
s += lst(11, 40, 110, 1160, 520, '$INFO[ListItem.StartTime,[COLOR accent],[/COLOR]  ]$INFO[ListItem.Label]',
         sub='$INFO[ListItem.StartDate]$INFO[ListItem.Genre,  ·  ]', onup=11, ondown=11)
s += '''      <control type="textbox">
        <left>44</left><top>660</top><width>1150</width><height>250</height>
        <font>font12</font><textcolor>dim</textcolor>
        <label>$INFO[Container(11).ListItem.Plot]</label>
        <autoscroll delay="6000" time="3000" repeat="8000">true</autoscroll>
      </control>
''' + TAIL
write('DialogPVRChannelGuide.xml', s)

# ---------------------------------------------------------------- filtre de recherche du guide
s = head('Recherche dans le guide TV : ce qu\'on cherche et où. Les réglages rarement utiles '
         'sont gardés mais cachés : Kodi les lit quand même, avec leurs valeurs par défaut.',
         1240, 900, 340, 90, 9)
s += title('$LOCALIZE[19142]', 1240)
s += '''      <control type="grouplist" id="9001">
        <left>40</left><top>110</top><width>1160</width><height>660</height>
        <itemgap>10</itemgap><orientation>vertical</orientation>
        <ondown>9000</ondown>
'''
s += ctl('edit', 9, '$LOCALIZE[16017]', 1160)
# Textes d'Estuary (Kodi 21) pour chaque numéro : 10 cherche aussi dans les descriptions, 30 ignore les
# programmes terminés.
s += ctl('radiobutton', 10, '$LOCALIZE[19134]', 1160)
s += ctl('spincontrolex', 21, '$LOCALIZE[19141]', 1160)
s += ctl('spincontrolex', 23, '$LOCALIZE[19148]', 1160)
s += ctl('spincontrolex', 18, '$LOCALIZE[515]', 1160)
s += ctl('radiobutton', 30, '$LOCALIZE[19339]', 1160)
for kind, cid, lab in (('radiobutton', 11, '$LOCALIZE[19135]'), ('spincontrolex', 12, '$LOCALIZE[19130]'),
                       ('spincontrolex', 13, '$LOCALIZE[19131]'), ('edit', 14, '$LOCALIZE[19128]'),
                       ('edit', 15, '$LOCALIZE[19129]'), ('edit', 16, '$LOCALIZE[19126]'),
                       ('edit', 17, '$LOCALIZE[19127]'), ('radiobutton', 19, '$LOCALIZE[19121]'),
                       ('radiobutton', 20, '$LOCALIZE[19132]'), ('radiobutton', 22, '$LOCALIZE[19123]'),
                       ('radiobutton', 24, '$LOCALIZE[19124]'), ('radiobutton', 27, '$LOCALIZE[19125]'),
                       ('radiobutton', 31, '$LOCALIZE[19340]')):
    s += ctl(kind, cid, lab, 1160, '<visible>false</visible>')
s += '''      </control>
      <control type="grouplist" id="9000">
''' + FIRST % 26 + '''        <left>40</left><top>800</top><width>1160</width><height>80</height>
        <itemgap>16</itemgap><orientation>horizontal</orientation><align>right</align>
        <onup>9001</onup>
'''
for cid, lab, w in ((26, '$LOCALIZE[137]', 260), (29, '$LOCALIZE[190]', 260), (28, '$LOCALIZE[409]', 260), (25, '$LOCALIZE[222]', 260)):
    s += '        <control type="button" id="%d"><width>%d</width><height>72</height><label>%s</label><align>center</align><textoffsetx>0</textoffsetx></control>\n' % (cid, w, lab)
s += '      </control>\n' + TAIL_TOUCH
write('DialogPVRGuideSearch.xml', s)
print('ok')

# ---------------------------------------------------------------- fenêtre de recherche du guide
s = '''<?xml version="1.0" encoding="UTF-8"?>
<!-- Recherche dans le guide TV (Guide → menu contextuel → Rechercher des programmes similaires,
     ou recherches enregistrées). Liste 50 ; Kodi écrit l'en-tête dans les libellés 29 et 30. -->
<window>
  <defaultcontrol always="true">50</defaultcontrol>
  <views>50</views>
  <menucontrol>9000</menucontrol>
  <include>SidebarSelectGuide</include>
  <controls>
    <include>Background</include>
    <control type="image">
      <left>0</left><top>0</top><width>1920</width><height>1080</height>
      <texture>background.jpg</texture><aspectratio>scale</aspectratio>
    </control>
    <control type="image">
      <left>0</left><top>0</top><width>1920</width><height>1080</height>
      <texture>white.png</texture><colordiffuse>E6080B16</colordiffuse>
    </control>
    <control type="label">
      <left>160</left><top>36</top><width>1300</width><height>60</height>
      <font>font20_title</font><textcolor>text</textcolor>
      <label>$LOCALIZE[137]</label>
    </control>
    <control type="label">
      <left>160</left><top>92</top><width>1600</width><height>36</height>
      <font>font12</font><textcolor>mute</textcolor>
      <label>$INFO[Control.GetLabel(29)]$INFO[Control.GetLabel(30),  ·  ]</label>
    </control>
    <control type="label" id="29"><visible>false</visible></control>
    <control type="label" id="30"><visible>false</visible></control>
'''
s += lst(50, 160, 160, 1100, 880, '$INFO[ListItem.Label]',
         sub='$INFO[ListItem.ChannelName]$INFO[ListItem.StartDate,  ·  ]$INFO[ListItem.StartTime,  ]',
         icon='$INFO[ListItem.Icon]', onleft=9000, onup=50, ondown=50, h=88)
s += '''    <control type="group">
      <left>1300</left><top>160</top>
      <visible>!String.IsEmpty(Container(50).ListItem.Plot)</visible>
      <control type="image">
        <left>0</left><top>0</top><width>560</width><height>560</height>
        <texture border="16">rounded.png</texture><colordiffuse>panel</colordiffuse>
      </control>
      <control type="label">
        <left>30</left><top>24</top><width>500</width><height>90</height>
        <font>font14_bold</font><textcolor>text</textcolor><wrapmultiline>true</wrapmultiline>
        <label>$INFO[Container(50).ListItem.Label]</label>
      </control>
      <control type="textbox">
        <left>30</left><top>130</top><width>500</width><height>400</height>
        <font>font12</font><textcolor>dim</textcolor>
        <label>$INFO[Container(50).ListItem.Plot]</label>
      </control>
    </control>
    <include>SidebarGuide</include>
  </controls>
</window>
'''
write('MyPVRSearch.xml', s)
print('ok search')
