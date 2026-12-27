# -*- coding: utf-8 -*-
"""Torrents trouvés par Elementum (Burst), choisis par Raketa Flow avec les mêmes règles que les
sources vStream (langue, qualité, pas de CAM), sans aucune liste de choix à l'écran.

Elementum (depuis 0.1.115) renvoie ses résultats en liste quand on l'interroge directement
(« /movie/<id>/links?list=1 ») : Raketa Flow les classe, écarte les faux fichiers (« .exe »,
archives, autre épisode, autre année) et lance le meilleur par « /play?uri=… ».
Sans dépendance à Kodi (testable seul)."""
import datetime
import json
import os
import re
import threading

try:
    from urllib.parse import parse_qsl, urlencode, urlsplit
    from urllib.request import Request, urlopen
except ImportError:  # pragma: no cover - Python 2
    from urllib import urlencode
    from urllib2 import Request, urlopen
    from urlparse import parse_qsl, urlsplit

from . import sources, textmatch

ELEMENTUM_ID = 'plugin.video.elementum'
PORT = 65220
LIST_VERSION = (0, 1, 115)        # première version d'Elementum qui renvoie ses liens en liste
SEARCH_TIMEOUT = 150              # Burst interroge tous les sites : jusqu'à 2 min sur une petite box
MIN_SEEDS = 3                     # en dessous : torrent lent, essayé après les autres

# Fichiers qui ne sont pas des vidéos : programmes (souvent des virus déguisés en film), archives.
BAD_EXT = ('exe', 'msi', 'lnk', 'scr', 'bat', 'cmd', 'com', 'pif', 'vbs', 'js', 'jar', 'apk', 'dmg',
           'zip', 'rar', '7z', 'iso', 'torrent', 'url')
# Extension en FIN de nom seulement : « The.Bat.2026 » ou « [Torrenting.com] Film… » sont de vrais films.
_BAD_NAME = re.compile(r'\.(?:%s)\s*$' % '|'.join(BAD_EXT))
# Mêmes mots, écrits sans le point par certains sites (« FLUX exe ») ; « bat », « scr » ou « com »
# seuls sont des mots ordinaires (« The Bat », screener) : pas dans cette liste.
_BAD_WORDS = frozenset(('exe', 'msi', 'lnk', 'apk', 'zip', 'rar', 'pif', 'vbs'))
# Mots ajoutés au filtre « Bloquer » de Burst (même liste, sans les mots ambigus).
BURST_BLOCK = ('exe', 'msi', 'lnk', 'apk', 'zip', 'rar', 'pif', 'vbs')

_YEAR = re.compile(r'\b(19[2-9]\d|20[0-4]\d)\b')
_SXE = re.compile(r'\bs(\d{1,2}) ?e(\d{1,4})\b|\b(\d{1,2})x(\d{2,3})\b')
_SEASON = re.compile(r'\bs(\d{1,2})\b|\b(?:saison|season) (\d{1,2})\b')
_TAG = re.compile(r'\[/?(?:COLOR|B|I)[^\]]*\]', re.I)


# --- Le titre est-il sorti ? -----------------------------------------------------------------

def not_released(work_info, today=None):
    """Film annoncé mais pas encore sorti (date de sortie TMDB dans le futur) : tout torrent qui
    prétend l'avoir est un faux (souvent un « .exe »). Les épisodes ne sont pas concernés."""
    if work_info.get('kind') == 'episode':
        return False
    from . import episodes                  # (sa date tient compte d'une box rallumée sans l'heure)
    released = parse_day(work_info.get('released'))
    return bool(released) and released > (today or episodes.current_day())


def parse_day(value):
    """« 2026-07-17 » -> date, sinon None.

    Jamais datetime.strptime : dans Kodi (Python 3.11 sur Android), il garde le module _strptime du
    premier script qui l'a appelé ; une fois ce script fini, tout appel suivant lève « TypeError:
    'NoneType' object is not callable » (la recherche des liens s'arrêtait net, seule la
    bande-annonce restait)."""
    parts = str(value or '')[:10].split('-')
    if len(parts) != 3 or not all(part.isdigit() for part in parts):
        return None
    try:
        return datetime.date(int(parts[0]), int(parts[1]), int(parts[2]))
    except ValueError:
        return None


