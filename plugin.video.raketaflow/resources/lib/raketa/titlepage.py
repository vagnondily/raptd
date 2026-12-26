# -*- coding: utf-8 -*-
"""Page d'un titre : ce qu'il faut pour l'ouvrir d'un clic et pour ses boutons de lecture.

Un clic sur un film ou une série ouvre sa page (DialogVideoInfo du skin), comme sur les grandes
plateformes. La lecture part de la page :
  film  : « Lecture », ou « Continuer » (là où on s'est arrêté) et « Recommencer » ;
  série : « Lecture S1 · É1 », ou « Continuer S2 · É5 » (épisode en cours, ou celui qui suit le
          dernier vu) et « Recommencer » (épisode 1, depuis le début).
Un clic sur un épisode, lui, le lance tout de suite.

Les éléments des listes portent « raketa.q » : les paramètres de leur page, déjà encodés pour une
adresse (le skin ne sait pas encoder un titre comme « Fast & Furious »)."""
try:
    from urllib.parse import parse_qsl, urlencode, urlsplit
except ImportError:  # pragma: no cover
    from urllib import urlencode
    from urlparse import parse_qsl, urlsplit

from .catalog import PLUGIN, plugin_url

QUERY = 'raketa.q'            # paramètres de la page (film ou série), pour « a=page » et « a=info_play »
PAGE = 'raketa.page'          # un clic ouvre la page (pas dans « Continuer » ni « Téléchargements »)
SEASONS = 'raketa.seasons'    # adresse des saisons d'une série (la page en a besoin)
CLICK_PLAY = 'Skin.HasSetting(raketa_click_play)'    # réglage : un clic lance la lecture, sans page


def _params(path):
    if not path or '?' not in path:
        return {}
    return dict(parse_qsl(urlsplit(path).query, keep_blank_values=True))


def page_query(entry):
    """« k=movie&id=…&t=… » pour un film ou une série connus de TMDB, sinon ''."""
    kind = entry.get('kind')
    tmdb = str(entry.get('tmdb') or '')
    if kind not in ('movie', 'show') or not tmdb.isdigit():
        return ''
    title = entry.get('title') or entry.get('label') or ''
    if not title:
        return ''
    art = entry.get('art') or {}
    pairs = [('k', kind), ('id', tmdb), ('t', title)]
    if str(entry.get('year') or '').isdigit() and int(entry['year']) > 0:
        pairs.append(('y', str(entry['year'])))
    if _params(entry.get('path')).get('an') == '1' or entry.get('anime'):
        pairs.append(('an', '1'))
    poster = art.get('poster') or art.get('thumb') or ''
    fanart = art.get('fanart') or art.get('landscape') or ''
    if poster.startswith('http'):
        pairs.append(('p', poster))
    if fanart.startswith('http'):
        pairs.append(('f', fanart))
    return urlencode(pairs)


def seasons_path(entry):
    """Adresse Raketa des saisons d'une série : celle de son élément, sinon faite d'après TMDB
    (série de la file « À suivre », d'une liste…). Sans elle, la page garderait les saisons de la
    série ouverte avant. '' pour un film."""
    if entry.get('kind') != 'show':
        return ''
    path = entry.get('path') or ''
    if _params(path).get('a') == 'browse':
        return path
    tmdb = str(entry.get('tmdb') or '')
    title = entry.get('title') or entry.get('label') or ''
    if not tmdb.isdigit() or not title:
        return ''
    from . import episodes
    anime = '1' if _params(path).get('an') == '1' or entry.get('anime') else ''
    return plugin_url(a='browse', u=episodes.seasons_path(tmdb, title), n=title, an=anime)


def page_seasons_paths(params):
    """Adresses possibles des saisons d'une série ouverte par son adresse (« a=info_play ») : celle
    des rangées TMDB / Trakt (avec le fond, sFanart), puis celle faite d'après TMDB seule. La page
    charge ses saisons à l'adresse de son élément : il faut la même pour les retrouver dans le cache."""
    tmdb, title = str(params.get('id') or ''), params.get('t') or ''
    if params.get('k') not in ('show', 'tvshow') or not tmdb.isdigit() or not title:
        return []
    from . import episodes, vstream
    anime = '1' if params.get('an') == '1' else ''
    out = []
    fanart = params.get('f') or ''
    if fanart.startswith('http'):
        rows = vstream.tmdb_url('showSeriesSaison', siteUrl='tv/%s' % tmdb, sMovieTitle=title,
                                sTmdbId=tmdb, sId=tmdb, sFanart=fanart)
        out.append(plugin_url(a='browse', u=rows, n=title, an=anime))
    out.append(plugin_url(a='browse', u=episodes.seasons_path(tmdb, title), n=title, an=anime))
    return out


