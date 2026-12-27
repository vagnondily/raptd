# -*- coding: utf-8 -*-
"""Analyse de texte sans dépendance à Kodi : titres, langues, qualités, saisons."""
import re
import unicodedata

_TAGS = re.compile(r'\[/?(?:COLOR|B|I|UPPERCASE|LOWERCASE|CAPITALIZE|LIGHT|CR)[^\]]*\]', re.I)


_REAL_TAGS = re.compile(r'\[/?(?:COLOR(?:[ =][^\]]*)?|B|I|UPPERCASE|LOWERCASE|CAPITALIZE|LIGHT|CR)\]', re.I)


def unframe(text):
    """« [BDRip 1080p] », « [Integrale] » : ce qu'un site écrit entre crochets, sans le prendre pour une balise de
    Kodi ([B], [I]…)."""
    return re.sub(r'[\[\]]', ' ', _REAL_TAGS.sub('', text or ''))


def strip_tags(text):
    """Retire les balises Kodi ([COLOR], [B]…) d'un libellé."""
    text = text or ''
    return (_TAGS.sub('', text).replace('[CR]', ' ') if '[' in text else text).strip()


_CURLY = re.compile(u'[\u2018\u2019\u02bc\xb4`\xb7\u2010-\u2015\u2026]')
_POWERS = re.compile(u'([\xb2\xb3\xb9])')


# Sigles : « S.W.A.T. », « E.T. » (en majuscules, et pas au milieu d'un nom écrit avec des points,
# « Il.Y.A.Longtemps »), et le titre « 9-1-1 » : un site sur deux les écrit d'un seul tenant.
_INITIALS = re.compile(r'(?<![\w.])(?:[A-Z](?:\.[A-Z])+|[A-Za-z](?:\.[A-Za-z]){2,})(?![^\W_])')   # (« S.h.i.e.l.d. »)
_DIGITS = re.compile(r'(?<![\w-])(\d)-(\d)-(\d)(?![\w-])')
_COUNTED = re.compile(r'(?:saisons?|seasons?|[e\xe9]pisodes?|\bs|\bep?)\W*$', re.I)


_LETTERS = re.compile('[a-z0-9]+')


def _one_word(match):
    if _COUNTED.search(match.string[:match.start()]):
        return match.group()              # « Saisons 1-2-3 »
    return ''.join(match.groups())


def fold(text):
    """Minuscules, sans accents, ponctuation remplacée par des espaces.

    L'apostrophe courbe (« L’Odyssée »), les tirets longs et « ³ » (« Alien³ ») deviennent des espaces ou
    des chiffres à part : retirés, ils collaient les mots et le bon titre n'était pas reconnu."""
    text = strip_tags(text)
    if '.' in text or '-' in text:
        text = _INITIALS.sub(lambda match: match.group().replace('.', ''), text)
        text = _DIGITS.sub(_one_word, text)
    if not text.isascii():
        text = _POWERS.sub(r' \1', _CURLY.sub(' ', text))
        for letter, plain in ((u'\u0153', 'oe'), (u'\u0152', 'oe'), (u'\xe6', 'ae'), (u'\xc6', 'ae')):
            text = text.replace(letter, plain)
        text = unicodedata.normalize('NFKD', text).encode('ascii', 'ignore').decode('ascii')
    return ' '.join(_LETTERS.findall(text.lower().replace('&', ' et ')))


_NOISE = re.compile(
    r'\b(?:saison(?: \d{1,2})?|season(?: \d{1,2})?|s\d{1,2}(?:e\d{1,3})?|episode(?: \d{1,4})?|ep|e\d{1,3}|'
    r'vf|vff|vfq|vostfr|vost|vo|multi|'
    r'truefrench|french|fr|1080p|720p|480p|2160p|4k|uhd|hd|sd|hdlight|webrip|web|dl|bluray|cam|ts|'
    r'hdcam|dvdrip|bdrip|brrip|hdrip|x26[45]|h26[45]|hevc|integrale|complete|streaming|film|serie|anime)\b')
_YEAR = re.compile(r'\b(19[2-9]\d|20[0-4]\d)\b')