# --- Adresses d'Elementum -------------------------------------------------------------------

def version_tuple(text):
    numbers = []
    for part in str(text or '').split('.')[:3]:
        digits = re.match(r'\d+', part)
        numbers.append(int(digits.group(0)) if digits else 0)
    return tuple(numbers + [0] * (3 - len(numbers)))


def has_list_mode(version):
    return version_tuple(version) >= LIST_VERSION


def _episode_numbers(work_info):
    try:
        return int(work_info.get('season')), int(work_info.get('episode'))
    except (TypeError, ValueError):
        return None, None


def links_path(work_info):
    """Route d'Elementum qui cherche les torrents d'une œuvre (None si l'œuvre n'a pas d'id TMDB)."""
    tmdb = str(work_info.get('tmdb') or '')
    if not tmdb.isdigit():
        return None
    if work_info.get('kind') == 'episode':
        season, episode = _episode_numbers(work_info)
        if season is None:
            return None
        return '/show/%s/season/%d/episode/%d/links' % (tmdb, season, episode)
    return '/movie/%s/links' % tmdb


def direct_url(work_info):
    """Lecture automatique par Elementum lui-même (versions sans liste) : la route « /play »
    choisit toujours seule, quel que soit le réglage lu au démarrage d'Elementum (les routes
    « library/…/play » le figent au démarrage et peuvent ouvrir la liste de choix)."""
    tmdb = str(work_info.get('tmdb') or '')
    if not tmdb.isdigit():
        return None
    if work_info.get('kind') == 'episode':
        season, episode = _episode_numbers(work_info)
        if season is None:
            return None
        return 'plugin://%s/show/%s/season/%d/episode/%d/play?doresume=never' % (
            ELEMENTUM_ID, tmdb, season, episode)
    return 'plugin://%s/movie/%s/play?doresume=never' % (ELEMENTUM_ID, tmdb)


def play_url(cand, work_info):
    """Adresse qui lit CE torrent : pas de question de reprise (Raketa Flow s'en charge), pas de
    liste de fichiers (le bon fichier est trouvé seul, sinon le torrent suivant est essayé)."""
    query = dict(parse_qsl(urlsplit(cand.get('path') or '').query))
    if not query:
        query = {'type': 'movie', 'tmdb': str(work_info.get('tmdb') or '')}
        if work_info.get('kind') == 'episode':
            season, episode = _episode_numbers(work_info)
            query = {'type': 'episode', 'show': str(work_info.get('tmdb') or ''),
                     'season': str(season), 'episode': str(episode)}
    query.update(uri=cand['uri'], doresume='never', skip_file_dialog='true')
    return 'plugin://%s/play?%s' % (ELEMENTUM_ID, urlencode(sorted(query.items())))


def lasting(entry, now=False):
    """Le même torrent, avec une adresse qui marchera encore plus tard. Un site qui donne un fichier .torrent est
    noté par Elementum avec le chemin de ce fichier, qu'il efface à la fin de la lecture (et à chaque
    démarrage) : relancer le titre échouait toujours, et les autres box ne recevaient rien. L'aimant fait de
    son empreinte marche partout. now : lu tout de suite, le fichier (plus rapide) sert s'il est encore là."""
    play = entry.get('play') or ''
    parts = urlsplit(play)
    query = dict(parse_qsl(parts.query))
    uri, code = query.get('uri') or '', str(entry.get('hash') or '')
    if not uri or uri.startswith(('magnet:', 'http://', 'https://')) or re.match(r'[0-9a-fA-F]{40}$', uri) \
            or not re.match(r'[0-9a-fA-F]{40}$', code) or now and os.path.isfile(uri):
        return entry
    query['uri'] = 'magnet:?' + 'xt=urn:btih:' + code + '&' + urlencode([('dn', entry.get('name') or code)])
    return dict(entry, uri=query['uri'], play=play.partition('?')[0] + '?' + urlencode(sorted(query.items())))


