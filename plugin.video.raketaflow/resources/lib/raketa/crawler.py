# -*- coding: utf-8 -*-
"""Recherche des sources d'une œuvre en parcourant les dossiers vStream.

Le parcours ne dépend pas de Kodi : il reçoit une fonction `lister(adresse)` qui renvoie
les éléments d'un dossier sous forme de dicts {'label', 'path', 'folder'}.
"""
import difflib
import re
import threading
import time
from urllib.parse import parse_qsl, quote_plus, urlsplit

from . import direct, linkpref, sources, textmatch, vstream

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
FACTS_WAIT = 4           # s laissées à TMDB, depuis le début de la recherche, pour dire si un titre proche
                         # est un autre film
TWIN_WAIT = 1.5          # … dont au plus, pour les saisons d'une série du même nom
FACTS_AGE = 30 * 24 * 3600
_ANIMATION = 16          # genre « Animation » de TMDB
TWIN_SHARE = 5           # même titre : compte s'il a au moins un cinquième des votes du film voulu
QUICK_BUDGET = 3         # s : une source idéale (1re langue, bonne qualité, hébergeur fiable) suffit


_SUBTITLE = re.compile(r'\s*:\s*|\s+[-\u2013]\s+')      # « Titre : sous-titre », « Titre - sous-titre »


# Marque ou saga écrite devant, que beaucoup de sites ne mettent pas : « Marvel's Daredevil », « Star Wars : Andor »,
# « Star Wars, épisode VI : Le Retour du Jedi ». (« Visions », « Rebels », « Resistance » : trop courants seuls.)
_BRAND = re.compile(r"^(?:Marvel['\u2019]s\s+|Star Wars\b[^:]*?(?:\s*:|\s[-\u2013])(?!\s*(?:Visions|Rebels|Resistance)\b)\s*)",
                    re.I)


_ROMAN = re.compile(r'\b(?:II|III|IV|VI|VII|VIII|IX)\b')


# « , 2ᵉ partie », « : Troisième volet », « : Chapitre 2 » à la fin d'un titre.
_LAST_PIECE = re.compile(r'[\s,:\u2013-]+(?:(?:(deuxi\xe8me|2\s?(?:\u1d49|e|\xe8me|eme|nde?))|'
                         r'(troisi\xe8me|3\s?(?:\u1d49|e|\xe8me|eme)))\s+(?:partie|volet|chapitre)|'
                         r'(?:partie|volet|chapitre)\s+(?:(2)|(3)))$', re.I)


def other_writings(title):
    """Autres façons d'écrire ce titre chez les sites : vStream écarte lui-même un résultat qui n'a pas presque
    tous les mots demandés."""
    found = []
    bare = _BRAND.sub('', title or '')
    if bare != title and textmatch.title_words(bare):
        found.append(bare)
    piece = _LAST_PIECE.search(title or '')
    if piece:                             # « Le Parrain, 2ᵉ partie » / « Le Parrain 2 »
        found.append('%s %d' % (title[:piece.start()], (piece.lastindex - 1) % 2 + 2))
    digits = _ROMAN.sub(lambda match: textmatch.ROMAN[match.group().lower()], title or '')
    if digits != title and not found:
        found.append(digits)              # « Gladiator II » / « Gladiator 2 »
    film = re.sub(r',?\s+le film$', '', title or '', flags=re.I)
    if film != title and textmatch.title_words(film):
        found.append(film)                # « Sonic 2, le film »
    return found


def _only_letters(title):
    """« S.W.A.T. », « 9-1-1 » : d'un seul tenant (« SWAT »), ou ''."""
    letters = re.findall(r'[^\W_]+', title or '')
    return ''.join(letters) if len(letters) > 1 and all(len(letter) == 1 for letter in letters) else ''


def short_title(title):
    """« Vaiana : La Légende du bout du monde » -> « Vaiana »."""
    return _SUBTITLE.split(title or '')[0].strip()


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
        self.about = None                   # donne ses autres titres et sa saga (voir tmdb_facts)
        self.last_resort = False            # prêt à essayer un titre que rien ne confirme (« unsure »)
        self._facts, self._asked, self._asked_at = (), None, 0.0

    def ask(self):
        """Question posée à TMDB dès le début : sa réponse est là quand les sites ont répondu."""
        if self.about and self._asked is None:
            self._asked, self._asked_at = _start(self.about), time.time()

    def facts(self):
        """Ce que TMDB en sait, demandé une seule fois ; None si TMDB ne répond pas à temps."""
        if self._facts == ():
            self.ask()
            left = min(FACTS_WAIT, max(0.0, self._asked_at + FACTS_WAIT - time.time()))
            self._facts = (self._asked(left) if self._asked else None) or None
        return self._facts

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
        titles = [self.title] + other_writings(self.title)
        joined = _only_letters(self.title)
        if joined:
            # vStream ne compte pas les mots d'une lettre : « S.W.A.T. » n'y trouve presque rien, « SWAT » si.
            titles.insert(0, joined)
        # (« Rocky 2 » trouve aussi « Rocky II », l'inverse non)
        short = _ROMAN.sub(lambda match: textmatch.ROMAN[match.group().lower()], short_title(self.title))
        if short not in titles and len(re.sub(r'[^A-Za-z]', '', textmatch.fold(short))) >= 4:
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


def _forms(title):
    """Le titre, et sans sa fin quand elle ne dit rien : « Dune : Première partie » s'écrit aussi « Dune »,
    « … Mockingjay - Part 1 » aussi « … Mockingjay » (jamais « The Hunger Games »)."""
    if not _empty_subtitle(title):
        return [title]
    cut = [match.start() for match in _SUBTITLE.finditer(title)]
    return [title, title[:cut[-1]]] if cut and cut[-1] else [title]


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


# Éditions et versions écrites après un titre : le même film.
_EDITION = re.compile(
    r"\b(?:(?:director s|directors|final|theatrical|ultimate|extended|integral) cut|"
    r"(?:special|ultimate|extended|collector|limited|anniversary|criterion|theatrical) (?:edition|version)|"
    r"(?:edition|version) (?:speciale|collector|limitee|ultime|longue|integrale|originale|restauree|remasterisee|"
    r"cinema|francaise|anglaise|non censuree|extended)|non censuree?|film complet|sous titres?|haute definition)\b")