def page_path(entry):
    """Adresse qui ouvre la page du titre (dossiers de la fenêtre Vidéos)."""
    query = page_query(entry)
    return '%s?a=page&%s' % (PLUGIN, query) if query else ''


# --- Où en est-on ----------------------------------------------------------------------------------

def _launched(entry):
    """Faux pour un titre remis à « pas vu » à la main : il ne reste que le lien retenu."""
    return isinstance(entry, dict) and any(entry.get(k) for k in ('kind', 'position', 'watched'))


def _episode_entries(tmdb, saved):
    """Épisodes de cette série dans la reprise : [(saison, épisode, entrée)]."""
    prefix = 'ep:tmdb%s:' % tmdb
    out = []
    for key, entry in (saved or {}).items():
        if not key.startswith(prefix) or not _launched(entry):
            continue
        parts = key.split(':')
        if len(parts) != 4 or not parts[2].isdigit() or not parts[3].isdigit():
            continue
        out.append((int(parts[2]), int(parts[3]), entry))
    return out


def show_progress(tmdb, saved):
    """Épisode lancé en dernier : {'season', 'episode', 'position', 'total', 'watched'}, ou None
    si la série n'a jamais été commencée. Les épisodes spéciaux (saison 0) ne comptent que s'il n'y
    a rien d'autre."""
    found = _episode_entries(tmdb, saved)
    if not found:
        return None
    regular = [f for f in found if f[0] > 0] or found
    season, episode, entry = max(regular, key=lambda f: (f[2].get('updated') or 0, f[0], f[1]))
    return {'season': season, 'episode': episode, 'position': int(entry.get('position') or 0),
            'total': int(entry.get('total') or 0), 'watched': bool(entry.get('watched')),
            'show': entry.get('show') or ''}


def movie_progress(tmdb, saved):
    """{'position', 'total', 'watched'} d'un film (quelle que soit l'année retenue), ou None."""
    prefix = 'movie:tmdb%s:' % tmdb
    entries = [(k, e) for k, e in (saved or {}).items() if k.startswith(prefix) and _launched(e)]
    if not entries:
        return None
    key, entry = max(entries, key=lambda item: item[1].get('updated') or 0)
    return {'position': int(entry.get('position') or 0), 'total': int(entry.get('total') or 0),
            'watched': bool(entry.get('watched')), 'year': key[len(prefix):]}


