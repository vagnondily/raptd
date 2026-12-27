# -*- coding: utf-8 -*-
"""« Pour toi » : analyse de ce qui a été regardé (genres, films ou séries, animés, récence) et
rangées composées d'après ces goûts : une sélection qui mélange plusieurs sources, puis des
rangées par genre préféré, riches en films, sans les titres déjà vus ou commencés.

La partie « calcul » (analyse, plan des rangées, adresses TMDB) est pure et testée ; la partie
Kodi (lecture de l'historique, rangées publiées pour le skin) est en bas du fichier."""
import datetime
import hashlib
import math

from . import textmatch

# Genre « canonique » -> (genres TMDB des films, genres TMDB des séries, texte du nom).
# Les séries TMDB regroupent certains genres (Action & Aventure, SF & Fantastique, Guerre & Politique).
GENRES = {
    'action': ('28', '10759', 33250),
    'adventure': ('12', '10759', 33251),
    'animation': ('16', '16', 33252),
    'comedy': ('35', '35', 33253),
    'crime': ('80', '80', 33254),
    'documentary': ('99', '99', 33255),
    'drama': ('18', '18', 33256),
    'family': ('10751', '10751', 33257),
    'fantasy': ('14', '10765', 33258),
    'history': ('36', '', 33259),
    'horror': ('27', '', 33260),
    'music': ('10402', '', 33261),
    'mystery': ('9648', '9648', 33262),
    'romance': ('10749', '', 33263),
    'scifi': ('878', '10765', 33264),
    'thriller': ('53', '', 33265),
    'war': ('10752', '10768', 33266),
    'western': ('37', '37', 33267),
    'kids': ('', '10762', 33268),
}

# Noms de genres (TMDB en français et en anglais, comme vStream et Kodi les donnent) -> genres.
_NAMES = {
    'action': ('action',), 'aventure': ('adventure',), 'adventure': ('adventure',),
    'action et adventure': ('action', 'adventure'), 'action et aventure': ('action', 'adventure'),
    'animation': ('animation',), 'comedie': ('comedy',), 'comedy': ('comedy',), 'crime': ('crime',),
    'documentaire': ('documentary',), 'documentary': ('documentary',), 'drame': ('drama',),
    'drama': ('drama',), 'familial': ('family',), 'family': ('family',), 'famille': ('family',),
    'fantastique': ('fantasy',), 'fantasy': ('fantasy',), 'histoire': ('history',), 'history': ('history',),
    'horreur': ('horror',), 'horror': ('horror',), 'epouvante': ('horror',), 'musique': ('music',),
    'music': ('music',), 'mystere': ('mystery',), 'mystery': ('mystery',), 'romance': ('romance',),
    'science fiction': ('scifi',), 'sci fi': ('scifi',), 'thriller': ('thriller',), 'guerre': ('war',),
    'war': ('war',), 'western': ('western',), 'kids': ('kids',), 'enfants': ('kids',),
    'science fiction et fantastique': ('scifi', 'fantasy'), 'sci fi et fantasy': ('scifi', 'fantasy'),
    'war et politics': ('war',), 'guerre et politique': ('war',), 'feuilleton': ('drama',),
    'soap': ('drama',),
}

DEFAULT_GENRES = ('action', 'comedy', 'thriller', 'scifi', 'drama')
KIDS_GENRES = ('animation', 'family', 'kids', 'comedy', 'adventure', 'fantasy')
HALF_LIFE_DAYS = 60.0          # un titre vu il y a 2 mois compte moitié moins qu'un titre d'hier
MIX_LIMIT = 40
TOP_MOVIE_GENRES = 5


def genre_keys(text):
    """Genres reconnus dans un texte (« Action / Aventure », une liste, une ligne « 2023 · Drame »)."""
    if not text:
        return []
    if isinstance(text, (list, tuple)):
        text = ' / '.join(str(t) for t in text)
    found = []
    for part in str(text).replace('|', '/').replace(u'·', '/').replace(',', '/').split('/'):
        for key in _NAMES.get(textmatch.fold(part), ()):
            if key not in found:
                found.append(key)
    return found


def _age_days(entry, now):
    updated = entry.get('updated') or now
    return max(0.0, (now - updated) / 86400.0)


