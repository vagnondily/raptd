# -*- coding: utf-8 -*-
"""Distribution d'un titre et filmographie d'une personne (TMDB, avec la clé de vStream).

Page d'un titre : une rangée « Distribution » (photo, nom, rôle). Un clic sur un acteur ouvre tous ses
films et ses séries, les plus connus d'abord ; un clic sur l'un d'eux ouvre sa page, comme partout.

Les réponses de TMDB sont lourdes (300 rôles pour un acteur connu) : on ne garde sur la box que ce qui
s'affiche."""
import re

from . import catalog, direct

CAST_MAX = 20                          # acteurs montrés sur la page d'un titre
DIRECTORS_MAX = 2                      # et réalisateurs, à la suite
FILMS_MAX = 150                        # titres d'une filmographie
LONG_PLOTS = 60                        # au-delà, résumés plus courts (la liste reste légère à lire)
CAST_AGE = 30 * 24 * 3600
PERSON_AGE = 7 * 24 * 3600
EMPTY_AGE = 24 * 3600                  # réponse vide (titre tout juste annoncé) : redemandée le lendemain
FEW = 5                                # série : moins de rôles que ça dans la dernière saison = on lit tout
FACE = 'w185'                          # photo de 185 px de large : affichée en 150 px

TALK, NEWS, REALITY = 10767, 10763, 10764
# « Lui-même », « Self - Guest »… : passage dans une émission, pas un rôle.
_SELF = re.compile(r'^\s*(self|himself|herself|themselves|lui[- ]m[eê]me|elle[- ]m[eê]me|soi[- ]m[eê]me)\b', re.I)
_VOICE = re.compile(r'\s*\((?:voice|voix)[^)]*\)', re.I)
_DIRECTOR = 'Director'


def _face(path):
    return direct.IMG + FACE + path if path else ''


def _role(text):
    """« Miles Morales / Spider-Man (voice) » -> « Miles Morales / Spider-Man »."""
    return re.sub(r'\s+', ' ', _VOICE.sub('', text or '')).strip()


def cast_of(data, limit=CAST_MAX):
    """[{'id', 'name', 'role', 'photo'}] d'une réponse « credits » (film) ou « aggregate_credits »
    (série). Un réalisateur a role = None et job = 'director'. Une personne n'y est qu'une fois."""
    data = data or {}
    out, seen = [], set()

    def add(person, **more):
        pid = str(person.get('id') or '')
        name = person.get('name') or ''
        if not pid.isdigit() or not name or pid in seen:
            return False
        seen.add(pid)
        out.append(dict(more, id=pid, name=name, photo=_face(person.get('profile_path'))))
        return True

    cast = [p for p in data.get('cast') or [] if isinstance(p, dict)]
    cast.sort(key=lambda p: p.get('order') if isinstance(p.get('order'), int) else 999)
    for person in cast:
        if len(out) >= limit:
            break
        role = person.get('character')
        if role is None:                                   # série : un rôle par personnage joué
            roles = [r for r in person.get('roles') or [] if isinstance(r, dict) and r.get('character')]
            roles.sort(key=lambda r: -(r.get('episode_count') or 0))
            role = roles[0]['character'] if roles else ''
        add(person, role=_role(role))
    directors = 0
    for person in data.get('crew') or []:
        if directors >= DIRECTORS_MAX:
            break
        if isinstance(person, dict) and person.get('job') == _DIRECTOR and add(person, role=None, job='director'):
            directors += 1
    return out


# Ordre d'une filmographie : ses rôles et ses réalisations, puis les épisodes où elle est invitée, puis
# les films et documentaires où elle joue son propre rôle. Les émissions ne servent que s'il n'y a
# presque rien d'autre (présentateur : sinon sa page était vide).
ROLE, GUEST, HIMSELF, SHOWS = range(4)
DOCUMENTARY = 99


def _count(credit):
    count = credit.get('episode_count')
    return count if isinstance(count, int) else 99


def _group(credit):
    genres, tv = set(credit.get('genre_ids') or ()), credit.get('media_type') == 'tv'
    himself = _SELF.match(credit.get('character') or '')
    if genres & {TALK, NEWS, REALITY} or (himself and tv and DOCUMENTARY not in genres):
        return SHOWS
    if himself:
        return HIMSELF
    return GUEST if tv and _count(credit) <= 2 else ROLE


def _known(credit):
    """Ce qui range les titres d'un groupe : le nombre de votes, baissé pour un petit rôle."""
    try:
        votes = float(credit.get('vote_count') or 0)
    except (TypeError, ValueError):
        votes = 0.0
    if credit.get('media_type') == 'tv':
        if 2 < _count(credit) <= 5:                        # mini-série, ou quelques épisodes d'une série
            votes = min(votes * 0.3, 500.0)                # célèbre : pas devant ses films
    elif isinstance(credit.get('order'), int) and credit['order'] >= 15:
        votes *= 0.3                                       # petit rôle
    return votes


