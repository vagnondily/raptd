# -*- coding: utf-8 -*-
"""Recherche des sources d'une œuvre en parcourant les dossiers vStream.

Le parcours ne dépend pas de Kodi : il reçoit une fonction `lister(adresse)` qui renvoie
les éléments d'un dossier sous forme de dicts {'label', 'path', 'folder'}.
"""
import re
import threading
import time
from urllib.parse import parse_qsl, urlsplit

from . import linkpref, sources, textmatch, vstream

MIN_SIMILARITY = 0.6
MAX_RESULTS = 6          # résultats de recherche explorés
MAX_DEPTH = 4            # dossiers imbriqués sous un résultat
MAX_LISTINGS = 14        # dossiers ouverts par résultat
ENOUGH_GOOD = 4          # on s'arrête quand on a assez de bonnes sources
SOFT_BUDGET = 12         # s : passé ce délai, une bonne source suffit pour lancer la lecture
HARD_BUDGET = 35         # s : passé ce délai, n'importe quelle source suffit
FOREIGN_WAIT = 8         # s de plus pour trouver le son français quand il est voulu en premier
DUB_WAIT = 10            # s au plus pour la recherche en plus de la version française d'un animé
NEAR_WAIT = 10           # s laissées au site de l'épisode précédent avant de lancer avec un autre
QUICK_BUDGET = 3         # s : une source idéale (1re langue, bonne qualité, hébergeur fiable) suffit


_SUBTITLE = re.compile(r'\s*:\s*|\s+[-\u2013]\s+')      # « Titre : sous-titre », « Titre - sous-titre »


class Work(object):
    """L'œuvre à lire : un film ou un épisode."""

    def __init__(self, kind, title, year=None, season=None, episode=None, tmdb=None, cat=None, anime=False):
        self.kind = kind                    # 'movie' ou 'episode'
        self.title = title
        self.year = int(year) if str(year or '').isdigit() else None
        # (0 compte : saison des épisodes spéciaux)
        self.season = int(season) if str('' if season is None else season).isdigit() else None
        self.episode = int(episode) if str('' if episode is None else episode).isdigit() else None
        self.tmdb = tmdb
        self.cat = cat
        self.anime = bool(anime)

    @property
    def is_episode(self):
        return self.kind == 'episode'

    def search_cats(self):
        if self.cat:
            return [self.cat]
        if self.is_episode:
            # Animé connu comme tel : ses sites d'abord (une série au même titre passait avant lui).
            return [vstream.CAT_ANIMES, vstream.CAT_SERIES] if self.anime else [vstream.CAT_SERIES, vstream.CAT_ANIMES]
        return [vstream.CAT_MOVIES, vstream.CAT_ANIMES] if self.anime else [vstream.CAT_MOVIES]

    def searches(self):
        """(titre, catégorie) à demander, dans l'ordre, tant qu'aucun lien n'est trouvé : le titre
        complet, puis sans son sous-titre (« Rogue One : A Star Wars Story » → « Rogue One »), car vStream
        écarte lui-même les résultats qui n'ont pas presque tous les mots demandés. (« The Walking Dead »
        trouvé pour « The Walking Dead : Daryl Dixon » est refusé ensuite : voir pick_results.)"""
        titles = [self.title]
        short = _SUBTITLE.split(self.title or '')[0].strip()
        if short != self.title and len(re.sub(r'[^A-Za-z]', '', textmatch.fold(short))) >= 4:
            titles.append(short)
        return [(title, cat) for title in titles for cat in self.search_cats()]


def _site_numbers(params):
    """(saison, épisode) écrits dans l'adresse du site (« …&season=2&episode=3 », Coflix), ou None."""
    query = dict(parse_qsl(urlsplit(str(params.get('siteUrl') or '')).query))
    season, episode = str(query.get('season', '')), str(query.get('episode', ''))
    return (int(season), int(episode)) if season.isdigit() and episode.isdigit() else None