def minutes_left(position, total):
    return int(max(0, total - position) // 60) if total and total > position else 0


def play_buttons(params, saved, next_for=None):
    """Boutons de lecture de la page : [{'role', 'season', 'episode', 'url', 'left'}].

    'main' (Lecture / Continuer) d'abord, puis 'restart' (Recommencer) s'il y a quelque chose à
    reprendre. next_for(info) donne l'épisode qui suit le dernier vu (episodes.next_for)."""
    kind = 'show' if params.get('k') in ('show', 'tvshow') else 'movie'
    tmdb = str(params.get('id') or '')
    title = params.get('t') or ''
    anime = '1' if params.get('an') == '1' else ''
    if not tmdb.isdigit() or not title:
        return []
    if kind == 'movie':
        common = dict(a='play', k='movie', id=tmdb, t=title, y=params.get('y') or '', an=anime)
        state = movie_progress(tmdb, saved)
        if state and state['position'] and not state['watched']:
            # Film lancé ailleurs avec une autre année (liste Trakt, tuile sans année) : la reprise et
            # le lien retenu sont rangés sous cette année-là.
            common['y'] = state.get('year') or common['y']
            return [{'role': 'resume', 'url': plugin_url(st='resume', **common),
                     'left': minutes_left(state['position'], state['total'])},
                    {'role': 'restart', 'url': plugin_url(st='0', **common)}]
        return [{'role': 'play', 'url': plugin_url(**common)}]

    def episode_url(season, episode, start=None):
        return plugin_url(a='play', k='episode', id=tmdb, t=title, s=season, e=episode, an=anime, st=start)

    first = {'role': 'play', 'season': 1, 'episode': 1, 'url': episode_url(1, 1)}
    state = show_progress(tmdb, saved)
    if not state:
        return [first]
    restart = {'role': 'restart', 'season': 1, 'episode': 1, 'url': episode_url(1, 1, '0')}
    if not state['watched']:
        # Épisode en cours (ou à peine lancé) : on le reprend là où il s'est arrêté.
        main = {'role': 'resume', 'season': state['season'], 'episode': state['episode'],
                'url': episode_url(state['season'], state['episode'], 'resume' if state['position'] else None),
                'left': minutes_left(state['position'], state['total'])}
        return [main, restart]
    following = None
    if next_for:
        try:
            following = next_for({'kind': 'episode', 'tmdb': tmdb, 'show': title, 'title': title,
                                  'season': state['season'], 'episode': state['episode'],
                                  'anime': bool(anime)}, strict=True)
        except LookupError:        # liste illisible (TMDB lent) : la suite est sûrement l'épisode d'après
            following = {'season': state['season'], 'episode': int(state['episode']) + 1}
        except Exception:          # pas de réseau : on repart du début plutôt que de ne rien proposer
            following = None
    if not following:
        # Rien à lancer après (série finie, épisode suivant pas encore sorti, suite introuvable) : « Recommencer »,
        # et les colonnes s'ouvrent quand même où l'on en est.
        return [dict(restart, at=(state['season'], state['episode']))]
    main = {'role': 'resume', 'season': following['season'], 'episode': following['episode'],
            'url': episode_url(following['season'], following['episode'])}
    return [main, restart]


def _known_listing(path, anime=False):
    """Éléments d'une liste déjà chargée sur la box (colonnes de la page, dossier parcouru), ou None.
    Rien n'est téléchargé : la page doit s'ouvrir tout de suite."""
    if not path:
        return None
    try:
        from . import listing
        store_ = listing.cache()
        for kind in ('w:', 'b:'):
            cached = store_.get_with_age(kind + ('an:' if anime else '') + path)[0]
            if cached is not None:
                return listing._unpack(cached)[0]
    except Exception:      # cache illisible : la page s'ouvre quand même, sur la position par défaut
        return None
    return None


def open_at(buttons, seasons=None, anime=False):
    """Où ouvrir les colonnes d'une série : la saison et l'épisode du premier bouton (celui
    à reprendre, ou S1 · É1). Les saisons sont rangées 1, 2, 3… puis 0 (spéciaux) à la fin.
    seasons : adresse Raketa des saisons (ou liste d'adresses possibles) ; si la box les a déjà, leur vraie place est prise (saisons
    manquantes, épisodes numérotés 62 à 77 dans la saison 2 d'un animé). Sinon, la saison N est à la
    place N-1 et l'épisode E à la place E-1. Pour les spéciaux, on laisse la saison 1."""
    first = buttons[0] if buttons else {}
    try:
        season, episode = first.get('at') or (first.get('season'), first.get('episode'))
        season, episode = int(season or 0), int(episode or 0)
    except (TypeError, ValueError):
        season, episode = 0, 0
    if season < 1:
        season, episode = 1, 1
    where = {'season': season, 'seasonpos': season - 1, 'epos': max(episode - 1, 0)}
    from .catalog import order_seasons
    known = None
    for path in ([seasons] if isinstance(seasons, str) else list(seasons or [])):
        known = _known_listing(_params(path).get('u'), anime) if path else None
        if known:
            break
    for pos, entry in enumerate(order_seasons(list(known or []))):
        if entry.get('kind') == 'season' and str(entry.get('season')) == str(season):
            where['seasonpos'] = pos
            episodes = _known_listing(_params(entry.get('path')).get('u'), anime)
            for index, item in enumerate(episodes or []):
                if item.get('kind') == 'episode' and str(item.get('episode')) == str(episode):
                    where['epos'] = index
                    break
            break
    return where


def page_entry(params, details=None):
    """Élément Raketa d'une page ouverte par son adresse (« a=page »), complété par la fiche TMDB."""
    kind = 'show' if params.get('k') in ('show', 'tvshow') else 'movie'
    tmdb = str(params.get('id') or '')
    title = params.get('t') or ''
    anime = '1' if params.get('an') == '1' else ''
    year = params.get('y') or ''
    art = {}
    if params.get('p'):
        art.update(poster=params['p'], thumb=params['p'])
    if params.get('f'):
        art.update(fanart=params['f'], landscape=params['f'])
    entry = {'label': title, 'title': title, 'kind': kind, 'tmdb': tmdb, 'year': year, 'art': art,
             'mediatype': 'tvshow' if kind == 'show' else 'movie'}
    for key in ('plot', 'genre', 'rating'):
        if details and details.get(key):
            entry[key] = details[key]
    if details and details.get('art'):
        entry['art'] = dict(details['art'], **art)
    if details and not year and details.get('year'):
        entry['year'] = details['year']
    if kind == 'show':
        from . import episodes
        entry['folder'] = True
        entry['path'] = plugin_url(a='browse', u=episodes.seasons_path(tmdb, title), n=title, an=anime)
    else:
        entry['path'] = plugin_url(a='play', k='movie', id=tmdb, t=title, y=entry['year'] or '', an=anime)
    return entry
