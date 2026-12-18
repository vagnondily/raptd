# -*- coding: utf-8 -*-
"""Épisode suivant, saut d'intro (AniSkip pour les animes) et essais de sources dans l'ordre.

Sans dépendance à Kodi : testé par tests/test_nextup.py.
"""
import json

try:
    from urllib.parse import quote
    from urllib.request import Request, urlopen
except ImportError:  # pragma: no cover
    from urllib import quote
    from urllib2 import Request, urlopen

from . import textmatch

ANISKIP_URL = 'https://api.aniskip.com/v2/skip-times/%d/%d?types=op&types=ed&types=recap&episodeLength=%d'
JIKAN_URL = 'https://api.jikan.moe/v4/anime?q=%s&limit=8&sfw=true'
USER_AGENT = 'RaketaFlow/2.0 (Kodi)'

INTRO, OUTRO, RECAP = 'op', 'ed', 'recap'

# Bouton flottant « Passer l'intro » des commandes du lecteur (propriétés de la fenêtre Home).
INTRO_OFFER = 'raketa.intro.offer'     # '1' : bouton affiché (épisode, début de l'épisode)
INTRO_END = 'raketa.intro.end'         # fin (s) de l'intro connue en cours, sinon vide
INTRO_OFFER_UNTIL = 15 * 60            # au-delà, plus d'intro à passer
INTRO_SKIPPED = 'raketa.intro.skipped' # '1' : intro passée avec ce bouton (le bouton disparaît)
INTRO_SKIPPED_AT = 'raketa.intro.skipped_at'  # heure du dernier saut (un 2e appui rapide est ignoré)


# --- Épisode suivant -------------------------------------------------------------------

def next_episode(episodes, season, episode, seasons=()):
    """Épisode qui suit (saison, épisode) ou None.

    episodes : éléments de la saison en cours ({'season', 'episode', ...})
    seasons  : numéros des saisons de la série (pour passer à la saison suivante)
    Renvoie {'season', 'episode', 'item'} ; 'item' vaut None si c'est le 1er épisode
    d'une saison pas encore listée (on sait seulement qu'elle existe).
    """
    season, episode = int(season or 0), int(episode or 0)
    later = sorted((e for e in episodes if _int(e.get('season'), season) == season
                    and _int(e.get('episode'), 0) > episode), key=lambda e: _int(e.get('episode'), 0))
    if later:
        return {'season': season, 'episode': _int(later[0].get('episode'), 0), 'item': later[0]}
    following = sorted(s for s in (_int(s, 0) for s in seasons) if s > season)
    if following:
        return {'season': following[0], 'episode': 1, 'item': None}
    return None


def season_neighbours(episodes, season, episode):
    """(précédent, suivant) dans la liste d'une saison, pour la liste « Épisodes » du lecteur."""
    ordered = sorted(episodes, key=lambda e: _int(e.get('episode'), 0))
    numbers = [_int(e.get('episode'), 0) for e in ordered]
    if int(episode or 0) not in numbers:
        return None, None
    index = numbers.index(int(episode))
    return (ordered[index - 1] if index > 0 else None,
            ordered[index + 1] if index + 1 < len(ordered) else None)


def _int(value, default=None):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


# --- Saut d'intro --------------------------------------------------------------------

def parse_aniskip(payload):
    """Réponse AniSkip -> [{'type': 'op'|'ed'|'recap', 'start': s, 'end': s}]."""
    if isinstance(payload, (bytes, str)):
        payload = json.loads(payload)
    if not payload or not payload.get('found'):
        return []
    out = []
    for result in payload.get('results') or []:
        interval = result.get('interval') or {}
        kind = {'op': INTRO, 'mixed-op': INTRO, 'ed': OUTRO, 'mixed-ed': OUTRO, 'recap': RECAP}.get(
            result.get('skipType') or result.get('skip_type'))
        start, end = interval.get('startTime', interval.get('start_time')), \
            interval.get('endTime', interval.get('end_time'))
        if kind and start is not None and end is not None and float(end) > float(start):
            out.append({'type': kind, 'start': float(start), 'end': float(end)})
    out.sort(key=lambda seg: seg['start'])
    return out