# --- Résultats ------------------------------------------------------------------------------

def _seeds(tagline):
    """« 12 / 40 - 1080p - 1.6 GB » -> (12, 40, '1.6 GB')."""
    parts = [p.strip() for p in (tagline or '').split(' - ')]
    seeds = peers = 0
    match = re.match(r'(\d+)\s*/\s*(\d+)', parts[0] if parts else '')
    if match:
        seeds, peers = int(match.group(1)), int(match.group(2))
    size = parts[-1] if len(parts) > 1 and re.search(r'\d\s*[KMGT]i?B', parts[-1], re.I) else ''
    return seeds, peers, size


def parse_view(data):
    """Torrents de la réponse d'Elementum ({'items': [...]}) : nom, site, aimant, santé."""
    found = []
    for item in (data or {}).get('items') or []:
        if not isinstance(item, dict):
            continue
        path = item.get('path') or ''
        uri = dict(parse_qsl(urlsplit(path).query)).get('uri', '')
        info = item.get('info') or {}
        name = item.get('label') or info.get('title') or ''
        if not uri or not name:
            continue
        seeds, peers, size = _seeds(info.get('tagline', ''))
        found.append({'name': name, 'provider': _TAG.sub('', item.get('label2') or '').strip(),
                      'uri': uri, 'path': path, 'seeds': seeds, 'peers': peers, 'size': size,
                      'hash': info.get('code', '')})
    return found


def bad_file(name):
    """Nom d'un fichier qui n'est pas une vidéo (programme, archive) : True."""
    lowered = (name or '').lower().strip()
    if _BAD_NAME.search(lowered):
        return True
    return bool(_BAD_WORDS.intersection(textmatch.fold(lowered).split()))


def is_video_path(path):
    """Fichier que Kodi lit déjà : False seulement pour un programme ou une archive (« .exe »,
    « .zip »…). Une extension inconnue (« .rmvb », « Film.FRENCH ») reste une vidéo."""
    tail = (path or '').split('?')[0].split('|')[0].rstrip('/').rsplit('/', 1)[-1].lower()
    if '.' not in tail:
        return True
    return tail.rsplit('.', 1)[-1] not in BAD_EXT


# Numérotation des animés : « [SubsPlease] Titre - 07 (1080p) », « Titre - 01 ~ 12 » (lot).
_DASH_NUMBER = re.compile(r'\s-\s(\d{1,4})(?:v\d)?(?:\s*[~-]\s*(\d{1,4})(?:v\d)?)?(?=[\s\[\(.]|$)')


def _anime_numbers(name):
    """(premier, dernier) épisode d'un nom « Titre - 07 », ou None (pas ce genre de nom, ou une année)."""
    found = _DASH_NUMBER.search(name or '')
    if not found:
        return None
    rest = name[found.end():]
    if re.match(r'\.[01]\b|\s*\S{0,2}pisodes?\b|\s+(?:sur|of)\s+\d', rest, re.I):
        return None                          # son 5.1, « 13 épisodes » (taille du lot)
    low = int(found.group(1))
    high = int(found.group(2)) if found.group(2) else low
    more = re.match(r'\s+(?:\u00e0|a|au|to)\s+(\d{1,4})\b', rest, re.I)      # « 01 à 35 »
    if more:
        high = int(more.group(1))
    if 1900 <= low <= 2099 or high < low:
        return None
    return low, high


