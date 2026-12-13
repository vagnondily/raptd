#!/usr/bin/env python3
"""Génère Includes_Sections.xml (menu latéral, sections, rangées de l'accueil) et Timers.xml du skin.

Pour changer une rangée (titre, source, style), modifier SECTIONS ci-dessous puis relancer :
  python3 tools/gen_sections.py
"""
import os
from xml.sax.saxutils import escape

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'skin.raketaflow', '1080i', 'Includes_Sections.xml')
TIMERS = os.path.join(ROOT, 'skin.raketaflow', '1080i', 'Timers.xml')

P = 'plugin://plugin.video.raketaflow/?'
E = 'plugin://plugin.video.elementum/'
ROWS = 6
ROW_HEIGHT = 400          # titre 50 + tuiles 344 : toutes les rangées ont la même hauteur
EAGER_ROWS = 3            # rangées chargées tout de suite ; les suivantes quand on s'en approche


def row(rid):
    return P + 'a=row&id=%s&w=1' % rid


# section -> (titre affiché, icône, [(titre de rangée, adresse, style poster|wide)])
SECTIONS = [
    ('home', 'Accueil', 'home', [
        ('Continuer à regarder', P + 'a=continue&w=1', 'wide'),
        ('Films à l’affiche', row('movies_now'), 'poster'),
        ('Séries populaires', row('series_popular'), 'poster'),
        ('Chaînes TV', 'pvr://channels/tv/*', 'wide'),
        ('Films populaires', row('movies_popular'), 'poster'),
        ('Animes du moment', row('anime_popular'), 'poster'),
    ]),
    ('movies', 'Films', 'movies', [
        ('À l’affiche', row('movies_now'), 'poster'),
        ('Populaires', row('movies_popular'), 'poster'),
        ('Box-office', row('movies_boxoffice'), 'poster'),
        ('Les mieux notés', row('movies_top'), 'poster'),
        ('Nouveautés', row('movies_news'), 'poster'),
        ('Par genre', row('movies_genres'), 'wide'),
    ]),
    ('series', 'Séries', 'series', [
        ('Populaires', row('series_popular'), 'poster'),
        ('En cours de diffusion', row('series_onair'), 'poster'),
        ('Les mieux notées', row('series_top'), 'poster'),
        ('Nouveautés', row('series_news'), 'poster'),
        ('Par genre', row('series_genres'), 'wide'),
    ]),
    ('anime', 'Animes', 'anime', [
        ('Populaires', row('anime_popular'), 'poster'),
        ('Nouveautés', row('anime_news'), 'poster'),
        ('Les mieux notés', row('anime_top'), 'poster'),
    ]),
    ('docs', 'Documentaires', 'docs', [
        ('Films documentaires', row('docs_movies'), 'poster'),
        ('Séries documentaires', row('docs_series'), 'poster'),
        ('Sites de documentaires', row('docs_sites'), 'wide'),
    ]),
    ('replay', 'Replay', 'replay', [
        ('Replay TV', row('replay_sites'), 'wide'),
        ('Chaînes en direct de vStream', row('tv_sites'), 'wide'),
    ]),
    ('mylist', 'Ma liste', 'mylist', [
        ('Mes séries en cours', E + 'shows/trakt/progress', 'poster'),
        ('Ma liste : films', E + 'movies/trakt/watchlist', 'poster'),
        ('Ma liste : séries', E + 'shows/trakt/watchlist', 'poster'),
        ('Recommandés pour moi', E + 'movies/trakt/recommendations', 'poster'),
        ('Tendances films', E + 'movies/trakt/trending', 'poster'),
        ('Tendances séries', E + 'shows/trakt/trending', 'poster'),
    ]),
]

SEARCH = ('search', 'Rechercher', 'search', ['ActivateWindow(Videos,"%sa=search",return)' % P])
LIVETV = ('livetv', 'TV en direct', 'livetv', ['ActivateWindow(TVChannels)'])
SETTINGS = ('settings', 'Réglages', 'settings', ['ActivateWindow(SkinSettings)'])


