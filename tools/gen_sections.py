#!/usr/bin/env python3
"""Génère Includes_Sections.xml (menu latéral, sections, rangées de l'accueil) et Timers.xml du skin.

Pour changer une rangée (titre, source, style), modifier SECTIONS ci-dessous puis relancer :
  python3 tools/gen_sections.py
"""
import os
import zlib
from xml.sax.saxutils import escape
from urllib.parse import quote, unquote

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'skin.raketaflow', '1080i', 'Includes_Sections.xml')
TIMERS = os.path.join(ROOT, 'skin.raketaflow', '1080i', 'Timers.xml')
TOUCH_MENU = os.path.join(ROOT, 'skin.raketaflow', '1080i', 'Custom_1181_RaketaMenu.xml')

P = 'plugin://plugin.video.raketaflow/?'
E = 'plugin://plugin.video.elementum/'
ROWS = 16
LOOKAHEAD = 3             # « rangée suivante » cherchée parmi les 3 rangées qui suivent
ROW_HEIGHT = 400          # titre 50 + tuiles 344 : toutes les rangées ont la même hauteur
EAGER_ROWS = 3            # rangées chargées tout de suite ; les suivantes quand on s'en approche
CUSTOM = 6                # rangées « Mes extensions » (ajoutées par le menu contextuel)
# Mode tactile (téléphone) : moins de catalogues par rubrique, pour ne pas se perdre au doigt.
# Les rangées perso en tête (Continuer, À suivre…) s'ajoutent à ces 5 ; « Mes listes »,
# « Mes extensions » et « Ma liste » (Trakt) restent complètes : ce sont les rangées de l'utilisateur.
TOUCH_CATALOG = 5
TOUCH_FULL = ('lists', 'extensions', 'mylist')
TOUCH = 'Skin.HasSetting(raketa_touch)'
TOUCH_MENU_ID = 1181

# Gauche et Retour depuis une rangée. Menu de gauche caché en mode tactile : y envoyer le
# focus échouerait et Retour (le geste du téléphone) serait avalé. Retour ramène alors à
# l'Accueil depuis une autre rubrique (focus sur 9099, qui recharge l'accueil : SendClick
# n'exécute pas les actions d'un bouton du skin), sinon Kodi le traite.
# Retour remet la sélection du menu sur la rubrique affichée (une rubrique ouverte par une tuile
# « Explorer » ou par la recherche n'y laissait pas sa marque : le menu montrait l'ancienne).
# Page d'une plateforme ou d'une liste Trakt : Retour revient à la page d'avant (la plateforme, puis
# « Mes listes » ou l'Accueil), comme partout ailleurs ; Gauche ouvre toujours le menu.
ON_PLATFORM = 'String.IsEqual(Window(Home).Property(raketa.section),platform)'
_PARENT = 'Window(Home).Property(raketa.platform.parent)'
PLATFORM_BACK = ['        <onback condition="%s + !String.IsEmpty(%s)">RunPlugin(plugin://plugin.video.raketaflow/'
                 '?a=platform&amp;id=$INFO[%s])</onback>' % (ON_PLATFORM, _PARENT, _PARENT),
                 '        <onback condition="%s + String.IsEmpty(%s)">SetProperty(raketa.goto,'
                 '$INFO[Window(Home).Property(raketa.platform.origin)],home)</onback>' % (ON_PLATFORM, _PARENT)]
MENU_BACK = '\n'.join(['        <onback condition="!%s">SetFocus(9000,$VAR[RaketaMenuPos],absolute)</onback>' % ON_PLATFORM]
                      + PLATFORM_BACK)
# Titre de Raketa Flow lancé sans sa page (« Continuer à regarder », épisodes, téléchargements, ou
# réglage « lancer dès le clic ») : jamais PlayMedia, qui fait attendre Kodi et peut le figer
# (include RaketaLaunch) ; Raketa Flow pose seul la question « Reprendre ? ».
PLAY_DIRECT = ('        <include content="RaketaLaunch"><param name="when" value="'
               '!ListItem.IsFolder + String.IsEqual(ListItem.Property(IsPlayable),true)'
               ' + String.StartsWith(ListItem.FolderPath,plugin://plugin.video.raketaflow/)'
               ' + [String.IsEmpty(ListItem.Property(raketa.page)) | Skin.HasSetting(raketa_click_play)]" /></include>')

# Tuile de Raketa Flow qui n'est pas un titre (Explorer, plateforme, chaîne, « Nouvelle liste »…) :
# une commande. Le clic par défaut de Kodi est un PlayMedia : il attendait l'extension lui-même, et
# Retour pendant ce temps (une question ouverte, une recherche) le figeait jusqu'à 5 s.
TILE_RUN = ('        <onclick condition="!ListItem.IsFolder + !String.IsEqual(ListItem.Property(IsPlayable),true)'
            ' + String.IsEmpty(ListItem.Property(raketa.page))'
            ' + String.StartsWith(ListItem.FolderPath,plugin://plugin.video.raketaflow/)">'
            'RunPlugin($ESCINFO[ListItem.FolderPath])</onclick>')

# Tuile « Plus… » que Kodi met au bout d'une rangée coupée à sa limite : elle garde l'adresse de la
# rangée (w=1), donc un clic sur un titre l'y lançait, et la liste s'arrêtait là. w=0 à la fin (le
# dernier gagne) : la liste s'ouvre comme un dossier, avec sa suite. $ESCINFO met l'ensemble entre guillemets.
MORE_TILE = ('        <onclick condition="String.IsEqual(ListItem.Property(node.type),target_folder)'
             ' + String.StartsWith(ListItem.FolderPath,plugin://plugin.video.raketaflow/)">'
             'ActivateWindow(Videos,$ESCINFO[ListItem.FolderPath,,&amp;w=0],return)</onclick>')

# Démarrage : « Qui regarde ? » va s'ouvrir et le profil n'est pas encore choisi (le même texte que
# l'expression RaketaProfileWait d'Includes.xml, que les timers ne savent pas lire).
PROFILE_WAIT = ('Skin.HasSetting(raketa_profile_ask) + String.IsEmpty(Window(Home).Property(raketa.profile.done))'
                ' + [!String.IsEmpty(Window(Home).Property(raketa.boot))'
                ' | !Integer.IsGreater(Skin.TimerElapsedSecs(raketa_startup),20)]')

ROW_NAV = ['        <onleft>9000</onleft>', MENU_BACK]
# Accueil tactile (touch_home) : pastilles des catalogues et grille du catalogue choisi.
PILLS, GRID = 5900, 5950
PILL_ROW = 'Container(%d).ListItem.Property(row)' % PILLS
# Retour au doigt : d'une rubrique, on revient à l'Accueil (sur l'Accueil, Kodi ne fait rien).
TOUCH_BACK = ['        <onback condition="!String.IsEqual(Window(Home).Property(raketa.section),home) + !%s">'
              'SetFocus(9099)</onback>' % ON_PLATFORM] + PLATFORM_BACK


def row(rid, extra=''):
    return P + 'a=row&id=%s&w=1%s' % (rid, extra)


def trakt(route):
    """Liste Trakt d'Elementum, lue par Raketa Flow : un clic suit les mêmes règles que le reste
    (vStream, puis Elementum avec tes règles), jamais la liste de sources d'Elementum."""
    return P + 'a=browse&w=1&u=' + quote(E + route, safe='')


def L(sid):
    """Texte traduit du skin (language/resource.language.*/strings.po, source tools/i18n/skin.tsv)."""
    return '$LOCALIZE[%d]' % sid


def custom(k):
    """Rangée perso n° k : lue au clic sur « Mes extensions » (le service publie raketa.custom.*)."""
    base = 'Window(Home).Property(raketa.custom.r%d.' % k
    return ('$INFO[%slabel)]' % base, '$INFO[%spath)]' % base, '$INFO[%sstyle)]' % base)


# section -> (titre affiché, icône, [(titre de rangée, adresse, style poster|wide|top)])
# Rangées spéciales, remplies par l'extension (propriétés raketa.<nom>.label / .path) :
# « @because » Parce que tu as regardé X, « @saga » La saga X, « @queue » À suivre,
# « @downloads » Téléchargements (hors connexion), « @foryou » Sélection pour toi.
# « @shows » Mes séries en cours (« @showstv » sans les animés, « @showsanime » animés seulement).
# « @newep » Nouveaux épisodes des séries suivies (raketa/newepisodes.py).
SPECIAL = {'@newep': 'newep', '@because': 'because', '@saga': 'saga', '@queue': 'queue', '@downloads': 'downloads',
           '@foryou': 'foryou', '@shows': 'shows', '@showstv': 'showstv', '@showsanime': 'showsanime'}
LISTS = 6                 # rangées « Mes listes » (une par liste de lecture)
FORYOU = 12               # rangées « Pour toi » (goûts analysés par l'extension : raketa/taste.py)


def foryourow(k):
    """Rangée « Pour toi » n° k : publiée par l'extension (raketa.foryou.*), lue au clic."""
    base = 'Window(Home).Property(raketa.foryou.r%d.' % k
    return ('$INFO[%slabel)]' % base, '$INFO[%spath)]' % base, 'poster')


def listrow(k):
    """Liste de lecture n° k : lue au clic sur « Mes listes » (l'extension publie raketa.lists.*)."""
    base = 'Window(Home).Property(raketa.lists.r%d.' % k
    return ('$INFO[%slabel)]' % base, '$INFO[%spath)]' % base, 'poster')