def pick_mal_id(payload, title, season=1, year=None):
    """Meilleure fiche MyAnimeList (Jikan) pour le titre (et la saison) demandés."""
    if isinstance(payload, (bytes, str)):
        payload = json.loads(payload)
    best, best_score = None, 0.0
    wanted = title if not season or int(season) <= 1 else '%s %d' % (title, int(season))
    for entry in (payload or {}).get('data') or []:
        names = [entry.get('title'), entry.get('title_english'), entry.get('title_japanese')]
        names += [t.get('title') for t in entry.get('titles') or [] if isinstance(t, dict)]
        score = max([textmatch.title_similarity(wanted, n) for n in names if n] or [0.0])
        if season and int(season) > 1:
            # « Titre Season 2 », « Titre 2nd Season », « Titre II »
            flat = ' '.join(textmatch.fold(n) for n in names if n)
            marks = ('season %d' % int(season), '%d' % int(season), _ordinal(int(season)))
            score += 0.2 if any(m in flat for m in marks) else -0.2
        if year and entry.get('year') and abs(int(entry['year']) - int(year)) <= 1:
            score += 0.05
        if entry.get('type') in ('TV', 'ONA'):
            score += 0.05
        if score > best_score:
            best, best_score = entry.get('mal_id'), score
    return best if best_score >= 0.6 else None


def _ordinal(number):
    return {2: '2nd season', 3: '3rd season'}.get(number, '%dth season' % number)


def _get_json(url, timeout=6, opener=urlopen):
    response = opener(Request(url, headers={'User-Agent': USER_AGENT, 'Accept': 'application/json'}),
                      timeout=timeout)
    try:
        return json.loads(response.read(512 * 1024).decode('utf-8', 'replace'))
    finally:
        response.close()


def anime_segments(title, season, episode, length=0, year=None, mal_id=None, opener=urlopen):
    """Intro/générique/récap d'un épisode d'anime via Jikan + AniSkip. Renvoie (mal_id, segments)."""
    try:
        if not mal_id:
            mal_id = pick_mal_id(_get_json(JIKAN_URL % quote(title.encode('utf-8')), opener=opener),
                                 title, season, year)
        if not mal_id:
            return None, []
        payload = _get_json(ANISKIP_URL % (int(mal_id), int(episode), int(length or 0)), opener=opener)
        return mal_id, parse_aniskip(payload)
    except Exception:   # réseau indisponible, API changée : pas de saut automatique
        return mal_id, []


def learned_intro(history):
    """Fenêtre d'intro apprise des sauts manuels précédents sur la même série (médiane)."""
    marks = sorted(float(h['start']) for h in history or [] if h.get('start') is not None)
    if len(marks) < 1:
        return None
    middle = marks[len(marks) // 2]
    ends = sorted(float(h['end']) for h in history if h.get('end') is not None)
    length = (ends[len(ends) // 2] - middle) if ends else 85.0
    length = max(30.0, min(150.0, length))
    return {'type': INTRO, 'start': max(0.0, middle - 3), 'end': middle + length, 'learned': True}


def intro_offer(is_episode, position, segment, enabled=True, intro_over=False):
    """(offre, fin) pour le bouton « Passer l'intro » des commandes du lecteur.

    Épisodes de séries et d'animés seulement, pendant leurs 15 premières minutes : jamais pour un
    film ni la TV, et plus une fois l'intro passée (`intro_over`). `fin` est la fin de l'intro ou
    du récap connu en cours (AniSkip, ou appris des sauts précédents) : le bouton y saute
    directement ; sinon il avance de 85 s."""
    if not enabled or not is_episode or position >= INTRO_OFFER_UNTIL:
        return '', ''
    if segment and segment.get('type') != OUTRO:
        return '1', '%d' % int(segment['end'])
    if intro_over:
        return '', ''
    return '1', ''


def intro_is_over(segments, position):
    """L'intro connue de cet épisode (AniSkip ou apprise) est derrière nous."""
    return any(s.get('type') == INTRO and position >= s['end'] - 2 for s in segments or [])


def active_segment(segments, position, margin=1.0):
    """Segment à proposer à `position` (s), ou None."""
    for segment in segments or []:
        if segment['start'] - margin <= position < segment['end'] - 2:
            return segment
    return None


# --- Essais de sources ---------------------------------------------------------------

def try_in_order(candidates, attempt, max_tries=5, cancelled=lambda: False, on_try=lambda index, cand: None):
    """Essaie les sources une à une ; renvoie (source qui marche ou None, nombre d'essais).

    attempt(cand) -> True si la lecture a démarré. Une exception compte comme un échec
    (hébergeur qui plante, pas de média) : on passe simplement à la suivante.
    """
    tried = 0
    for cand in candidates[:max(1, max_tries)]:
        if cancelled():
            break
        on_try(tried, cand)
        tried += 1
        try:
            if attempt(cand):
                return cand, tried
        except Exception:
            continue
    return None, tried