def core_title(text):
    """Titre réduit à l'essentiel, pour comparer un résultat de site à l'œuvre cherchée."""
    text = fold(text)
    text = _YEAR.sub(' ', text)
    text = _NOISE.sub(' ', text)
    return re.sub(r'\s+', ' ', text).strip()


def _loose_core(text):
    """Titre fait d'une année ou d'un mot « technique » (« 2012 », « 1984 », « Cam ») : on garde
    le premier mot, on retire les années et mots techniques qui suivent."""
    # « S01 1923 » : la saison écrite devant par le site n'est pas le premier mot du titre.
    words = re.sub(r'^s\d{1,2}(?:e\d{1,3})? ', '', fold(text)).split()
    return ' '.join(w for i, w in enumerate(words)
                    if i == 0 or not (_YEAR.fullmatch(w) or _NOISE.fullmatch(w)))


ROMAN = {'ii': '2', 'iii': '3', 'iv': '4', 'vi': '6', 'vii': '7', 'viii': '8', 'ix': '9'}


# « Deuxième partie », « 2ème volet », « Part Two » : un numéro, comme « Dune 2 ».
_PIECE = r'(?:partie|volet|chapitre|part|chapter)'
_ORDINAL = re.compile(r'\b(?:(premiere?|1ere?|1re|first)|(deuxieme|seconde?|2eme|2nde?|2e)|(troisieme|3eme|3e|third))'
                      r'(?= %s\b)' % _PIECE)
_COUNT = re.compile(r'\b(%s) (?:(un|one|i)|(deux|two)|(trois|three))\b' % _PIECE)
_FIRST_PART = re.compile(r'\b(?:1 (?:partie|volet|chapitre)|(?:partie|volet|chapitre) 1)\b')


_SAME = {'and': 'et', 'part': 'partie', 'chapter': 'chapitre'}


def _alike(core):
    """Écritures différentes d'un même titre : « and » / « & », « Rocky II » / « Rocky 2 »,
    « Dune : Deuxième partie » / « Dune 2 »."""
    core = _ORDINAL.sub(lambda match: str(match.lastindex), core)
    core = _COUNT.sub(lambda match: '%s %s' % (match.group(1), match.lastindex - 1), core)
    return ' '.join(_SAME.get(w) or ROMAN.get(w, w) for w in core.split())


def _numbers(text):
    """Numéros d'un titre (« Toy Story 2 » -> {'2'}), années et saisons à part."""
    text = _alike(_NOISE.sub(' ', _YEAR.sub(' ', fold(text))))
    return set(re.findall(r'\b\d{1,3}\b', text))


def _numbered_subtitle(a, b):
    """« Avatar 2 : La Voie de l'eau » et « Avatar : La Voie de l'eau » : même film, un site a ajouté le
    numéro au milieu. (« Retour vers le futur 2 » finit par son numéro : c'est un autre film.)"""
    def bare(core):
        words = core.split()
        spots = [i for i, w in enumerate(words) if w.isdigit()]
        return [w for w in words if not w.isdigit()], bool(spots) and spots[-1] == len(words) - 1
    (wa, last_a), (wb, last_b) = bare(a), bare(b)
    if wa != wb or last_a or last_b:
        return False
    # Il faut un vrai sous-titre après le numéro : « Sonic 2, le film » n'est pas « Sonic, le film ».
    after = re.split(r'\b\d+\b', a if re.search(r'\b\d+\b', a) else b)[-1].split()
    return len(wa) >= 2 and any(len(w) > 2 and w not in ('les', 'des', 'une', 'the', 'film', 'movie') for w in after)


def _after_the_number(plain, numbered):
    """« Le Retour du Jedi » et « Star Wars : Episode VI - Le Retour du Jedi » : le site a écrit la saga
    devant. (« Rocky » et « Rocky 2 » : le titre est avant le numéro, c'est un autre film.)"""
    a, b = plain.split(), numbered.split()
    spots = [i for i, w in enumerate(b) if w.isdigit()]
    if len(a) < 2 or (len(a) == 2 and a[0] in ('le', 'la', 'les', 'l', 'un', 'une', 'the', 'a')):
        return False                      # « La Mission » n'est pas « Rambo II : La Mission »
    return bool(spots) and not any(w.isdigit() for w in a) and b[spots[-1] + 1:] == a


