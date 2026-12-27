# -*- coding: utf-8 -*-
"""« Nouveaux épisodes » : une rangée de l'accueil et une pastille quand un épisode d'une série suivie sort.

Séries suivies : celles que le profil a commencées (« Mes séries en cours »). Deux parties séparées :

  les faits      ce que TMDB dit d'une série (dernier épisode sorti, prochain, liste de la saison),
                 lus au repos par le service, une série à la fois, gardés sur la box et partagés entre
                 les profils ;
  la décision    ce qu'on montre à ce profil (pastille, carte), recalculée sans réseau à chaque fois
                 que quelque chose change : un épisode vu, un nouveau jour, un autre profil.

Un épisode n'est annoncé que le LENDEMAIN de sa date TMDB : le jour même, un clic ne trouverait
souvent aucun lien. Les dates sont gardées, jamais les textes (« Sorti hier » serait faux demain)."""
import datetime
import time

from .torrents import parse_day

WINDOW = 14                 # jours : au-delà, un épisode n'est plus « nouveau »
NEAR = 3                    # retard d'au plus 3 épisodes : la carte reste, même après 15 jours d'absence
CARDS = 20                  # cartes de la rangée
SHOWS = 30                  # séries suivies regardées
CREDITS = 0.85              # quitté pendant le générique : cet épisode est vu
FORGOTTEN = 183 * 24 * 3600     # pas lancée depuis 6 mois : seule la suite d'une série finie est annoncée
FOLLOWED = 3 * 365 * 24 * 3600  # et plus rien après 3 ans
HOUR, DAY = 3600, 24 * 3600
RETRY = (30 * 60, 6 * HOUR, DAY)            # TMDB ne répond pas pour cette série : essai suivant
PLOT = 300


# --- Décision (sans réseau) --------------------------------------------------------------------------