# Suites et listes, lues dans le nom d'origine (« flat » n'a plus ses tirets) : « S02E08-E10 », « 2x08-10 »,
# « S02E08 & E09 », « S02E05E06E07 », « S01-S05 », « Saisons 1 à 4 », « Saison 2 Épisodes 1-8 ».
_DASHES = re.compile(u'[\u2010-\u2015\u2212]')
_SPACE = r'[ ._]*'
_TO = u'(?:-|~|(?:to|thru|through|\u00e0|au?)(?![^\\W_]))'
_AND = r'(?:&|,|\+|(?:et|and)(?![^\W_]))'
_WORD = r'(?<![^\W_])'                                        # début d'un mot
_END = r'(?![^\W_])(?!\.[01](?!\d))(?![ ._-]?bits?\b)'        # ni « 720p », ni « 5.1 », ni « 10 bit »
_FIRST = re.compile(_WORD + r'(?:s(\d{1,2})[ ._-]?e(\d{1,4})|(\d{1,2})x(\d{2,3}))(?!\d)')
_THEN = re.compile(
    r'(' + _SPACE + '(?:' + _TO + '|' + _AND + ')?' + _SPACE + r')(?:s(\d{1,2})[ ._-]?)?e(\d{1,4})(?!\d)|'
    r'(' + _SPACE + '(?:' + _TO + '|' + _AND + ')' + _SPACE + r')(\d{1,2})x(\d{2,3})(?!\d)|'
    # Sans lettre, seulement collé : « S02E08 - 13 Reasons » n'est pas une suite.
    r'[-~](\d{1,4})' + _END)
_NOT_A_NUMBER = (360, 480, 540, 576, 720)                    # « S02E08-720 » : une qualité
_SEASONS = re.compile(
    _WORD + r'(?:s(\d{1,2})' + _SPACE + _TO + _SPACE + r's(\d{1,2})(?![ ._-]?e\d)|s(\d{2})-(\d{2})|'
    r'(?:saisons?|seasons?)[ ._]*(\d{1,2})' + _SPACE + _TO + _SPACE + r'(?:saison|season)[ ._]*(\d{1,2})|'
    r'(?:saisons|seasons)[ ._]*(\d{1,2})' + _SPACE + _TO + _SPACE + r'(\d{1,2})|'
    r'(?:saison|season)[ ._]*(\d{1,2})(?:-|[ ._]+' + _TO.replace('-|~|', '') + r'[ ._]+)(\d{1,2}))' + _END)
_BARE = re.compile(
    _WORD + u'(e|ep[ ._:-]*|[e\u00e9]pisode[ ._:-]*|(?:eps|[e\u00e9]pisodes)[ ._:-]*)(\\d{1,4})'
    r'((?:(?:' + _SPACE + '(?:' + _TO + '|' + _AND + ')' + _SPACE + u'(?:e|ep|[e\u00e9]pisodes?)?' + _SPACE
    + r'|e)\d{1,4}(?!\d))*)' + _END)


def _named_episodes(text):
    """[(premier, dernier)] des épisodes d'un nom qui en annonce plusieurs, [] sinon."""
    spans, several = [], False
    for start in _FIRST.finditer(text):
        a, b, c, d = start.groups()
        last = (int(a or c), int(b or d))
        spans.append((last, last))
        end = start.end()
        while True:
            more = _THEN.match(text, end)
            if not more:
                break
            link, season, episode, xlink, xseason, xepisode, glued = more.groups()
            if glued and (int(glued) in _NOT_A_NUMBER or len(glued) == 4 and last[1] < 900):
                break                     # (« One Piece S21E1071-1085 », mais « S02E08-1080 », « S02E08-2019 »)
            number = (int(season or xseason or last[0]), int(episode or xepisode or glued))
            link = (link or xlink or '').strip(' ._')
            to = bool(glued) or bool(link) and not re.match(_AND, link)     # une suite, pas une liste
            if to and number < last:
                break
            spans.append((last if to else number, number))
            last, end, several = number, more.end(), True
    return spans if several else []