SECTIONS = [
    ('home', L(31100), 'home', [
        (L(31120), P + 'a=continue&w=1', 'wide'),
        ('@newep', '@newep', 'wide'),            # clic : l'épisode, comme dans « Continuer »
        ('@shows', '@shows', 'poster'),          # clic : la page de la série, pas l'épisode
        (L(31344), P + 'a=providers&w=1', 'wide'),       # Netflix, Prime Video… et leurs listes Trakt
        # Rubriques sorties du menu de gauche, en tuiles (voir EXPLORE)
        (L(31345), P + 'a=explore&w=1', 'wide'),
        ('@downloads', '@downloads', 'wide'),
        ('@queue', '@queue', 'poster'),
        ('@foryou', '@foryou', 'poster'),
        ('@because', '@because', 'poster'),
        ('@saga', '@saga', 'poster'),
        (L(31146), row('movies_trending', '&max=10'), 'top'),
        (L(31236), row('trakt_movies_trending'), 'poster'),
        (L(31239), row('trakt_shows_trending'), 'poster'),
        (L(31123), P + 'a=tv_row&w=1', 'wide'),
        (L(31121), row('movies_now'), 'poster'),
        (L(31241), row('trakt_anime_trending'), 'poster'),
    ]),
    # Pour toi : sélection mélangée puis rangées par genre préféré (films surtout), sans les titres vus.
    ('foryou', L(31343), 'foryou', [foryourow(k) for k in range(1, FORYOU + 1)]),
    # « Par genre » juste après le Top 10 : on choisit son genre sans descendre toute la page.
    ('movies', L(31101), 'movies', [
        (L(31147), row('movies_trending', '&max=10'), 'top'),
        (L(31131), row('movies_genres'), 'wide'),
        (L(31126), row('movies_now'), 'poster'),
        (L(31236), row('trakt_movies_trending'), 'poster'),
        (L(31237), row('trakt_movies_popular'), 'poster'),
        (L(31238), row('trakt_movies_boxoffice'), 'poster'),
        (L(31245), row('movies_action'), 'poster'),
        (L(31246), row('movies_comedy'), 'poster'),
        (L(31247), row('movies_french'), 'poster'),
        (L(31248), row('movies_horror'), 'poster'),
        (L(31249), row('movies_scifi'), 'poster'),
        (L(31250), row('movies_thriller'), 'poster'),
        (L(31251), row('movies_family'), 'poster'),
        (L(31252), row('movies_romance'), 'poster'),
        (L(31127), row('movies_popular'), 'poster'),
        (L(31129), row('movies_top'), 'poster'),
    ]),
    ('series', L(31102), 'series', [
        ('@showstv', '@showstv', 'poster'),
        (L(31148), row('series_trending', '&max=10'), 'top'),
        (L(31131), row('series_genres'), 'wide'),
        (L(31239), row('trakt_shows_trending'), 'poster'),
        (L(31240), row('trakt_shows_popular'), 'poster'),
        (L(31132), row('series_onair'), 'poster'),
        (L(31253), row('series_kdrama'), 'poster'),
        (L(31254), row('series_crime'), 'poster'),
        (L(31255), row('series_drama'), 'poster'),
        (L(31262), row('series_comedy'), 'poster'),
        (L(31256), row('series_scifi'), 'poster'),
        (L(31257), row('series_action'), 'poster'),
        (L(31258), row('series_french'), 'poster'),
        (L(31259), row('series_mystery'), 'poster'),
        # (« Populaires » : déjà là avec « Populaires sur Trakt » ; 16 rangées au plus.)
        (L(31133), row('series_top'), 'poster'),
        (L(31130), row('series_news'), 'poster'),
    ]),
    ('anime', L(31103), 'anime', [
        ('@showsanime', '@showsanime', 'poster'),
        (L(31346), row('anime_popular', '&max=10'), 'top'),
        (L(31131), P + 'a=anime_genres&w=1', 'wide'),
        (L(31241), row('trakt_anime_trending'), 'poster'),
        (L(31242), row('trakt_anime_popular'), 'poster'),
        (L(31260), row('anime_action'), 'poster'),
        (L(31347), row('anime_comedy'), 'poster'),
        (L(31348), row('anime_fantasy'), 'poster'),
        (L(31349), row('anime_drama'), 'poster'),
        (L(31350), row('anime_mystery'), 'poster'),
        (L(31351), row('anime_family'), 'poster'),
        (L(31243), row('trakt_anime_movies'), 'poster'),
        (L(31261), row('anime_films'), 'poster'),
        (L(31130), row('anime_news'), 'poster'),
        (L(31129), row('anime_top'), 'poster'),
    ]),
    ('lists', L(31225), 'list',
     # Plateformes (Netflix, Prime Video…) et listes Trakt en premier : tout en bas, personne ne les trouvait.
     [(L(31344), P + 'a=providers&w=1', 'wide'), (L(31370), P + 'a=trakt_lists&w=1', 'wide'),
      ('@downloads', '@downloads', 'wide'), ('@queue', '@queue', 'poster')]
     + [listrow(k) for k in range(1, LISTS + 1)]             # raketa/lists.py, FIRST_ROW
     + [(L(31226), P + 'a=lists_row&w=1', 'wide')]),
    ('docs', L(31104), 'docs', [
        (L(31244), row('trakt_docs'), 'poster'),
        (L(31134), row('docs_movies'), 'poster'),
        (L(31135), row('docs_series'), 'poster'),
        (L(31136), row('docs_sites'), 'wide'),
    ]),
    ('replay', L(31105), 'replay', [
        (L(31137), row('replay_sites'), 'wide'),
        (L(31138), row('tv_sites'), 'wide'),
    ]),
    # Tout le catalogue de vStream (ses menus et ses sites), dans le design du skin.
    ('vstream', L(31224), 'vstream', [
        (L(31227), row('vs_menu'), 'wide'),
        (L(31228), row('vs_movies'), 'wide'),
        (L(31229), row('vs_series'), 'wide'),
        (L(31230), row('vs_anime'), 'wide'),
        (L(31231), row('vs_docs'), 'wide'),
        (L(31232), row('vs_direct'), 'wide'),
        (L(31233), row('vs_replay'), 'wide'),
        (L(31234), row('vs_mine'), 'wide'),
    ]),
    ('extensions', L(31080), 'extension',
     # Les rangées ne se chargent qu'à l'approche (Mi Box) : la rangée toujours remplie en premier,
     # les rangées perso (masquées tant qu'elles sont vides) ensuite.
     [(L(31145), P + 'a=addons&w=1', 'wide')] + [custom(k) for k in range(1, CUSTOM + 1)]),
    ('mylist', L(31106), 'mylist', [
        (L(31139), trakt('shows/trakt/progress'), 'poster'),
        (L(31140), trakt('movies/trakt/watchlist'), 'poster'),
        (L(31141), trakt('shows/trakt/watchlist'), 'poster'),
        (L(31142), trakt('movies/trakt/recommendations'), 'poster'),
        (L(31143), trakt('movies/trakt/trending'), 'poster'),
        (L(31144), trakt('shows/trakt/trending'), 'poster'),
    ]),
]

# Profil Enfants (raketa.kids) : mêmes entrées du menu, rangées pour enfants à la place.
KIDS = 'String.IsEqual(%s,1)' % 'Window(Home).Property(raketa.kids)'
NOT_KIDS = 'String.IsEmpty(%s)' % 'Window(Home).Property(raketa.kids)'
KIDS_SECTIONS = {
    'home': [(L(31120), P + 'a=continue&w=1', 'wide'),
             ('@newep', '@newep', 'wide'),
             ('@shows', '@shows', 'poster'),
             ('@queue', '@queue', 'poster'),
             ('@foryou', '@foryou', 'poster'),
             ('@because', '@because', 'poster'),
             (L(31270), row('kids_movies'), 'poster'),
             (L(31273), row('kids_series'), 'poster'),
             (L(31271), row('kids_animation'), 'poster'),
             (L(31275), row('kids_anime'), 'poster'),
             (L(31274), row('kids_family_series'), 'poster'),
             (L(31129), row('kids_top'), 'poster'),
             (L(31276), row('kids_french'), 'poster')],
    'movies': [(L(31270), row('kids_movies'), 'poster'),
               (L(31271), row('kids_animation'), 'poster'),
               (L(31129), row('kids_top'), 'poster')],
    'series': [(L(31273), row('kids_series'), 'poster'),
               (L(31274), row('kids_family_series'), 'poster'),
               (L(31276), row('kids_french'), 'poster')],
    'anime': [(L(31275), row('kids_anime'), 'poster'),
              (L(31271), row('kids_animation'), 'poster'),
              (L(31273), row('kids_series'), 'poster')],
}
# Entrées cachées au profil Enfants (placées après Accueil, Films, Séries, Animés et Mes listes :
# les numéros d'élément utilisés pour replacer la sélection du menu ne bougent pas).
ADULT_ONLY = ('docs', 'replay', 'vstream', 'extensions', 'livetv', 'guide', 'mylist', 'settings')

SEARCH = ('search', L(31107), 'search', ['RunPlugin(%sa=search)' % P])
# Sans add-on TV allumé (aucune chaîne prête, analyse en cours), Kodi afficherait « Aucune extension
# enregistreur vidéo activée » : l'extension dit plutôt où en est l'analyse, puis ouvre la TV.
# TV allumée mais vide (IPTV Simple éteint par Kodi après une erreur, instance éteinte, module de
# lecture éteint) : l'extension répare et relance la TV au lieu d'ouvrir une page vide.
_TV_READY = 'System.HasPVRAddon + PVR.HasTVChannels'
LIVETV = ('livetv', L(31016), 'livetv', [(_TV_READY, 'ActivateWindow(TVChannels)'),
                                         ('!System.HasPVRAddon | !PVR.HasTVChannels',
                                          'RunPlugin(%sa=tv_wait&window=TVChannels)' % P)])
GUIDE = ('guide', L(31078), 'guide', [(_TV_READY, 'ActivateWindow(TVGuide)'),
                                      ('!System.HasPVRAddon | !PVR.HasTVChannels',
                                       'RunPlugin(%sa=tv_wait&window=TVGuide)' % P)])
SETTINGS = ('settings', L(31027), 'settings', ['ActivateWindow(Settings)'])
POWER = ('power', L(31204), 'power', ['ActivateWindow(ShutdownMenu)'])
PROFILE = ('profile', '$INFO[Window(Home).Property(raketa.profile.label),,]', 'person',
           ['RunPlugin(%sa=profiles)' % P])
# Menu de gauche court : profil en haut, puis l'essentiel. Les autres rubriques sont des tuiles de
# la rangée « Explorer » de l'Accueil (a=explore, ouvertes par le minuteur raketa_goto).
# TV en direct et Réglages (cachés au profil Enfants) viennent après Mes listes : les numéros
# des premières entrées, qui servent à replacer la sélection, ne changent pas d'un profil à l'autre.
SIDEBAR = ('profile', 'search', 'home', 'movies', 'series', 'anime', 'lists', 'livetv', 'settings', 'power')
EXPLORE = ('foryou', 'docs', 'replay', 'guide', 'vstream', 'extensions', 'mylist')
# Rubriques que raketa.goto sait ouvrir : tuiles « Explorer », plus TV en direct et Mes listes
# (touches rouge et bleue de la télécommande, voir remote.py), et l'Accueil (Retour d'une plateforme).
GOTO = EXPLORE + ('livetv', 'lists', 'home')


def prop(name):
    return 'Window(Home).Property(raketa.%s)' % name


def leading_personal(rows):
    """Rangées perso en tête (Continuer, Téléchargements, À suivre, Parce que…, Saga) : souvent
    vides, elles ne comptent pas dans les paliers de chargement, sinon les rangées suivantes
    attendraient un palier que personne n'atteint (une rangée vide ne prend pas le focus)."""
    count = 0
    for _label, path, _style in rows:
        # Les emplacements « Mes listes » aussi : souvent vides (moins de 6 listes), ils ne doivent
        # pas bloquer « Plateformes » et « Gérer mes listes » qui les suivent.
        if path in SPECIAL or any(part in path for part in ('a=continue', 'raketa.lists.r', 'a=explore',
                                                            'a=providers')):
            count += 1
        else:
            break
    return count


def first_depth(key, rows):
    """Rangées chargées à l'ouverture. « Mes listes » : toutes (lues sur la box, souvent vides) ; les
    emplacements vides cacheraient sinon « Gérer mes listes », jamais atteinte donc jamais chargée."""
    return len(rows) if key == 'lists' else 1 + leading_personal(rows)


def section_actions(key, title, rows, go_home=True):
    actions = ['SetProperty(raketa.title,"%s",home)' % title,
               'SetProperty(raketa.depth,%d,home)' % first_depth(key, rows)]
    if key in TOUCH_FULL:
        actions.append('ClearProperty(raketa.touchmax,home)')
    else:
        actions.append('SetProperty(raketa.touchmax,%d,home)' % (leading_personal(rows) + TOUCH_CATALOG))
    if any(E in unquote(r[1]) for r in rows):     # liste d'Elementum, directe ou lue par Raketa (trakt())
        # Elementum dort sur une petite box : on le réveille, ses rangées se rechargent ensuite.
        actions.append('RunPlugin(%sa=elementum_wake)' % P)
    for n in range(1, ROWS + 1):
        label, path, style = rows[n - 1] if n <= len(rows) else ('', '', 'poster')
        if label.startswith('$INFO['):        # nom choisi par l'utilisateur : ses guillemets sont protégés
            actions.append('SetProperty(raketa.r%d.label,$ESC%s,home)' % (n, label[1:]))
        else:
            actions.append('SetProperty(raketa.r%d.label,"%s",home)' % (n, label))
        actions.append('SetProperty(raketa.r%d.path,"%s",home)' % (n, path))
        actions.append('SetProperty(raketa.r%d.style,%s,home)' % (n, style))
    actions.append('SetProperty(raketa.section,%s,home)' % key)   # en dernier : sert de condition au démarrage
    if go_home:
        actions += ['SetProperty(raketa.jump,1,home)', 'ActivateWindow(Home)']
    return actions