def title_words(text):
    """Mots d'un titre, sans année ni mots techniques."""
    return _alike(core_title(text)).split()


def title_numbers(text):
    return _numbers(text)


def find_year(text, title=''):
    """Année écrite dans un libellé. title : œuvre cherchée, dont l'année fait partie du titre
    (« Blade Runner 2049 », « 2012 ») ne compte pas."""
    mine = set(_YEAR.findall(fold(title))) if title else ()
    years = [y for y in _YEAR.findall(strip_tags(text or '')) if y not in mine]
    if not years:
        return None
    return int(years[-1] if title else years[0])


def title_similarity(wanted, candidate, numbers=False):
    """Score entre 0 et 1 : 1 = même titre, 0 = rien à voir.

    numbers=True (films) : les numéros comptent, « Toy Story 2 » n'est pas « Toy Story 4 » et
    « Dune » n'est pas « Dune 2 »."""
    score = _similarity(wanted, candidate, numbers)
    if score < 0.9 and _INITIALS.search(strip_tags(wanted)) and _INITIALS.search(strip_tags(candidate)):
        # Le même sigle des deux côtés compte pour plus d'un mot : « Marvel : Les Agents du S.H.I.E.L.D. »
        # et « Marvel's Agents of S.H.I.E.L.D. ».
        score = max(score, _similarity(letters_apart(wanted), letters_apart(candidate), numbers))
    return score


def letters_apart(text):
    return _INITIALS.sub(lambda match: match.group().replace('.', ' '), strip_tags(text))


def _similarity(wanted, candidate, numbers):
    a = core_title(wanted) or _loose_core(wanted)
    b = core_title(candidate) or _loose_core(candidate)
    a, b = _alike(a), _alike(b)
    if not a or not b:
        return 0.0
    if numbers:
        na, nb = _numbers(wanted), _numbers(candidate)
        # « Dune : Première partie » s'écrit aussi « Dune » : ce 1 ne compte que face à un autre numéro.
        opening = (_FIRST_PART.search(a) and na - {'1'} == nb) or (_FIRST_PART.search(b) and nb - {'1'} == na)
        if na != nb and not opening:
            if na and nb:
                return 0.0
            if _after_the_number(a, b) or _after_the_number(b, a):
                return _plain_similarity(a, b)
            return 0.9 if _numbered_subtitle(a, b) else min(0.5, _plain_similarity(a, b))
    score = _plain_similarity(a, b)
    if score == 1.0 and _repeats(a) != _repeats(b):
        # « Beetlejuice Beetlejuice » n'est pas « Beetlejuice » (mais « Joker (Joker) » est « Joker »).
        plain = _alike(core_title(re.sub(r'\([^)]*\)|\[[^\]]*\]', ' ', strip_tags(candidate))))
        score = 1.0 if plain == a else 0.5
    return score


def _repeats(core):
    """Mots écrits plusieurs fois (petits mots à part)."""
    words = sorted(w for w in core.split() if len(w) > 3)
    return [w for i, w in enumerate(words) if i and words[i - 1] == w]


def _plain_similarity(a, b):
    if a == b:
        return 1.0
    ta, tb = set(a.split()), set(b.split())
    common = len(ta & tb)
    if not common:
        return 0.0
    jaccard = common / float(len(ta | tb))
    # « Dune » contre « Dune deuxième partie » : un titre contient l'autre.
    if (' %s ' % a) in (' %s ' % b) or (' %s ' % b) in (' %s ' % a):
        jaccard = max(jaccard, 0.75 if len(ta) > 1 or len(tb) == 1 else 0.6)
    return round(jaccard, 3)


# --- Saisons et épisodes -------------------------------------------------------------

_SXE = re.compile(r'\bs(\d{1,2})\s*[ex]\s*(\d{1,3})\b|\b(\d{1,2})x(\d{2,3})\b', re.I)
_SEASON = re.compile(r'\b(?:saison|season|s)\s*(\d{1,2})\b', re.I)
_EPISODE = re.compile(r'\b(?:episode|ep|e)\s*(\d{1,3})\b', re.I)


