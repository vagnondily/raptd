# -*- coding: utf-8 -*-
"""Listes publiques iptv-org et rangement des chaînes. Sans dépendance à Kodi.

iptv-org (https://github.com/iptv-org/iptv) publie des listes M3U de chaînes diffusées
librement, rangées par catégorie, langue, pays, région, subdivision et ville :
  https://iptv-org.github.io/iptv/categories/news.m3u
  https://iptv-org.github.io/iptv/languages/fra.m3u
  https://iptv-org.github.io/iptv/countries/mg.m3u
  https://iptv-org.github.io/iptv/regions/afr.m3u
Chaque chaîne y porte tvg-id="Nom.cc@flux" (cc = pays), tvg-logo et group-title
(catégories séparées par « ; »). Raketa Flow s'en sert pour ranger la TV comme un bouquet :
pays favori en premier (Madagascar), puis par catégorie, numéros qui se suivent.
"""
import re

BASE = 'https://iptv-org.github.io/iptv/'

COUNTRIES = [
    ('mg', 'Madagascar'), ('fr', 'France'), ('re', 'La Réunion'), ('mu', 'Maurice'), ('km', 'Comores'),
    ('yt', 'Mayotte'), ('sc', 'Seychelles'), ('be', 'Belgique'), ('ch', 'Suisse'), ('lu', 'Luxembourg'),
    ('mc', 'Monaco'), ('ca', 'Canada'), ('sn', 'Sénégal'), ('ci', 'Côte d’Ivoire'), ('cm', 'Cameroun'),
    ('cd', 'RD Congo'), ('cg', 'Congo'), ('ga', 'Gabon'), ('bj', 'Bénin'), ('tg', 'Togo'), ('ml', 'Mali'),
    ('bf', 'Burkina Faso'), ('ne', 'Niger'), ('gn', 'Guinée'), ('ht', 'Haïti'), ('ma', 'Maroc'),
    ('dz', 'Algérie'), ('tn', 'Tunisie'), ('za', 'Afrique du Sud'), ('ng', 'Nigeria'), ('ke', 'Kenya'),
    ('us', 'États-Unis'), ('uk', 'Royaume-Uni'), ('es', 'Espagne'), ('it', 'Italie'), ('de', 'Allemagne'),
    ('pt', 'Portugal'), ('in', 'Inde'), ('cn', 'Chine'), ('jp', 'Japon'), ('int', 'International'),
]
# Noms des autres pays (groupes « Autres · … » et filtres de la TV) ; COUNTRIES reste la liste courte
# proposée pour ajouter des listes iptv-org.
COUNTRY_NAMES = dict(COUNTRIES + [
    ('ad', 'Andorre'), ('ae', 'Émirats arabes unis'), ('af', 'Afghanistan'), ('ag', 'Antigua-et-Barbuda'),
    ('ai', 'Anguilla'), ('al', 'Albanie'), ('am', 'Arménie'), ('ao', 'Angola'), ('ar', 'Argentine'),
    ('as', 'Samoa américaines'), ('at', 'Autriche'), ('au', 'Australie'), ('aw', 'Aruba'), ('az', 'Azerbaïdjan'),
    ('ba', 'Bosnie-Herzégovine'), ('bb', 'Barbade'), ('bd', 'Bangladesh'), ('bg', 'Bulgarie'), ('bh', 'Bahreïn'),
    ('bi', 'Burundi'), ('bm', 'Bermudes'), ('bn', 'Brunei'), ('bo', 'Bolivie'), ('bq', 'Pays-Bas caribéens'),
    ('br', 'Brésil'), ('bs', 'Bahamas'), ('bt', 'Bhoutan'), ('bw', 'Botswana'), ('by', 'Biélorussie'),
    ('bz', 'Belize'), ('cf', 'Centrafrique'), ('cl', 'Chili'), ('co', 'Colombie'), ('cr', 'Costa Rica'),
    ('cu', 'Cuba'), ('cv', 'Cap-Vert'), ('cw', 'Curaçao'), ('cy', 'Chypre'), ('cz', 'Tchéquie'),
    ('dj', 'Djibouti'), ('dk', 'Danemark'), ('dm', 'Dominique'), ('do', 'République dominicaine'),
    ('ec', 'Équateur'), ('ee', 'Estonie'), ('eg', 'Égypte'), ('eh', 'Sahara occidental'), ('er', 'Érythrée'),
    ('et', 'Éthiopie'), ('fi', 'Finlande'), ('fj', 'Fidji'), ('fo', 'Îles Féroé'), ('gd', 'Grenade'),
    ('ge', 'Géorgie'), ('gf', 'Guyane'), ('gh', 'Ghana'), ('gi', 'Gibraltar'), ('gl', 'Groenland'),
    ('gm', 'Gambie'), ('gp', 'Guadeloupe'), ('gq', 'Guinée équatoriale'), ('gr', 'Grèce'), ('gt', 'Guatemala'),
    ('gu', 'Guam'), ('gw', 'Guinée-Bissau'), ('gy', 'Guyana'), ('hk', 'Hong Kong'), ('hn', 'Honduras'),
    ('hr', 'Croatie'), ('hu', 'Hongrie'), ('id', 'Indonésie'), ('ie', 'Irlande'), ('il', 'Israël'), ('iq', 'Irak'),
    ('ir', 'Iran'), ('is', 'Islande'), ('jm', 'Jamaïque'), ('jo', 'Jordanie'), ('kg', 'Kirghizistan'),
    ('kh', 'Cambodge'), ('kn', 'Saint-Kitts-et-Nevis'), ('kp', 'Corée du Nord'), ('kr', 'Corée du Sud'),
    ('kw', 'Koweït'), ('ky', 'Îles Caïmans'), ('kz', 'Kazakhstan'), ('la', 'Laos'), ('lb', 'Liban'),
    ('lc', 'Sainte-Lucie'), ('li', 'Liechtenstein'), ('lk', 'Sri Lanka'), ('lr', 'Liberia'), ('ls', 'Lesotho'),
    ('lt', 'Lituanie'), ('lv', 'Lettonie'), ('ly', 'Libye'), ('md', 'Moldavie'), ('me', 'Monténégro'),
    ('mk', 'Macédoine du Nord'), ('mm', 'Birmanie'), ('mn', 'Mongolie'), ('mo', 'Macao'), ('mq', 'Martinique'),
    ('mr', 'Mauritanie'), ('ms', 'Montserrat'), ('mt', 'Malte'), ('mv', 'Maldives'), ('mw', 'Malawi'),
    ('mx', 'Mexique'), ('my', 'Malaisie'), ('mz', 'Mozambique'), ('na', 'Namibie'), ('nc', 'Nouvelle-Calédonie'),
    ('ni', 'Nicaragua'), ('nl', 'Pays-Bas'), ('no', 'Norvège'), ('np', 'Népal'), ('nz', 'Nouvelle-Zélande'),
    ('om', 'Oman'), ('pa', 'Panama'), ('pe', 'Pérou'), ('pf', 'Polynésie française'),
    ('pg', 'Papouasie-Nouvelle-Guinée'), ('ph', 'Philippines'), ('pk', 'Pakistan'), ('pl', 'Pologne'),
    ('pm', 'Saint-Pierre-et-Miquelon'), ('pr', 'Porto Rico'), ('ps', 'Palestine'), ('py', 'Paraguay'),
    ('qa', 'Qatar'), ('ro', 'Roumanie'), ('rs', 'Serbie'), ('ru', 'Russie'), ('rw', 'Rwanda'),
    ('sa', 'Arabie saoudite'), ('sd', 'Soudan'), ('se', 'Suède'), ('sg', 'Singapour'), ('si', 'Slovénie'),
    ('sk', 'Slovaquie'), ('sl', 'Sierra Leone'), ('sm', 'Saint-Marin'), ('so', 'Somalie'), ('sr', 'Suriname'),
    ('ss', 'Soudan du Sud'), ('st', 'Sao Tomé-et-Principe'), ('sv', 'Salvador'), ('sx', 'Saint-Martin'),
    ('sy', 'Syrie'), ('sz', 'Eswatini'), ('td', 'Tchad'), ('th', 'Thaïlande'), ('tj', 'Tadjikistan'),
    ('tl', 'Timor oriental'), ('tm', 'Turkménistan'), ('to', 'Tonga'), ('tr', 'Turquie'),
    ('tt', 'Trinité-et-Tobago'), ('tw', 'Taïwan'), ('tz', 'Tanzanie'), ('ua', 'Ukraine'), ('ug', 'Ouganda'),
    ('uy', 'Uruguay'), ('uz', 'Ouzbékistan'), ('va', 'Vatican'),
    ('vc', 'Saint-Vincent-et-les-Grenadines'), ('ve', 'Venezuela'), ('vg', 'Îles Vierges britanniques'),
    ('vi', 'Îles Vierges des États-Unis'), ('vn', 'Viêt Nam'), ('ws', 'Samoa'), ('xk', 'Kosovo'), ('ye', 'Yémen'),
    ('zm', 'Zambie'), ('zw', 'Zimbabwe'),
])
LANGUAGES = [
    ('fra', 'Français'), ('mlg', 'Malgache'), ('eng', 'Anglais'), ('ara', 'Arabe'), ('spa', 'Espagnol'),
    ('por', 'Portugais'), ('deu', 'Allemand'), ('ita', 'Italien'), ('swa', 'Swahili'), ('hin', 'Hindi'),
    ('zho', 'Chinois'), ('jpn', 'Japonais'),
]
REGIONS = [
    ('afr', 'Afrique'), ('ssa', 'Afrique subsaharienne'), ('eur', 'Europe'), ('amer', 'Amériques'),
    ('arab', 'Monde arabe'), ('asia', 'Asie'), ('int', 'International'),
]
# Catégories iptv-org -> libellé (français, anglais) et ordre dans le bouquet.
CATEGORIES = [
    ('general', 'Généralistes', 'General'), ('news', 'Info', 'News'), ('sports', 'Sport', 'Sports'),
    ('movies', 'Cinéma', 'Movies'), ('series', 'Séries', 'Series'), ('entertainment', 'Divertissement',
                                                                      'Entertainment'),
    ('kids', 'Jeunesse', 'Kids'), ('animation', 'Animation', 'Animation'), ('family', 'Famille', 'Family'),
    ('documentary', 'Documentaires', 'Documentary'), ('science', 'Sciences', 'Science'),
    ('culture', 'Culture', 'Culture'), ('education', 'Éducation', 'Education'), ('music', 'Musique', 'Music'),
    ('comedy', 'Humour', 'Comedy'), ('lifestyle', 'Art de vivre', 'Lifestyle'), ('cooking', 'Cuisine', 'Cooking'),
    ('travel', 'Voyage', 'Travel'), ('outdoor', 'Nature', 'Outdoor'), ('auto', 'Auto-moto', 'Auto'),
    ('classic', 'Classiques', 'Classic'), ('business', 'Économie', 'Business'), ('weather', 'Météo', 'Weather'),
    ('legislative', 'Institutions', 'Legislative'), ('public', 'Service public', 'Public'),
    ('religious', 'Religion', 'Religious'), ('shop', 'Téléachat', 'Shop'), ('relax', 'Détente', 'Relax'),
    ('interactive', 'Interactif', 'Interactive'), ('undefined', 'Autres', 'Other'),
]
OTHER = 'undefined'