_ADDED = frozenset((
    'le la les l un une the a an s d de du des et of '                                        # petits mots
    'extended remaster remastered remasterise remasterisee restaure restauree uncut unrated uncensored redux imax '
    'complet version edition inedit exclu exclue nouveau nouveaute gratuit regarder voir telecharger en '
    'francais francaise anglais stfr dub dubbed audio telesync custom repack proper 3d qualite tv '
    'marvel disney pixar dreamworks netflix hbo wars star').split())                           # marque, saga devant
# Séries : parties d'une même série (« Kaamelott : Livre 1 », « La Casa de Papel - Partie 5 »), pays.
_ARTICLES = frozenset('le la les l un une the a an'.split())
_PARTS = frozenset('livre partie part volume vol chapitre chapter book arc cour mini us uk'.split())
_BRACKETS = re.compile(r'\[[^\]]*\]|\([^)]*\)')
_FRAMED = re.compile(r'\[[^\]]*\]')
# Saison, langue ou qualité : ce qui suit n'est plus le titre (« Dark.S01E05.FRENCH.720p.HDTV.x264-ÉQUIPE »).
_AFTER = re.compile(
    r"(?<![^\W_])(?:s\d{1,2}(?:[ ._-]?x?ep?\d{1,4}(?:[ ._-]?e\d{1,4})*(?:v\d)?)?|ep?\d{1,4}|\d{1,2}x\d{2,3}|"
    r"(?:saison|season)s?[ ._]*\d{1,2}|"
    r"vf[fiq2]?|vo|vost\w*|multi|truefrench|french|subfrench|qc|\d{3,4}[pi]|4k(?:light)?|"
    r"(?:full[ ._-]?|[uf])?hd(?:light|rip|cam|ts|tc|tv|r(?:10)?)?|(?:bd|br|web|dvd)[ ._-]?rip|blu[ ._-]?ray|"
    r"web[ ._-]?dl|dvd(?:scr)?|remux|[xh][ ._]?26[45]|hevc|xvid|divx|\d{1,2}[ ._-]?bits?|md|ld|"
    r"\d{1,2}h\d{2})(?![^\W_])", re.I)


def _bare(work, label):
    """Titre écrit par un site, sans ce qu'il ajoute entre crochets, entre parenthèses ou à la suite."""
    bare = _BRACKETS.sub(' ', textmatch.strip_tags(label))
    if not textmatch.title_words(bare):
        return label
    wanted = textmatch.fold(work.title)
    for tag in _AFTER.finditer(bare):
        before = set(textmatch.title_words(bare[:tag.start()]))
        # (« S01E05 Dark » : devant le titre ; « The French Dispatch » : dedans)
        if textmatch.fold(tag.group()) not in wanted.split() \
                and (before - _ADDED or before and before >= set(textmatch.title_words(wanted))):
            return bare[:tag.start()]
    return bare


def _label_parts(work, label):
    return [p for p in _SUBTITLE.split(_bare(work, label)) if not _EMPTY.match(textmatch.fold(p))]


def _after_the_saga(work, label):
    """Le titre voulu, entier, derrière le nom de sa saga : « Predator : Prey », « John Wick 5 - Ballerina »."""
    mine, parts = textmatch.title_words(work.title), _label_parts(work, label)
    return any(textmatch.title_words(' '.join(parts[start:])) == mine for start in range(1, len(parts)))


def _extra_words(work, label):
    """Mots du site en plus du titre voulu : « Joker : Folie à deux » pour « Joker », « Saw X » pour « Saw »,
    « Fear the Walking Dead » pour « The Walking Dead ». Vide : c'est le même titre. None : on ne peut pas
    comparer ainsi (saga écrite devant, « John Wick 5 - Ballerina », ou titre abrégé ou complété au milieu)."""
    mine = textmatch.title_words(work.title)
    parts = _label_parts(work, label)
    if _after_the_saga(work, label):
        return None
    theirs = [w for w in textmatch.title_words(_EDITION.sub(' ', textmatch.fold(' '.join(parts)))) if w not in _ADDED]
    wanted = [w for w in mine if w not in _ADDED]
    if set(wanted) - set(theirs):
        return None
    # (les numéros sont comparés par title_similarity : « Avatar 2 : La Voie de l'eau » est le bon film)
    extra = set(w for w in theirs if not w.isdigit()) - set(wanted)
    if work.is_episode:
        extra -= _PARTS
    if extra and len(wanted) > 1 and (theirs[0], theirs[-1]) == (wanted[0], wanted[-1]):
        return None                       # au milieu : « Demon Slayer - Kimetsu no Yaiba : Le Train de l'infini »
    return extra


_BIG_NUMBER = re.compile(r' ((?:19|20)\d\d)\b')


def _another_number(work, label, year):
    """« Fear Street: 1978 » pour « Fear Street : Partie 1 - 1994 », sortis la même année."""
    mine = set(_BIG_NUMBER.findall(textmatch.fold(work.title)))
    theirs = set(number for number in _BIG_NUMBER.findall(' ' + textmatch.fold(label))
                 if number != str(year) and abs(int(number) - (work.year or 0)) > 1)       # (l'année du film)
    return bool(mine and theirs) and not mine & theirs


def _loses_its_number(title, label):
    """« Blade Runner » pour « Blade Runner 2049 », « Wonder Woman » pour « Wonder Woman 1984 »."""
    numbers = set(_BIG_NUMBER.findall(textmatch.fold(title)))
    return bool(numbers) and not numbers & set(textmatch.fold(label).split())


def _fit(work, label, titles):
    """À quel point le libellé désigne un film qui porte un de ces titres."""
    theirs = _bare(work, label)
    return max([textmatch.title_similarity(form, theirs, numbers=True)
                for title in titles if not _loses_its_number(title, label) for form in _forms(title)] or [0])