def films_of(data, limit=FILMS_MAX):
    """Films et séries d'une personne (« combined_credits ») : ce qu'elle a joué ou réalisé, le plus
    connu d'abord (voir _group). Sans les titres adultes. Un titre n'y est qu'une fois."""
    data = data or {}
    best = {}
    credits = [c for c in data.get('cast') or [] if isinstance(c, dict)]
    credits += [c for c in data.get('crew') or [] if isinstance(c, dict) and c.get('job') == _DIRECTOR]
    for credit in credits:
        kind = credit.get('media_type')
        if kind not in ('movie', 'tv') or not credit.get('id') or credit.get('adult'):
            continue
        if not (credit.get('title') or credit.get('name')):
            continue
        key, rank = (kind, credit['id']), (-_group(credit), _known(credit))
        if key not in best or rank > (-_group(best[key]), _known(best[key])):
            best[key] = credit
    if sum(1 for c in best.values() if _group(c) != SHOWS) >= FEW:
        best = dict((key, c) for key, c in best.items() if _group(c) != SHOWS)
    # Sans affiche : à la fin (une grille ne commence pas par des cartes vides).
    ordered = sorted(best.values(), key=lambda c: (not c.get('poster_path'), _group(c), -_known(c),
                                                   -(float(c.get('popularity') or 0)), str(c.get('id'))))
    return ordered[:limit]


_KEEP = ('id', 'media_type', 'title', 'name', 'poster_path', 'backdrop_path', 'overview', 'vote_average',
         'release_date', 'first_air_date', 'genre_ids', 'origin_country', 'original_language')
_PLOT = 400                                # résumé affiché en haut de la grille : 3 lignes


def _slim(credit, plot=_PLOT):
    kept = dict((k, credit[k]) for k in _KEEP if credit.get(k) not in (None, ''))
    if len(kept.get('overview') or '') > plot:
        kept['overview'] = kept['overview'][:plot].rsplit(' ', 1)[0] + '…'
    return kept


def _is_anime(credit):
    return 16 in (credit.get('genre_ids') or ()) and (credit.get('original_language') == 'ja'
                                                       or 'JP' in (credit.get('origin_country') or ()))


def entries_of(credits, conf):
    """Éléments Raketa (mêmes adresses que les rangées TMDB : même page, mêmes règles de lecture)."""
    out = []
    for credit in credits or []:
        make = direct._movie_item if credit.get('media_type') == 'movie' else direct._show_item
        item = make(conf, credit)
        entry = catalog.convert(item, True, _is_anime(credit)) if item else None
        if entry:
            out.append(entry)
    return out


# --- Lecture (TMDB, gardée sur la box) -------------------------------------------------------------

def _kept(conf, key, max_age, url, parse):
    """Réponse TMDB réduite par parse, gardée max_age secondes. Périmée mais là : rendue quand même si
    TMDB ne répond pas. None : rien à montrer (pas de clé, pas de réseau, réponse illisible)."""
    old = age = None
    if conf.cache is not None:
        old, age = conf.cache.get_with_age(key)
        if old is not None and 0 <= age <= (max_age if old else EMPTY_AGE):
            return old
    answer = conf.get(url) if conf.api_key else None
    if not answer or not isinstance(answer[0], dict):
        return old
    found = parse(answer[0])
    if conf.cache is not None:
        conf.cache.put(key, found)
    return found


def _url(conf, path, extra=''):
    return '%s%s?language=%s&api_key=%s%s' % (direct.TMDB_API, path, conf.lang, conf.api_key, extra)


def cast(conf, kind, tmdb):
    """Distribution d'un film ou d'une série ([] : TMDB n'en a pas ; None : il n'a pas répondu)."""
    tmdb = str(tmdb or '')
    if conf is None or not tmdb.isdigit():
        return []
    kind = 'tv' if kind in ('show', 'tvshow', 'tv') else 'movie'
    found = _kept(conf, 'c1:%s:%s:%s' % (kind, tmdb, conf.lang), CAST_AGE,
                  _url(conf, '%s/%s/credits' % (kind, tmdb)), cast_of)
    if kind == 'tv' and found is not None and len(found) < FEW:
        # Série dont la dernière saison n'a presque pas de distribution : celle de toutes les saisons.
        # Pas demandée d'office : pour une longue série, la réponse pèse plus d'un mégaoctet.
        found = _kept(conf, 'c2:%s:%s' % (tmdb, conf.lang), CAST_AGE,
                      _url(conf, 'tv/%s/aggregate_credits' % tmdb), cast_of) or found
    return found


def person(conf, pid):
    """{'name', 'photo', 'films': [...]} d'une personne, ou None (réseau)."""
    pid = str(pid or '')
    if conf is None or not pid.isdigit():
        return None

    def parse(data):
        return {'name': data.get('name') or '', 'photo': _face(data.get('profile_path')),
                'films': [_slim(c, _PLOT if n < LONG_PLOTS else 160)
                          for n, c in enumerate(films_of(data.get('combined_credits')))]}
    return _kept(conf, 'p1:%s:%s' % (pid, conf.lang), PERSON_AGE,
                 _url(conf, 'person/%s' % pid, '&append_to_response=combined_credits'), parse)