def url(kind, code):
    """kind : 'countries', 'languages', 'categories', 'regions' ; code : 'mg', 'fra', 'news'…"""
    return '%s%s/%s.m3u' % (BASE, kind, code)


def choices(kind):
    """(code, libellé) proposés dans le sélecteur des réglages TV."""
    if kind == 'countries':
        return COUNTRIES
    if kind == 'languages':
        return LANGUAGES
    if kind == 'regions':
        return REGIONS
    return [(code, fr) for code, fr, _ in CATEGORIES if code not in ('undefined', 'interactive')]


def label_of(kind, code):
    return dict(choices(kind)).get(code, code)


_TVG_COUNTRY = re.compile(r'\.([a-z]{2})(?:@|$)', re.I)


_SOURCE_COUNTRY = re.compile(r'/countries/([a-z]{2})\.m3u', re.I)


_NAME_TO_CODE = None


def country_from_group(group):
    """« Madagascar », « France | Info »… -> code du pays si le groupe porte un nom de pays."""
    global _NAME_TO_CODE
    if _NAME_TO_CODE is None:
        english = {'madagascar': 'mg', 'france': 'fr', 'reunion': 're', 'mauritius': 'mu', 'comoros': 'km',
                   'seychelles': 'sc', 'belgium': 'be', 'switzerland': 'ch', 'morocco': 'ma',
                   'algeria': 'dz', 'tunisia': 'tn', 'senegal': 'sn', 'ivory coast': 'ci',
                   'cameroon': 'cm', 'south africa': 'za', 'united kingdom': 'uk', 'uk': 'uk',
                   'usa': 'us', 'united states': 'us', 'germany': 'de', 'spain': 'es', 'italy': 'it'}
        _NAME_TO_CODE = dict((_plain(name), code) for code, name in COUNTRY_NAMES.items())
        _NAME_TO_CODE.update(english)
    for part in re.split(r'[;|/]', group or ''):
        code = _NAME_TO_CODE.get(_plain(part).strip())
        if code and code != 'int':
            return code
    return ''