def analyse(entries, genres_of=None, now=0):
    """Goûts d'après la reprise : genres pondérés, part des films / séries / animés, titres vus.

    entries : valeurs de resume.json. genres_of(kind, tmdb) : genres d'un titre quand l'entrée n'en
    dit rien (fiche TMDB en cache)."""
    works = {}
    for entry in entries or ():
        tmdb = str(entry.get('tmdb') or '')
        kind = entry.get('kind')
        if kind not in ('movie', 'episode'):
            continue
        key = ('show' if kind == 'episode' else 'movie', tmdb or textmatch.fold(entry.get('show') or entry.get('title', '')))
        work = works.setdefault(key, {'kind': key[0], 'tmdb': tmdb, 'updated': 0, 'watched': 0, 'started': 0,
                                      'best': 0.0, 'anime': False, 'genres': [],
                                      'title': entry.get('show') or entry.get('title', '')})
        work['updated'] = max(work['updated'], entry.get('updated') or 0)
        work['anime'] = work['anime'] or bool(entry.get('anime'))
        total = float(entry.get('total') or 0)
        done = 1.0 if entry.get('watched') else (float(entry.get('position') or 0) / total if total else 0.0)
        work['best'] = max(work['best'], done)
        if entry.get('watched'):
            work['watched'] += 1
        else:
            work['started'] += 1
        for text in (entry.get('genres'), entry.get('meta')):
            for genre in genre_keys(text):
                if genre not in work['genres']:
                    work['genres'].append(genre)
    scores, shares = {}, {'movie': 0.0, 'show': 0.0, 'anime': 0.0}
    show_scores = {}                 # genres des séries regardées (rangées « séries pour toi »)
    for work in works.values():
        if not work['genres'] and genres_of and work['tmdb'].isdigit():
            work['genres'] = genre_keys(genres_of(work['kind'], work['tmdb']))
        if work['kind'] == 'movie':
            weight = 1.0 if work['watched'] else 0.25 + 0.65 * work['best']
        else:
            weight = min(2.0, 0.5 + 0.3 * work['watched'] + 0.1 * work['started'])
        weight *= max(0.25, 0.5 ** (_age_days(work, now) / HALF_LIFE_DAYS))
        work['weight'] = weight
        shares['anime' if work['anime'] else work['kind']] += weight
        for rank, genre in enumerate(work['genres'][:4]):
            scores[genre] = scores.get(genre, 0.0) + weight * (1.0 if rank == 0 else 0.7)
            if work['kind'] == 'show':
                show_scores[genre] = show_scores.get(genre, 0.0) + weight * (1.0 if rank == 0 else 0.7)
    ranked = sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))
    show_ranked = sorted(show_scores.items(), key=lambda kv: (-kv[1], kv[0]))
    recent = sorted((w for w in works.values() if w['tmdb'].isdigit()), key=lambda w: -w['updated'])
    seen = set((w['kind'], w['tmdb']) for w in works.values() if w['tmdb'].isdigit())
    return {'genres': ranked, 'show_genres': show_ranked, 'shares': shares, 'recent': recent, 'seen': seen,
            'count': len(works)}


def plan(profile, kids=False):
    """Rangées « Pour toi » : [(texte, arguments, spécification)], riches en films.

    texte : identifiant du titre traduit ; arguments : identifiants de genres à insérer dedans."""
    allowed = KIDS_GENRES if kids else tuple(GENRES)
    liked = [g for g, _ in profile.get('genres') or () if g in allowed]
    defaults = KIDS_GENRES if kids else DEFAULT_GENRES
    movie_genres = [g for g in liked if GENRES[g][0]]
    for genre in defaults:                       # peu d'historique : genres populaires en renfort
        if len(movie_genres) >= TOP_MOVIE_GENRES:
            break
        if genre not in movie_genres and GENRES[genre][0]:
            movie_genres.append(genre)
    movie_genres = movie_genres[:TOP_MOVIE_GENRES]
    # Séries : d'abord les genres des séries regardées, puis les goûts en général.
    show_liked = [g for g, _ in profile.get('show_genres') or () if g in allowed]
    show_genres = []
    for genre in show_liked + liked:
        if GENRES[genre][1] and genre not in show_genres:
            show_genres.append(genre)
    show_genres = show_genres or [g for g in defaults if GENRES[g][1]]
    rows = [(33270, (), {'p': 'mix'})]
    for genre in movie_genres[:3]:
        rows.append((33271, (genre,), {'p': 'genre', 'k': 'movie', 'g': genre}))
    if len(movie_genres) >= 2:
        rows.append((33272, tuple(movie_genres[:2]), {'p': 'genre', 'k': 'movie', 'g': ','.join(movie_genres[:2])}))
    rows.append((33273, (movie_genres[0],), {'p': 'gems', 'k': 'movie', 'g': movie_genres[0]}))
    rows.append((33274, (movie_genres[0],), {'p': 'new', 'k': 'movie', 'g': movie_genres[0]}))
    shares = profile.get('shares') or {}
    if show_genres:
        rows.append((33275, (show_genres[0],), {'p': 'genre', 'k': 'show', 'g': show_genres[0]}))
    if shares.get('anime') or 'animation' in liked[:3]:
        rows.append((33276, (), {'p': 'anime'}))
    for genre in movie_genres[3:]:
        rows.append((33271, (genre,), {'p': 'genre', 'k': 'movie', 'g': genre}))
    if len(show_genres) >= 2:
        rows.append((33275, (show_genres[1],), {'p': 'genre', 'k': 'show', 'g': show_genres[1]}))
    return rows