def specials_at(n):
    """[(clé, nom)] des rangées spéciales qu'une rubrique peut mettre à la place n. Sans ce tri, chaque
    rangée testait les neuf : autant de conditions recalculées par Kodi à chaque image."""
    paths = set(rows[n - 1][1] for rows in [r for _k, _t, _i, r in SECTIONS] + list(KIDS_SECTIONS.values())
                if n <= len(rows))
    return [(key, name) for key, name in sorted(SPECIAL.items()) if key in paths]


def row_visible(n):
    """Rangée affichée : adresse renseignée, et pas de « Continuer » vide, de chaînes absentes
    ni de « Parce que tu as regardé » sans historique. En mode tactile, seulement les premières
    rangées de la rubrique (raketa.touchmax, posée par la rubrique ; vide = toutes)."""
    path = prop('r%d.path' % n)
    touchmax = prop('touchmax')
    return ('!String.IsEmpty(%s)'
            ' + [!String.Contains(%s,a=continue) | Skin.HasSetting(raketa_has_continue)]'
            ' + [[!String.StartsWith(%s,pvr://) + !String.Contains(%s,a=tv_row)] | PVR.HasTVChannels]'
            '%s'
            ' + [!%s | String.IsEmpty(%s) | Integer.IsGreaterOrEqual(%s,%d)]') % (
                path, path, path, path, ''.join(
                    ' + [!String.IsEqual(%s,%s) | !String.IsEmpty(%s)]' % (path, key, prop(name + '.path'))
                    for key, name in specials_at(n)),
                TOUCH, touchmax, touchmax, n)


def list_id(n):
    return 5000 + n * 10 + 1


POINTER_SETTING = 'raketa_pointer'


def row_down(n):
    """Bas : va à la rangée n. Vue en dernier sur une autre page, elle repart de son premier titre.

    Kodi garde la position d'une rangée quand son contenu change : « Films » s'ouvrait au 5e titre,
    les premiers cachés à gauche. Jamais dans l'onfocus de la rangée : Kodi garde la réponse d'une
    condition pendant toute une image, la rangée se redonnait la main sans fin et Kodi se figeait.
    C'est la rangée (le groupe) qui est cachée, pas sa liste : Control.IsVisible(liste) répond toujours oui,
    et Bas partait dans une rangée cachée."""
    lid = list_id(n)
    stale = ('Control.IsVisible(%d) + !String.IsEqual(%s,%s) + Integer.IsGreater(Container(%d).CurrentItem,1)'
             % (lid - 1, prop('rowof.%d' % n), prop('section'), lid))
    return ['        <ondown condition="%s">SetFocus(%d,0,absolute)</ondown>' % (stale, lid),
            '        <ondown condition="![%s]">%d</ondown>' % (stale, lid)]


def tile_list(n):
    """Une seule liste par rangée : la mise en page (affiche ou vignette) suit raketa.rN.style.

    Type de la liste (paramètre rowtype de HomeRows) : « fixedlist » à la télécommande (la sélection
    reste à gauche, la rangée glisse dessous) ; « list » avec un pointeur (Magic Remote des TV LG,
    souris) : dans une fixedlist, Kodi fait défiler la rangée sous le pointeur et un clic ouvre
    toujours l'affiche de gauche, alors qu'une list prend l'affiche pointée."""
    lid = list_id(n)
    wide = 'String.IsEqual(%s,wide)' % prop('r%d.style' % n)
    top = 'String.IsEqual(%s,top)' % prop('r%d.style' % n)
    lines = [
        '      <control type="$PARAM[rowtype]" id="%d">' % lid,
        '        <left>0</left><top>50</top><width>1780</width><height>344</height>',
        '        <orientation>horizontal</orientation>',
        '        <focusposition>0</focusposition><movement>0</movement>',
        '        <scrolltime tween="cubic" easing="out">220</scrolltime>',
        '        <preloaditems>1</preloaditems>',
        # Un clic sur un film ou une série ouvre sa page (Lecture, saisons, saga…) ; « Continuer » et
        # « Téléchargements » n'ont pas raketa.page : le clic y reprend la lecture.
        '        <onclick condition="!String.IsEmpty(ListItem.Property(raketa.page)) + !Skin.HasSetting(raketa_click_play)">Action(Info)</onclick>',
        PLAY_DIRECT,
        TILE_RUN,
        MORE_TILE,
    ] + ROW_NAV + [
        # Chargement progressif : atteindre la rangée n charge les rangées jusqu'à n + 2.
        '        <onfocus condition="Integer.IsLess(%s,%d)">SetProperty(raketa.depth,%d,home)</onfocus>'
        % (prop('depth'), n, n),
        # La page où cette rangée a été vue en dernier (voir row_down).
        '        <onfocus condition="!String.IsEqual(%s,%s)">SetProperty(raketa.rowof.%d,$INFO[%s],home)</onfocus>'
        % (prop('rowof.%d' % n), prop('section'), n, prop('section')),
    ]
    if n > 1:
        lines.append('        <onup>%d</onup>' % list_id(n - 1))
    else:
        # vStream absent : ▲ revient au bouton « Lancer l'assistant » (7000, Home.xml).
        lines.append('        <onup condition="!System.HasAddon(plugin.video.vstream)">7000</onup>')
    if n < ROWS:
        lines += row_down(n + 1)
    lines += [
        '        <itemlayout condition="%s" width="424" height="344">' % wide,
        '          <include content="WideTile" />',
        '        </itemlayout>',
        '        <itemlayout condition="%s" width="320" height="344">' % top,
        '          <include content="TopTile" />',
        '        </itemlayout>',
        '        <itemlayout width="232" height="344">',
        '          <include content="PosterTile" />',
        '        </itemlayout>',
        '        <focusedlayout condition="%s" width="424" height="344">' % wide,
        '          <include content="WideTile"><param name="focused" value="Control.HasFocus(%d)" /></include>' % lid,
        '        </focusedlayout>',
        '        <focusedlayout condition="%s" width="320" height="344">' % top,
        '          <include content="TopTile"><param name="focused" value="Control.HasFocus(%d)" /></include>' % lid,
        '        </focusedlayout>',
        '        <focusedlayout width="232" height="344">',
        '          <include content="PosterTile"><param name="focused" value="Control.HasFocus(%d)" /></include>' % lid,
        '        </focusedlayout>',
        '        <content target="videos" limit="40">$VAR[Row%dContent]</content>' % n,
        '      </control>',
    ]
    return lines


def home_rows():
    out = ['  <include name="HomeRows">',
           '    <param name="rowtype" default="fixedlist" />',
           '    <definition>']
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
            '        <label>$VAR[Row%dLabel]</label>' % n,
            '      </control>',
            '      <control type="label">',
            '        <left>20</left><top>140</top><width>1500</width><height>60</height>',
            '        <font>font13</font><textcolor>mute</textcolor>',
            '        <label>%s</label>' % L(31001),
            '        <visible>Container(%d).IsUpdating</visible>' % lid,
            '      </control>',
            '      <control type="label">',
            '        <left>20</left><top>140</top><width>1500</width><height>60</height>',
            '        <font>font13</font><textcolor>mute</textcolor>',
            '        <label>$VAR[EmptyRowText]</label>',
            '        <visible>!Container(%d).IsUpdating + Integer.IsEqual(Container(%d).NumItems,0)</visible>'
            % (lid, lid),
            '      </control>',
        ]
        out += tile_list(n)
        out.append('    </control>')
    out += ['    </definition>', '  </include>']
    return out


# --- Accueil tactile : sur le modèle de la page TV ------------------------------------------------
# Au doigt, une rangée « fixedlist » lance toujours sa première affiche : Kodi y fait glisser la
# rangée d'un cran au lieu de choisir l'affiche touchée. La page TV marche, elle, au doigt : une
# liste de groupes (list) et une grille de chaînes (panel) choisissent l'élément touché et défilent
# sous le doigt. L'accueil tactile reprend ce modèle : une pastille par catalogue (Continuer,
# Tendances…) et la grille du catalogue choisi, qui défile de haut en bas.
PILL_W, PILL_H = 400, 84
POSTER_ZOOM = 125           # affiches 25 % plus grandes qu'à la télécommande : 6 par ligne
GRID_TOP, GRID_W = 272, 1750


def pill_layout(selected):
    """Pastille de catalogue : la pastille choisie est pleine (couleur d'accent), les autres
    discrètes. À la télécommande, un liseré blanc montre que les pastilles ont le focus."""
    tag = 'focusedlayout' if selected else 'itemlayout'
    lines = ['        <%s width="%d" height="%d">' % (tag, PILL_W, PILL_H)]

    def pill(left, top, color, visible=None):
        out = ['          <control type="image">',
               '            <left>%d</left><top>%d</top><width>%d</width><height>%d</height>'
               % (left, top, PILL_W - 2 * left, PILL_H - 2 * top),
               '            <texture border="32">pill.png</texture><colordiffuse>%s</colordiffuse>' % color]
        if visible:
            out.append('            <visible>%s</visible>' % visible)
        return out + ['          </control>']
    if selected:
        lines += pill(4, 6, 'focus', 'Control.HasFocus(%d)' % PILLS) + pill(8, 10, 'accent')
    else:
        lines += pill(8, 10, 'E61A1F30')
    lines += ['          <control type="label">',
              '            <left>28</left><top>10</top><width>%d</width><height>%d</height>' % (PILL_W - 56, PILL_H - 20),
              '            <font>font13_semi</font><textcolor>%s</textcolor>' % ('focustext' if selected else 'dim'),
              '            <align>center</align><aligny>center</aligny>',
              '            <label>$VAR[PillLabel]</label>',
              '          </control>',
              '        </%s>' % tag]
    return lines


def grid_layouts():
    """Grille : vignettes 16:9 pour « Continuer » et les chaînes, sinon des affiches agrandies."""
    focused = '<param name="focused" value="Control.HasFocus(%d)" />' % GRID
    zoom = ('<animation effect="zoom" start="%d" end="%d" center="0,0" time="0" condition="true">'
            'Conditional</animation>' % (POSTER_ZOOM, POSTER_ZOOM))
    pw, ph = 232 * POSTER_ZOOM // 100, 344 * POSTER_ZOOM // 100
    lines = []
    for tag in ('itemlayout', 'focusedlayout'):
        param = focused if tag == 'focusedlayout' else ''
        lines += ['        <%s condition="$EXP[TouchGridWide]" width="424" height="344">' % tag,
                  '          <include content="WideTile">%s</include>' % param,
                  '        </%s>' % tag,
                  '        <%s width="%d" height="%d">' % (tag, pw, ph),
                  '          <control type="group">',
                  '            ' + zoom,
                  '            <include content="PosterTile">%s</include>' % param,
                  '          </control>',
                  '        </%s>' % tag]
    return lines