def _another_film(work, label, others, titles):
    """Le libellé désigne aussi bien, ou mieux, un de ces autres films que celui voulu."""
    best = _fit(work, label, others)
    return best >= MIN_SIMILARITY and best >= _fit(work, label, [work.title] + titles)


def _known_as_another(work, label, facts, year=None):
    """Le libellé est le titre d'une autre œuvre connue, trouvée par TMDB sous des mots proches : « Fear the
    Walking Dead », « La Nouvelle Guerre des boutons ». year : seulement celles sorties cette année-là."""
    others = [title for title, when in facts.get('near') or [] if not year or abs((when or 0) - year) <= 1]
    theirs = _fit(work, label, others)
    return theirs >= 0.9 and theirs > _fit(work, label, [work.title] + facts['titles'])


def _another_run(work, year):
    """Série refaite sous le même titre (« Charmed » 1998 et 2018, « The Office » 2001 et 2005) : l'année du site
    est celle de l'autre. (Un site peut donner l'année de la série ou celle de la saison.)"""
    facts = work.facts() if work.is_episode else None
    if not facts or not facts.get('runs') or not facts.get('year'):
        return False
    mine = [facts['year'], (facts.get('season_years') or {}).get(str(work.season))]
    return min(abs(year - run) for run in facts['runs']) < min(abs(year - own) for own in mine if own)


def _which_run(work, season, episode=None):
    """Séries du même nom : un site montre cette saison (et cet épisode) : 'mine' si seule la série voulue va
    jusque-là, 'other' si seule une autre y va (« Charmed » : 8 saisons depuis 1998, 4 depuis 2018), '' sinon."""
    sizes = (work.facts() or {}).get('sizes') or []
    if not season or len(sizes) < 2 or not all(sizes):
        return ''

    def reaches(shown):
        # (un épisode double compté pour deux par le site : un ou deux numéros de plus ne prouvent rien)
        return season <= max(map(int, shown)) if episode is None else episode <= shown.get(str(season), -2) + 2
    # (une saison toute neuve : le site l'a parfois avant TMDB)
    mine = reaches(sizes[0]) or episode is None and season == max(map(int, sizes[0])) + 1
    theirs = any(reaches(shown) for shown in sizes[1:])
    return 'mine' if mine and not theirs else 'other' if theirs and not mine else ''


def _closer(work, found, season, episode=None):
    """Ce que montre le site doit aussi être plus proche de la série désignée que de l'autre : ces nombres changent
    (une série en cours a des épisodes que TMDB ne comptait pas encore), et chaque site numérote à sa façon."""
    sizes = (work.facts() or {}).get('sizes')
    if not found or found == 'other' and episode is not None and sizes[0].get(str(season), 0) < 2:
        return ''                 # (saison absente ou à peine annoncée quand TMDB a répondu : sortie depuis)

    def gap(shown):
        return abs(max(map(int, shown)) - season if episode is None else shown.get(str(season), 0) - episode)
    mine, theirs = gap(sizes[0]), min(map(gap, sizes[1:]))
    return found if (mine < theirs if found == 'mine' else theirs < mine) else ''


def _run_of(work, folders):
    """La même chose d'après ce qu'un site montre d'une série : ses saisons, ou les épisodes de la saison voulue.
    (Animés : chaque site a ses propres saisons et numéros, ils ne prouvent rien.)"""
    if work.anime:
        return ''
    numbers = [_season_episode(item) for item in folders if not textmatch.title_words(item.get('label', ''))
               or textmatch.title_similarity(work.title, item.get('label', '')) >= 0.9]
    seasons = [season for season, episode in numbers if season and episode is None]
    if seasons:
        # Deux fois la même saison : les deux séries y sont peut-être, mélangées.
        return _closer(work, _which_run(work, max(seasons)), max(seasons)) if len(set(seasons)) == len(seasons) else ''
    episodes = [episode for season, episode in numbers if episode and season in (None, work.season)]
    return _closer(work, _which_run(work, work.season, max(episodes)), work.season, max(episodes)) if episodes else ''


# Noms de torrents : l'adresse du site ou l'équipe devant le titre, et les mots d'un lot de saisons.
_FIRST = re.compile(r'^\W*(?:www[ ._][\w-]+[ ._][a-z]{2,6}|[\w-]+\.[a-z]{2,6}(?=[\])\s]*\s[-–|]\s)|'
                    r'[\w.]+-(?:raws?|(?:fan)?subs?|team|rips?))(?![^\W_])[\W_]*', re.I)
_PACK = frozenset('integrale integrales integral complete completes collection coffret pack serie series saison '
                  'saisons season seasons episode episodes fr amzn nf dsnp hmax hulu atvp pcok pmtp adn'.split())


def _without_site(work, name):
    """« www.site.cm Breaking.Bad.S03E04 », « Équipe-Raws Titre S01E05 » : ce qui est devant ne compte pas. (Pas
    « Breaking.Bad - S03E04 » : le titre serait perdu.)"""
    facts, rest = work.facts() or {}, _FIRST.sub('', name, count=1)
    titles = [work.title] + (facts.get('titles') or [])
    there = set(textmatch.title_words(rest))
    gone = set(textmatch.title_words(name)) - there
    # (« Dark.Winds - S01E05 - The Dark », « www.Site.Fear.The.Walking.Dead » : le titre d'une autre série)
    if _AFTER.match(rest) or any(gone & set(textmatch.title_words(title)) for title, _ in facts.get('near') or []):
        return name
    return rest if any(set(textmatch.title_words(t) or ['?']) <= there for t in titles) else name