def country_of(channel):
    """Pays d'une chaîne : tvg-country, sinon le suffixe de tvg-id (« TVM.mg@SD » -> « mg »), sinon un
    groupe au nom d'un pays (« Madagascar »), sinon le pays de la liste (countries/mg.m3u)."""
    from .iptv import country_code
    attrs = channel.get('attrs') or {}
    country = (attrs.get('tvg-country') or '').split(';')[0].strip().lower()
    if country:
        return country_code(country)
    match = _TVG_COUNTRY.search(attrs.get('tvg-id', ''))
    if match:
        return country_code(match.group(1))
    return country_code(channel.get('country')) or country_from_group(attrs.get('group-title'))


def distinct_names(channels, favourites=(), lang='fr', owners=None):
    """Deux chaînes du même nom dans deux pays (TVM de Madagascar et de Malte) : celle d'un pays favori,
    sinon d'un pays voisin, garde le nom ; l'autre reçoit son pays (« TVM · Malte »). Favoris, chaînes
    masquées et test d'une chaîne se font par nom : sans ça, l'une était prise pour l'autre.
    Jamais d'après l'ordre de la liste : il change chaque nuit.
    owners : {nom: pays} déjà décidés (chaînes ★ ou masquées), même si celle de ce pays manque aujourd'hui."""
    from . import iptv
    favourites = [iptv.country_code(c) for c in favourites if c and c.strip()]
    near = NEAR.get(lang, ())

    def closeness(country):
        if not country:
            return (9, 0, '')              # sans pays connu : elle garde son nom de toute façon
        for rank, places in ((1, favourites), (2, near)):
            if country in places:
                return (rank, list(places).index(country), '')
        return (3, 0, country)
    given = owners or {}
    owners = dict(given)
    for channel in channels:
        name, country = iptv.channel_key(channel.get('name')), country_of(channel)
        if name and name not in given and (name not in owners or closeness(country) < closeness(owners[name])):
            owners[name] = country
    for channel in channels:
        if iptv.official(channel):               # direct officiel sur YouTube : garde toujours son nom
            owners[iptv.channel_key(channel.get('name'))] = country_of(channel)
    out = []
    for channel in channels:
        country = country_of(channel)
        owner = owners.get(iptv.channel_key(channel.get('name')))
        if country and owner and country != owner and not iptv.official(channel):
            place = COUNTRY_NAMES.get(country) if lang == 'fr' else ''
            channel = dict(channel, name='%s · %s' % (channel['name'], place or country.upper()))
        out.append(channel)
    return out