def touch_home():
    out = ['  <include name="HomeTouchGrid">',
           '    <control type="group" id="5000">',
           '      <left>170</left><top>0</top><width>%d</width><height>1080</height>' % GRID_W,
           '      <defaultcontrol always="true">%d</defaultcontrol>' % GRID,
           # Pastilles des catalogues : toucher une pastille charge son catalogue dans la grille,
           # remise en haut (la grille garde encore les anciennes affiches à cet instant).
           '      <control type="list" id="%d">' % PILLS,
           '        <left>0</left><top>176</top><width>%d</width><height>%d</height>' % (GRID_W, PILL_H),
           '        <orientation>horizontal</orientation>',
           '        <scrolltime tween="cubic" easing="out">200</scrolltime>',
           '        <onleft>9093</onleft><ondown>%d</ondown>' % GRID] + TOUCH_BACK
    out += pill_layout(False) + pill_layout(True)
    out.append('        <content>')
    for n in range(1, ROWS + 1):
        out += ['          <item>',
                # « r1 » et non « 1 » : Kodi lit un nombre seul comme le numéro d'un texte traduit
                '            <property name="row">r%d</property>' % n,
                '            <onclick>SetFocus(%d,0,absolute)</onclick>' % GRID,
                '            <visible>%s</visible>' % escape(row_visible(n)),
                '          </item>']
    out += ['        </content>',
            '      </control>',
            # La grille : on la fait défiler du doigt, on touche une affiche pour la lancer.
            '      <control type="panel" id="%d">' % GRID,
            '        <left>0</left><top>%d</top><width>%d</width><height>%d</height>'
            % (GRID_TOP, GRID_W, 1080 - GRID_TOP),
            '        <orientation>vertical</orientation>',
            '        <scrolltime tween="cubic" easing="out">220</scrolltime>',
            '        <preloaditems>1</preloaditems>',
            '        <onup>SetProperty(raketa.pills,1,home)</onup><onup>%d</onup>' % PILLS,
            '        <onleft>9093</onleft>',
            '        <onclick condition="!String.IsEmpty(ListItem.Property(raketa.page)) + !Skin.HasSetting(raketa_click_play)">Action(Info)</onclick>',
            PLAY_DIRECT,
            TILE_RUN,
            MORE_TILE,
            '        <onfocus>ClearProperty(raketa.pills,home)</onfocus>'] + TOUCH_BACK + [
            # pendant le chargement d'un autre catalogue, les anciennes affiches s'estompent
            '        <animation effect="fade" start="100" end="25" time="150" condition="Container(%d).IsUpdating">'
            'Conditional</animation>' % GRID]
    out += grid_layouts()
    out += ['        <content target="videos" limit="60">$VAR[TouchGridContent]</content>',
            '      </control>',
            '      <control type="label">',
            '        <left>0</left><top>%d</top><width>%d</width><height>80</height>' % (GRID_TOP + 160, GRID_W),
            '        <font>font13</font><textcolor>mute</textcolor><align>center</align>',
            '        <label>%s</label>' % L(31001),
            '        <visible>Container(%d).IsUpdating + Integer.IsEqual(Container(%d).NumItems,0)</visible>'
            % (GRID, GRID),
            '      </control>',
            '      <control type="label">',
            '        <left>0</left><top>%d</top><width>%d</width><height>80</height>' % (GRID_TOP + 160, GRID_W),
            '        <font>font13</font><textcolor>mute</textcolor><align>center</align>',
            '        <label>$VAR[EmptyRowText]</label>',
            '        <visible>!Container(%d).IsUpdating + Integer.IsEqual(Container(%d).NumItems,0)</visible>'
            % (GRID, GRID),
            '      </control>',
            '    </control>',
            '  </include>']
    return out


