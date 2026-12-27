# -*- coding: utf-8 -*-
"""Classement des sources : langue, qualité, hébergeur. Sans dépendance à Kodi."""
import re

from . import hoststats, later, textmatch

debrid, = later.modules('debrid')

# Ordres de langue proposés dans les réglages (même ordre que settings.xml).
LANG_ORDERS = (
    ('multi', 'vf', 'vostfr', 'vo'),
    ('vf', 'multi', 'vostfr', 'vo'),
    ('vostfr', 'multi', 'vf', 'vo'),
    ('vo', 'vostfr', 'multi', 'vf'),
)
FRENCH = ('vf', 'multi')       # une source avec le son français (un fichier MULTI l'a aussi)
# Qualité minimale souhaitée (index du réglage -> hauteur).
MIN_HEIGHTS = (0, 480, 720, 1080)
# Qualité maximale (index du réglage -> hauteur, 0 = sans limite).
MAX_HEIGHTS = (0, 2160, 1080, 720)

UNKNOWN_HEIGHT = 600     # ni HD ni SD annoncé : on suppose « correct »


class Prefs(object):
    """Préférences de choix, lues depuis les réglages de l'add-on."""

    def __init__(self, lang_order=0, min_quality=2, max_quality=0, allow_lower=True, block_cam=True,
                 quality_first=False, prefer_hosts='', avoid_hosts='', unknown_lang='vf', debrid_names=None,
                 debrid_first=True, prefer_hdr=False, prefer_surround=False):
        self.langs = LANG_ORDERS[lang_order] if 0 <= lang_order < len(LANG_ORDERS) else LANG_ORDERS[0]
        # « Français d'abord » : le son français passe avant la qualité et avant toute version sous-titrée.
        self.french_first = self.langs[0] == 'vf'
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
        self.prefer_hdr = prefer_hdr               # TV HDR : HDR10 / Dolby Vision d'abord, à qualité égale
        self.prefer_surround = prefer_surround     # barre de son / ampli : 5.1 / Atmos d'abord
        self.voice = ''                            # langue du son choisie à la main pour ce titre (voices.py)
        self.host_stats = {}                       # hébergeurs appris sur cette box (hoststats)


def _host_list(text):
    return [h.strip().lower() for h in (text or '').replace(';', ',').split(',') if h.strip()]


def describe(candidate):
    """Texte court pour l'utilisateur : « Uqload · 1080p · MULTI »."""
    parts = [candidate.get('host') or candidate.get('site') or 'Source']
    if candidate.get('height'):
        parts.append('4K' if candidate['height'] >= 2160 else '%dp' % candidate['height'])
    if candidate.get('hdr'):
        parts.append('Dolby Vision' if candidate['hdr'] == 'dv' else 'HDR')
    if candidate.get('audio'):
        parts.append('Atmos' if candidate['audio'] == 'atmos' else '5.1')
    if candidate.get('lang'):
        parts.append(candidate['lang'].upper())
    if candidate.get('debrid'):
        parts.append('Premium')
    return ' · '.join(parts)


def lang_rank(cand, prefs):
    """Place de la langue d'une source. Sans langue annoncée, un lien d'un site français est sans doute
    en français : après ceux qui le disent (VF, MULTI), avant les versions sous-titrées."""
    lang = cand.get('lang')
    if lang:
        return prefs.langs.index(lang) if lang in prefs.langs else len(prefs.langs)
    if prefs.unknown_lang == 'vf' and prefs.french_first:
        return max(prefs.langs.index(one) for one in FRENCH) + 0.5
    return prefs.langs.index(prefs.unknown_lang) if prefs.unknown_lang in prefs.langs else len(prefs.langs)


def is_foreign(cand, prefs):
    """Pas de son français alors que l'utilisateur le veut en premier."""
    return prefs.french_first and (cand.get('lang') or prefs.unknown_lang) not in FRENCH


def is_ideal(cand, prefs, near=False):
    """Source qui remplit toutes les règles (première langue voulue, bonne qualité, hébergeur
    fiable) : inutile d'attendre les sites lents, on lance. near : « français d'abord », un fichier
    MULTI (son français compris) suffit aussi."""
    if not cand or cand.get('below_min') or cand.get('cam'):
        return False
    if prefs.french_first:
        if cand.get('lang') != 'vf' and not (near and cand.get('lang') in FRENCH):
            return False
    elif (cand.get('lang') or prefs.unknown_lang) != prefs.langs[0]:
        return False
    wanted = min(1080, prefs.max_height or 1080)
    if (cand.get('height') or 0) < max(wanted, prefs.min_height):
        return False
    return not _is_shaky(cand, prefs)


def _is_shaky(cand, prefs):
    return bool(prefs.host_stats) and hoststats.unreliable(prefs.host_stats, hoststats.host_key(cand))


def duration_verdict(total, runtime_minutes, kind=''):
    """La vidéo a-t-elle la durée du titre ? 'ok', 'short' (sans doute un extrait, une bande-annonce
    ou un faux), 'very_short' (moins d'un quart : certainement pas le titre) ou '' (on ne sait pas).

    TMDB arrondit et les génériques varient : seule une vidéo BEAUCOUP plus courte est signalée."""
    try:
        total, expected = float(total or 0), float(runtime_minutes or 0) * 60
    except (TypeError, ValueError):
        return ''
    if total <= 0 or expected <= 0:
        return ''
    if kind == 'episode':
        if expected < 15 * 60:
            return ''                    # épisodes très courts : durée trop variable
        short = total < expected * 0.35
    else:
        short = total < expected * 0.4 and expected - total > 30 * 60
    if not short:
        return 'ok'
    return 'very_short' if total < expected * 0.25 else 'short'