def source_country(url):
    """countries/mg.m3u d'iptv-org -> « mg » (les chaînes de la liste viennent de ce pays)."""
    from .iptv import country_code
    match = _SOURCE_COUNTRY.search(url or '')
    return country_code(match.group(1)) if match else ''


# Mots des groupes d'autres listes (« Actualités », « Movies HD », « Religious | Gospel »…) -> catégorie.
_GROUP_WORDS = [
    ('news', r'news|infos?|information|actualites?|noticias|nachrichten|journal'),
    ('sports', r'sports?|deportes|football|soccer|fight|racing|esports?'),
    ('movies', r'movies?|films?|cinemas?|cine|peliculas'),
    ('series', r'series|tv shows?|feuilletons?|telenovelas?'),
    ('kids', r'kids?|children|enfants?|jeunesse|cartoons?|junior|infantil'),
    ('animation', r'animation|animes?|dessins? animes?'),
    ('music', r'music|musique|musica|clips?|hits'),
    ('religious', r'religio\w*|church|eglise|islam\w*|christian\w*|gospel|catholi\w*|evangel\w*|quran|coran|'
                  r'bible|faith|spiritual\w*'),
    ('documentary', r'docs?|documentar\w*'),
    ('entertainment', r'entertainment|divertissement|variety|varietes|reality'),
    ('culture', r'culture|arts?'),
    ('education', r'education|educational|learning|school|ecole'),
    ('comedy', r'comedy|humou?r|comedie'),
    ('lifestyle', r'lifestyle|fashion'),
    ('cooking', r'cooking|cuisine|food|recettes?'),
    ('travel', r'travel|voyages?|tourism'),
    ('outdoor', r'outdoor|nature|animals?|animaux|wildlife|hunting|chasse|fishing|peche'),
    ('auto', r'auto|cars?|motors?|motorsports?'),
    ('business', r'business|economy|economie|finance|bourse'),
    ('weather', r'weather|meteo'),
    ('legislative', r'legislative|parliament|parlement|government|gouvernement|senat'),
    ('shop', r'shopping|teleachat|shop'),
    ('general', r'general|generalistes?'),
]
# Dans le nom de la chaîne, seulement des mots sans ambiguïté (« France Info », « Gospel TV »…).
_NAME_WORDS = [
    ('news', r'news|info|infos'), ('sports', r'sports?'), ('kids', r'kids|junior|cartoons?'),
    ('music', r'music|musique|hits'), ('religious', r'gospel|church|eglise|islam|quran|coran|bible'),
    ('movies', r'movies|cinema'), ('weather', r'weather|meteo'), ('cooking', r'cuisine|cooking'),
    ('documentary', r'docu\w*'),
]