def timers():
    """Timers.xml : Kodi ne lit pas les includes dans ce fichier, on l'écrit en entier."""
    out = ['<?xml version="1.0" encoding="UTF-8"?>',
           '<!-- Fichier généré par tools/gen_sections.py : modifier le script, pas ce fichier. -->',
           '<timers>',
           # Signe de vie de l'apparence pour le service : il efface raketa.skin.beat, l'apparence le
           # remet aussitôt. Plus de signe de vie = plus d'apparence (Kodi l'a retirée pour la mettre
           # à jour) : écran noir, que le service répare (service.py, _watch_skin).
           '  <timer>',
           '    <name>raketa_skin_beat</name>',
           '    <description>Signe de vie de l\'apparence (écran noir après une mise à jour)</description>',
           '    <start>String.IsEmpty(Window(Home).Property(raketa.skin.beat))</start>',
           # Arrêt au bout d'une seconde, quoi qu'il arrive : Kodi ne regarde la condition de départ
           # qu'à l'arrêt. Avec « signe présent » comme arrêt, un signe effacé par le service juste
           # après le départ laissait le minuteur en marche pour toujours (faux écran noir réparé).
           '    <stop>Integer.IsGreater(Skin.TimerElapsedSecs(raketa_skin_beat),0)</stop>',
           '    <onstart>SetProperty(raketa.skin.beat,1,home)</onstart>',
           '  </timer>',
           # vStream a sa propre question « Reprendre la lecture » : il la pose dès qu'un titre qu'il
           # connaît s'ouvre avant 3 min (« Depuis le début », ou reprise qui attend l'hébergeur), par-dessus
           # la réponse déjà donnée à Raketa Flow. Fermée sans choix, elle ne change rien à la vidéo ; le
           # temps qu'elle se ferme, DialogSelect.xml la cache. Lancée depuis les menus de vStream
           # (raketa.playing vide), elle reste.
           '  <timer>',
           '    <name>raketa_vstream_resume</name>',
           '    <description>Une seule question « Reprendre ? » : celle de Raketa Flow</description>',
           '    <start>Window.IsActive(selectdialog) + !String.IsEmpty(Window(Home).Property(raketa.playing))'
           ' + String.IsEqual(Control.GetLabel(1),Reprendre la lecture)</start>',
           '    <stop>Integer.IsGreater(Skin.TimerElapsedSecs(raketa_vstream_resume),0)</stop>',
           '    <onstart>Dialog.Close(selectdialog,true)</onstart>',
           '  </timer>',
           # Les rangées se chargent après l'ouverture de l'accueil : focus dès que la première est prête.
           '  <timer>',
           '    <name>raketa_home_focus</name>',
           '    <description>Focus sur la première rangée de l\'accueil</description>',
           # (ou focus resté sur « Lancer l'assistant », caché dès que vStream est installé)
           '    <start reset="true">Window.IsActive(Home) + [String.IsEmpty(System.CurrentControlId)'
           ' | [Control.HasFocus(7000) + System.HasAddon(plugin.video.vstream)]]'
           ' + !Window.IsActive(DialogBusy.xml)</start>',
           '    <stop>[!String.IsEmpty(System.CurrentControlId) + !Control.HasFocus(7000)] | !Window.IsActive(Home)'
           ' | Integer.IsGreater(Skin.TimerElapsedSecs(raketa_home_focus),0)</stop>',
           '    <onstart>SetFocus(5000)</onstart>',
           # Aucune rangée ne peut prendre le focus (catalogue vide ou en panne) : le menu de
           # gauche, sinon la télécommande ne ferait plus rien sur l'accueil.
           '    <onstop condition="Window.IsActive(Home) + [String.IsEmpty(System.CurrentControlId)'
           ' | [Control.HasFocus(7000) + System.HasAddon(plugin.video.vstream)]]'
           ' + !Skin.HasSetting(raketa_touch)">SetFocus(9000)</onstop>',
           # En mode tactile le menu de gauche est caché : le bouton Menu de la barre.
           '    <onstop condition="Window.IsActive(Home) + [String.IsEmpty(System.CurrentControlId)'
           ' | [Control.HasFocus(7000) + System.HasAddon(plugin.video.vstream)]]'
           ' + Skin.HasSetting(raketa_touch)">SetFocus(9095)</onstop>',
           '  </timer>',
           # Accueil tactile : à l'ouverture la grille n'est pas encore chargée et Kodi donne le
           # focus aux pastilles ; dès que la grille a des affiches, elle le reprend (sauf si l'on
           # est monté vers les pastilles à la télécommande : raketa.pills).
           '  <timer>',
           '    <name>raketa_touch_grid</name>',
           '    <description>Focus sur la grille de l\'accueil tactile</description>',
           '    <start reset="true">Window.IsActive(Home) + %s + Control.HasFocus(%d) + String.IsEmpty(%s)'
           ' + Integer.IsGreater(Container(%d).NumItems,0)</start>' % (TOUCH, PILLS, prop('pills'), GRID),
           '    <stop>!Control.HasFocus(%d) | !Window.IsActive(Home)'
           ' | Integer.IsGreater(Skin.TimerElapsedSecs(raketa_touch_grid),0)</stop>' % PILLS,
           '    <onstart>SetFocus(%d)</onstart>' % GRID,
           '  </timer>',
           # Changement de section : une image plus tard (rangées affichées/masquées à jour),
           # on va sur la première rangée visible, en haut de l'écran.
           '  <timer>',
           '    <name>raketa_section_jump</name>',
           '    <description>Première rangée après un changement de section</description>',
           '    <start reset="true">Window.IsActive(Home) + String.IsEqual(%s,1)</start>' % prop('jump'),
           '    <stop>String.IsEmpty(%s) | !Window.IsActive(Home)</stop>' % prop('jump')]
    # Page d'une plateforme (ouverte depuis « Mes listes », absente du menu) : le menu de
    # gauche se place sur « Mes listes », pour que Gauche / Retour y ramènent.
    lists_at = sidebar_index()['lists']
    out.append('    <onstart condition="String.IsEqual(%s,platform) + !Skin.HasSetting(raketa_touch)">'
               'SetFocus(9000,%d,absolute)</onstart>' % (prop('section'), lists_at))
    for n in range(1, ROWS + 1):
        cond = row_visible(n) + ''.join(' + ![%s]' % row_visible(k) for k in range(1, n))
        out.append('    <onstart condition="%s">SetFocus(%d,0,absolute)</onstart>' % (escape(cond), list_id(n)))
    # Mode tactile : première pastille, puis haut de la grille (la grille garde sinon la
    # position qu'elle avait dans le catalogue d'avant).
    out += ['    <onstart condition="%s">SetFocus(%d,0,absolute)</onstart>' % (TOUCH, PILLS),
            '    <onstart condition="%s">SetFocus(%d,0,absolute)</onstart>' % (TOUCH, GRID),
            '    <onstart condition="!%s">SetProperty(raketa.fresh,1,home)</onstart>' % TOUCH,
            '    <onstart>ClearProperty(raketa.jump,home)</onstart>',
            '  </timer>']
    # Kodi reprend le titre choisi avant s'il est aussi dans la nouvelle rangée : elle s'ouvrait dessus,
    # les premiers titres cachés à gauche. Une fois chargée, elle repart du début (une seule fois).
    loaded = ' | '.join('[Control.HasFocus(%d) + !Container(%d).IsUpdating + Integer.IsGreater(Container(%d).NumItems,0)]'
                        % (list_id(n), list_id(n), list_id(n)) for n in range(1, ROWS + 1))
    out += ['  <timer>',
            '    <name>raketa_fresh_row</name>',
            '    <description>Nouvelle page chargée : premier titre de la rangée</description>',
            '    <start reset="true">Window.IsActive(Home) + String.IsEqual(%s,1) + [%s]</start>' % (prop('fresh'), loaded),
            '    <stop>String.IsEmpty(%s)</stop>' % prop('fresh')]
    out += ['    <onstart condition="Control.HasFocus(%d) + Integer.IsGreater(Container(%d).CurrentItem,1)">'
            'SetFocus(%d,0,absolute)</onstart>' % ((list_id(n),) * 3) for n in range(1, ROWS + 1)]
    out += ['    <onstart>ClearProperty(raketa.fresh,home)</onstart>',
            '  </timer>']
    # Une rangée apparaît ou disparaît (« Continuer », chaînes TV, « À suivre », téléchargements…) ou
    # l'accueil se rouvre : on redonne le focus à la rangée active pour que la liste défile jusqu'à elle.
    # Si c'est elle qui vient de disparaître, raketa_lost_row passe à la suivante (Kodi restait dans la rangée cachée).
    flags = [('continue_on', 'Skin.HasSetting(raketa_has_continue)'),
             ('continue_off', '!Skin.HasSetting(raketa_has_continue)'),
             ('tv_on', 'PVR.HasTVChannels'), ('tv_off', '!PVR.HasTVChannels')]
    for name in sorted(set(SPECIAL.values())):
        flags += [(name + '_on', '!String.IsEmpty(%s)' % prop(name + '.path')),
                  (name + '_off', 'String.IsEmpty(%s)' % prop(name + '.path'))]
    for name, cond in flags:
        out += ['  <timer>',
                '    <name>raketa_refocus_%s</name>' % name,
                '    <description>Recentre l\'accueil sur la rangée active</description>',
                '    <start reset="true">Window.IsActive(Home) + %s</start>' % cond,
                '    <stop>!Window.IsActive(Home) | ![%s]</stop>' % cond]
        # (jamais vers une rangée cachée : à la réouverture de l'accueil, le dernier de ces minuteurs y ramenait)
        out += ['    <onstart condition="Control.HasFocus(%d) + Control.IsVisible(%d)">SetFocus(%d)</onstart>'
                % (list_id(n), list_id(n) - 1, list_id(n)) for n in range(1, ROWS + 1)]
        out.append('  </timer>')
    gone = ' | '.join('[Control.HasFocus(%d) + ![%s]]' % (list_id(n), row_visible(n)) for n in range(1, ROWS + 1))
    # (« Bas » irait à la fenêtre ouverte par-dessus : on attend qu'elle se ferme)
    lost = 'Window.IsActive(Home) + !System.HasActiveModalDialog + !String.IsEmpty(%s) + String.IsEmpty(%s) + [%s]' % (prop('r1.path'), prop('jump'), gone)
    out += ['  <timer>',
            '    <name>raketa_lost_row</name>',
            '    <description>La rangée active a disparu : la suivante prend la main</description>',
            '    <start reset="true">%s</start>' % escape(lost),
            '    <stop>![%s] | Integer.IsGreater(Skin.TimerElapsedSecs(raketa_lost_row),0)</stop>' % escape(lost),
            '    <onstart>Action(Down)</onstart>',
            '  </timer>']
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
    # Défilement continu : en approchant de la fin d'une liste vStream, l'extension a fourni
    # l'adresse de la même liste avec 2 pages de plus (raketa.more) ; on la recharge et on
    # revient sur l'élément où l'on était (raketa.index), sans que l'on voie de « page suivante ».
    more = 'Container.Property(raketa.more)'
    out += ['  <timer>',
            '    <name>raketa_more</name>',
            '    <description>Charge la suite de la liste</description>',
            '    <start reset="true">Window.IsActive(Videos) + !Container.IsUpdating'
            ' + String.IsEqual(ListItem.Property(raketa.near_end),true) + !String.IsEmpty(%s)</start>' % more,
            '    <stop>!Window.IsActive(Videos) | Integer.IsGreater(Skin.TimerElapsedSecs(raketa_more),0)</stop>',
            '    <onstart>SetProperty(raketa.scrollpos,$INFO[ListItem.Property(raketa.index)],home)</onstart>',
            '    <onstart>Container.Update($INFO[%s],replace)</onstart>' % more,
            '  </timer>',
            '  <timer>',
            '    <name>raketa_more_restore</name>',
            '    <description>Revient sur l\'élément après le chargement de la suite</description>',
            '    <start reset="true">Window.IsActive(Videos) + !Container.IsUpdating'
            ' + !String.IsEmpty(%s)</start>' % prop('scrollpos'),
            '    <stop>String.IsEmpty(%s) | !Window.IsActive(Videos)</stop>' % prop('scrollpos')]
    for view in (50, 51, 52):
        out.append('    <onstart condition="Control.IsVisible(%d)">SetFocus(%d,$INFO[%s],absolute)</onstart>'
                   % (view, view, prop('scrollpos')))
    opening = prop('opening')
    root = ('Window.IsActive(Videos) + !Window.IsActive(busydialog) + !Window.IsActive(busydialognocancel)'
            ' + !Container.IsUpdating + String.IsEmpty(Container.FolderPath)'
            ' + Integer.IsGreater(Container.NumItems,0) + !String.IsEmpty(%s)'
            # (une vidéo se lance : son écran de chargement recevrait le Retour, et l'annulerait)
            ' + !System.HasActiveModalDialog + String.IsEmpty(%s)' % (opening, prop('loading.title')))
    cancelled = ['  <timer>',
                 '    <name>raketa_cancelled_folder</name>',
                 '    <description>Dossier abandonné par Retour : pas la racine des vidéos de Kodi</description>',
                 '    <start reset="true">%s</start>' % root,
                 '    <stop>String.IsEmpty(%s)</stop>' % opening,
                 '    <onstart condition="!String.IsEqual(%s,1)">RunPlugin(%sa=page&amp;r=1&amp;$INFO[%s])</onstart>'
                 % (opening, P, opening),
                 '    <onstart>Action(Back)</onstart>',
                 '    <onstart>ClearProperty(raketa.opening,home)</onstart>',
                 '  </timer>']
    out += ['    <onstart>ClearProperty(raketa.scrollpos,home)</onstart>',
            '  </timer>'] + cancelled
    # Page d'une série : les deux colonnes s'ouvrent sur la saison et l'épisode à reprendre
    # (ou S1 · É1). Sans cela, Kodi garde la place de la page précédente (une autre série).
    # raketa.for : la page à qui appartiennent les boutons (5005), pour ne pas suivre ceux
    # d'une page précédente. Une seule fois par page (raketa.infoseason / infoep), dans les
    # 12 premières secondes, et seulement si l'on est encore sur le bouton de lecture : on ne
    # déplace jamais ce que l'on parcourt. raketa_info_open compte le temps depuis l'ouverture.
    page_q = 'ListItem.Property(raketa.q)'
    buttons = 'Container(5005).ListItemAbsolute(0)'
    # infobrowsed : on est descendu dans les colonnes (puis revenu au bouton) : on n'y touche plus.
    # IsUpdating : Kodi garde les éléments de la page d'avant pendant le chargement (une place
    # demandée sur l'ancienne liste serait ramenée à sa taille, et gardée).
    fresh = ('Window.IsActive(movieinformation) + Control.HasFocus(21)'
             ' + !Integer.IsGreater(Skin.TimerElapsedSecs(raketa_info_open),12)'
             ' + String.IsEqual(%s.Property(raketa.for),%s)'
             ' + !String.IsEqual(Window(Home).Property(raketa.infobrowsed),%s)'
             ' + !Container(5010).IsUpdating' % (buttons, page_q, page_q))
    out += ['  <timer>',
            '    <name>raketa_info_open</name>',
            '    <description>Page d\'un titre : temps depuis son ouverture</description>',
            '    <start reset="true">Window.IsActive(movieinformation)</start>',
            '    <stop>!Window.IsActive(movieinformation)</stop>',
            '  </timer>',
            '  <timer>',
            '    <name>raketa_info_season</name>',
            '    <description>Page d\'une série : ouvre la saison à reprendre</description>',
            '    <start reset="true">%s + Integer.IsGreater(Container(5010).NumItems,0)'
            ' + !String.IsEmpty(%s.Property(raketa.seasonpos))'
            ' + !String.IsEqual(Window(Home).Property(raketa.infoseason),%s)</start>' % (fresh, buttons, page_q),
            '    <stop>!Window.IsActive(movieinformation) | Integer.IsGreater(Skin.TimerElapsedSecs(raketa_info_season),0)</stop>',
            '    <onstart>SetProperty(raketa.infoseason,$INFO[%s],home)</onstart>' % page_q,
            '    <onstart>SetFocus(5010,$INFO[%s.Property(raketa.seasonpos)],absolute)</onstart>' % buttons,
            '    <onstart>SetFocus(21)</onstart>',
            '  </timer>',
            '  <timer>',
            '    <name>raketa_info_episode</name>',
            '    <description>Page d\'une série : place la colonne sur l\'épisode à reprendre</description>',
            '    <start reset="true">%s + String.IsEqual(Window(Home).Property(raketa.infoseason),%s)'
            ' + !String.IsEqual(Window(Home).Property(raketa.infoep),%s)'
            ' + Integer.IsGreater(Container(5020).NumItems,0) + !Container(5020).IsUpdating'
            ' + String.IsEqual(Container(5020).ListItemAbsolute(0).Season,%s.Property(raketa.season))</start>'
            % (fresh, page_q, page_q, buttons),
            '    <stop>!Window.IsActive(movieinformation) | Integer.IsGreater(Skin.TimerElapsedSecs(raketa_info_episode),0)</stop>',
            '    <onstart>SetProperty(raketa.infoep,$INFO[%s],home)</onstart>' % page_q,
            '    <onstart>SetFocus(5020,$INFO[%s.Property(raketa.epos)],absolute)</onstart>' % buttons,
            '    <onstart>SetFocus(21)</onstart>',
            '  </timer>']
    # Commandes du lecteur : elles s'effacent seules (5 s en lecture, 15 s en
    # pause), sauf si un menu (audio, sous-titres, source…) est ouvert par-dessus.
    out += ['  <timer>',
            '    <name>raketa_osd_autoclose</name>',
            '    <description>Cache les commandes du lecteur sans toucher la télécommande</description>',
            '    <start>Window.IsActive(videoosd)</start>',
            '    <stop>!Window.IsActive(videoosd) | [System.IdleTime(5) + !Player.Paused] | System.IdleTime(15)</stop>',
            '    <onstop condition="Window.IsActive(videoosd) + !Window.IsVisible(DialogSelect.xml)'
            ' + !Window.IsVisible(DialogSettings.xml) + !Window.IsVisible(DialogSubtitles.xml)'
            ' + !Window.IsVisible(DialogPlayerProcessInfo.xml) + !Window.IsVisible(DialogPVRChannelsOSD.xml)'
            ' + !Window.IsVisible(raketa-tracks.xml) + !Skin.HasSetting(raketa_osd_keep)">Dialog.Close(videoosd)</onstop>',
            '  </timer>']
    # Retour pendant une vidéo : arrêt juste après la sortie du plein écran (voir VideoFullScreen.xml). C'est le
    # service qui le fait (letgo.py) ; ici, le filet : la demande est encore là une seconde après.
    asked = '!String.IsEmpty(Window(Home).Property(raketa.backstop))'
    out += ['  <timer>',
            '    <name>raketa_back_wait</name>',
            '    <description>Vidéo quittée : le service doit l\'arrêter</description>',
            '    <start reset="true">' + asked + ' + [String.IsEqual(Window(Home).Property(raketa.leave),stop)'
            ' | !Window.IsActive(fullscreenvideo) + !Window.IsActive(fullscreenlivetv)]</start>',
            '    <stop>String.IsEmpty(Window(Home).Property(raketa.backstop))</stop>',
            '  </timer>',
            '  <timer>',
            '    <name>raketa_back_stop</name>',
            '    <description>Retour = arrêt net, sans écran noir</description>',
            '    <start reset="true">' + asked + ' + Integer.IsGreater(Skin.TimerElapsedSecs(raketa_back_wait),0)</start>',
            '    <stop>String.IsEmpty(Window(Home).Property(raketa.backstop))</stop>',
            '    <onstart>ClearProperty(raketa.backstop,home)</onstart>',
            '    <onstart>ClearProperty(raketa.leave,home)</onstart>',
            '    <onstart condition="Player.HasVideo">PlayerControl(Stop)</onstart>',
            '  </timer>']
    # Écran d'ouverture : l'accueil s'ouvre quand le service a préparé ses rangées (barre et
    # pourcentage à l'écran). Filets : sans aucun signe du service après 10 s, ou au bout de 50 s,
    # l'accueil s'ouvre quand même ; OK sur la télécommande l'ouvre tout de suite.
    # Avec plusieurs profils (« Qui regarde ? » au démarrage), l'accueil attend le choix du profil :
    # le service a jusqu'à 60 s pour démarrer (Mi Box 2), sinon l'alarme de 2 min reste le filet.
    out += ['  <timer>',
            '    <name>raketa_startup</name>',
            '    <description>Ouverture : accueil dès que Raketa Flow est prêt</description>',
            '    <start reset="true">Window.IsActive(startup)</start>',
            '    <stop>!Window.IsActive(startup)'
            ' | [!String.IsEmpty(Window(Home).Property(raketa.boot.done))'
            ' + Integer.IsGreater(Skin.TimerElapsedSecs(raketa_startup),0)]'
            ' | [String.IsEmpty(Window(Home).Property(raketa.boot))'
            ' + Integer.IsGreater(Skin.TimerElapsedSecs(raketa_startup),10)'
            ' + !Skin.HasSetting(raketa_profile_ask)]'
            ' | [String.IsEmpty(Window(Home).Property(raketa.boot))'
            ' + Integer.IsGreater(Skin.TimerElapsedSecs(raketa_startup),60)]'
            ' | [Integer.IsGreater(Skin.TimerElapsedSecs(raketa_startup),50)'
            ' + String.IsEmpty(Window(Home).Property(raketa.profile.picking))'
            # pas de $EXP ici : Kodi ne les remplace que dans les fenêtres (voir RaketaProfileWait)
            ' + ![' + PROFILE_WAIT + ']]</stop>',
            '    <onstop condition="Window.IsActive(startup)">CancelAlarm(raketa_startup,true)</onstop>',
            '    <onstop condition="Window.IsActive(startup)">ReplaceWindow($INFO[System.StartupWindow])</onstop>',
            '  </timer>']
    out += goto_timer()
    out += tv_empty_timer()
    out.append('</timers>')
    return out