def _number(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return -1


def _key(item):
    """(saison, épisode) d'un épisode normal, sinon None (spéciaux : saison 0)."""
    if not item:
        return None
    key = (_number(item.get('s')), _number(item.get('e')))
    return key if key[0] > 0 and key[1] > 0 else None


def _over(entry):
    """Épisode vu en entier, ou quitté pendant le générique de fin."""
    if entry.get('seen') or entry.get('watched'):
        return True
    total = entry.get('total') or 0
    return bool(total and (entry.get('position') or 0) / float(total) >= CREDITS)


def progress(entries, tmdb):
    """Où en est le profil dans une série, d'après la reprise, ou None s'il ne l'a jamais commencée.

    seen : {épisode vu en entier: quand} ; started : épisodes commencés ; last : dernier lancement ;
    on_shelf : pas retirée de « Mes séries en cours »."""
    mine = [e for e in entries or () if isinstance(e, dict) and e.get('kind') == 'episode'
            and str(e.get('tmdb') or '') == str(tmdb)]
    if not mine:
        return None
    regular = []
    for entry in mine:
        key = _key({'s': entry.get('season'), 'e': entry.get('episode')})
        if key:
            regular.append((key, entry))
    return {'seen': dict((key, e.get('updated') or 0) for key, e in regular if _over(e)), 'any': bool(regular),
            'started': set(key for key, e in regular if e.get('position')),
            'last': max(e.get('updated') or 0 for e in mine),
            'on_shelf': max(e.get('updated') or 0 for e in mine) > max(e.get('shelf_off') or 0 for e in mine)}


def reached(prog, facts):
    """(épisode le plus loin vu en entier ou None, numéros changés ?).

    Le plus loin, et pas le dernier lancé : revoir le premier épisode ne fait pas reculer. Numéros
    changés : TMDB a fondu, coupé ou renuméroté des saisons (animés) et le dernier épisode vu n'existe
    plus sous son numéro ; rien ne se compare, jusqu'au prochain épisode vu sous les nouveaux."""
    seen, gone = prog['seen'], _renumbered(facts or {})
    known, lost = [key for key in seen if not gone(key)], [key for key in seen if gone(key)]
    moved = bool(lost) and max(seen[k] for k in lost) > max([seen[k] for k in known] or [0])
    return (max(known) if known else None), moved


def _renumbered(facts):
    """Fonction : cet épisode vu n'existe plus chez TMDB sous ce numéro. Seulement si on en est sûr :
    saison disparue, trou dans une saison lue, ou numéro plus loin que tout ce que TMDB connaît."""
    seasons = facts.get('seasons') or []
    listed_ = set(filter(None, (_key(i) for i in facts.get('episodes') or [])))
    last, coming = _key(facts.get('last')), _key(facts.get('next'))
    sheet, upto = set(filter(None, (last, coming))), tuple(facts.get('upto') or ())
    if last and last not in listed_ and last <= upto and last[0] in set(key[0] for key in listed_):
        listed_ = set()            # liste gardée avec les anciens numéros : la fiche seule compte
    read = set(key[0] for key in listed_)
    known = listed_ | sheet

    def gone(key):
        if seasons and key[0] not in seasons:
            return True
        if key in known or not known:
            return False
        if key[0] in read and key <= upto:
            return True
        return (key[0] in read or bool(last) and key[0] == last[0]) and key > max(known)
    return gone


def timeline(facts):
    """{(saison, épisode): jour de sortie}. Un épisode annoncé sans date n'y est pas : il n'est pas sorti.

    La fiche de la série (dernier et prochain épisode) est relue chaque jour, la liste d'une saison
    beaucoup moins : pour ce qui suit le dernier épisode sorti, seule la fiche compte. Sinon un épisode
    repoussé d'un mois était annoncé « sorti » à sa première date."""
    facts = facts or {}
    last, coming = facts.get('last'), facts.get('next')
    limit, after = _key(last), _key(coming)
    coming_day = parse_day(coming.get('air')) if after else None
    line = {}
    for item in facts.get('episodes') or []:
        key, day = _key(item), parse_day((item or {}).get('air'))
        if not key or not day:
            continue
        known = key <= limit if limit else (not after or key < after)
        if known or (after and key > after and day == coming_day):          # (plusieurs le même jour)
            line[key] = day
    for item in (last, coming):
        key, day = _key(item), parse_day((item or {}).get('air'))
        if key and day:
            line[key] = day
    return line


def decide(facts, prog, today, continuing=(), dismissed=None):
    """{'fresh': pastille ?, 'card': None ou {'season', 'episode', 'air', 'count', 'latest'}}.

    La carte est le premier épisode pas encore vu, s'il est sorti depuis peu ou si le retard est petit.
    Loin derrière (saisons à rattraper) : la pastille seule. Série laissée depuis plus de 6 mois :
    seulement si on était à jour (la saison suivante arrive), jamais pour une série abandonnée en route.
    Un épisode retiré de la rangée compte toujours dans le retard : il n'a pas été vu.
    continuing : épisodes déjà dans « Continuer à regarder » ; dismissed : retiré de la rangée jusqu'à
    cet épisode compris."""
    out = {'fresh': False, 'card': None}
    if not facts or not prog or not prog['any'] or not prog['on_shelf']:
        return out
    line = timeline(facts)
    released = sorted(key for key, day in line.items() if (today - day).days >= 1)
    if not released:
        return out
    latest, seasons = released[-1], facts.get('seasons') or []
    if (today - line[latest]).days > WINDOW:
        return out
    if dismissed:
        dismissed = tuple(dismissed)
        if seasons and dismissed[0] not in seasons:
            dismissed = None                                # (saison fondue dans une autre)
        elif latest <= dismissed:
            return out
    far, moved = reached(prog, facts)
    launched = datetime.date.fromtimestamp(prog['last'])
    left = (today - launched).days * DAY > FORGOTTEN
    fresh = latest not in prog['started'] and latest not in prog['seen']
    if moved:
        seen_on = datetime.date.fromtimestamp(max(prog['seen'].values()))
        out['fresh'] = fresh and not left and line[latest] > seen_on
        return out
    if far and latest <= far:
        return out
    if not far or not facts.get('from') or _number(facts['from']) > far[0]:
        out['fresh'] = fresh and not left                   # rien vu en entier, ou saison pas encore lue
        return out
    behind = [key for key in released if key > far]
    first = behind[0]
    if left and (line[first] < launched or first[0] != latest[0]):
        return out                                          # la suite existait déjà, ou une saison entière manquée
    out['fresh'] = fresh
    if any(key >= first for key in continuing):
        return out                                          # déjà juste au-dessus (ou plus loin)
    if (today - line[first]).days <= WINDOW or len(behind) <= NEAR:
        shown = [key for key in behind if not dismissed or key > dismissed]
        out['card'] = {'season': shown[0][0], 'episode': shown[0][1], 'air': line[shown[0]].isoformat(),
                       'count': len(shown), 'latest': list(latest)}
    return out


def newest(facts, today):
    """Dernier épisode sorti d'après la fiche (« prochain » compris, une fois sa date passée), ou None."""
    known = [i for i in ((facts or {}).get('last'), (facts or {}).get('next')) if _key(i)
             and parse_day(i.get('air')) and (today - parse_day(i['air'])).days >= 0]
    return max(known, key=_key) if known else None


def listed(facts, item):
    """La liste des saisons gardée va jusqu'à cet épisode, avec sa date."""
    return _key(item) in set(_key(i) for i in (facts or {}).get('episodes') or [] if parse_day(i.get('air')))


def seasons_to_read(facts, prog, today):
    """Saisons à lire pour choisir la carte : celle du dernier épisode vu, et la suivante. [] s'il n'y a
    rien de neuf, si la liste a déjà été lue depuis la sortie du dernier épisode, ou si le retard est
    trop grand. Donc une lecture par nouvel épisode : dates, titres et images y sont à jour."""
    if not facts or not prog or not prog['on_shelf']:
        return []
    far, moved = reached(prog, facts)
    last = newest(facts, today)
    if not far or moved or not last or _key(last) <= far or (today - parse_day(last['air'])).days > WINDOW:
        return []
    if tuple(facts.get('upto') or ()) == _key(last) and _number(facts.get('from') or 10 ** 6) <= far[0]:
        return []
    wanted = [s for s in facts.get('seasons') or [] if far[0] <= s <= _key(last)[0]]
    return wanted if len(wanted) <= 2 else []


def texts(facts, key):
    """Titre, résumé et image d'un épisode : la fiche du jour d'abord, puis la liste de la saison (lue
    à la sortie de l'épisode d'avant, elle dit souvent « Épisode 6 », sans image)."""
    out = {'name': '', 'plot': '', 'still': ''}
    for item in [(facts or {}).get('last'), (facts or {}).get('next')] + list((facts or {}).get('episodes') or []):
        if _key(item) == key:
            for part in out:
                out[part] = out[part] or item.get(part) or ''
    return out


def next_check(facts, today, now):
    """Heure (secondes) de la prochaine lecture de la fiche TMDB d'une série."""
    last, coming = parse_day((facts.get('last') or {}).get('air')), parse_day((facts.get('next') or {}).get('air'))
    since = (today - last).days if last else None
    if facts.get('status') in ('Ended', 'Canceled') and not coming and (since is None or since > WINDOW):
        return now + 7 * DAY
    if coming and coming > today:
        # Date connue : rien ne change avant (au plus un jour, une date peut être avancée).
        return now + min(DAY, max(6 * HOUR, (coming - today).days * DAY))
    return now + (6 * HOUR if since is None or since <= 60 else DAY)


def is_due(facts, now):
    """La fiche est à relire (jamais lue, ou heure passée ; une heure absurde ne bloque rien)."""
    due = (facts or {}).get('due') or 0
    return due <= now or due > now + 8 * DAY


def pick_today(box_day, saved=None, server=None):
    """Aujourd'hui, même sur une box mal réglée : au démarrage, certaines sont en 1970 ou en 2015 tant
    qu'elles n'ont pas reçu l'heure du réseau. saved : dernière date donnée par TMDB."""
    if server and abs((server - box_day).days) > 1:
        return server
    return max(box_day, saved) if saved else box_day


def server_day(headers):
    """Date de l'en-tête « Date » d'une réponse HTTP, ou None (sans strptime, voir torrents.parse_day)."""
    from email.utils import parsedate
    found = parsedate((headers or {}).get('date') or '')
    try:
        return datetime.date(*found[:3]) if found else None
    except ValueError:
        return None


# --- Faits lus chez TMDB -------------------------------------------------------------------------------

def _light(item):
    """Épisode de la fiche d'une série, réduit à ce qui sert."""
    if not isinstance(item, dict):
        return None
    out = {'s': item.get('season_number'), 'e': item.get('episode_number'), 'air': item.get('air_date') or '',
           'name': item.get('name') or '', 'still': item.get('still_path') or '',
           'plot': (item.get('overview') or '')[:PLOT]}
    return out if _key(out) else None


def facts_of(data, tmdb, genres):
    """Faits d'une série depuis « tv/{id} », ou None si la réponse n'est pas celle de cette série."""
    if not isinstance(data, dict) or str(data.get('id') or '') != str(tmdb):
        return None
    ids = [g.get('id') for g in data.get('genres') or [] if isinstance(g, dict)]
    return {'last': _light(data.get('last_episode_to_air')), 'next': _light(data.get('next_episode_to_air')),
            'status': data.get('status') or '', 'genres': [genres[g] for g in ids if g in genres],
            'poster': data.get('poster_path') or '', 'fanart': data.get('backdrop_path') or '',
            'seasons': sorted(set(_number(s.get('season_number')) for s in data.get('seasons') or []
                                  if isinstance(s, dict) and _number(s.get('season_number')) > 0
                                  and s.get('episode_count') != 0))}


def with_seasons(facts, first, items):
    """Faits complétés par les épisodes de leurs saisons (à partir de la saison first)."""
    episodes = []
    for item in items:
        art = item.get('art') or {}
        still = art.get('landscape') or ''
        entry = {'s': item.get('season'), 'e': item.get('episode'), 'air': (item.get('aired') or '')[:10],
                 'name': item.get('name') or '', 'still': still if still.startswith('http') else '',
                 'plot': (item.get('plot') or '')[:PLOT]}
        if _key(entry):
            episodes.append(entry)
    return dict(facts, episodes=episodes, **{'from': first})


# --- Côté Kodi --------------------------------------------------------------------------------------------

PENDING = 'raketa.newep.pending'       # rangée à remettre à jour quand la télécommande en sera sortie
IDLE_SHOW = 300                        # personne depuis 5 min : on peut la remettre à jour sans attendre
QUERY = 'n1:%s:%s'


def _facts_cache():
    import os
    from . import kodi, store
    return store.Cache(os.path.dirname(kodi.profile_path('meta', 'index')))


def _shared():
    from . import kodi, store
    return store.JsonDict(kodi.profile_path('newep_day.json'))


def _state(path=None):
    """Ce que ce profil a sur son écran : {'cards', 'fresh', 'dismissed'} (fichier du profil)."""
    from . import kodi, store
    return store.JsonDict(path or kodi.user_path('newep.json'))


def today():
    """Aujourd'hui. ahead : box réglée des jours trop loin (vu à la dernière réponse de TMDB) ; sans cela,
    les épisodes étaient annoncés avant leur sortie, et leurs séries relues sans arrêt."""
    shared, day = _shared(), datetime.date.today()
    ahead = _number(shared.get('ahead') or 0)
    if ahead > 0:
        day -= datetime.timedelta(ahead)
    return pick_today(day, parse_day(shared.get('day')))


def last_day():
    """Dernière date donnée par TMDB, ou None."""
    return parse_day(_shared().get('day'))


def _note_day(headers):
    """Retient la date donnée par TMDB. Jamais celle de la box : c'est elle qu'on vérifie."""
    server = server_day(headers)
    if server:
        shared, ahead = _shared(), (datetime.date.today() - server).days
        for name, value in (('day', server.isoformat()), ('ahead', ahead if ahead > 1 else 0)):
            if (shared.get(name) or 0) != value:
                shared.set(name, value)
    return server


def fresh_shows():
    """Séries à marquer d'une pastille (lu une fois par rangée affichée : un seul petit fichier)."""
    try:
        return set(str(t) for t in _state().get('fresh') or [])
    except Exception:
        return set()


def _continuing(resume):
    """{tmdb: {(saison, épisode)}} des épisodes déjà dans « Continuer à regarder »."""
    out = {}
    for entry in resume.in_progress():
        key = _key({'s': entry.get('season'), 'e': entry.get('episode')})
        if entry.get('kind') == 'episode' and key:
            out.setdefault(str(entry.get('tmdb') or ''), set()).add(key)
    return out


def _lang():
    """Langue des fiches (réglage de vStream) : la même que direct.kodi_config, sans lire tout vStream."""
    try:
        import xbmcaddon
        from . import vstream
        return xbmcaddon.Addon(vstream.ADDON_ID).getSetting('tmdb_lang') or 'fr-FR'
    except Exception:
        return 'fr-FR'


def update(day=None):
    """Recalcule la rangée et les pastilles du profil (sans réseau). True si quelque chose a changé."""
    from . import kodi, profiles, store
    pid, state = profiles.active_id(), _state()
    resume = store.ResumeStore(kodi.user_path('resume.json'))
    day = day or today()
    saved = state.all()
    dismissed, everything = saved.get('dismissed') or {}, list(resume.all().values())
    kids, cache, lang = profiles.is_kids(), _facts_cache(), _lang()
    continuing = _continuing(resume)
    cards, fresh = [], []
    for rank, show in enumerate(resume.shows(limit=SHOWS)):
        tmdb = str(show['tmdb'])
        facts = cache.get_with_age(QUERY % (tmdb, lang))[0]
        if not facts:
            continue
        if kids and not profiles.kid_friendly({'kind': 'show', 'genre': facts.get('genres')}):
            continue
        found = decide(facts, progress(everything, tmdb), day, continuing.get(tmdb) or (), dismissed.get(tmdb))
        if found['fresh']:
            fresh.append(tmdb)
        if found['card']:
            card = dict(found['card'], tmdb=tmdb, show=show['show'], anime=bool(show.get('anime')),
                        genre=facts.get('genres') or [], rank=rank)
            card.update(texts(facts, (card['season'], card['episode'])), poster=facts.get('poster') or '',
                        fanart=facts.get('fanart') or '')
            cards.append(card)
    # Sorties les plus récentes d'abord, puis les séries regardées en dernier.
    cards.sort(key=lambda c: c['rank'])
    cards.sort(key=lambda c: c['air'], reverse=True)
    cards = cards[:CARDS]
    if profiles.active_id() != pid:
        return False                                   # profil changé pendant le calcul : le sien suivra
    if saved.get('cards', []) == cards and saved.get('fresh', []) == fresh:
        return False
    try:
        state.merge({'cards': cards, 'fresh': fresh}, new_keys=('cards', 'fresh'))
    except (IOError, OSError) as error:        # box pleine : les cartes déjà gardées s'affichent quand même
        kodi.log('Nouveaux épisodes : %s' % error)
        return False
    return True


def dismiss(tmdb, season, episode, all_out=False):
    """Plus de carte ni de pastille pour cette série jusqu'à un épisode plus récent que celui-ci.
    all_out (retirée de « Continuer à regarder ») : et que tous ceux déjà sortis ; sinon l'épisode
    d'après prenait aussitôt sa place dans « Nouveaux épisodes »."""
    tmdb, key = str(tmdb or ''), _key({'s': season, 'e': episode})
    if not tmdb.isdigit() or not key:
        return False
    if all_out:
        day, facts = today(), _facts_cache().get_with_age(QUERY % (tmdb, _lang()))[0]
        key = max([key] + [k for k, out in timeline(facts).items() if (day - out).days >= 0])
    state = _state()
    dismissed = state.get('dismissed') or {}
    if tuple(dismissed.get(tmdb) or (0, 0)) < key:
        dismissed[tmdb] = list(key)
        state.set('dismissed', dismissed)
    return True


def cards(day=None):
    """[(carte, jours depuis la sortie)] à afficher (profil Enfants : filtrées encore une fois)."""
    from . import profiles
    day, kids, out = day or today(), profiles.is_kids(), []
    for card in _state().get('cards') or []:
        air = parse_day(card.get('air'))
        if air and (not kids or profiles.kid_friendly({'kind': 'show', 'genre': card.get('genre')})):
            out.append((card, (day - air).days))
    return out


def _safe_to_show():
    """La rangée peut apparaître ou changer sans déplacer celle où se trouve la télécommande : pas dans
    une rangée de l'accueil, ou dans la première (elle est au-dessus), ou personne depuis 5 min."""
    import xbmc
    from . import kodi
    return (not kodi.browsing_rows() or kodi.HOME.getProperty('raketa.section') not in ('', 'home')
            or xbmc.getCondVisibility('Control.HasFocus(5011)') or xbmc.getGlobalIdleTime() >= IDLE_SHOW)


def show(force=False):
    """Pose la rangée sur l'accueil (titre et adresse). L'adresse change seulement si la rangée change :
    cartes, titre ou image arrivés depuis, jour (« Sorti hier »), profil. False : reportée, la télécommande est dans une rangée."""
    import zlib
    from . import catalog, kodi, profiles
    if not force and not _safe_to_show():
        kodi.HOME.setProperty(PENDING, '1')
        return False
    kodi.HOME.clearProperty(PENDING)
    found = cards()
    label = path = ''
    if found:
        label = kodi.T(33489)
        sign = [profiles.active_id()] + [(c['tmdb'], c['season'], c['episode'], c['count'], c.get('name') or '',
                                          c.get('still') or '', days) for c, days in found]
        path = catalog.plugin_url(a='newep', w=1, v='%x' % (zlib.crc32(repr(sign).encode('utf-8')) & 0xffffffff))
    for part, value in (('label', label), ('path', path)):
        if kodi.HOME.getProperty('raketa.newep.' + part) != value:
            kodi.HOME.setProperty('raketa.newep.' + part, value)
    return True


def publish(force=True):
    """Recalcul et affichage, sans réseau (démarrage, fin d'épisode, retrait, profil, langue)."""
    update()
    return show(force)


def flush():
    """Service : rangée reportée, ou nouveau jour (« Sorti hier » n'est plus vrai, une carte expire, un
    épisode prévu est sorti)."""
    from . import kodi, marks
    now = time.time()
    if not 0 <= now - _LAST.get('at', 0) < 60:         # (appelée chaque seconde : le jour, une fois par minute)
        _LAST['at'], day = now, today().isoformat()
        if _LAST.get('day') and _LAST['day'] != day:
            update()
            kodi.HOME.setProperty(PENDING, '1')
        _LAST['day'] = day
    if not kodi.HOME.getProperty(PENDING) or not show():
        return False
    if not kodi.browsing_rows():
        marks.publish_revision()                       # pastilles des autres rangées
    else:
        kodi.HOME.setProperty(MARKS_PENDING, '1')
    return True


MARKS_PENDING = 'raketa.newep.marks'
_LAST = {}


def flush_marks():
    """Service : pastilles des autres rangées, une fois la télécommande sortie des rangées."""
    from . import kodi, marks
    if kodi.HOME.getProperty(MARKS_PENDING) and not kodi.browsing_rows():
        kodi.HOME.clearProperty(MARKS_PENDING)
        marks.publish_revision()


def _read_show(conf, cache, show_entry, prog, day, now, offline):
    """Relit une série chez TMDB (1 à 3 petites requêtes). False : pas de réponse."""
    from . import direct, episodes, listing
    tmdb, title = str(show_entry['tmdb']), show_entry['show']
    key = QUERY % (tmdb, conf.lang)
    old = cache.get_with_age(key)[0] or {}
    answer = conf.get('%stv/%s?language=%s&api_key=%s' % (direct.TMDB_API, tmdb, conf.lang, conf.api_key))
    found = facts_of(answer[0], tmdb, direct.GENRES) if answer else None
    if found is None and offline():
        return False                                   # pas d'internet : TMDB n'y est pour rien
    if found is None:
        fails = min(int(old.get('fails') or 0) + 1, len(RETRY))
        cache.put(key, dict(old, fails=fails, due=int(now + RETRY[fails - 1])))
        return True
    server = _note_day(answer[1])
    day = pick_today(day, parse_day(_shared().get('day')), server)
    found.update(fails=0, episodes=old.get('episodes') or [], upto=old.get('upto'), **{'from': old.get('from')})
    for part, make in (('poster', conf.poster), ('fanart', conf.fanart)):
        found[part] = make(found[part]) if found[part] else ''
    for part in ('last', 'next'):
        if found[part] and found[part]['still']:
            found[part]['still'] = direct.IMG + 'w300' + found[part]['still']
    due = next_check(found, day, now)
    if now - (show_entry.get('updated') or 0) > FORGOTTEN:
        due = max(due, now + 3 * DAY)                  # laissée depuis longtemps : on attend une saison
    seasons = seasons_to_read(found, prog, day)
    if seasons:
        items, anime = [], bool(show_entry.get('anime'))
        for season in seasons:
            # (force : la copie gardée peut dater de 7 jours, l'épisode du jour n'y serait pas)
            entries, _, _ = listing.fetch(episodes.season_path(tmdb, title, season), True, anime,
                                          force=True, direct_only=True)
            for entry in entries:
                if entry.get('kind') == 'episode':
                    items.append(dict(entry, name=episodes.episode_name(entry)))
        last, got = newest(found, day), set(_number(i.get('season')) for i in items)
        fuller = dict(with_seasons(found, seasons[0], items), upto=list(_key(last)))
        short = min(int(old.get('short') or 0) + 1, len(RETRY))
        if listed(fuller, last) and got.issuperset(seasons):
            found = fuller
        else:                                          # liste pas à jour, ou pas toute reçue : bientôt relue
            if seasons[0] in got and short == len(RETRY):
                found = fuller                         # TMDB n'y mettra pas le dernier : on fait avec
            found['short'], due = short, now + RETRY[short - 1]
    found['due'] = int(due)
    cache.put(key, found)
    return True


def refresh(stop, now=None):
    """Service, au repos : relit les séries à leur heure, l'une après l'autre. Interrompue (une vidéo
    démarre, on touche la télécommande), elle reprend où elle en était. Renvoie dans combien de
    secondes revenir. stop() est vérifié avant chaque série."""
    import xbmc
    from . import direct, kodi, player, profiles, stall
    conf = direct.kodi_config()
    if conf is None or not conf.api_key:
        return HOUR
    now = time.time() if now is None else now
    pid = profiles.active_id()
    resume = player.resume_store()
    entries = list(resume.all().values())
    cache, day = _facts_cache(), today()
    shows = [s for s in resume.shows(limit=SHOWS) if now - (s.get('updated') or 0) < FOLLOWED]

    def wanted(entry):
        """Fiche à relire, ou saison jamais lue (on vient de finir l'épisode d'avant, autre profil)."""
        facts = cache.get_with_age(QUERY % (entry['tmdb'], conf.lang))[0]
        return is_due(facts, now) or (not facts.get('short') and not facts.get('fails') and bool(
            seasons_to_read(facts, progress(entries, entry['tmdb']), day)))

    done, cut, offline = 0, False, False
    for entry in shows:
        tmdb = str(entry['tmdb'])
        if not wanted(entry):
            continue
        if stop() or profiles.active_id() != pid:
            cut = True
            break
        try:
            answered = _read_show(conf, cache, entry, progress(entries, tmdb), day, now,
                                  lambda: not stall.online(should_stop=stop))
        except Exception as error:                     # réponse bizarre : cette série attend, pas les autres
            kodi.log('Nouveaux épisodes, série %s : %s' % (tmdb, type(error).__name__), xbmc.LOGWARNING)
            key = QUERY % (tmdb, conf.lang)
            cache.put(key, dict(cache.get_with_age(key)[0] or {}, fails=1, due=int(now + DAY)))
            answered = True
        if not answered:
            offline = True                             # inutile d'essayer les autres
            break
        done += 1
        if done == 8 and profiles.active_id() == pid and update():
            kodi.HOME.setProperty(PENDING, '1')        # les séries regardées en dernier d'abord
    if done and profiles.active_id() == pid and update():
        kodi.HOME.setProperty(PENDING, '1')
        kodi.log('Nouveaux épisodes : %d carte(s), %d série(s) marquée(s)'
                 % (len(_state().get('cards') or []), len(fresh_shows())))
    return 0 if cut else 15 * 60 if offline else 10 * 60