def judge_name(work, name):
    """Nom d'un torrent d'épisode : '' (la bonne série), 'other' (une autre, connue : « Dexter: New Blood » pour
    « Dexter »), 'unsure' (des mots en plus que rien n'explique : essayé en dernier). Les traqueurs renvoient tout
    nom qui contient les mots demandés."""
    if not work.is_episode or not textmatch.title_words(work.title):
        # (« 1923 » : aucun mot à comparer, seulement le nombre. « 1883 » est une autre série.)
        return '' if not work.is_episode or set(textmatch.fold(work.title).split()) <= set(
            textmatch.fold(name).split()) else 'unsure'
    if not _extra_words(work, name) and not (work.facts() or {}).get('runs'):
        return ''
    facts, name = work.facts(), _without_site(work, name)
    if facts:
        year = textmatch.find_year(name, work.title)
        if _known_as_another(work, name, facts) or year and _another_run(work, year):
            return 'other'
    extra = _extra_words(work, name) or set()
    # (« Kaamelott Livre I », « WWW Yggtorrent - Titre », « Titre - Intégrale Saisons 1-5 » : c'est la même série)
    extra = set(word for word in extra - _PACK
                if not re.match(r'(?:[ivx]+|www|torrent\w*|\w*torrents?|mkv|mp4|avi|\d+v\d)$', word))
    for title in facts['titles'] + facts['parts'] if facts else []:
        words = set(textmatch.title_words(title) + textmatch.title_words(textmatch.letters_apart(title)))   # (« M.D. »)
        extra = set() if extra <= words | set(word + 's' for word in words) else extra       # (« Journey's » : « Journeys »)
    return 'unsure' if extra else ''


def _twin(work, label, year=None, near=False, from_animes=False):
    """Une autre œuvre connue a le même titre, aux petits mots près : 'same', le libellé dit l'une ou l'autre
    (« Le Roi lion », 1994 ou 2019) ; 'other', il dit plutôt l'autre (« The Batman » pour « Batman »).
    Série : 'same' si le site ne donne pas l'année, et que ce n'est pas celui qui a joué l'épisode d'avant."""
    if work.is_episode:
        # (« One Piece » chez un site d'animés n'est pas la série avec acteurs de 2023)
        others = 'drawn' if from_animes else 'runs'
        if year or near or not (work.facts() or {}).get(others):
            return ''
        # (« Charmed », saison 6 : celle de 2018 s'est arrêtée à la quatrième. Animés : voir _run_of)
        return '' if not work.anime and 'mine' in (_which_run(work, work.season), _which_run(work, work.season, work.episode)) else 'same'
    facts = work.facts()
    theirs = _fit(work, label, facts['twins']) if facts and facts.get('twins') else 0
    mine = _fit(work, label, [work.title] + facts['titles']) if theirs else 0
    return '' if theirs < max(mine, MIN_SIMILARITY) else 'same' if theirs == mine else 'other'


def _other_series(work, label):
    """Série dont il manque des mots au libellé : « The Walking Dead » pour « Fear the Walking Dead », « Bref »
    pour « Bref.2 ». Souvent une autre, sauf si elle porte aussi ce nom. None : TMDB ne répond pas."""
    theirs = _bare(work, label)
    names = _SUBTITLE.split(work.title)[1:]           # « Star Wars : The Clone Wars » / « The Clone Wars »
    if _empty_subtitle(work.title):
        names = [short_title(work.title)]
    names = [name for name in names if len(textmatch.title_words(name)) > 1 or _empty_subtitle(work.title)]
    if any(textmatch.title_similarity(name, theirs) >= 0.9 for name in names):
        return False
    facts = work.facts()
    if facts is None:
        return None
    return not any(textmatch.title_similarity(name, theirs) >= 0.9 for name in facts['titles'])


def _missing_words(work, label):
    """Mots du titre voulu que le site n'a pas écrits (petits mots, parties et pays à part)."""
    small = _ADDED | _PARTS
    return set(textmatch.title_words(work.title)) - small - set(textmatch.title_words(_bare(work, label)))


def _swapped(work, label):
    """Film dont il manque un vrai mot au libellé : « La Guerre des boutons » pour « La Guerre des mondes », « Le
    Cercle des disparus » pour « Le Cercle des poètes disparus ». (« Rocky 3 » pour « Rocky III : L'Œil du
    tigre », « Le Retour du Jedi » sans « Star Wars » : une partie entière en moins, pas un mot.)"""
    if not _missing_words(work, label) or _after_the_saga(work, label) \
            or textmatch.title_similarity(work.title, label, numbers=True) >= 0.9:   # « (500) jours ensemble »
        return False
    parts, theirs = _SUBTITLE.split(work.title or ''), _bare(work, label)
    forms = [parts] + [piece for i in range(1, len(parts)) for piece in (parts[:i], parts[i:])]
    return all(textmatch.title_similarity(' '.join(form), theirs, numbers=True) < 0.9 for form in forms)


def _other_words(work, label):
    """Un mot qui manque est remplacé par un tout autre (« mondes » / « boutons » ; « anneaux » / « aneaux » est une
    faute de frappe)."""
    theirs = set(textmatch.title_words(_bare(work, label))) - set(textmatch.title_words(work.title)) - _ADDED
    return bool(theirs) and any(all(difflib.SequenceMatcher(None, word, other).ratio() < 0.75 for other in theirs)
                                for word in _missing_words(work, label))


def _same_work(work, label):
    """Un titre proche, sans année ni numéro TMDB qui le confirme, est-il bien cette œuvre ? None : on ne
    peut pas le savoir (des mots manquent, et TMDB ne répond pas ou ne dit rien)."""
    if work.is_episode and work.anime:
        return True                       # titres d'animés trop variés d'un site à l'autre
    if _loses_its_number(work.title, label):
        return False
    extra = _extra_words(work, label)
    if work.is_episode and extra is None and _missing_words(work, label):
        other = _other_series(work, label)
        return None if other is None else not other
    if not extra and (extra is not None or work.is_episode) and (
            work.is_episode or textmatch.title_numbers(work.title) == textmatch.title_numbers(label)):
        return True                       # (« Expendables 2 : Unité spéciale » : sa saga le dit, plus bas)
    swapped = extra is None and not work.is_episode and _swapped(work, label)
    facts = work.facts()
    if facts is None:
        return None if swapped else not extra
    if not work.is_episode and _after_the_saga(work, label):
        # (« Le Monde perdu : Jurassic Park » finit par « Jurassic Park », et c'est un autre film)
        whole = sorted(textmatch.title_words(_bare(work, label)))
        return not any(sorted(textmatch.title_words(title)) == whole for title in facts['saga'])
    if _another_film(work, label, facts['saga'], facts['titles']) or _known_as_another(work, label, facts):
        return False
    if swapped and _fit(work, label, facts['titles']) < 0.9:
        return False if _other_words(work, label) else None
    return not extra or any(extra <= set(textmatch.title_words(title)) for title in facts['titles'] + facts['parts'])