def row_content_values(n, first='', near=''):
    """Adresse à charger pour la rangée n (rangées spéciales, « Continuer » rechargé après une
    lecture). first : condition placée en tête (grille tactile) ; near : chargement progressif."""
    path = prop('r%d.path' % n)
    specials = [('String.IsEqual(%s,%s)' % (path, key), name) for key, name in specials_at(n)]
    plain = ''.join(' + !%s' % cond for cond, _ in specials)
    # Rangées de l'extension : rechargées quand les marques des affiches changent (raketa.marks,
    # changé par le service après une lecture : « Vu », avancement, épisode en cours).
    marks = '$INFO[%s,&amp;mk=]' % prop('marks')
    # (Pas « Nouveaux épisodes » : son adresse change déjà avec ses cartes, elles n'ont pas de marque.)
    # (Rangée spéciale vide : rien à charger, sinon Kodi demandait l'adresse « &mk=… », une erreur au journal.)
    out = ['    <value condition="%s%s%s%s">$INFO[%s]%s</value>'
           % (first, cond, '' if name == 'newep' else ' + !String.IsEmpty(%s)' % prop(name + '.path'), near,
              prop(name + '.path'), '' if name == 'newep' else marks) for cond, name in specials]
    ours = 'String.Contains(%s,plugin.video.raketaflow)' % path
    out += [
        # « Continuer » se recharge quand le service change raketa.rev (fin de lecture).
        '    <value condition="%sString.Contains(%s,a=continue)%s">$INFO[%s]$INFO[%s,&amp;rev=]</value>'
        % (first, path, near, path, prop('rev')),
        '    <value condition="%s!String.Contains(%s,a=continue) + %s%s%s">$INFO[%s]%s</value>'
        % (first, path, ours, plain, near, path, marks),
        '    <value condition="%s!%s%s%s">$INFO[%s]</value>' % (first, ours, plain, near, path),
    ]
    return out


def row_content_vars():
    out = []
    for n in range(1, ROWS + 1):
        path = prop('r%d.path' % n)
        # Une Mi Box peine à lancer 6 extensions à la fois : les rangées lointaines attendent.
        near = ' + Integer.IsGreaterOrEqual(%s,%d)' % (prop('depth'), n - 2) if n > EAGER_ROWS else ''
        specials = [('String.IsEqual(%s,%s)' % (path, key), name) for key, name in specials_at(n)]
        out += ['  <variable name="Row%dLabel">' % n]
        out += ['    <value condition="%s">$INFO[%s]</value>' % (cond, prop(name + '.label'))
                for cond, name in specials]
        out += ['    <value>$INFO[%s]</value>' % prop('r%d.label' % n),
                '  </variable>',
                '  <variable name="Row%dContent">' % n]
        out += row_content_values(n, near=near)
        out.append('  </variable>')
    # Grille tactile : le catalogue de la pastille choisie (une seule liste chargée à la fois).
    out.append('  <variable name="TouchGridContent">')
    for n in range(1, ROWS + 1):
        out += row_content_values(n, first='String.IsEqual(%s,r%d) + ' % (PILL_ROW, n))
    out += ['  </variable>',
            '  <variable name="PillLabel">']
    out += ['    <value condition="String.IsEqual(ListItem.Property(row),r%d)">$VAR[Row%dLabel]</value>' % (n, n)
            for n in range(1, ROWS + 1)]
    out.append('  </variable>')
    out.append('  <expression name="TouchGridWide">%s</expression>' % escape(' | '.join(
        '[String.IsEqual(%s,r%d) + String.IsEqual(%s,wide)]' % (PILL_ROW, n, prop('r%d.style' % n))
        for n in range(1, ROWS + 1))))
    conds = []
    out.append('  <variable name="NextRowLabel">')
    for n in range(1, ROWS):
        # 3 rangées d'avance suffisent (une rangée vide est cachée) : le fichier reste léger pour la box.
        # Rangées perso toutes vides (premier jour, petite liste) : on regarde jusqu'à la première rangée
        # jamais vide de chaque page, sinon la page semblait finie avant « Top 10 » ou « Plateformes ».
        near = set(m for m in range(n + 1, n + LOOKAHEAD + 1) if m <= ROWS)
        for m in sorted(near | next_sure(n)):
            cond = 'Control.HasFocus(%d) + %s' % (list_id(n), row_visible(m))
            cond += ''.join(' + ![%s]' % row_visible(k) for k in range(n + 1, m))
            conds.append(cond)
            out.append('    <value condition="%s">$VAR[Row%dLabel]</value>' % (escape(cond), m))
    out.append('  </variable>')
    # Une rangée suit celle qui a le focus (pour afficher l'indice « rangée suivante »).
    out.append('  <expression name="HasNextRow">%s</expression>'
               % escape(' | '.join('[%s]' % c for c in conds)))
    return out


def layout():
    """Empreinte des rangées de toutes les rubriques."""
    rows = [(key, rows) for key, _title, _icon, rows in SECTIONS] + sorted(KIDS_SECTIONS.items())
    return '%x' % (zlib.crc32(repr(rows).encode('utf-8')) & 0xffffffff)


def next_sure(n):
    """Pour chaque page, sa première rangée jamais vide après la n-ième."""
    def sure(path):
        return path and not path.startswith(('@', '$INFO[')) and 'a=continue' not in path and 'a=tv_row' not in path
    pages = [section[3] for section in SECTIONS] + list(KIDS_SECTIONS.values())
    found = (next((m for m, row in enumerate(rows, 1) if m > n and sure(row[1])), 0) for rows in pages)
    return set(m for m in found if m)


def default_section():
    key, title, _icon, rows = SECTIONS[0]
    # Une mise à jour recharge l'apparence sans relancer Kodi : les rangées posées par l'ancienne version
    # restent en mémoire, à d'autres places (l'accueil montrait « @shows », « @queue »). LAYOUT change
    # avec les rangées : l'accueil est alors reposé. Sauf si une rubrique vient d'être choisie (jump) : ses
    # rangées sont déjà celles de la nouvelle version. Pareil quand la langue de Kodi change (réglages, fin de
    # l'installation) : les titres posés dans l'ancienne langue restaient jusqu'au redémarrage.
    stale = '[String.IsEmpty(%s) | [[!String.IsEqual(%s,%s) | !String.IsEqual(%s,System.Language)] + String.IsEmpty(%s)]]' % (
        prop('section'), prop('layout'), layout(), prop('lang'), prop('jump'))
    out = ['  <include name="HomeDefaultSection">']
    for cond, section_rows in ((NOT_KIDS, rows), (KIDS, KIDS_SECTIONS[key])):
        for action in section_actions(key, title, section_rows, go_home=False):
            out.append('    <onload condition="%s + %s">%s</onload>' % (escape(stale), cond, escape(action)))
    out.append('    <onload>SetProperty(raketa.lang,$INFO[System.Language],home)</onload>')
    out.append('    <onload>SetProperty(raketa.layout,%s,home)</onload>' % layout())
    out.append('  </include>')
    return out


def onclick_lines(actions, indent='          ', tag='onclick'):
    """actions : textes, ou (condition, texte) pour une action réservée à un profil."""
    lines = []
    for action in actions:
        if isinstance(action, tuple):
            lines.append('%s<%s condition="%s">%s</%s>' % (indent, tag, escape(action[0]), escape(action[1]), tag))
        else:
            lines.append('%s<%s>%s</%s>' % (indent, tag, escape(action), tag))
    return lines


def section_include(key):
    return 'RaketaSection_%s' % key


def section_action_list(key):
    """Actions qui ouvrent une rubrique (textes, ou (condition, texte))."""
    if key == 'guide':
        return list(GUIDE[3])
    if key == 'livetv':
        return list(LIVETV[3])
    for skey, title, _icon, rows in SECTIONS:
        if skey == key:
            actions = section_actions(key, title, rows)
            if key in KIDS_SECTIONS:
                actions = ([(NOT_KIDS, a) for a in actions]
                           + [(KIDS, a) for a in section_actions(key, title, KIDS_SECTIONS[key])])
            return actions
    raise KeyError(key)


def goto_timer():
    """Tuile de la rangée « Explorer » : l'extension pose raketa.goto=<rubrique> (a=goto) et ce
    minuteur l'ouvre avec les mêmes actions que le menu (textes traduits et conditions compris)."""
    goto = prop('goto')
    out = ['  <timer>',
           '    <name>raketa_goto</name>',
           '    <description>Ouvre la rubrique d\'une tuile « Explorer » de l\'accueil</description>',
           # Pas tant qu'une fenêtre modale est ouverte (page d'un titre qui se ferme après une
           # touche de couleur) : Kodi refusait d'ouvrir la rubrique mais l'accueil changeait derrière.
           '    <start reset="true">!String.IsEmpty(%s) + !System.HasActiveModalDialog</start>' % goto,
           '    <stop>String.IsEmpty(%s)</stop>' % goto]
    for key in GOTO:
        here = 'String.IsEqual(%s,%s)' % (goto, key)
        for action in section_action_list(key):
            cond, text = action if isinstance(action, tuple) else (None, action)
            cond = here + (' + [%s]' % cond if cond else '')
            out.append('    <onstart condition="%s">%s</onstart>' % (escape(cond), escape(text)))
    out += ['    <onstart>ClearProperty(raketa.goto,home)</onstart>',
            '  </timer>']
    return out


def tv_empty_timer():
    """Kodi rouvre la TV sur le dernier groupe utilisé, et garde les groupes disparus de la liste :
    « Madagascar » sans chaîne qui marche, la page s'ouvrait vide. Restée vide 1 s avec la sélection
    dans la grille : « Toutes les chaînes ». (Sur les pastilles, l'utilisateur choisit : rien ne bouge.)"""
    empty = ('Window.IsActive(TVChannels) + PVR.HasTVChannels + Control.HasFocus(50)'
             ' + !Container(50).IsUpdating + !Integer.IsGreater(Container(50).NumItems,0)')
    return ['  <timer>',
            '    <name>raketa_tv_empty</name>',
            '    <description>Groupe de chaînes vide : toutes les chaînes</description>',
            '    <start reset="true">%s</start>' % empty,
            '    <stop>![%s] | Integer.IsGreater(Skin.TimerElapsedSecs(raketa_tv_empty),0)</stop>' % empty,
            '    <onstop condition="%s">ActivateWindow(TVChannels,pvr://channels/tv/*/)</onstop>' % escape(empty),
            '  </timer>']