def _season_episode(item):
    params = item.get('params') or {}
    exact = _site_numbers(params)
    if exact:
        return exact              # épisode appelé par son nom (« Pilote »), ou saison 1 imposée par vStream
    season, episode = textmatch.season_episode(item.get('label', ''))
    if season is None and str(params.get('sSeason', '')).isdigit():
        season = int(params['sSeason'])
    if episode is None and str(params.get('sEpisode', '')).isdigit():
        episode = int(params['sEpisode'])
    return season, episode


# Sous-titres qui ne désignent pas une autre œuvre : les sites les laissent souvent de côté.
_EMPTY = re.compile(r'^(?:la serie|the series|premiere partie|premier volet|partie (?:1|un)|part (?:1|one)|'
                    r'a star wars story|une saga .+|un chapitre .+|une histoire .+|l histoire .+)$')


def _empty_subtitle(title):
    return bool(_EMPTY.match(textmatch.fold(_SUBTITLE.split(title or '')[-1]).strip()))


def _only_the_short_title(work, label):
    """Le site n'a écrit que le début du titre (« Avatar » pour « Avatar : De feu et de cendres », « NCIS »
    pour « NCIS : Los Angeles ») : c'est souvent une autre œuvre."""
    parts = _SUBTITLE.split(work.title or '')
    if len(parts) < 2 or _empty_subtitle(work.title):
        return False
    theirs = set(textmatch.title_words(label))
    # Film : seule la fin compte (« Mission : Impossible » n'est pas « Mission : Impossible - Fallout »).
    for part in parts[1:] if work.is_episode else parts[-1:]:
        words = set(textmatch.title_words(part)) - set(textmatch.title_words(parts[0]))
        if not words or 2 * len(words & theirs) >= len(words):
            return False
    # Film numéroté (« Rocky III : L'Œil du tigre » / « Rocky 3 ») : le numéro suffit.
    return work.is_episode or not (textmatch.title_numbers(work.title)
                                   and textmatch.title_numbers(work.title) == textmatch.title_numbers(label))


def pick_results(work, items, prefs=None, near=None):
    """Garde les résultats de recherche qui ressemblent à l'œuvre, du plus sûr au moins sûr. À titre
    égal, ceux de la langue voulue d'abord : leurs sites sont fouillés en premier. near : genre de lien
    de l'épisode précédent (linkpref) ; son site passe devant les autres."""
    picked = []
    for order, item in enumerate(items):
        if not item.get('folder'):
            continue          # en-têtes de sites (« 1. Site X ») et textes
        label = item.get('label', '')
        sim = textmatch.title_similarity(work.title, label, numbers=not work.is_episode)
        if sim < MIN_SIMILARITY:
            continue
        if sim < 0.9 and vstream.is_navigation(label):
            continue          # « Page suivante », « Recherche »… (mais « Searching », « Search Party » restent)
        params = item.get('params') or {}
        # L'année donnée par le site d'abord ; sinon celle du libellé, sans prendre un nombre du titre pour
        # une année (« Blade Runner 2049 », « 2012 », « Wonder Woman 1984 » étaient toujours écartés).
        year = _int(params.get('sYear')) or textmatch.find_year(label, work.title)
        if work.year and year and abs(year - work.year) > 1 and not work.is_episode:
            continue
        theirs = str(params.get('sTmdbId') or '')
        if str(work.tmdb or '').isdigit() and theirs.isdigit() and int(theirs) and theirs != str(work.tmdb):
            continue          # même titre, autre œuvre : « One Piece » (animé, ou série avec acteurs)
        same = theirs.isdigit() and int(theirs) and theirs == str(work.tmdb or '')
        if not same and _only_the_short_title(work, label):
            # Gardé seulement si l'année confirme ; pour un animé, si elle ne dit pas le contraire.
            close = bool(work.year and year and abs(year - work.year) <= 1)
            if not close and not (work.is_episode and work.anime and not (work.year and year)):
                continue
        if work.anime and not work.is_episode and any(n is not None for n in _season_episode(item)):
            continue          # film d'animation cherché aussi chez les animés : pas un épisode de la série
        season_ok = 0
        if work.is_episode:
            season, _ = _season_episode(item)
            if season is not None and work.season is not None:
                if season != work.season:
                    continue
                season_ok = 1
        year_ok = 1 if (work.year and year == work.year) else 0
        picked.append((-season_ok, -sim, -year_ok, _lang_place(item, prefs), order, item))
    if picked and min(entry[1] for entry in picked) <= -1.0:
        # Le titre exact existe : on n'explore pas les titres seulement proches (« Fear the
        # Walking Dead » pour « The Walking Dead »), dont les liens passeraient sinon devant
        # par la langue ou la qualité.
        picked = [entry for entry in picked if entry[1] <= -0.9]
    # Le site de l'épisode précédent d'abord, même s'il n'écrit pas la saison dans ses titres (une
    # autre saison est déjà écartée), mais pas pour un titre moins ressemblant.
    best = min([entry[1] for entry in picked] or [0])
    picked.sort(key=lambda entry: (not (_near(entry[-1], near) and entry[1] <= best + 0.1),) + entry[:5])
    return [entry[-1] for entry in picked[:MAX_RESULTS]]


