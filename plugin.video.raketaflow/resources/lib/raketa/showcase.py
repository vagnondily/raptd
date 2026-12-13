# -*- coding: utf-8 -*-
"""Diaporama de l'installation : les vrais films, séries et animés du moment (tendances TMDb).

Chaque diapositive est une petite scène dessinée par la fenêtre (accueil, recherche de source,
reprise, épisode suivant, passer l'intro, langues, TV, guide) et remplie ici avec des titres
réels : affiche, fond, titre, année et genre. Sans réseau ni clé TMDb, les scènes restent en
« squelette » (cases vides), jamais avec du contenu inventé.

La clé TMDb est celle que vStream utilise déjà (lue dans ses réglages, jamais recopiée ici).
"""
import json
import time

try:
    from urllib.parse import urlencode
    from urllib.request import Request, urlopen
except ImportError:  # pragma: no cover
    from urllib import urlencode
    from urllib2 import Request, urlopen

API = 'https://api.themoviedb.org/3/'
IMAGES = 'https://image.tmdb.org/t/p/'
MAX_AGE = 3 * 24 * 3600
ROW = 6

# Les scènes, dans l'ordre du diaporama : (nom, titre, texte, ce qu'elle montre).
SLIDES = [
    ('home', 32870, 32871, 'movie'),
    ('play', 32872, 32873, 'movie'),
    ('resume', 32874, 32875, 'movie'),
    ('upnext', 32876, 32877, 'tv'),
    ('skip', 32878, 32879, 'anime'),
    ('tracks', 32880, 32881, 'tv'),
    ('tv', 32882, 32883, None),
    ('guide', 32884, 32885, None),
]

GENRES = {
    'fr': {28: 'Action', 12: 'Aventure', 16: 'Animation', 35: 'Comédie', 80: 'Policier',
           99: 'Documentaire', 18: 'Drame', 10751: 'Familial', 14: 'Fantastique', 36: 'Histoire',
           27: 'Horreur', 10402: 'Musique', 9648: 'Mystère', 10749: 'Romance', 878: 'Science-fiction',
           53: 'Thriller', 10752: 'Guerre', 37: 'Western', 10759: 'Action & aventure', 10762: 'Jeunesse',
           10765: 'Science-fiction & fantastique', 10768: 'Guerre & politique', 10764: 'Téléréalité',
           10766: 'Feuilleton', 10767: 'Talk-show', 10763: 'Info'},
    'en': {28: 'Action', 12: 'Adventure', 16: 'Animation', 35: 'Comedy', 80: 'Crime',
           99: 'Documentary', 18: 'Drama', 10751: 'Family', 14: 'Fantasy', 36: 'History',
           27: 'Horror', 10402: 'Music', 9648: 'Mystery', 10749: 'Romance', 878: 'Science fiction',
           53: 'Thriller', 10752: 'War', 37: 'Western', 10759: 'Action & adventure', 10762: 'Kids',
           10765: 'Sci-fi & fantasy', 10768: 'War & politics', 10764: 'Reality', 10766: 'Soap',
           10767: 'Talk', 10763: 'News'},
}

# Chaînes gratuites réelles montrées sur la scène TV (noms seulement, sans logo).
CHANNELS = ['TVM', 'RTA', 'Kolo TV', 'Viva TV', 'France 24', 'Euronews', 'TV5Monde', 'Africanews']


# --- Lecture des réponses TMDb (sans Kodi, testé) ---------------------------------------------