def _plain(text):
    import unicodedata
    text = unicodedata.normalize('NFKD', text or '')
    return ''.join(c for c in text if not unicodedata.combining(c)).lower()


def _guess(text, table):
    text = _plain(text)
    for code, words in table:
        if re.search(r'(?<![a-z0-9])(?:%s)(?![a-z0-9])' % words, text):
            return code
    return None


def categories_of(channel):
    """Catégories iptv-org d'une chaîne (group-title « News;General »), en codes.
    Groupe inconnu : on devine avec les mots du groupe, puis du nom ; sinon « Autres »."""
    raw = (channel.get('attrs') or {}).get('group-title', '')
    known = dict((fr.lower(), code) for code, fr, _ in CATEGORIES)
    known.update((en.lower(), code) for code, _, en in CATEGORIES)
    known.update((code, code) for code, _, _ in CATEGORIES)
    out = []
    for part in re.split(r'[;|,/]', raw):
        code = known.get(part.strip().lower())
        if code and code not in out and code != OTHER:
            out.append(code)
    if not out:
        guess = _guess(raw, _GROUP_WORDS) or _guess(channel.get('name', ''), _NAME_WORDS)
        if guess:
            out.append(guess)
    return out or [OTHER]


def category_label(code, lang='fr'):
    for key, fr, en in CATEGORIES:
        if key == code:
            return fr if lang == 'fr' else en
    return code.capitalize()


def _category_rank(code):
    for index, (key, _, _) in enumerate(CATEGORIES):
        if key == code:
            return index
    return len(CATEGORIES)