def _near(item, near):
    params = item.get('params') or {}
    return linkpref.same_site(params.get('sourceName') or params.get('site') or '', near)


def _lang_place(item, prefs):
    if prefs is None or not prefs.french_first:
        return 0
    lang = textmatch.detect_lang((item.get('params') or {}).get('sLang', '')) \
        or textmatch.detect_lang(item.get('label', ''))
    return sources.lang_rank({'lang': lang}, prefs)


def _int(value):
    return int(value) if str(value or '').isdigit() else None


class Explorer(object):
    """Parcourt un résultat et rassemble ses liens d'hébergeurs."""

    def __init__(self, work, lister, should_stop):
        self.work = work
        self.lister = lister
        self.should_stop = should_stop
        self.found = []
        self.lock = threading.Lock()

    def explore(self, result, result_rank):
        season_known = False
        if self.work.is_episode:
            season, episode = _season_episode(result)
            season_known = season == self.work.season
        queue = [(result, 0, [result.get('label', '')], season_known, False)]
        listings = 0
        seen = set()
        while queue and listings < MAX_LISTINGS and not self.should_stop():
            folder, depth, context, season_ok, episode_ok = queue.pop(0)
            if folder['path'] in seen:
                continue
            seen.add(folder['path'])
            listings += 1
            try:
                children = self.lister(folder['path'])
            except Exception:   # un site en panne ne doit pas tout arrêter
                continue
            for order, child in enumerate(children):
                params = child.get('params') or vstream.params_of(child.get('path'))
                child['params'] = params
                label = child.get('label', '')
                if vstream.is_hoster(params):
                    if self.work.anime and not self.work.is_episode and _season_episode(child)[1] is not None:
                        continue              # un épisode, pas le film
                    if self.work.is_episode and not episode_ok:
                        season, episode = _season_episode(child)
                        if episode != self.work.episode or (season is not None and season != self.work.season):
                            continue
                    self._add(child, context, result_rank, depth, order)
                    continue
                if not child.get('folder') or depth + 1 > MAX_DEPTH:
                    continue
                if self.work.anime and not self.work.is_episode and _season_episode(child)[1] is not None:
                    continue
                if vstream.is_navigation(label) \
                        and textmatch.title_similarity(self.work.title, label) < MIN_SIMILARITY:
                    continue      # (les dossiers de « Search Party » répètent son titre : ils restent)
                child_season_ok, child_episode_ok = season_ok, episode_ok
                if self.work.is_episode:
                    season, episode = _season_episode(child)
                    if episode is not None:
                        if episode != self.work.episode:
                            continue
                        if season is not None and season != self.work.season:
                            # vStream écrit « saison 1 » quand le site ne donne que le numéro d'épisode : le
                            # dossier parent dit la vraie saison, et au-delà de 100 le numéro est absolu
                            # (« One Piece » 1071). Sans cela, tout animé après la saison 1 était écarté.
                            if season != 1 or not (season_ok or self.work.episode >= 100):
                                continue
                        if season is None and not season_ok:
                            continue
                        child_episode_ok = True
                    elif season is not None:
                        if season != self.work.season:
                            continue
                        child_season_ok = True
                entry = (child, depth + 1, context + [label], child_season_ok, child_episode_ok)
                # Les dossiers qui ciblent l'épisode passent devant.
                if child_episode_ok and not episode_ok:
                    queue.insert(0, entry)
                else:
                    queue.append(entry)

    def _add(self, child, context, result_rank, depth, order):
        info = sources.analyse(child.get('label', ''), child['params'], ' '.join(context), self.work.title)
        info.update({
            'path': child['path'],
            'label': textmatch.strip_tags(child.get('label', '')),
            'site': child['params'].get('sourceName') or child['params'].get('site', ''),
            'media_url': child['params'].get('sMediaUrl', ''),
            'order': result_rank * 1000 + depth * 100 + order,
        })
        with self.lock:
            if all(c['path'] != info['path'] for c in self.found):
                self.found.append(info)