def tmdb_facts(work, conf):
    """Ce qu'il faut savoir d'une œuvre pour juger un titre proche, ou None (pas de clé, pas de réponse) :
    'titles' ses autres titres, 'parts' les noms de ses saisons, 'saga' les titres des autres films de sa saga,
    'when' leur année, 'older' les films d'avant qui portent exactement son titre court, 'twins' les titres
    d'autres films connus qui ont le même, aux petits mots près (« Le Roi lion », 1994 et 2019 ; « Dune », 1984,
    et « Dune : Première partie »), 'near' [titre, année] des autres œuvres trouvées avec les mots du titre.
    Séries : 'year' et 'season_years' leurs années, 'runs' celles des autres séries du même titre, 'drawn' celles
    de ces séries qui sont des dessins animés.
    conf : direct.Config."""
    if conf is None or not str(work.tmdb or '').isdigit():
        return None
    name = 'facts4:%s:%s' % (work.kind, work.tmdb)
    kept = conf.cache.get(name, FACTS_AGE) if conf.cache else None
    if kept:
        # (TMDB lent ou en panne : attendre sa nouvelle réponse perdait celle qu'on avait. Refaite à côté, pour la suite.)
        if 0 < kept.get('again', 0) < time.time():
            _start(lambda: _ask_facts(work, conf, name))
        return kept
    return _ask_facts(work, conf, name)


def _ask_facts(work, conf, name):
    """Demande à TMDB ce que rend tmdb_facts, et le garde sous ce nom si la réponse est entière."""
    def ask(path, more=''):
        answer = conf.get('%s%s?language=%s&api_key=%s%s' % (direct.TMDB_API, path, conf.lang, conf.api_key, more))
        return answer[0] if answer and isinstance(answer[0], dict) else None

    def others(films):
        return [film for film in films or [] if str(film.get('id')) != str(work.tmdb)]

    def released(film):
        return _int((film.get('release_date') or film.get('first_air_date') or film.get('air_date') or '')[:4]) or 0

    def words(title):
        return [w for w in textmatch.title_words(title) if w not in _ARTICLES]

    def same_name(title):
        """Ce qui se compare : les mots, ou le texte entier quand il est en japonais, coréen… (Il n'en reste aucun
        mot : Naruto et Naruto Shippuden passaient pour deux séries du même nom, et la VF après la VOSTFR.)"""
        foreign = any(letter.isalpha() and not textmatch.fold(letter) for letter in title)
        return title.strip().lower() if foreign else words(title) or title.strip().lower()

    def names(film):
        return [film[key] for key in ('title', 'original_title', 'name', 'original_name') if film.get(key)]

    begin = time.time()
    data = ask('%s/%s' % ('tv' if work.is_episode else 'movie', work.tmdb), '&append_to_response=alternative_titles')
    if not data:
        return None
    more = data.get('alternative_titles') or {}
    more = more.get('titles') or more.get('results') or []
    facts = {'titles': names(data) + [title for item in more for title in names(item)],
             'parts': [part['name'] for part in data.get('seasons') or [] if part.get('name')],
             'saga': [], 'when': {}, 'older': [], 'twins': [], 'near': [], 'runs': [], 'drawn': [], 'sizes': []}
    whole = True
    # Une de ces listes manque : on ne peut rien affirmer. (Demandées ensemble.)
    group = (data.get('belongs_to_collection') or {}).get('id')
    saga = _start(lambda: ask('collection/%s' % group)) if group else None
    if work.is_episode:
        facts['year'] = released(data)
        facts['season_years'] = dict((str(part.get('season_number')), released(part))
                                     for part in data.get('seasons') or [] if released(part))
        waiting = []
        shows = ask('search/tv', '&query=' + quote_plus(work.title.encode('utf-8')))
        whole = bool(shows)               # (sans cette réponse, le reste sert quand même, mais n'est pas gardé)
        own = [same_name(title) for title in [work.title] + facts['titles']]
        for show in others((shows or {}).get('results')):
            count = show.get('vote_count') or 0
            same = any(same_name(title) in own for title in names(show))
            if count >= 5 and not same:
                facts['near'] += [[title, released(show)] for title in names(show)]
            if same and released(show) and facts['year'] and abs(released(show) - facts['year']) > 1 \
                    and count * TWIN_SHARE >= (data.get('vote_count') or 0):
                facts['runs'].append(released(show))
                waiting.append(_start(lambda ident=show.get('id'): ask('tv/%s' % ident)))
                if _ANIMATION in (show.get('genre_ids') or [_ANIMATION]):
                    facts['drawn'].append(released(show))
        if waiting:
            # Combien d'épisodes par saison : la série voulue, puis chacune des autres ({} : TMDB ne l'a pas dit ;
            # pas de réponse à temps : redemandé demain, le reste est gardé).
            # (jamais plus que ce que la recherche des liens attend : elle repartirait sans rien savoir)
            answers = [data] + [wait(max(0, min(TWIN_WAIT, begin + FACTS_WAIT - 0.4 - time.time())))
                                for wait in waiting]
            facts['sizes'] = [dict((str(part.get('season_number')), part.get('episode_count') or 0)
                                   for part in (answer or {}).get('seasons') or [] if part.get('season_number'))
                              for answer in answers]
            if None in answers:
                facts['again'] = time.time() + 86400
    if not work.is_episode:
        short = short_title(work.title)
        films = ask('search/movie', '&query=' + quote_plus(short.encode('utf-8')))
        if not films:
            return None
        votes = data.get('vote_count') or 0
        mine = [same_name(form) for form in _forms(work.title)]
        for film in others(films.get('results')):
            count = film.get('vote_count') or 0
            if count < 10:
                continue
            facts['near'] += [[title, released(film)] for title in names(film)]
            if short != work.title and work.year \
                    and '1900' < (film.get('release_date') or '')[:4] <= str(work.year):
                facts['older'] += [title for title in names(film)
                                   if textmatch.title_similarity(short, title, numbers=True) >= 1]
            # (« Titanic » : ceux de 1943 et 1953 sont trop peu connus pour être confondus)
            if count * TWIN_SHARE >= votes and work.year and abs(released(film) - work.year) > 1 \
                    and any(same_name(form) in mine for form in _forms(film.get('title') or '')):
                facts['twins'].append(film['title'])
    if saga:
        films = saga(FACTS_WAIT)
        if not films:
            return None
        for film in others(films.get('parts')):
            facts['saga'] += names(film)
            facts['when'].update((title, released(film)) for title in names(film))
    if conf.cache and whole:
        conf.cache.put(name, facts)
    return facts


