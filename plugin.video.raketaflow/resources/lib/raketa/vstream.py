# -*- coding: utf-8 -*-
"""Adresses plugin:// de vStream : construction et lecture. Sans dépendance à Kodi."""
import re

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


def changed(path, values):
    """La même adresse vStream, avec ces paramètres-là changés."""
    head, _, query = path.partition('?')
    kept = [(k, v) for k, v in parse_qsl(query, keep_blank_values=True) if k not in values]
    return head + '?' + urlencode(kept + sorted(values.items()))


def with_media(path, media):
    """La même source vStream (titre, Trakt, « vu »), mais lue à l'adresse media."""
    return changed(path, {'sHosterIdentifier': 'lien_direct', 'sMediaUrl': media, 'bGetRedirectUrl': 'False'})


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


# « Suivant », « Next », « Plus » seuls ou finis par « > » : « Plus belle la vie », « Next Exit » sont des titres.
_NEXT_PAGE = re.compile(r'^(?:page\s*\d+\b.*|page suivante\b.*|(?:suivant|next|plus)(?:\s*|\b.*>\s*))$|>>+\s*$', re.I)


def is_next_page(label, art=None):
    """« Page 2 > » (addNext de vStream) : page suivante d'une liste."""
    from .textmatch import fold, strip_tags
    icon = ' '.join((art or {}).values()) if isinstance(art, dict) else ''
    if icon.endswith('next.png') or '/next.png' in icon:
        return True
    text = strip_tags(label or '').strip()
    return bool(_NEXT_PAGE.search(text)) or fold(text).startswith(('page suivante', 'next page'))


def is_navigation(label):
    """Entrées de pagination ou de menu à ne pas explorer pendant la recherche d'une source."""
    from .textmatch import fold
    flat = fold(label)
    return any(flat.startswith(word) or (' %s ' % word) in (' %s ' % flat) for word in _NAVIGATION)