def _named_seasons(text, anime):
    """Saisons d'une suite (« S01-S05 ») : ensemble, vide si le nom n'en annonce pas."""
    found = set()
    for match in _SEASONS.finditer(text):
        low, high = [number for number in match.groups() if number]
        if match.group(3) and anime:
            continue                          # « Titre S02-05 » : l'épisode 5 de la saison 2
        if match.group(9) and len(high) > len(low) and high.startswith('0'):
            continue                          # « Titre Saison 2-08 » : de même
        if int(low) < int(high):
            found.update(range(int(low), int(high) + 1))
    return found


def _bare_episodes(text):
    """[(premier, dernier)] des « Épisode 5 », « Ep 5 », « E05 » écrits loin de leur saison. « 24 épisodes »
    et « Épisodes : 24 » restent la taille du lot."""
    spans = []
    for word, first, more in _BARE.findall(text):
        others = [int(number) for number in re.findall(r'\d+', more)]
        if int(first) >= 1900:
            continue                      # une année
        if others or not word.rstrip(' ._:-').endswith('s'):
            spans.append((int(first), max([int(first)] + others)))
    return spans


def _plain_seasons(text):
    """« Titre 2nd Season - 05 » (Erai-raws) : saison 2, épisode 5. (« 1st & 2nd Season » : lot de plusieurs.)"""
    if re.search(r'\d(?:st|nd|rd|th)[ ._]*(?:[&+,-]|and|et|to|thru|through)?[ ._]*\d{1,2}(?:st|nd|rd|th)[ ._]+season', text or '', re.I):
        return text
    return re.sub(r'\b(\d{1,2})(?:st|nd|rd|th)([ ._]+)season\b', r'season\2\1', text or '', flags=re.I)


def _wrong_episode(flat, season, episode, name='', anime=False):
    flat, name = _plain_seasons(flat), _plain_seasons(name)
    text = _DASHES.sub('-', (name or '').lower())
    spans = _named_episodes(text) if episode is not None else []
    if spans:
        return not any(low <= (season, episode) <= high for low, high in spans)
    episodes = [(int(a or c), int(b or d)) for a, b, c, d in _SXE.findall(flat)]
    if episodes:
        return (season, episode) not in episodes
    several = _named_seasons(text, anime)
    if season in several:
        return False                          # lot de plusieurs saisons : Elementum y prend le bon fichier
    seasons = [int(a or b) for a, b in _SEASON.findall(flat)]
    if seasons or several:
        if season not in seasons:
            return True
        # « Titre S2 - 08 » : la bonne saison, mais un autre épisode. Un grand numéro peut compter depuis
        # le début de la série (« Titre S3 - 38 » pour S3E1), plus d'une saison habituelle (24 épisodes).
        numbers = _anime_numbers(name)
        spans = ([numbers] if numbers else []) or _bare_episodes(text)
        return bool(spans and episode is not None
                    and all(high < (100 if season == 1 else 25) for low, high in spans)
                    and not any(low <= episode <= high for low, high in spans))
    numbers = _anime_numbers(name)
    spans = [numbers] if numbers else _bare_episodes(text)
    if not spans or episode is None or any(low <= episode <= high for low, high in spans):
        return False
    # Saison 1 : le numéro est celui de l'épisode. Plus loin, il peut compter depuis le début de la
    # série (« Titre - 19 » pour S2E7), jamais moins que le numéro dans la saison. Au-delà de 100, TMDB
    # compte aussi depuis le début (« One Piece » S21E1071) : c'est le même numéro.
    return season == 1 or episode >= 100 or all(high < episode for low, high in spans)


def _wrong_year(flat, year):
    try:
        year = int(year)
    except (TypeError, ValueError):
        return False
    years = [int(y) for y in _YEAR.findall(flat)]
    return bool(years) and all(abs(y - year) > 1 for y in years)