def _same_page(item, items):
    """Résultats du même site qui portent le même titre, sans année non plus (une fiche par saison)."""
    def page(one):
        params = one.get('params') or {}
        return params.get('site'), bool(params.get('sYear') or textmatch.find_year(one.get('label', ''))), sorted(textmatch.title_words(textmatch.strip_tags(one.get('label', ''))))
    return [one for one in items if one.get('folder') and page(one) == page(item)]


def pick_results(work, items, prefs=None, near=None, aside=None):
    """Garde les résultats de recherche qui ressemblent à l'œuvre, du plus sûr au moins sûr. À titre
    égal, ceux de la langue voulue d'abord : leurs sites sont fouillés en premier. near : genre de lien
    de l'épisode précédent (linkpref) ; son site passe devant les autres. aside : liste où mettre ceux que
    rien ne confirme ni ne contredit (essayés en dernier recours)."""
    picked, doubtful = [], set()
    for order, item in enumerate(items):
        if not item.get('folder'):
            continue          # en-têtes de sites (« 1. Site X ») et textes
        label = item.get('label', '')
        params = item.get('params') or {}
        theirs = str(params.get('sTmdbId') or '')
        same = theirs.isdigit() and int(theirs) and theirs == str(work.tmdb or '')
        sim = textmatch.title_similarity(work.title, label, numbers=not work.is_episode)
        if sim < 1 and '[' in label and not work.is_episode:
            # (« Dune [WEBRIP MD] (TrueFrench) » : une qualité entre crochets n'est pas un mot du titre)
            bare = _FRAMED.sub(lambda found: ' ' if _AFTER.search(found.group()) else found.group(), label)
            sim = max(sim, textmatch.title_similarity(work.title, bare, numbers=True)) if bare != label else sim
        if sim < MIN_SIMILARITY:
            continue
        if sim < 0.9 and vstream.is_navigation(label):
            continue          # « Page suivante », « Recherche »… (mais « Searching », « Search Party » restent)
        # L'année donnée par le site d'abord ; sinon celle du libellé, sans prendre un nombre du titre pour
        # une année (« Blade Runner 2049 », « 2012 », « Wonder Woman 1984 » étaient toujours écartés).
        year = _int(params.get('sYear')) or textmatch.find_year(label, work.title)
        if work.year and year and abs(year - work.year) > 1 and not work.is_episode:
            continue
        if work.is_episode and year and not same and _another_run(work, year):
            continue                      # « Charmed » (1998) pour celle de 2018
        if not work.is_episode and _another_number(work, label, year):
            continue
        if str(work.tmdb or '').isdigit() and theirs.isdigit() and int(theirs) and theirs != str(work.tmdb):
            continue          # même titre, autre œuvre : « One Piece » (animé, ou série avec acteurs)
        close = bool(work.year and year and abs(year - work.year) <= 1)
        if close and year != work.year and sim < 0.95 and not same and not work.is_episode:
            # Un an d'écart (sortie française plus tard) : bon, sauf si c'est le film voisin de la saga,
            # « Hunger Games » (2012) pour « Hunger Games : L'Embrasement » (2013).
            facts = work.facts()
            when = (facts or {}).get('when') or {}
            if facts and _another_film(work, label, [title for title in facts['saga']
                                                     if abs((when.get(title) or year) - year) <= 1], facts['titles']):
                continue
        if close and sim < 0.95 and not same and not work.is_episode:
            # La même année ne suffit pas : « La Nouvelle Guerre des boutons » et « La Guerre des boutons » (2011),
            # « Le Chant du Danube » et « Le Chant du loup » (2019).
            facts = work.facts()
            if facts and (_known_as_another(work, label, facts, year) or _swapped(work, label)
                          and _other_words(work, label) and _fit(work, label, facts['titles']) < 0.9):
                continue
        if not same and not close:
            if _only_the_short_title(work, label):
                # Gardé seulement si l'année confirme ; pour un animé, si elle ne dit pas le contraire.
                if not (work.is_episode and work.anime and not (work.year and year)):
                    continue
            else:
                doubtful.add(order)       # rien ne le confirme : vérifié plus bas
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
    # « Joker : Folie à deux » trouvé pour « Joker », sans le vrai : refusé, et la recherche continue.
    sure = []
    for entry in picked:
        item = entry[-1]
        if entry[4] in doubtful:
            same = _same_work(work, item.get('label', ''))
            if not same:
                if same is None and aside is not None:
                    aside.append(item)
                continue
            params = item.get('params') or {}
            twin = _twin(work, item.get('label', ''), _int(params.get('sYear'))
                         or textmatch.find_year(item.get('label', ''), work.title), _near(item, near),
                         item.get('from_animes'))
            if twin and work.is_episode:
                shown = _run_of(work, _same_page(item, items))     # (« Charmed S1 » … « Charmed S8 » chez ce site)
                twin = 'other' if shown == 'other' else '' if shown == 'mine' else twin
            if twin == 'other':
                continue
            if item.get('contrary') and (twin or entry[1] > -0.95 or not work.facts()):
                if aside is not None:
                    aside.append(item)
                continue
            if twin:
                # « Le Roi lion » sans année : 1994 ou 2019 ? Après ceux dont le site donne l'année.
                item['unsure'] = textmatch.strip_tags(item.get('label', ''))
                item['twin'] = work.is_episode     # (les saisons et épisodes de sa page peuvent trancher)
        sure.append(entry)
    picked = sure
    # Le site de l'épisode précédent d'abord, même s'il n'écrit pas la saison dans ses titres (une
    # autre saison est déjà écartée), mais pas pour un titre moins ressemblant.
    best = min([entry[1] for entry in picked] or [0])
    picked.sort(key=lambda entry: (bool(entry[-1].get('unsure')),
                                   not (_near(entry[-1], near) and entry[1] <= best + 0.1)) + entry[:5])
    return [entry[-1] for entry in picked[:MAX_RESULTS]]