def prop(name):
    return 'Window(Home).Property(raketa.%s)' % name


def section_actions(key, title, rows, go_home=True):
    actions = ['SetProperty(raketa.title,"%s",home)' % title,
               'SetProperty(raketa.depth,1,home)']
    for n in range(1, ROWS + 1):
        label, path, style = rows[n - 1] if n <= len(rows) else ('', '', 'poster')
        actions.append('SetProperty(raketa.r%d.label,"%s",home)' % (n, label))
        actions.append('SetProperty(raketa.r%d.path,"%s",home)' % (n, path))
        actions.append('SetProperty(raketa.r%d.style,%s,home)' % (n, style))
    actions.append('SetProperty(raketa.section,%s,home)' % key)   # en dernier : sert de condition au démarrage
    if go_home:
        actions += ['SetProperty(raketa.jump,1,home)', 'ActivateWindow(Home)']
    return actions


def row_visible(n):
    """Rangée affichée : adresse renseignée, et pas de « Continuer » vide ni de chaînes absentes."""
    path = prop('r%d.path' % n)
    return ('!String.IsEmpty(%s)'
            ' + [!String.Contains(%s,a=continue) | Skin.HasSetting(raketa_has_continue)]'
            ' + [!String.StartsWith(%s,pvr://) | PVR.HasTVChannels]') % (path, path, path)


def list_id(n):
    return 5000 + n * 10 + 1


def tile_list(n):
    """Une seule liste par rangée : la mise en page (affiche ou vignette) suit raketa.rN.style."""
    lid = list_id(n)
    wide = 'String.IsEqual(%s,wide)' % prop('r%d.style' % n)
    lines = [
        '      <control type="fixedlist" id="%d">' % lid,
        '        <left>0</left><top>50</top><width>1780</width><height>344</height>',
        '        <orientation>horizontal</orientation>',
        '        <focusposition>0</focusposition><movement>0</movement>',
        '        <scrolltime tween="cubic" easing="out">220</scrolltime>',
        '        <preloaditems>1</preloaditems>',
        '        <onleft>9000</onleft><onback>9000</onback>',
        # Chargement progressif : atteindre la rangée n charge les rangées jusqu'à n + 2.
        '        <onfocus condition="Integer.IsLess(%s,%d)">SetProperty(raketa.depth,%d,home)</onfocus>'
        % (prop('depth'), n, n),
    ]
    if n > 1:
        lines.append('        <onup>%d</onup>' % list_id(n - 1))
    if n < ROWS:
        lines.append('        <ondown>%d</ondown>' % list_id(n + 1))
    lines += [
        '        <itemlayout condition="%s" width="424" height="344">' % wide,
        '          <include content="WideTile" />',
        '        </itemlayout>',
        '        <itemlayout width="232" height="344">',
        '          <include content="PosterTile" />',
        '        </itemlayout>',
        '        <focusedlayout condition="%s" width="424" height="344">' % wide,
        '          <include content="WideTile"><param name="focused" value="Control.HasFocus(%d)" /></include>' % lid,
        '        </focusedlayout>',
        '        <focusedlayout width="232" height="344">',
        '          <include content="PosterTile"><param name="focused" value="Control.HasFocus(%d)" /></include>' % lid,
        '        </focusedlayout>',
        '        <content target="videos" limit="40">$VAR[Row%dContent]</content>' % n,
        '      </control>',
    ]
    return lines