def _ids(genres, kind):
    column = 0 if kind == 'movie' else 1
    ids = []
    for genre in str(genres or '').split(','):
        value = GENRES.get(genre, ('', '', 0))[column]
        if value and value not in ids:
            ids.append(value)
    return ','.join(ids)            # virgule = tous ces genres à la fois (TMDB « discover »)


KIDS_MOVIES = 'certification_country=US&certification.lte=PG'
# Séries d'un profil Enfants (TMDB n'a pas d'âge pour elles) : ni crime, drame, mystère ou guerre, ni
# actualités, téléréalité, feuilleton ou débat.
KIDS_SHOWS = 'without_genres=80,18,9648,10768,10763,10764,10766,10767'


def discover_query(spec, today=None, kids=False):
    """(type, siteUrl, filtre) de la recherche TMDB « discover » d'une rangée, ou None."""
    kind = 'show' if spec.get('k') == 'show' else 'movie'
    site = 'discover/tv' if kind == 'show' else 'discover/movie'
    parts = []
    if spec.get('p') == 'anime':
        kind, site = 'show', 'discover/tv'
        # Enfants : comme la rangée de l'accueil (catalog.ROWS['kids_anime']), sinon « L'Attaque des Titans ».
        parts += ['with_original_language=ja', 'with_genres=%s' % ('16,10762' if kids else '16'),
                  'sort_by=popularity.desc', 'vote_count.gte=%d' % (5 if kids else 50)]
    else:
        ids = _ids(spec.get('g'), kind)
        if not ids:
            return None
        if kids and kind == 'show' and not set(ids.split(',')) & {'10751', '10762'}:
            ids += ',10762'            # « Comédie » : seulement celles pour enfants, sinon la rangée se vide
        parts.append('with_genres=%s' % ids)
        if spec.get('p') == 'gems':
            parts += ['sort_by=vote_average.desc', 'vote_count.gte=%d' % (300 if kind == 'show' else 1500)]
        elif spec.get('p') == 'new':
            from . import episodes
            today = today or episodes.current_day()
            since = (today - datetime.timedelta(days=365)).isoformat()
            field = 'first_air_date.gte' if kind == 'show' else 'primary_release_date.gte'
            parts += ['%s=%s' % (field, since), 'sort_by=popularity.desc', 'vote_count.gte=40']
        else:
            parts += ['sort_by=popularity.desc', 'vote_count.gte=%d' % (80 if kind == 'show' else 150)]
    if kids and kind == 'movie':
        parts.append(KIDS_MOVIES)
    if kids and kind == 'show':
        parts.append(KIDS_SHOWS)
    return kind, site, '&'.join(parts)


def interleave(groups, seen=(), limit=MIX_LIMIT):
    """Mélange plusieurs listes une par une (1er de chaque, puis 2e…), sans doublon ni titre vu."""
    out, keys = [], set()
    seen = set(seen or ())
    depth = max([len(g) for g in groups] or [0])
    for index in range(depth):
        for group in groups:
            if index >= len(group):
                continue
            entry = group[index]
            key = (entry.get('kind'), str(entry.get('tmdb') or '')) if entry.get('tmdb') else \
                ('title', textmatch.fold(entry.get('title') or entry.get('label') or ''))
            if key in keys or key in seen:
                continue
            keys.add(key)
            out.append(entry)
            if len(out) >= limit:
                return out
    return out


def drop_seen(entries, seen):
    seen = set(seen or ())
    return [e for e in entries if (e.get('kind'), str(e.get('tmdb') or '')) not in seen]


def signature(rows, profile):
    """Empreinte du plan et des titres vus : les rangées se rechargent quand les goûts changent."""
    text = repr([(r[0], r[1], sorted(r[2].items())) for r in rows]) + repr(sorted(profile.get('seen') or ()))
    return hashlib.md5(text.encode('utf-8')).hexdigest()[:8]