# Sites de vStream qui n'écrivent pas toujours l'année ou le numéro TMDB d'une fiche. (Les autres les donnent
# à chaque fiche : répétés, ils y sont vrais.)
_MAY_LACK = {'sYear': ('french_stream', 'french_stream_clone', 'pastebin'),
             'sTmdbId': ('coflix', 'darkiworld', 'pastebin')}


def own_values(work, items):
    """vStream remplit un seul jeu de paramètres pour toute une page : une fiche sans année ni numéro TMDB garde
    ceux de la fiche du dessus. Répétés sous un autre titre, chez un site qui peut ne pas les écrire, ils ne
    disent rien de celle-ci : retirés ('contrary' : ils parlaient d'une autre œuvre, et peuvent être vrais)."""
    above, out = {}, []
    wanted = {'sYear': '' if work.is_episode else str(work.year or ''), 'sTmdbId': str(work.tmdb or '')}
    for item in items:
        params, dropped = item.get('params') or {}, {}
        words = textmatch.title_words(item.get('label', ''))
        for name, sites in _MAY_LACK.items():
            site, value = params.get('site') or '', str(params.get(name) or '')
            if value and site in sites:
                before, title = above.get((site, name)) or ('', [])
                if before != value:
                    above[(site, name)] = value, words
                elif title != words:
                    dropped[name] = value
        if dropped:
            item = dict(item, params=dict((k, v) for k, v in params.items() if k not in dropped))
            if any(wanted[name] and value != wanted[name] for name, value in dropped.items()):
                item['contrary'] = True
        out.append(item)
    return out


def short_titles(work, items):
    """Résultats qui n'ont que le début du titre (« Vaiana » pour « Vaiana : La Légende du bout du monde ») et
    que rien ne contredit : essayés en dernier recours, quand aucun site n'a rien de sûr. Films seulement (pour
    une série, le titre court est la série d'origine)."""
    if work.is_episode or work.anime:
        return []
    found = {}
    for item in items:
        label, params = item.get('label', ''), item.get('params') or {}
        if not item.get('folder') or vstream.is_navigation(label) or not _only_the_short_title(work, label):
            continue
        if textmatch.title_similarity(work.title, label, numbers=True) < MIN_SIMILARITY \
                or set(textmatch.title_words(_EDITION.sub(' ', textmatch.fold(_bare(work, label))))) - _ADDED \
                - set(textmatch.title_words(work.title)):
            continue                      # un autre sous-titre : une autre œuvre
        year = _int(params.get('sYear')) or textmatch.find_year(label, work.title)
        if year or (_int(params.get('sTmdbId')) or 0):
            continue                      # une année ou un numéro TMDB : pick_results a déjà tranché
        site = params.get('sourceName') or params.get('site') or ''
        found.setdefault(site, {})[item.get('path')] = item
    kept = []
    for entries in found.values():
        entries = list(entries.values())
        # Plusieurs « Vaiana » sur un site : le bon ne se reconnaît pas, sauf si c'est la même affiche.
        thumbs = set((item.get('params') or {}).get('sThumb') or '' for item in entries)
        if len(entries) == 1 or (len(thumbs) == 1 and '' not in thumbs):
            kept += entries
    if not kept:
        return []
    facts = work.facts()                  # sans TMDB, impossible de savoir si un autre film porte ce titre
    return [item for item in kept if facts and not _another_film(
        work, item.get('label', ''), facts['saga'] + facts['older'], facts['titles'])][:MAX_RESULTS]


def _near(item, near):
    params = item.get('params') or {}
    return linkpref.same_site(params.get('sourceName') or params.get('site') or '', near)


