# -*- coding: utf-8 -*-
"""Adresses plugin:// de vStream : construction et lecture. Sans dépendance à Kodi."""
try:
    from urllib.parse import urlencode, parse_qsl, urlsplit
except ImportError:  # pragma: no cover - Kodi 18 n'est pas visé
    from urllib import urlencode
    from urlparse import parse_qsl, urlsplit

ADDON_ID = 'plugin.video.vstream'
BASE = 'plugin://%s/' % ADDON_ID

# Catégories de recherche vStream (rechercheHandler.importPlugin).
CAT_MOVIES, CAT_SERIES, CAT_ANIMES, CAT_MISC, CAT_REPLAY = '1', '2', '3', '5', '6'


def url(**params):
    """plugin://plugin.video.vstream/?site=…&function=…, paramètres dans un ordre stable."""
    ordered = []
    for key in ('site', 'function'):
        if key in params:
            ordered.append((key, params.pop(key)))
    ordered.extend(sorted((k, v) for k, v in params.items() if v not in (None, '')))
    return BASE + '?' + urlencode([(k, str(v)) for k, v in ordered])


def params_of(path):
    """Paramètres d'une adresse vStream (valeur unique par clé)."""
    if not path or '?' not in path:
        return {}
    return dict(parse_qsl(urlsplit(path).query, keep_blank_values=True))


def is_vstream(path):
    return (path or '').startswith(BASE) or (path or '').startswith('plugin://%s?' % ADDON_ID)


def is_hoster(params):
    """Un lien final, lisible (choix d'un hébergeur)."""
    return params.get('site') == 'cHosterGui' and params.get('function') == 'play'


def search_url(text, cat):
    return url(site='globalSearch', function='showSearch', searchtext=text, sCat=cat)


def tmdb_url(function, **params):
    return url(site='themoviedb_org', function=function, **params)


_NAVIGATION = ('page suivante', 'suivant', 'next page', 'page precedente', '>>>', 'aller a la page',
               'recherche', 'rechercher', 'search', 'bande annonce', 'trailer')


def is_navigation(label):
    """Entrées de pagination ou de menu à ne pas explorer pendant la recherche d'une source."""
    from .textmatch import fold
    flat = fold(label)
    return any(flat.startswith(word) or (' %s ' % word) in (' %s ' % flat) for word in _NAVIGATION)