def analyse(torrent, work_info):
    """Ce que le nom du torrent annonce (langue, qualité, CAM…) et s'il faut l'écarter : raison
    ('fake', 'episode', 'year') ou ''."""
    title = work_info.get('show') or work_info.get('title') or ''
    name = torrent.get('name', '')
    found = sources.analyse(name, title=title)
    flat = sources._without_title(name, title)
    reason = ''
    if bad_file(name):
        reason = 'fake'
    elif work_info.get('kind') == 'episode':
        season, episode = _episode_numbers(work_info)
        if season is not None and _wrong_episode(flat, season, episode, name, bool(work_info.get('anime'))):
            reason = 'episode'
    elif _wrong_year(flat, work_info.get('year')):
        reason = 'year'
    found.update(host='', reason=reason)
    return found


def rank(found, prefs, work_info, judge=None):
    """Torrents du meilleur au moins bon, avec les règles de Raketa Flow. judge(nom) : 'other' si le nom est
    celui d'une autre série (« Dexter: New Blood » pour « Dexter »), 'unsure' si rien ne le confirme.

    Un nom sans langue annoncée vient presque toujours d'un site anglais : compté comme VO (et
    non comme VF, comme pour les sites français de vStream). À règles égales, le plus partagé
    d'abord ; un torrent presque sans partage passe après les autres.
    Renvoie (liste triée, nombre écartés, nombre de faux fichiers)."""
    candidates = []
    rejected = fakes = 0
    for torrent in found:
        details = analyse(torrent, work_info)
        if details['reason']:
            rejected += 1
            fakes += details['reason'] == 'fake'
            continue
        if torrent.get('seeds', 0) <= 0 and torrent.get('peers', 0) <= 0:
            rejected += 1
            continue
        verdict = judge(torrent.get('name', '')) if judge else ''
        if verdict == 'other':
            rejected += 1
            continue
        cand = dict(torrent, **details)
        if verdict:
            cand['unsure'] = torrent.get('name', '')      # essayé après les autres
        cand['order'] = (0 if torrent.get('seeds', 0) >= MIN_SEEDS else 1, -torrent.get('seeds', 0))
        candidates.append(cand)
    unknown = prefs.unknown_lang
    prefs.unknown_lang = 'vo'
    try:
        ranked, dropped = sources.rank(candidates, prefs)
    finally:
        prefs.unknown_lang = unknown
    return ranked, rejected + dropped, fakes


def describe(cand):
    """« 1080p · MULTI · 154 sources » pour l'écran de lancement."""
    parts = []
    if cand.get('height'):
        parts.append('4K' if cand['height'] >= 2160 else '%dp' % cand['height'])
    if cand.get('lang'):
        parts.append(cand['lang'].upper())
    if cand.get('seeds'):
        parts.append(u'%d ↑' % cand['seeds'])
    if cand.get('size'):
        parts.append(cand['size'])
    return u' · '.join(parts)


# --- Recherche ------------------------------------------------------------------------------

def fetch(work_info, timeout=SEARCH_TIMEOUT, should_stop=lambda: False, port=PORT, opener=urlopen,
          wait=None):
    """Torrents trouvés par Elementum : liste, [] s'il n'a rien trouvé, None s'il ne répond pas
    (ancienne version, service arrêté), 'stop' si l'utilisateur a annulé."""
    path = links_path(work_info)
    if not path:
        return None
    url = 'http://127.0.0.1:%d%s?list=1' % (port, path)
    box = {}

    def run():
        try:
            request = Request(url, headers={'User-Agent': 'RaketaFlow (Kodi)', 'Accept': 'application/json'})
            response = opener(request, timeout=timeout)
            try:
                box['data'] = json.loads(response.read().decode('utf-8') or '{}')
            finally:
                response.close()
        except Exception as error:     # service absent, délai dépassé, réponse illisible
            box['error'] = error

    worker = threading.Thread(target=run)
    worker.daemon = True
    worker.start()
    waited = 0.0
    wait = wait or (lambda seconds: worker.join(seconds))
    while worker.is_alive() and waited < timeout:
        if should_stop():
            return 'stop'
        wait(0.5)
        waited += 0.5
    if worker.is_alive() or 'error' in box:
        return None
    return parse_view(box.get('data'))
