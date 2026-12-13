# -*- coding: utf-8 -*-
"""Classement des sources : langue, qualité, hébergeur. Sans dépendance à Kodi."""
from . import debrid, textmatch

# Ordres de langue proposés dans les réglages (même ordre que settings.xml).
LANG_ORDERS = (
    ('multi', 'vf', 'vostfr', 'vo'),
    ('vf', 'multi', 'vostfr', 'vo'),
    ('vostfr', 'multi', 'vf', 'vo'),
    ('vo', 'vostfr', 'multi', 'vf'),
)
# Qualité minimale souhaitée (index du réglage -> hauteur).
MIN_HEIGHTS = (0, 480, 720, 1080)
# Qualité maximale (index du réglage -> hauteur, 0 = sans limite).
MAX_HEIGHTS = (0, 2160, 1080, 720)

UNKNOWN_HEIGHT = 600     # ni HD ni SD annoncé : on suppose « correct »


class Prefs(object):
    """Préférences de choix, lues depuis les réglages de l'add-on."""

    def __init__(self, lang_order=0, min_quality=2, max_quality=0, allow_lower=True, block_cam=True,
                 quality_first=False, prefer_hosts='', avoid_hosts='', unknown_lang='vf', debrid_names=None,
                 debrid_first=True):
        self.langs = LANG_ORDERS[lang_order] if 0 <= lang_order < len(LANG_ORDERS) else LANG_ORDERS[0]
        self.min_height = MIN_HEIGHTS[min_quality] if 0 <= min_quality < len(MIN_HEIGHTS) else 720
        self.max_height = MAX_HEIGHTS[max_quality] if 0 <= max_quality < len(MAX_HEIGHTS) else 0
        self.allow_lower = allow_lower
        self.block_cam = block_cam
        self.quality_first = quality_first
        self.prefer_hosts = _host_list(prefer_hosts)
        self.avoid_hosts = _host_list(avoid_hosts)
        self.unknown_lang = unknown_lang
        self.debrid_names = debrid_names or {}     # hébergeurs débridés par un compte premium
        self.debrid_first = debrid_first


def _host_list(text):
    return [h.strip().lower() for h in (text or '').replace(';', ',').split(',') if h.strip()]


def describe(candidate):
    """Texte court pour l'utilisateur : « Uqload · 1080p · MULTI »."""
    parts = [candidate.get('host') or candidate.get('site') or 'Source']
    if candidate.get('height'):
        parts.append('%dp' % candidate['height'])
    if candidate.get('lang'):
        parts.append(candidate['lang'].upper())
    if candidate.get('debrid'):
        parts.append('Premium')
    return ' · '.join(parts)


def analyse(label, params=None, context=''):
    """Extrait langue, qualité, capture en salle et hébergeur d'une source vStream.

    label   : libellé affiché par vStream (« Titre [1080p] (VF) Uqload »)
    params  : paramètres de l'adresse plugin:// (sLang, sRes, realHoster…)
    context : libellés des dossiers parcourus pour arriver là (« VF », « 1080p »…)
    """
    params = params or {}
    text = ' '.join([label or '', params.get('sLang', ''), params.get('sRes', ''), context or ''])
    height, cam = textmatch.detect_quality(text)
    lang = textmatch.detect_lang(' '.join([params.get('sLang', ''), label or '', context or '']))
    host = (params.get('realHoster') or params.get('sHosterIdentifier') or '').lower()
    if host.startswith('www.'):
        host = host[4:]
    return {'height': height, 'cam': cam, 'lang': lang, 'host': host}


def _host_matches(host, names):
    return any(name and (name == host or name in host) for name in names)


def rank(candidates, prefs):
    """Trie les sources de la meilleure à la moins bonne et retire les exclues.

    Chaque source est un dict avec au moins 'height', 'cam', 'lang', 'host', 'order'.
    Renvoie (liste triée, nombre de sources écartées).
    """
    kept = []
    dropped = 0
    for cand in candidates:
        if prefs.block_cam and cand.get('cam'):
            dropped += 1
            continue
        premium = bool(prefs.debrid_names) and debrid.host_name(cand) in prefs.debrid_names
        if _host_matches(cand.get('host', ''), prefs.avoid_hosts) and not premium:
            dropped += 1
            continue
        height = cand.get('height') or UNKNOWN_HEIGHT
        if prefs.max_height and height > prefs.max_height:
            dropped += 1
            continue
        below = height < prefs.min_height
        if below and not prefs.allow_lower:
            dropped += 1
            continue
        lang = cand.get('lang') or prefs.unknown_lang
        lang_rank = prefs.langs.index(lang) if lang in prefs.langs else len(prefs.langs)
        if premium and prefs.debrid_first:
            host_rank = 0                        # compte premium : lien direct, rapide, sans pub
        else:
            host_rank = 1 if _host_matches(cand.get('host', ''), prefs.prefer_hosts) else 2
        # Toujours d'abord « respecte la qualité minimale », puis langue/qualité selon le réglage.
        if prefs.quality_first:
            key = (below, -height, lang_rank, host_rank, cand.get('order', 0))
        else:
            key = (below, lang_rank, -height, host_rank, cand.get('order', 0))
        cand = dict(cand)
        cand['score_key'] = key
        cand['below_min'] = below
        cand['debrid'] = premium
        kept.append(cand)
    kept.sort(key=lambda c: c['score_key'])
    return kept, dropped