def home_rows():
    out = ['  <include name="HomeRows">']
    for n in range(1, ROWS + 1):
        gid = 5000 + n * 10
        lid = list_id(n)
        out += [
            '    <control type="group" id="%d">' % gid,
            '      <width>1780</width><height>%d</height>' % ROW_HEIGHT,
            '      <visible>%s</visible>' % escape(row_visible(n)),
            '      <control type="label">',
            '        <left>20</left><top>0</top><width>1500</width><height>50</height>',
            '        <font>font14_bold</font><textcolor>text</textcolor>',
            '        <label>$INFO[%s]</label>' % prop('r%d.label' % n),
            '      </control>',
            '      <control type="label">',
            '        <left>20</left><top>140</top><width>1500</width><height>60</height>',
            '        <font>font13</font><textcolor>mute</textcolor>',
            '        <label>Chargement…</label>',
            '        <visible>Container(%d).IsUpdating</visible>' % lid,
            '      </control>',
            '      <control type="label">',
            '        <left>20</left><top>140</top><width>1500</width><height>60</height>',
            '        <font>font13</font><textcolor>mute</textcolor>',
            '        <label>Rien à afficher pour le moment.</label>',
            '        <visible>!Container(%d).IsUpdating + Integer.IsEqual(Container(%d).NumItems,0)</visible>'
            % (lid, lid),
            '      </control>',
        ]
        out += tile_list(n)
        out.append('    </control>')
    out.append('  </include>')
    return out


def timers():
    """Timers.xml : Kodi ne lit pas les includes dans ce fichier, on l'écrit en entier."""
    out = ['<?xml version="1.0" encoding="UTF-8"?>',
           '<!-- Fichier généré par tools/gen_sections.py : modifier le script, pas ce fichier. -->',
           '<timers>',
           # Les rangées se chargent après l'ouverture de l'accueil : focus dès que la première est prête.
           '  <timer>',
           '    <name>raketa_home_focus</name>',
           '    <description>Focus sur la première rangée de l\'accueil</description>',
           '    <start reset="true">Window.IsActive(Home) + String.IsEmpty(System.CurrentControlId)'
           ' + !Window.IsActive(DialogBusy.xml)</start>',
           '    <stop>!String.IsEmpty(System.CurrentControlId) | !Window.IsActive(Home)'
           ' | Integer.IsGreater(Skin.TimerElapsedSecs(raketa_home_focus),0)</stop>',
           '    <onstart>SetFocus(5000)</onstart>',
           '  </timer>',
           # Changement de section : une image plus tard (rangées affichées/masquées à jour),
           # on va sur la première rangée visible, en haut comme sur Netflix.
           '  <timer>',
           '    <name>raketa_section_jump</name>',
           '    <description>Première rangée après un changement de section</description>',
           '    <start reset="true">Window.IsActive(Home) + String.IsEqual(%s,1)</start>' % prop('jump'),
           '    <stop>String.IsEmpty(%s) | !Window.IsActive(Home)</stop>' % prop('jump')]
    for n in range(1, ROWS + 1):
        cond = row_visible(n) + ''.join(' + ![%s]' % row_visible(k) for k in range(1, n))
        out.append('    <onstart condition="%s">SetFocus(%d)</onstart>' % (escape(cond), list_id(n)))
    out += ['    <onstart>ClearProperty(raketa.jump,home)</onstart>',
            '  </timer>']
    # Une rangée apparaît ou disparaît (« Continuer », chaînes TV) ou l'accueil se rouvre :
    # on redonne le focus à la rangée active pour que la liste défile jusqu'à elle.
    flags = [('continue_on', 'Skin.HasSetting(raketa_has_continue)'),
             ('continue_off', '!Skin.HasSetting(raketa_has_continue)'),
             ('tv_on', 'PVR.HasTVChannels'), ('tv_off', '!PVR.HasTVChannels')]
    for name, cond in flags:
        out += ['  <timer>',
                '    <name>raketa_refocus_%s</name>' % name,
                '    <description>Recentre l\'accueil sur la rangée active</description>',
                '    <start reset="true">Window.IsActive(Home) + %s</start>' % cond,
                '    <stop>!Window.IsActive(Home) | ![%s]</stop>' % cond]
        out += ['    <onstart condition="Control.HasFocus(%d)">SetFocus(%d)</onstart>' % (list_id(n), list_id(n))
                for n in range(1, ROWS + 1)]
        out.append('  </timer>')
    # Vue imposée selon le contenu du dossier (vStream, Elementum, Raketa) : affiches pour les
    # films, séries et saisons, vignettes pour les épisodes, liste pour le reste (menus, liens).
    posters = 'Container.Content(movies) | Container.Content(tvshows) | Container.Content(seasons)'
    views = [(51, 'posters', posters),
             (52, 'thumbs', 'Container.Content(episodes)'),
             (50, 'list', '![%s | Container.Content(episodes)]' % posters)]
    for view, name, cond in views:
        out += ['  <timer>',
                '    <name>raketa_view_%s</name>' % name,
                '    <description>Vue %d selon le contenu</description>' % view,
                '    <start reset="true">Window.IsActive(Videos) + !Container.IsUpdating + [%s]'
                ' + !Control.IsVisible(%d)</start>' % (cond, view),
                '    <stop>Control.IsVisible(%d) | !Window.IsActive(Videos)'
                ' | Integer.IsGreater(Skin.TimerElapsedSecs(raketa_view_%s),1)</stop>' % (view, name),
                '    <onstart>Container.SetViewMode(%d)</onstart>' % view,
                '  </timer>']
    out.append('</timers>')
    return out