def season_episode(text):
    """Renvoie (saison, épisode) trouvés dans un libellé, None pour l'inconnu."""
    flat = fold(text)
    match = _SXE.search(flat)
    if match:
        if match.group(1):
            return int(match.group(1)), int(match.group(2))
        return int(match.group(3)), int(match.group(4))
    season = _SEASON.search(flat)
    episode = _EPISODE.search(flat)
    return (int(season.group(1)) if season else None,
            int(episode.group(1)) if episode else None)


# --- Langue et qualité -------------------------------------------------------------

LANGS = ('multi', 'vf', 'vostfr', 'vo')

_LANG_RULES = (
    # (« Multi-Subs » : plusieurs sous-titres ; « Dual Audio » : japonais ou hindi, et anglais. Pas du français.)
    ('multi', re.compile(r'\bmulti\b(?! *(?:subs?|subbed|subtitles?|sous)\b)|'
                         r'\bvf\s*(?:\+|et)\s*vo|\bvo\s*(?:\+|et)\s*vf')),
    ('vostfr', re.compile(r'\bvostfr\b|\bvost\b|\bvosta\b|\bsub\s*fr|\bsous titre|\bvo\s*st')),
    ('vf', re.compile(r'\bvff\b|\bvfq\b|\bvfi\b|\bvf\b|\btruefrench\b|\bfrench\b|\bversion francaise\b')),
    ('vo', re.compile(r'\bvo\b|\bvoa\b|\benglish\b|\bvost?en\b')),
)


def detect_lang(text):
    flat = fold(text)
    for lang, rule in _LANG_RULES:
        if rule.search(flat):
            return lang
    return None


_CAM = re.compile(
    r'\b(?:hd)?cam(?:rip)?\b|\bhq\s*cam\b|\btelesync\b|\bhd\s*ts\b|\bhdts\b|\bts\b|\bhdtc\b|\btc\b|\btelecine\b|'
    r'\bscreener\b|\bdvdscr\b|\bscr\b|\bqualite cam\b|\bversion cine(?:ma)?\b')

_QUALITY_RULES = (
    (2160, re.compile(r'\b2160p\b|\b4k\b|\buhd\b')),
    (1440, re.compile(r'\b1440p\b|\b2k\b')),
    (1080, re.compile(r'\b1080[pi]\b|\bfhd\b|\bfull\s*hd\b|\bbluray\b|\bblu ray\b|\bremux\b')),
    (720, re.compile(r'\b720p\b|\bhd\b|\bhdlight\b|\bhd light\b|\bweb\s*dl\b|\bwebrip\b|\bhdrip\b|\bhdtv\b|\bweb\b')),
    (576, re.compile(r'\b576p\b')),
    (480, re.compile(r'\b480p\b|\bsd\b|\bdvdrip\b|\bdvd\b|\bxvid\b|\br5\b')),
    (360, re.compile(r'\b360p\b|\b240p\b|\bld\b')),
)


_DOLBY_VISION = re.compile(r'\bdolby ?vision\b|\bdovi\b|\bdv\b')
_HDR = re.compile(r'\bhdr(?: ?10(?: ?plus)?)?\b|\bhdr10p\b|\bhlg\b')
_ATMOS = re.compile(r'\batmos\b')
_SURROUND = re.compile(r'\b[57] 1\b|\bddp? ?[57] ?1\b|\bddp\b|\be ?ac ?3\b|\bdts(?: ?hd)?(?: ?ma)?\b|\btruehd\b|'
                       r'\bdolby digital(?: plus)?\b|\bac3\b')


def detect_premium(text):
    """Image et son « premium » annoncés : ('dv' | 'hdr' | None, 'atmos' | '5.1' | None)."""
    flat = fold(text)
    video = 'dv' if _DOLBY_VISION.search(flat) else ('hdr' if _HDR.search(flat) else None)
    audio = 'atmos' if _ATMOS.search(flat) else ('5.1' if _SURROUND.search(flat) else None)
    return video, audio


def detect_quality(text):
    """Renvoie (hauteur en pixels ou None, est_une_capture_en_salle)."""
    flat = fold(text)
    is_cam = bool(_CAM.search(flat))
    for height, rule in _QUALITY_RULES:
        if rule.search(flat):
            return height, is_cam
    return None, is_cam