def section_includes():
    """Actions d'une rubrique, écrites une seule fois (les 5 menus de gauche y renvoient) :
    le fichier reste léger pour la box."""
    out = []
    for key, title, _icon, rows in SECTIONS:
        actions = section_action_list(key)
        out.append('  <include name="%s">' % section_include(key))
        out += onclick_lines(actions, '    ')
        out.append('  </include>')
        if key == 'home':
            # Bouton caché de l'accueil (9099) : l'extension lui donne le focus après un changement
            # de profil, ce qui recharge les rangées (SendClick n'exécute pas les actions d'un bouton).
            out.append('  <include name="%sOnFocus">' % section_include(key))
            out += onclick_lines([a for a in actions if (a[1] if isinstance(a, tuple) else a) != 'ActivateWindow(Home)'],
                                 '    ', 'onfocus')
            out.append('  </include>')
    return out


def sidebar_item(key, label, icon, actions, visible=None):
    """actions : textes, (condition, texte), ou le nom d'un include d'actions (rubrique)."""
    lines = ['        <item>',
             '          <label>%s</label>' % escape(label),
             '          <icon>icons/%s.png</icon>' % icon,
             '          <property name="section">%s</property>' % key]
    if isinstance(actions, str):
        lines.append('          <include>%s</include>' % actions)
    else:
        lines += onclick_lines(actions)
    if visible:
        lines.append('          <visible>%s</visible>' % visible)
    lines.append('        </item>')
    return lines


def menu_pos():
    """Place, dans le menu de gauche, de la rubrique affichée sur l'accueil (Retour y mène)."""
    index = sidebar_index()
    out = ['  <variable name="RaketaMenuPos">']
    for key in sorted(index):
        if index[key] != index['home']:
            out.append('    <value condition="String.IsEqual(%s,%s)">%d</value>' % (prop('section'), key, index[key]))
    out += ['    <value>%d</value>' % index['home'],
            '  </variable>']
    return out


def sidebar(name, onright, onback=(), touch_right=None):
    out = ['  <include name="%s">' % name,
           '    <control type="group">',
           '      <include>SidebarBackdrop</include>',
           '      <control type="list" id="9000">',
           '        <left>0</left><top>140</top><width>480</width><height>920</height>',
           '        <visible>!%s</visible>          <!-- mode tactile : rail de gros boutons (touch_rail) -->' % TOUCH,
           '        <hitrect x="0" y="140" w="150" h="920" />          <!-- toucher/souris : seulement la colonne des icônes -->',
           '        <orientation>vertical</orientation>',
           '        <scrolltime>120</scrolltime>']
    out += ['        <onright%s>%s</onright>' % (' condition="%s"' % escape(c) if c else '', a) for c, a in onright]
    out += ['        <onback%s>%s</onback>' % (' condition="%s"' % escape(c) if c else '', escape(a)) for c, a in onback]
    out += ['        <include>SidebarItemLayout</include>',
            '        <content>']
    fixed = {'profile': PROFILE, 'search': SEARCH, 'livetv': LIVETV + (NOT_KIDS,),
             'settings': SETTINGS + (NOT_KIDS,), 'power': POWER}
    sections = dict((key, (title, icon)) for key, title, icon, _rows in SECTIONS)
    for key in SIDEBAR:
        if key in fixed:
            out += sidebar_item(*fixed[key])
        else:
            title, icon = sections[key]
            out += sidebar_item(key, title, icon, section_include(key), NOT_KIDS if key in ADULT_ONLY else None)
    out += ['        </content>',
            '      </control>']
    out += touch_rail(onright, touch_right)
    out += ['    </control>',
            '  </include>']
    return out


# --- Mode tactile ---------------------------------------------------------------------------------
# Sur un téléphone, les éléments de 60 px du menu font 4 mm : trop petits pour un doigt. À la place,
# un rail de navigation (150 px, sur fond sombre) : Retour en haut, puis Accueil, Rechercher et Menu
# (rubriques en grandes tuiles), chacun avec son icône et son nom. Le bouton de ce qui est affiché
# est en couleur d'accent, avec un trait à gauche.
RAIL_LEFT, RAIL_W, RAIL_H, RAIL_ICON = 10, 130, 120, 52


def _nav(tag, moves):
    """Lignes <onup>… d'un bouton : moves = [(condition ou None, cible)] ; aucune : noop."""
    if not moves:
        return ['          <%s>noop</%s>' % (tag, tag)]
    return ['          <%s%s>%s</%s>' % (tag, ' condition="%s"' % escape(c) if c else '', a, tag)
            for c, a in moves]