def row_content_vars():
    out = []
    for n in range(1, ROWS + 1):
        path = prop('r%d.path' % n)
        # Une Mi Box peine à lancer 6 extensions à la fois : les rangées lointaines attendent.
        near = ' + Integer.IsGreaterOrEqual(%s,%d)' % (prop('depth'), n - 2) if n > EAGER_ROWS else ''
        out += [
            '  <variable name="Row%dContent">' % n,
            # « Continuer » se recharge quand le service change raketa.rev (fin de lecture).
            '    <value condition="String.Contains(%s,a=continue)%s">$INFO[%s]$INFO[%s,&amp;rev=]</value>'
            % (path, near, path, prop('rev')),
            '    <value condition="!String.Contains(%s,a=continue)%s">$INFO[%s]</value>' % (path, near, path),
            '  </variable>',
        ]
    conds = []
    out.append('  <variable name="NextRowLabel">')
    for n in range(1, ROWS):
        for m in range(n + 1, ROWS + 1):
            cond = 'Control.HasFocus(%d) + %s' % (list_id(n), row_visible(m))
            cond += ''.join(' + ![%s]' % row_visible(k) for k in range(n + 1, m))
            conds.append(cond)
            out.append('    <value condition="%s">$INFO[%s]</value>' % (escape(cond), prop('r%d.label' % m)))
    out.append('  </variable>')
    # Une rangée suit celle qui a le focus (pour afficher l'indice « rangée suivante »).
    out.append('  <expression name="HasNextRow">%s</expression>'
               % escape(' | '.join('[%s]' % c for c in conds)))
    return out


def default_section():
    key, title, _icon, rows = SECTIONS[0]
    out = ['  <include name="HomeDefaultSection">']
    for action in section_actions(key, title, rows, go_home=False):
        out.append('    <onload condition="String.IsEmpty(%s)">%s</onload>' % (prop('section'), escape(action)))
    out.append('  </include>')
    return out


def sidebar_item(key, label, icon, actions, visible=None):
    lines = ['        <item>',
             '          <label>%s</label>' % escape(label),
             '          <icon>icons/%s.png</icon>' % icon,
             '          <property name="section">%s</property>' % key]
    lines += ['          <onclick>%s</onclick>' % escape(a) for a in actions]
    if visible:
        lines.append('          <visible>%s</visible>' % visible)
    lines.append('        </item>')
    return lines