TEXTS = ('Recherche de « %s »…', 'Analyse des sites : %d/%d', '%d sources prêtes', 'Recherche sur %s')


def site_label(item):
    """« Coflix », « French Stream »… : le site d'un résultat vStream, lisible."""
    params = item.get('params') or {}
    name = params.get('sourceName') or params.get('site') or ''
    name = ' '.join(w for w in name.replace('_', ' ').replace('-', ' ').split() if w.lower() not in ('com', 'net', 'org'))
    return name.title() if name.islower() else name


def find_sources(work, lister, prefs, should_stop=lambda: False, progress=lambda text, pct: None,
                 parallel=3, texts=TEXTS, soft_budget=SOFT_BUDGET, hard_budget=HARD_BUDGET,
                 clock=time.time, sleep=time.sleep, quick_budget=QUICK_BUDGET, near=None):
    """Cherche, explore et classe les sources. Renvoie (sources triées, résultats retenus, écartées).
    near : genre de lien de l'épisode précédent ; on attend un peu la réponse de son site."""
    finished = threading.Event()        # résultat rendu : les fils arrêtent de fouiller vStream

    def over():
        return finished.is_set() or should_stop()

    explorer = Explorer(work, lister, over)
    results, known, begun, ranked = [], set(), clock(), []
    for title, cat in work.searches():
        late = clock() - begun > hard_budget
        if should_stop() or (ranked and (late or title != work.title)) or (late and title != work.title):
            break
        progress(texts[0] % title, 5)
        more = bool(ranked)               # déjà de quoi lancer : la version française, si elle vient vite
        items = _within(DUB_WAIT, lister, vstream.search_url(title, cat)) if more \
            else _listed(lister, vstream.search_url(title, cat))
        for item in items:
            item['params'] = item.get('params') or vstream.params_of(item.get('path'))
        fresh = [r for r in pick_results(work, items, prefs, near) if r.get('path') not in known]
        if not fresh:
            continue
        known.update(r.get('path') for r in fresh)
        results += fresh
        _explore_all(fresh, explorer, prefs, near, over, should_stop, progress, parallel, texts,
                     0 if more else soft_budget, hard_budget, clock, sleep, quick_budget)
        ranked = sources.rank(list(explorer.found), prefs)[0]
        if _enough(work, ranked, prefs, near):
            break                 # sinon : autre catégorie (animé rangé ailleurs), puis titre court
    finished.set()
    ranked, dropped = sources.rank(list(explorer.found), prefs)
    return ranked, results, dropped


def _listed(lister, url):
    try:
        return lister(url) or []
    except Exception:
        return []


def _within(seconds, lister, url):
    """Résultats d'une recherche s'ils arrivent à temps, sinon rien."""
    found = []
    thread = threading.Thread(target=lambda: found.extend(_listed(lister, url)))
    thread.daemon = True
    thread.start()
    thread.join(seconds)
    return [] if thread.is_alive() else found