def rail_button(bid, top, icon, label, actions, visible=None, current=None, nav=None, extra=()):
    """Bouton du rail tactile : icône et nom dessous. actions : textes, (condition, texte) ou
    nom d'include ; current : condition « ce bouton mène à ce qui est affiché » ; nav : flèches
    {'up': [(condition, cible)], 'down': …, 'right': …} pour une télécommande ou un clavier."""
    nav = nav or {}
    lines = ['        <control type="button" id="%d">' % bid,
             '          <left>%d</left><top>%d</top><width>%d</width><height>%d</height>'
             % (RAIL_LEFT, top, RAIL_W, RAIL_H),
             '          <label />',
             '          <texturenofocus />',
             '          <texturefocus border="16" colordiffuse="26FFFFFF">rounded.png</texturefocus>',
             '          <onleft>noop</onleft>']
    for tag in ('up', 'down', 'right'):
        lines += _nav('on' + tag, nav.get(tag))
    lines += extra
    if isinstance(actions, str):
        lines.append('          <include>%s</include>' % actions)
    else:
        lines += onclick_lines(actions, '          ')
    if visible:
        lines.append('          <visible>%s</visible>' % escape(visible))
    lines.append('        </control>')
    icon_box = '          <left>%d</left><top>%d</top><width>%d</width><height>%d</height>' % (
        RAIL_LEFT + (RAIL_W - RAIL_ICON) // 2, top + 16, RAIL_ICON, RAIL_ICON)
    label_box = '          <left>%d</left><top>%d</top><width>%d</width><height>34</height>' % (
        RAIL_LEFT, top + 74, RAIL_W)

    def shown(*conds):
        conds = ['[%s]' % c for c in conds if c]
        return ['          <visible>%s</visible>' % escape(' + '.join(conds))] if conds else []
    looks = [('text', 'dim', '![%s]' % current), ('accent', 'accent', current)] if current else [('text', 'dim', None)]
    for icolor, tcolor, cond in looks:
        lines += ['        <control type="image">', icon_box,
                  '          <texture colordiffuse="%s">icons/%s.png</texture>' % (icolor, icon)]
        lines += shown(visible, cond) + ['        </control>']
        lines += ['        <control type="label">', label_box,
                  '          <font>font10</font><textcolor>%s</textcolor><align>center</align>' % tcolor,
                  '          <label>%s</label>' % escape(label)]
        lines += shown(visible, cond) + ['        </control>']
    if current:
        # trait d'accent contre le bord gauche, face au bouton de ce qui est affiché
        lines += ['        <control type="image">',
                  '          <left>0</left><top>%d</top><width>5</width><height>64</height>' % (top + 28),
                  '          <texture colordiffuse="accent">white.png</texture>']
        lines += shown(visible, current) + ['        </control>']
    return lines


# Voir l'include RaketaPersonBack (Includes.xml) : la même action, pour le bouton Retour du rail.
PERSON_BACK = 'Window.IsActive(Videos) + !String.IsEmpty(Container.Property(raketa.back))'
PERSON_PAGE = 'RunPlugin(%sa=page&r=1&$INFO[Container.Property(raketa.back)])' % P


def touch_rail(onright, content=None):
    """Rail tactile d'une fenêtre. Avant d'ouvrir le menu, le focus revient au contenu : à la
    fermeture du menu, la fenêtre retrouve sa sélection (et l'accueil, son grand visuel).
    content : où mène → depuis le rail (par défaut, comme le menu de gauche) : un téléphone
    avec un clavier, ou une box en mode tactile, ne reste jamais coincé sur le rail."""
    focus_content = [(c, 'SetFocus(%s)' % a) if c else 'SetFocus(%s)' % a for c, a in onright]
    on_home_section = 'Window.IsActive(home) + String.IsEqual(%s,home)' % prop('section')
    back_other = '!Window.IsActive(home)'
    back_home = 'Window.IsActive(home) + !String.IsEqual(%s,home)' % prop('section')
    right = content or onright
    out = ['      <control type="group">',
           '        <visible>%s</visible>' % TOUCH]
    # 1. Retour : dossier ou fenêtre précédente ; sur l'accueil, retour à la rubrique « Accueil »
    #    (sur la rubrique Accueil, le logo est à sa place).
    #    Films d'un acteur ouverts depuis une page : l'extension la rouvre (sur le téléphone aussi).
    out += rail_button(9096, 24, 'back', L(31331), ['Back'], back_other,
                       nav={'down': [(None, '9093')], 'right': right}, extra=['          <include>RaketaPersonBack</include>'])
    out += rail_button(9090, 24, 'back', L(31331), section_include('home'), back_home,
                       nav={'down': [(None, '9093')], 'right': right})
    # 2. Accueil (en couleur quand on y est), 3. Rechercher, 4. Menu : toutes les rubriques.
    out += rail_button(9093, 330, 'home', L(31100), section_include('home'), current=on_home_section,
                       nav={'up': [(back_other, '9096'), (back_home, '9090')], 'down': [(None, '9094')],
                            'right': right})
    out += rail_button(9094, 470, 'search', SEARCH[1], SEARCH[3],
                       nav={'up': [(None, '9093')], 'down': [(None, '9095')], 'right': right})
    out += rail_button(9095, 610, 'menu', L(31341), focus_content + ['ActivateWindow(%d)' % TOUCH_MENU_ID],
                       nav={'up': [(None, '9094')], 'right': right})
    out.append('      </control>')
    return out


# Rechercher est aussi sur le rail : sa tuile passe en bas, « Pour toi » prend sa place.
TOUCH_PRIMARY = ('home', 'foryou', 'movies', 'series', 'anime', 'livetv', 'lists', 'settings', 'profile', 'power')
TOUCH_SECONDARY = ('search', 'guide', 'docs', 'replay', 'vstream', 'extensions', 'mylist')


def menu_entries():
    """Les entrées du menu latéral, par clé : (libellé, icône, actions ou include, condition)."""
    entries = {}
    for entry, visible in ((SEARCH, None), (LIVETV, NOT_KIDS), (GUIDE, NOT_KIDS),
                           (SETTINGS, NOT_KIDS), (PROFILE, None), (POWER, None)):
        entries[entry[0]] = (entry[1], entry[2], entry[3], visible)
    for key, title, icon, _rows in SECTIONS:
        visible = '!String.IsEmpty(%s)' % prop('trakt.elementum') if key == 'mylist' else None
        if key in ADULT_ONLY:
            visible = NOT_KIDS + (' + ' + visible if visible else '')
        entries[key] = (title, icon, section_include(key), visible)
    return entries


def touch_menu_item(key, entry):
    label, icon, actions, visible = entry
    lines = ['        <item>',
             '          <label>%s</label>' % escape(label),
             '          <icon>icons/%s.png</icon>' % icon,
             '          <property name="section">%s</property>' % key,
             # d'abord fermer le menu : une rubrique ouvre l'accueil, Réglages une autre fenêtre
             '          <onclick>Dialog.Close(%d,true)</onclick>' % TOUCH_MENU_ID]
    if isinstance(actions, str):
        lines.append('          <include>%s</include>' % actions)
    else:
        lines += onclick_lines(actions)
    if visible:
        lines.append('          <visible>%s</visible>' % escape(visible))
    lines.append('        </item>')
    return lines


def tile_layouts(list_id, width, height, icon, icon_top, label_top, label_h, font):
    """Tuile du menu tactile : fond arrondi, icône, libellé dessous. La rubrique affichée a son
    icône et un liseré en couleur d'accent ; la tuile sélectionnée (télécommande) a un contour
    d'accent, seulement quand la liste a le focus : au doigt, rien ne paraît choisi d'avance."""
    has_focus = 'Control.HasFocus(%d)' % list_id
    current = '$EXP[SidebarCurrent]'
    box = '<left>10</left><top>10</top><width>%d</width><height>%d</height>' % (width - 20, height - 20)
    inner = '<left>14</left><top>14</top><width>%d</width><height>%d</height>' % (width - 28, height - 28)
    icon_box = '<left>%d</left><top>%d</top><width>%d</width><height>%d</height>' % (
        (width - icon) // 2, icon_top, icon, icon)
    out = []
    for tag in ('itemlayout', 'focusedlayout'):
        out.append('      <%s width="%d" height="%d">' % (tag, width, height))
        if tag == 'focusedlayout':
            out += ['        <control type="image">',
                    '          %s' % box,
                    '          <texture border="16">rounded.png</texture><colordiffuse>accent</colordiffuse>',
                    '          <visible>%s</visible>' % has_focus,
                    '        </control>',
                    '        <control type="image">',
                    '          %s' % inner,
                    '          <texture border="14">rounded.png</texture><colordiffuse>panel2</colordiffuse>',
                    '          <visible>%s</visible>' % has_focus,
                    '        </control>',
                    '        <control type="image">',
                    '          %s' % box,
                    '          <texture border="16">rounded.png</texture><colordiffuse>panel2</colordiffuse>',
                    '          <visible>!%s</visible>' % has_focus,
                    '        </control>']
        else:
            out += ['        <control type="image">',
                    '          %s' % box,
                    '          <texture border="16">rounded.png</texture><colordiffuse>panel2</colordiffuse>',
                    '        </control>']
        out += ['        <control type="image">',
                '          <left>%d</left><top>%d</top><width>%d</width><height>6</height>' % (
                    width // 2 - 40, height - 26, 80),
                '          <texture>white.png</texture><colordiffuse>accent</colordiffuse>',
                '          <visible>%s</visible>' % current,
                '        </control>']
        for color, cond in (('dim', '!' + current), ('accent', current)):
            out += ['        <control type="image">',
                    '          %s' % icon_box,
                    '          <texture colordiffuse="%s">$INFO[ListItem.Icon]</texture><aspectratio>keep</aspectratio>' % color,
                    '          <visible>%s</visible>' % cond,
                    '        </control>']
        out += ['        <control type="label">',
                '          <left>16</left><top>%d</top><width>%d</width><height>%d</height>' % (
                    label_top, width - 32, label_h),
                '          <align>center</align><aligny>center</aligny><font>%s</font><textcolor>text</textcolor>' % font,
                '          <label>$INFO[ListItem.Label]</label>',
                '        </control>',
                '      </%s>' % tag]
    return out


def touch_menu():
    """Fenêtre du menu tactile (1181) : les rubriques principales en grandes tuiles (5 x 2), les
    autres en bas, plus petites ; un gros bouton Fermer en haut à droite."""
    entries = menu_entries()
    out = ['<?xml version="1.0" encoding="UTF-8"?>',
           '<!-- Fichier généré par tools/gen_sections.py : modifier le script, pas ce fichier.',
           '     Menu du mode tactile (téléphone) : ouvert par le bouton Menu du rail. -->',
           '<window type="dialog" id="%d">' % TOUCH_MENU_ID,
           '  <defaultcontrol always="true">100</defaultcontrol>',
           '  <onload>SetFocus(100,0,absolute)</onload>',
           '  <animation effect="fade" start="0" end="100" time="160">WindowOpen</animation>',
           '  <animation effect="fade" start="100" end="0" time="120">WindowClose</animation>',
           '  <controls>',
           '    <control type="image">',
           '      <left>0</left><top>0</top><width>1920</width><height>1080</height>',
           '      <texture>white.png</texture><colordiffuse>FF080B16</colordiffuse>',
           '    </control>',
           '    <control type="image">',
           '      <left>60</left><top>46</top><width>330</width><height>56</height>',
           '      <texture>logo.png</texture><aspectratio align="left">keep</aspectratio>',
           '    </control>',
           # Fermer : gros bouton en haut à droite (comme la touche Retour)
           '    <control type="button" id="10">',
           '      <left>1560</left><top>24</top><width>320</width><height>110</height>',
           '      <label>%s</label><font>font14_bold</font>' % L(31336),
           '      <textoffsetx>96</textoffsetx><aligny>center</aligny>',
           '      <textcolor>text</textcolor><focusedcolor>focustext</focusedcolor>',
           '      <texturenofocus border="16" colordiffuse="E61A1F30">rounded.png</texturenofocus>',
           '      <texturefocus border="16" colordiffuse="accent">rounded.png</texturefocus>',
           '      <onclick>Dialog.Close(%d)</onclick>' % TOUCH_MENU_ID,
           '      <onleft>100</onleft><ondown>100</ondown>',
           '    </control>',
           '    <control type="image">',
           '      <left>1584</left><top>47</top><width>64</width><height>64</height>',
           '      <texture colordiffuse="text">icons/close.png</texture>',
           '      <visible>!Control.HasFocus(10)</visible>',
           '    </control>',
           '    <control type="image">',
           '      <left>1584</left><top>47</top><width>64</width><height>64</height>',
           '      <texture colordiffuse="focustext">icons/close.png</texture>',
           '      <visible>Control.HasFocus(10)</visible>',
           '    </control>',
           # Rubriques principales : 5 colonnes x 2 rangées de grandes tuiles
           '    <control type="panel" id="100">',
           '      <left>60</left><top>170</top><width>1800</width><height>600</height>',
           '      <orientation>vertical</orientation><scrolltime>160</scrolltime>',
           '      <onup>10</onup><ondown>200</ondown><onleft>noop</onleft><onright>noop</onright>']
    out += tile_layouts(100, 360, 300, 96, 56, 176, 80, 'font14_bold')
    out.append('      <content>')
    for key in TOUCH_PRIMARY:
        out += touch_menu_item(key, entries[key])
    out += ['      </content>',
            '    </control>',
            # Autres rubriques, plus petites
            '    <control type="label">',
            '      <left>80</left><top>790</top><width>1700</width><height>50</height>',
            '      <font>font13_semi</font><textcolor>mute</textcolor><label>%s</label>' % L(31337),
            '      <visible>Integer.IsGreater(Container(200).NumItems,0)</visible>',
            '    </control>',
            '    <control type="list" id="200">',
            '      <left>60</left><top>840</top><width>1800</width><height>140</height>',
            '      <orientation>horizontal</orientation><scrolltime>160</scrolltime>',
            '      <onup>100</onup><ondown>noop</ondown>']
    out += tile_layouts(200, 257, 140, 44, 20, 68, 50, 'font13_semi')      # 7 tuiles sur 1800 px
    out.append('      <content>')
    for key in TOUCH_SECONDARY:
        out += touch_menu_item(key, entries[key])
    out += ['      </content>',
            '    </control>',
            '    <control type="label">',
            '      <left>80</left><top>1010</top><width>1760</width><height>44</height>',
            '      <font>font12</font><textcolor>mute</textcolor><label>%s</label>' % L(31339),
            '    </control>',
            '  </controls>',
            '</window>']
    return out


def sidebar_index():
    """Position de chaque entrée dans le menu de gauche (0 = Profil). Une rubrique absente du menu
    renvoie à l'entrée d'où on l'ouvre : Accueil (tuiles « Explorer »), TV en direct pour le guide,
    Mes listes pour la page d'une plateforme."""
    index = dict((key, n) for n, key in enumerate(SIDEBAR))
    for key in EXPLORE:
        index.setdefault(key, index['home'])
    index['guide'] = index['livetv']
    index['platform'] = index['lists']
    return index


def sidebar_select():
    """Place la sélection du menu sur la section affichée à l'ouverture de chaque fenêtre.

    SetFocus(9000,n,absolute) choisit l'élément n du menu ; on rend ensuite le focus au contenu."""
    index = sidebar_index()
    out = ['  <include name="SidebarSelectHome">',
           # premier affichage de l'accueil : « Accueil » plutôt que le profil (élément 0)
           '    <onload condition="String.IsEmpty(%s)">Control.Move(9000,%d)</onload>' % (prop('section'), index['home']),
           '  </include>',
           '  <include name="SidebarSelectVideos">']
    for key in [k for k, _t, _i, _r in SECTIONS] + ['platform']:
        out.append('    <onload condition="String.IsEqual(%s,%s)">SetFocus(9000,%d,absolute)</onload>'
                   % (prop('section'), key, index[key]))
    for view in (50, 51, 52):
        out.append('    <onload condition="Control.IsVisible(%d)">SetFocus(%d)</onload>' % (view, view))
    out += ['  </include>',
            '  <include name="SidebarSelectTV">',
            '    <onload>SetFocus(9000,%d,absolute)</onload>' % index['livetv'],
            '    <onload condition="PVR.HasTVChannels">SetFocus(50)</onload>',
            '    <onload condition="!PVR.HasTVChannels">SetFocus(7002)</onload>',
            '  </include>',
            '  <include name="SidebarSelectGuide">',
            '    <onload>SetFocus(9000,%d,absolute)</onload>' % index['guide'],
            '    <onload>SetFocus(50)</onload>',
            '  </include>',
            '  <include name="SidebarSelectSettings">',
            '    <onload>SetFocus(9000,%d,absolute)</onload>' % index['settings'],
            '    <onload>SetFocus(9100)</onload>',          # rubriques des réglages (Lecture, TV…)
            '  </include>']
    # Mode tactile : le menu 9000 est caché (rail de gros boutons) ; ne pas le sélectionner.
    for i, line in enumerate(out):
        if '(9000' not in line:
            continue
        if ' condition="' in line:
            out[i] = line.replace('">', ' + !%s">' % TOUCH, 1)
        else:
            out[i] = line.replace('<onload>', '<onload condition="!%s">' % TOUCH, 1)
    return out


def main():
    out = ['<?xml version="1.0" encoding="UTF-8"?>',
           '<!-- Fichier généré par tools/gen_sections.py : modifier le script, pas ce fichier. -->',
           '<includes>']
    out += default_section()
    out += section_includes()
    out += sidebar_select()
    out += menu_pos()
    out += row_content_vars()
    out += home_rows()
    out += touch_home()
    # Retour sur le menu, depuis une autre rubrique : l'Accueil (9099 le recharge), comme sur les
    # grandes plateformes. Sur l'Accueil, Kodi ne fait rien.
    out += sidebar('SidebarHome', [(None, '5000')],
                   [('!String.IsEqual(%s,home)' % prop('section'), 'SetFocus(9099)')],
                   touch_right=[(None, str(GRID))])          # mode tactile : la grille d'affiches
    out += sidebar('SidebarVideos', [('Control.IsVisible(50)', '50'), ('Control.IsVisible(51)', '51'),
                                     ('Control.IsVisible(52)', '52')], [(PERSON_BACK, PERSON_PAGE)])
    out += sidebar('SidebarTV', [(None, '50')])
    out += sidebar('SidebarSettings', [(None, '100')])
    out += sidebar('SidebarGuide', [(None, '50')])
    out.append('</includes>')
    with open(OUT, 'w', encoding='utf-8') as handle:
        handle.write('\n'.join(out) + '\n')
    print('écrit', os.path.relpath(OUT, ROOT))
    with open(TIMERS, 'w', encoding='utf-8') as handle:
        handle.write('\n'.join(timers()) + '\n')
    print('écrit', os.path.relpath(TIMERS, ROOT))
    with open(TOUCH_MENU, 'w', encoding='utf-8') as handle:
        handle.write('\n'.join(touch_menu()) + '\n')
    print('écrit', os.path.relpath(TOUCH_MENU, ROOT))


if __name__ == '__main__':
    main()