def _without_title(text, title):
    """Le titre de l'œuvre ne dit rien de la source : « The French Dispatch » n'est pas en VF,
    « Dual » n'est pas MULTI, « Charlotte's Web » n'est pas du 720p."""
    flat = textmatch.fold(textmatch.unframe(text))
    wanted = textmatch.fold(title)
    if wanted:
        flat = re.sub(r'\b%s\b' % re.escape(wanted), ' ', flat)
    return flat


DEBRIDERS = ('realdebrid', 'alldebrid', 'debrid_link')       # noms donnés par vStream à ses comptes premium
_BEHIND = re.compile(r'(?:real|all)debrid/([^\s/\[\]]+)', re.I)


def real_host(params, label=''):
    """Hébergeur d'un lien vStream. Avec un compte premium, vStream met le nom du compte sur tous les
    liens : le vrai est dans realHoster (AllDebrid), dans le libellé (« RealDebrid/uqload »), sinon c'est
    le domaine du lien. '' : inconnu."""
    host = (params.get('realHoster') or params.get('sHosterIdentifier') or '').lower()
    if host in DEBRIDERS:
        behind = _BEHIND.search(label or '')
        host = behind.group(1).lower() if behind else debrid._base(debrid.domain_of(params.get('sMediaUrl', '')))
    return host[4:] if host.startswith('www.') else host


def analyse(label, params=None, context='', title=''):
    """Extrait langue, qualité, capture en salle et hébergeur d'une source vStream.

    label   : libellé affiché par vStream (« Titre [1080p] (VF) Uqload »)
    params  : paramètres de l'adresse plugin:// (sLang, sRes, realHoster…)
    context : libellés des dossiers parcourus pour arriver là (« VF », « 1080p »…)
    title   : titre de l'œuvre, retiré des textes avant l'analyse

    La source elle-même (sLang, sRes, son libellé) compte d'abord ; les dossiers parcourus ne
    complètent que ce qu'elle ne dit pas."""
    params = params or {}
    own = ' '.join([params.get('sRes', ''), _without_title(label or '', title)])
    around = _without_title(context or '', title)
    height, cam = textmatch.detect_quality(own)
    if not height:
        height, cam_around = textmatch.detect_quality(around)
        cam = cam or cam_around
    else:
        cam = cam or textmatch.detect_quality(around)[1]
    hdr, audio = textmatch.detect_premium(own)
    if not hdr or not audio:
        hdr_around, audio_around = textmatch.detect_premium(around)
        hdr, audio = hdr or hdr_around, audio or audio_around
    lang = (textmatch.detect_lang(params.get('sLang', '')) or textmatch.detect_lang(own)
            or textmatch.detect_lang(around))
    found = {'height': height, 'cam': cam, 'lang': lang, 'host': real_host(params, label), 'hdr': hdr,
             'audio': audio}
    if (params.get('sHosterIdentifier') or '').lower() in DEBRIDERS:
        found['unlocked'] = True             # compte premium réglé dans vStream : ce lien passe par lui
    return found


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
        if _host_matches(cand.get('host', ''), prefs.avoid_hosts) and not premium and not cand.get('unlocked'):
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
        place = lang_rank(cand, prefs)
        foreign = is_foreign(cand, prefs)
        if premium and prefs.debrid_first:
            host_rank = 0                        # compte premium : lien direct, rapide, sans pub
        else:
            host_rank = 1 if _host_matches(cand.get('host', ''), prefs.prefer_hosts) else 2
        # Bonus premium (réglages) : départage deux sources de même langue et même définition.
        extra = (2 if prefs.prefer_hdr and cand.get('hdr') == 'dv' else 1 if prefs.prefer_hdr and cand.get('hdr') else 0) \
            + (1 if prefs.prefer_surround and cand.get('audio') else 0)
        # Hébergeur qui rate presque toujours sur cette box : après les autres de même langue
        # (chaque lien mort coûte jusqu'à 30 s d'attente).
        shaky = 1 if prefs.host_stats and not premium and hoststats.unreliable(
            prefs.host_stats, hoststats.host_key(cand)) else 0
        # Titre que rien ne confirme (« Le Roi lion » sans année) : après les sûrs, quelle que soit sa langue.
        unsure = 1 if cand.get('unsure') else 0
        cam = 1 if cand.get('cam') else 0        # filmée en salle (si c'est permis) : après une copie propre
        # Toujours d'abord « respecte la qualité minimale », puis langue/qualité selon le réglage.
        if prefs.quality_first:
            key = (unsure, cam, below, -height, shaky, -extra, place, host_rank, cand.get('order', 0))
        else:
            # « Français d'abord » : une VF en 480p passe avant une version sous-titrée en 1080p.
            key = (unsure, int(foreign), cam, below, place, shaky, -height, -extra, host_rank, cand.get('order', 0))
        cand = dict(cand)
        cand['score_key'] = key
        cand['below_min'] = below
        cand['foreign'] = foreign and not prefs.quality_first
        cand['debrid'] = premium
        kept.append(cand)
    kept.sort(key=lambda c: c['score_key'])
    return kept, dropped