def _enough(work, ranked, prefs, near):
    """Faut-il aussi demander l'autre catégorie ? Les sites d'animés passent les premiers et n'ont souvent que
    des versions sous-titrées ; la version française est chez les sites de séries, comme parfois le site
    de l'épisode précédent."""
    if not ranked or not work.anime:
        return bool(ranked)
    if near and near.get('lang') and near['lang'] not in linkpref.FRENCH:
        return True                       # l'épisode précédent n'existait qu'en version sous-titrée
    if near and near.get('site'):
        return any(linkpref.same_site(c.get('site'), near) and not linkpref.other_language(c, near) for c in ranked)
    return not ranked[0]['foreign']


def _explore_all(results, explorer, prefs, near, over, should_stop, progress, parallel, texts,
                 soft_budget, hard_budget, clock, sleep, quick_budget):
    """Fouille les résultats d'une recherche, plusieurs à la fois, jusqu'à avoir de quoi lancer."""
    done = [0]
    awaited = set(i for i, item in enumerate(results) if _near(item, near))   # même site que l'épisode d'avant
    if near and prefs.french_first and not near.get('chosen') and sources.is_foreign(near, prefs):
        awaited.clear()               # il n'avait qu'une version sous-titrée : inutile de l'attendre
    active = []                       # sites interrogés en ce moment (affichés à l'écran)
    active_lock = threading.Lock()

    def status(ranked_count):
        with active_lock:
            names = []
            for name in active:
                if name and name not in names:
                    names.append(name)
        parts = []
        if names and len(texts) > 3:
            parts.append(texts[3] % ', '.join(names[:3]))
        parts.append(texts[1] % (done[0], len(results)))
        if ranked_count and len(texts) > 2:
            parts.append(texts[2] % ranked_count)
        return '  ·  '.join(parts)

    def pct():
        return 10 + int(80 * done[0] / max(1, len(results)))

    before = set(c['path'] for c in list(explorer.found))      # trouvés par la recherche d'avant

    def good_enough():
        ranked, _ = sources.rank(explorer.found, prefs)
        good = [c for c in ranked if not c['below_min'] and c['path'] not in before]
        if prefs.french_first and len(good) < 3 * ENOUGH_GOOD:
            good = [c for c in good if not c['foreign']]      # 4 versions sous-titrées ne suffisent pas
        return len(good) >= ENOUGH_GOOD

    def worker(queue):
        while not over() and not good_enough():
            try:
                rank_index, result = queue.pop(0)
            except IndexError:
                return
            name = site_label(result)
            with active_lock:
                active.append(name)
            try:
                explorer.explore(result, rank_index)
            finally:
                with active_lock:
                    active.remove(name)
                    awaited.discard(rank_index)
            done[0] += 1
            if over():
                return                # (pas de progression affichée après coup)
            progress(status(len(sources.rank(list(explorer.found), prefs)[0])), pct())

    queue = list(enumerate(results))
    threads = [threading.Thread(target=worker, args=(queue,)) for _ in range(max(1, parallel))]
    for thread in threads:
        thread.daemon = True          # un site très lent ne retient pas la lecture
        thread.start()
    begin = clock()
    while any(t.is_alive() for t in threads) and not should_stop():
        ranked, _ = sources.rank(explorer.found, prefs)
        good = sum(1 for c in ranked if not c['below_min'])
        waited = clock() - begin
        # Rien en français pour l'instant : quelques secondes de plus pour le trouver.
        patience = FOREIGN_WAIT if ranked and ranked[0]['foreign'] else 0
        if awaited and waited < NEAR_WAIT and not any(
                linkpref.same_site(c.get('site'), near) and not c['below_min']
                and not linkpref.other_language(c, near) for c in ranked):
            if results:
                progress(status(len(ranked)), pct())
            sleep(0.5)
            continue                  # le site de l'épisode précédent n'a pas encore répondu
        if (waited > soft_budget + patience and good) or (waited > hard_budget and ranked):
            break                     # assez attendu : on lance avec ce qu'on a
        if waited > quick_budget and ranked and sources.is_ideal(ranked[0], prefs, near=waited > 2 * quick_budget):
            break                     # la source idéale est là : inutile d'attendre les sites lents
        if results:
            progress(status(len(ranked)), pct())      # sites en cours, sources trouvées, pourcentage
        sleep(0.5)