def strength(profile):
    """0 à 100 : à quel point les rangées reflètent vraiment les goûts (titres analysés)."""
    return int(min(100, round(100 * (1 - math.exp(-profile.get('count', 0) / 6.0)))))


# --- Côté Kodi ----------------------------------------------------------------------------------

ROWS = 12                       # emplacements « Pour toi » du skin (raketa.foryou.r1 … r12)
PREFIX = 'raketa.foryou.'


def _genres_from_details(kind, tmdb):
    from . import suggest
    try:
        return suggest.details_for(kind, tmdb).get('genres') or []
    except Exception:
        return []


def current_profile():
    import time
    from . import player
    entries = list(player.resume_store()._all().values())
    return analyse(entries, _genres_from_details, now=time.time())


def _label(text_id, genres):
    from .kodi import T
    names = [T(GENRES[g][2]) for g in genres if g in GENRES]
    try:
        return T(text_id) % tuple(names) if names else T(text_id)
    except TypeError:
        return T(text_id)


def publish():
    """Rangées « Pour toi » (rubrique et sélection de l'accueil), lues par le skin."""
    from . import catalog, kodi, profiles
    home = kodi.HOME
    kids = profiles.is_kids()
    profile = current_profile()
    rows = plan(profile, kids=kids)[:ROWS]
    rev = signature(rows, profile)
    for k in range(1, ROWS + 1):
        if k <= len(rows):
            text_id, genres, spec = rows[k - 1]
            home.setProperty(PREFIX + 'r%d.label' % k, _label(text_id, genres))
            home.setProperty(PREFIX + 'r%d.path' % k, catalog.plugin_url(a='foryou', w=1, v=rev, **spec))
        else:
            home.clearProperty(PREFIX + 'r%d.label' % k)
            home.clearProperty(PREFIX + 'r%d.path' % k)
    # Accueil : la sélection seulement s'il y a un historique (sinon elle ferait doublon avec les tendances).
    if profile.get('count'):
        home.setProperty(PREFIX + 'label', _label(33270, ()))
        home.setProperty(PREFIX + 'path', home.getProperty(PREFIX + 'r1.path'))
    else:
        home.clearProperty(PREFIX + 'label')
        home.clearProperty(PREFIX + 'path')
    home.setProperty(PREFIX + 'strength', str(strength(profile)))
    if home.getProperty('raketa.section') == 'foryou':
        # Rubrique affichée : ses rangées (copiées au clic) reprennent les nouvelles adresses.
        for k in range(1, ROWS + 1):
            for part in ('label', 'path'):
                home.setProperty('raketa.r%d.%s' % (k, part), home.getProperty(PREFIX + 'r%d.%s' % (k, part)))
    kodi.log('Pour toi : %d titres analysés, genres %s' % (
        profile.get('count', 0), ', '.join('%s %.1f' % g for g in profile.get('genres', [])[:5]) or '-'))


def _fetch(kind, site, term, pages=2):
    from . import listing, vstream
    function = 'showSeries' if kind == 'show' else 'showMovies'
    path = vstream.tmdb_url(function, siteUrl=site, term=term)
    entries, _hosters, _next = listing.fetch_pages(path, pages, widget=True)
    return [e for e in entries if e.get('kind') in ('movie', 'show')]


def entries(spec):
    """Titres d'une rangée « Pour toi » (sans ceux déjà vus ou commencés)."""
    from . import profiles, recommend
    kids = profiles.is_kids()
    profile = current_profile()
    seen = profile.get('seen') or set()
    if spec.get('p') == 'mix':
        groups = []
        movies = [w for w in profile['recent'] if w['kind'] == 'movie'][:3]
        shows = [w for w in profile['recent'] if w['kind'] == 'show'][:1]
        for work in movies + shows:
            try:
                groups.append(recommend.similar({'kind': work['kind'], 'tmdb': work['tmdb'],
                                                 'title': work['title']}, limit=20))
            except Exception:
                pass
        liked = plan(profile, kids=kids)
        for _text, _genres, row_spec in liked[1:3]:          # les deux genres préférés en renfort
            query = discover_query(row_spec, kids=kids)
            if query:
                groups.append(_fetch(*query, pages=1))
        found = interleave(groups, seen)
    else:
        query = discover_query(spec, kids=kids)
        found = drop_seen(_fetch(*query), seen) if query else []
    if kids:
        # Films : recherche limitée aux tous publics, ou suggestions déjà triées (recommend.similar).
        found = profiles.kid_filter(found, rated=True)
    return found