def sidebar(name, onright):
    out = ['  <include name="%s">' % name,
           '    <control type="group">',
           '      <include>SidebarBackdrop</include>',
           '      <control type="list" id="9000">',
           '        <left>0</left><top>170</top><width>480</width><height>860</height>',
           '        <orientation>vertical</orientation>',
           '        <scrolltime>120</scrolltime>']
    out += ['        <onright%s>%s</onright>' % (' condition="%s"' % escape(c) if c else '', a) for c, a in onright]
    out += ['        <include>SidebarItemLayout</include>',
            '        <content>']
    out += sidebar_item(*SEARCH)
    for key, title, icon, rows in SECTIONS:
        if key == 'mylist':
            out += sidebar_item(*LIVETV)
        visible = 'System.HasAddon(plugin.video.elementum)' if key == 'mylist' else None
        out += sidebar_item(key, title, icon, section_actions(key, title, rows), visible)
    out += sidebar_item(*SETTINGS)
    out += ['        </content>',
            '      </control>',
            '    </control>',
            '  </include>']
    return out


def sidebar_select():
    """Place la sélection du menu sur la section affichée à l'ouverture de chaque fenêtre.

    SetFocus(9000,n,absolute) choisit l'élément n du menu ; on rend ensuite le focus au contenu."""
    keys = ['search'] + [key for key, _t, _i, _r in SECTIONS if key != 'mylist'] + ['livetv']
    index = dict((key, n) for n, key in enumerate(keys))
    index['mylist'] = len(keys)
    out = ['  <include name="SidebarSelectHome">',
           # premier affichage de l'accueil : « Accueil » (élément 1) plutôt que « Rechercher »
           '    <onload condition="String.IsEmpty(%s)">Control.Move(9000,1)</onload>' % prop('section'),
           '  </include>',
           '  <include name="SidebarSelectVideos">']
    for key, n in sorted(index.items(), key=lambda kv: kv[1]):
        if key in ('search', 'livetv'):
            continue
        out.append('    <onload condition="String.IsEqual(%s,%s)">SetFocus(9000,%d,absolute)</onload>'
                   % (prop('section'), key, n))
    for view in (50, 51, 52):
        out.append('    <onload condition="Control.IsVisible(%d)">SetFocus(%d)</onload>' % (view, view))
    out += ['  </include>',
            '  <include name="SidebarSelectTV">',
            '    <onload>SetFocus(9000,%d,absolute)</onload>' % index['livetv'],
            '    <onload condition="PVR.HasTVChannels">SetFocus(50)</onload>',
            '    <onload condition="!PVR.HasTVChannels">SetFocus(7002)</onload>',
            '  </include>',
            '  <include name="SidebarSelectSettings">',
            '    <onload condition="System.HasAddon(plugin.video.elementum)">SetFocus(9000,%d,absolute)</onload>'
            % (len(keys) + 1),
            '    <onload condition="!System.HasAddon(plugin.video.elementum)">SetFocus(9000,%d,absolute)</onload>'
            % len(keys),
            '    <onload>SetFocus(100)</onload>',
            '  </include>']
    return out


def main():
    out = ['<?xml version="1.0" encoding="UTF-8"?>',
           '<!-- Fichier généré par tools/gen_sections.py : modifier le script, pas ce fichier. -->',
           '<includes>']
    out += default_section()
    out += sidebar_select()
    out += row_content_vars()
    out += home_rows()
    out += sidebar('SidebarHome', [(None, '5000')])
    out += sidebar('SidebarVideos', [('Control.IsVisible(50)', '50'), ('Control.IsVisible(51)', '51'),
                                     ('Control.IsVisible(52)', '52')])
    out += sidebar('SidebarTV', [(None, '50')])
    out += sidebar('SidebarSettings', [(None, '100')])
    out.append('</includes>')
    with open(OUT, 'w', encoding='utf-8') as handle:
        handle.write('\n'.join(out) + '\n')
    print('écrit', os.path.relpath(OUT, ROOT))
    with open(TIMERS, 'w', encoding='utf-8') as handle:
        handle.write('\n'.join(timers()) + '\n')
    print('écrit', os.path.relpath(TIMERS, ROOT))


if __name__ == '__main__':
    main()