def organize(channels, mode='category', favourite_countries=('mg',), lang='fr', country_names=None):
    """Range les chaînes et fixe leur groupe (group-title), comme un bouquet.

    mode : 'category' (Généralistes, Info, Sport…), 'country' (un groupe par pays) ou
           'source' (un groupe par liste, dans l'ordre des réglages).
    favourite_countries : leurs chaînes forment un groupe à part, en tête (ex. Madagascar).
    Renvoie une nouvelle liste ordonnée ; chaque chaîne reçoit 'group' et 'number'.
    """
    names = dict(COUNTRY_NAMES)
    names.update(country_names or {})
    from .iptv import country_code
    favourites = [country_code(c) for c in favourite_countries if c and c.strip()]
    source_order = []
    for channel in channels:
        if channel.get('source') not in source_order:
            source_order.append(channel.get('source'))
    ranked = []
    for index, channel in enumerate(channels):
        country = country_of(channel)
        category = categories_of(channel)[0]
        if country in favourites:
            group, key = names.get(country, country.upper()), (0, favourites.index(country), _category_rank(category))
        elif mode == 'country':
            group = names.get(country, country.upper()) if country else ('Autres pays' if lang == 'fr' else 'Other')
            key = (1, 0 if country else 1, group.lower(), _category_rank(category))
        elif mode == 'source':
            group = channel.get('source') or 'TV'
            key = (1, source_order.index(channel.get('source')), '')
        elif category == OTHER and country:
            # Sans catégorie connue : rangée par pays (« Autres · France ») plutôt qu'un seul grand groupe.
            group = '%s · %s' % (category_label(OTHER, lang), names.get(country, country.upper()))
            key = (1, _category_rank(OTHER), group.lower())
        else:
            group = category_label(category, lang)
            key = (1, _category_rank(category), '')
        out = dict(channel)
        out['group'] = group
        ranked.append((key, (channel.get('name') or '').lower(), index, out))
    ranked.sort(key=lambda entry: entry[:3])
    result = [entry[-1] for entry in ranked]
    for number, channel in enumerate(result, 1):
        channel['number'] = number
    return result


# Pays voisins (langue, région) testés juste après les pays favoris.
NEAR = {
    'fr': ('fr', 're', 'mu', 'km', 'sc', 'yt', 'be', 'ch', 'ca', 'lu', 'mc', 'sn', 'ci', 'cm', 'ma', 'tn', 'dz',
           'cd', 'cg', 'bj', 'bf', 'ga', 'gn', 'ml', 'ne', 'tg', 'ht', 'pf', 'nc', 'gp', 'mq', 'gf'),
    'en': ('uk', 'us', 'ie', 'ca', 'au', 'nz', 'za', 'mu', 'ng', 'ke', 'gh'),
}


def test_order(channels, favourite_countries=('mg',), lang='fr', limit=0, favourite_names=(), worked=()):
    """Chaînes à tester, dans l'ordre : chaînes favorites (★), pays favoris (Madagascar…), celles qui
    marchaient au dernier test (worked : empreintes), pays voisins, puis le reste. Sans ce rang, une
    chaîne qui marche sortait de la TV dès qu'une morte à retester lui prenait sa place.

    Une liste mondiale (11 000 chaînes) ne se teste pas en entier sur une petite box : au-delà de
    `limit`, les chaînes ne sont pas testées. Renvoie (à tester, laissées de côté)."""
    from . import iptv
    favourites = [iptv.country_code(c) for c in favourite_countries if c and c.strip()]
    near = NEAR.get(lang, ())
    starred = dict((iptv.channel_key(n.lstrip(u'\u2605 ')), i) for i, n in enumerate(favourite_names or ()))
    ranked = []
    for index, channel in enumerate(channels):
        country = country_of(channel)
        star = starred.get(iptv.channel_key(channel.get('name', '')))
        if star is not None:
            rank = (-1, star)      # jamais laissées de côté par le plafond
        elif iptv.official(channel):
            rank = (-1, len(starred))    # direct officiel sur YouTube : rien à tester, toujours gardé
        elif country in favourites:
            rank = (0, favourites.index(country))
        elif worked and iptv.url_key(channel.get('url')) in worked:
            rank = (0, len(favourites))
        elif country in near:
            rank = (1, near.index(country))
        elif not country:
            rank = (2, 0)          # liste perso sans pays : souvent la plus utile, avant le reste du monde
        else:
            rank = (3, 0)
        ranked.append((rank, index, channel))
    ranked.sort(key=lambda entry: entry[:2])
    ordered = [entry[-1] for entry in ranked]
    if limit and len(ordered) > limit:
        return ordered[:limit], ordered[limit:]
    return ordered, []


_HEADER_EPG = re.compile(r'(?:url-tvg|x-tvg-url|tvg-url)="([^"]+)"', re.I)


def header_epg(text):
    """Guides XMLTV annoncés dans l'en-tête #EXTM3U d'une liste (url-tvg, x-tvg-url)."""
    first = ''
    for line in (text or '').splitlines():
        if line.strip():
            first = line.strip()
            break
    if not first.startswith('#EXTM3U'):
        return []
    found = []
    for value in _HEADER_EPG.findall(first):
        for part in value.split(','):
            part = part.strip()
            if part and part not in found:
                found.append(part)
    return found