def _lang_place(item, prefs):
    if prefs is None or not (prefs.french_first or prefs.voice):
        return 0
    lang = textmatch.detect_lang((item.get('params') or {}).get('sLang', '')) \
        or textmatch.detect_lang(item.get('label', ''))
    if not prefs.french_first:
        return int(linkpref.speaks(lang, prefs.voice) is False)      # langue choisie : ses pages d'abord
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
            for child in children:
                child['params'] = child.get('params') or vstream.params_of(child.get('path'))
            if result.get('twin'):
                shown = _run_of(self.work, [child for child in children if child.get('folder')])
                if shown == 'other':
                    return                # l'autre série du même nom : rien n'en est gardé
                if shown == 'mine':
                    result.pop('twin')
                    result.pop('unsure', None)
            for order, child in enumerate(children):
                params = child['params']
                label = child.get('label', '')
                if vstream.is_hoster(params):
                    if self.work.anime and not self.work.is_episode and _season_episode(child)[1] is not None:
                        continue              # un épisode, pas le film
                    if self.work.is_episode and not episode_ok:
                        season, episode = _season_episode(child)
                        if episode != self.work.episode or (season is not None and season != self.work.season):
                            continue
                    self._add(child, context, result_rank, depth, order, result.get('unsure'))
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
                            # (« Kaiju No. 8 Épisode 11 » : vStream lit « saison 8 », le numéro du titre)
                            if not (season_ok and str(season) in textmatch.title_numbers(self.work.title)
                                    or season == 1 and (season_ok or self.work.episode >= 100)):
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

    def _add(self, child, context, result_rank, depth, order, unsure=None):
        info = sources.analyse(child.get('label', ''), child['params'], ' '.join(context), self.work.title)
        info.update({
            'path': child['path'],
            'label': textmatch.strip_tags(child.get('label', '')),
            'site': child['params'].get('sourceName') or child['params'].get('site', ''),
            'media_url': child['params'].get('sMediaUrl', ''),
            'order': result_rank * 1000 + depth * 100 + order,
        })
        if unsure:
            info['unsure'] = unsure            # ce que le site a écrit, que rien ne confirme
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
    results, known, begun, ranked, aside = [], set(), clock(), [], {}
    searches = work.searches()
    work.ask()
    for title, cat in searches:
        spent, again = clock() - begun, title != searches[0][0]
        late = spent > hard_budget
        # Sites lents : deux recherches du titre complet prennent déjà tout le temps, et le titre court, celui que
        # les sites écrivent (« Demon Slayer »), n'était jamais demandé. Aucune page trouvée : il l'est quand même.
        if should_stop() or (ranked and (late or again)) or (late and again and (results or spent > 2 * hard_budget)):
            break
        progress(texts[0] % title, 5)
        more = bool(ranked)               # déjà de quoi lancer : la version française, si elle vient vite
        items = _within(DUB_WAIT, lister, vstream.search_url(title, cat)) if more \
            else _listed(lister, vstream.search_url(title, cat))
        for item in items:
            item['params'] = item.get('params') or vstream.params_of(item.get('path'))
            item['from_animes'] = work.anime and cat == vstream.CAT_ANIMES
        items = own_values(work, items)
        maybe = []
        fresh = [r for r in pick_results(work, items, prefs, near, maybe) if r.get('path') not in known]
        if work.last_resort and not ranked:
            if cat == vstream.CAT_MOVIES:
                maybe += short_titles(work, items)
            aside.update((r.get('path'), r) for r in maybe)
        if not fresh:
            continue
        known.update(r.get('path') for r in fresh)
        results += fresh
        _explore_all(fresh, explorer, prefs, near, over, should_stop, progress, parallel, texts,
                     0 if more else soft_budget, hard_budget, clock, sleep, quick_budget)
        ranked = sources.rank(list(explorer.found), prefs)[0]
        if _enough(work, ranked, prefs, near):
            break                 # sinon : autre catégorie (animé rangé ailleurs), puis titre court
    aside = [r for path, r in aside.items() if path not in known][:MAX_RESULTS]
    if not ranked and aside and not should_stop():
        # Rien de sûr nulle part, ou des pages sans lien : les titres mis de côté, signalés « unsure »
        # (jamais partagés).
        for item in aside:
            item['unsure'] = textmatch.strip_tags(item.get('label', ''))
        results += aside
        _explore_all(aside, explorer, prefs, near, over, should_stop, progress, parallel, texts,
                     soft_budget, hard_budget, clock, sleep, quick_budget)
    finished.set()
    ranked, dropped = sources.rank(list(explorer.found), prefs)
    return ranked, results, dropped


def _listed(lister, url):
    try:
        return lister(url) or []
    except Exception:
        return []


def _start(ask):
    """Pose une question à part. Renvoie de quoi l'attendre : réponse, ou None (trop tard, erreur)."""
    found = []

    def run():
        try:
            found.append(ask())
        except Exception:
            pass

    thread = threading.Thread(target=run)
    thread.daemon = True
    thread.start()

    def wait(seconds):
        thread.join(seconds)
        return found[0] if found else None
    return wait


def _within(seconds, lister, url):
    """Résultats d'une recherche s'ils arrivent à temps, sinon rien."""
    return _start(lambda: _listed(lister, url))(seconds) or []


def _enough(work, ranked, prefs, near):
    """Faut-il aussi demander l'autre catégorie ? Les sites d'animés passent les premiers et n'ont souvent que
    des versions sous-titrées ; la version française est chez les sites de séries, comme parfois le site
    de l'épisode précédent."""
    if not ranked or not work.anime:
        return bool(ranked)
    if near and near.get('lang') and near['lang'] not in linkpref.FRENCH \
            and linkpref.speaks(near['lang'], prefs.voice) is not False:
        return True                       # l'épisode précédent n'existait qu'en version sous-titrée
    if near and near.get('site'):
        return any(linkpref.same_site(c.get('site'), near) and not linkpref.other_language(c, near) for c in ranked)
    return not ranked[0]['foreign'] and linkpref.speaks(ranked[0].get('lang'), prefs.voice) is not False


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
    guess = all(item.get('unsure') for item in results)        # rien de sûr à attendre

    def usable(cand):
        return not cand['below_min'] and (guess or not cand.get('unsure'))

    def good_enough():
        ranked, _ = sources.rank(explorer.found, prefs)
        # (un film capté en salle ne fait pas arrêter : la vraie copie est peut-être chez le site d'après)
        good = [c for c in ranked if usable(c) and not c.get('cam') and c['path'] not in before]
        if prefs.french_first and len(good) < 3 * ENOUGH_GOOD:
            good = [c for c in good if not c['foreign']]      # 4 versions sous-titrées ne suffisent pas
        if prefs.voice and len(good) < 3 * ENOUGH_GOOD:
            good = [c for c in good if linkpref.speaks(c.get('lang'), prefs.voice) is not False]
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
        good = sum(1 for c in ranked if usable(c))
        waited = clock() - begin
        # Rien en français pour l'instant : quelques secondes de plus pour le trouver.
        patience = FOREIGN_WAIT if ranked and (ranked[0]['foreign'] or linkpref.speaks(
            ranked[0].get('lang'), prefs.voice) is False) else 0
        if awaited and waited < NEAR_WAIT and not any(
                linkpref.same_site(c.get('site'), near) and not c['below_min']
                and not linkpref.other_language(c, near) for c in ranked):
            if results:
                progress(status(len(ranked)), pct())
            sleep(0.5)
            continue                  # le site de l'épisode précédent n'a pas encore répondu
        if (waited > soft_budget + patience and good) or (waited > hard_budget and ranked):
            break                     # assez attendu : on lance avec ce qu'on a
        if waited > quick_budget and ranked and usable(ranked[0]) and sources.is_ideal(ranked[0], prefs, near=waited > 2 * quick_budget):
            break                     # la source idéale est là : inutile d'attendre les sites lents
        if results:
            progress(status(len(ranked)), pct())      # sites en cours, sources trouvées, pourcentage
        sleep(0.5)