def parse(results, kind, lang='fr'):
    """Titres utilisables : avec affiche et fond, sans contenu adulte."""
    names = GENRES['en' if lang == 'en' else 'fr']
    found = []
    for entry in results or []:
        if not isinstance(entry, dict) or entry.get('adult'):
            continue
        poster, backdrop = entry.get('poster_path'), entry.get('backdrop_path')
        name = entry.get('title') or entry.get('name') or ''
        if not (poster and backdrop and name):
            continue
        date = entry.get('release_date') or entry.get('first_air_date') or ''
        genres = [names[g] for g in entry.get('genre_ids') or [] if g in names]
        found.append({
            'name': name,
            'year': date[:4],
            'genre': genres[0] if genres else '',
            'overview': (entry.get('overview') or '').strip(),
            'rating': round(float(entry.get('vote_average') or 0), 1),
            'poster': IMAGES + 'w342' + poster,
            'fanart': IMAGES + 'w780' + backdrop,
            'kind': kind,
        })
    return found


def assign(pools):
    """Un titre différent par scène (films, séries, animés), plus la rangée d'affiches de l'accueil.

    pools : {'movie': [...], 'tv': [...], 'anime': [...]} ; renvoie {scène: titre} et la rangée.
    """
    used = set()

    def take(kind):
        for source in (kind, 'movie', 'tv', 'anime'):
            for entry in pools.get(source) or []:
                if entry['name'] not in used:
                    used.add(entry['name'])
                    return entry
        return None

    picks = {}
    for name, _title, _text, kind in SLIDES:
        if kind:
            entry = take(kind)
            if entry:
                picks[name] = entry
    row = []
    for source in ('movie', 'tv', 'anime'):
        for entry in pools.get(source) or []:
            if entry['name'] not in used and len(row) < ROW:
                used.add(entry['name'])
                row.append(entry)
    return picks, row


def meta_line(entry):
    parts = [entry.get('year'), entry.get('genre')]
    if entry.get('rating'):
        parts.append('★ %s' % entry['rating'])
    return '  ·  '.join(p for p in parts if p)


# --- Réseau ----------------------------------------------------------------------------------

def _get(path, params, timeout=6):
    request = Request(API + path + '?' + urlencode(params),
                      headers={'User-Agent': 'RaketaFlow/2.5 (Kodi)', 'Accept': 'application/json'})
    response = urlopen(request, timeout=timeout)
    try:
        return json.loads(response.read(2 * 1024 * 1024).decode('utf-8')).get('results') or []
    finally:
        response.close()


def fetch(api_key, lang='fr'):
    language = 'en-US' if lang == 'en' else 'fr-FR'
    base = {'api_key': api_key, 'language': language}
    pools = {
        'movie': parse(_get('trending/movie/week', base), 'movie', lang),
        'tv': parse(_get('trending/tv/week', base), 'tv', lang),
        'anime': parse(_get('discover/tv', dict(base, with_genres=16, with_original_language='ja',
                                                sort_by='popularity.desc')), 'anime', lang),
    }
    return pools


# --- Côté Kodi ---------------------------------------------------------------------------------

def _api_key():
    try:
        import xbmcaddon
        return xbmcaddon.Addon('plugin.video.vstream').getSetting('api_tmdb')
    except Exception:              # vStream pas encore installé
        return ''


def load(lang='fr', wait=None):
    """Tendances du moment, gardées 3 jours. `wait(secondes)` renvoie True pour abandonner :
    on réessaie tant que vStream (qui porte la clé) n'est pas encore installé."""
    from . import kodi, store
    cache = store.JsonDict(kodi.profile_path('showcase.json'))
    data = cache.all()
    if data.get('pools') and data.get('lang') == lang and time.time() - data.get('time', 0) < MAX_AGE:
        return data['pools']
    for _attempt in range(60):
        key = _api_key()
        if key:
            try:
                pools = fetch(key, lang)
            except Exception as error:     # pas de réseau : les scènes restent en squelette
                kodi.log('Diaporama : tendances indisponibles (%s)' % error)
                pools = None
            if pools and any(pools.values()):
                cache.set('pools', pools)
                cache.set('lang', lang)
                cache.set('time', int(time.time()))
                return pools
            if pools is not None:
                return data.get('pools') or {}
        if wait is None or wait(5):
            break
    return data.get('pools') or {}
