# -*- coding: utf-8 -*-
"""2.24, recherche des liens : épisodes d'animés après la saison 1, titres avec une année, même titre pour
deux œuvres, apostrophes courbes, numéros écrits autrement, listes TV."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'plugin.video.raketaflow', 'resources', 'lib'))

from raketa import crawler, iptv, sources, textmatch, torrents, vstream  # noqa: E402


def _folder(label, path=None, **params):
    params = dict({'site': 'coflix', 'function': 'showHosters'}, **params)
    return {'label': label, 'path': path or vstream.url(t=label, **params), 'folder': True, 'params': params}


def _link(label='Uqload', host='uqload'):
    params = dict(site='cHosterGui', function='play', realHoster=host, sMediaUrl='https://x/%s' % label)
    return {'label': label, 'path': vstream.url(**params), 'folder': False, 'params': params}


def _find(work, tree, asked=None):
    """tree : {catégorie ou adresse: éléments}. Rend les libellés trouvés."""
    def lister(path):
        if asked is not None:
            asked.append(path)
        params = vstream.params_of(path)
        if params.get('sCat'):
            return tree.get((params['sCat'], params.get('searchtext')), tree.get(params['sCat'], []))
        return tree.get(path, [])
    ranked, _, _ = crawler.find_sources(work, lister, sources.Prefs(), parallel=1, sleep=lambda s: None)
    return [c['label'] for c in ranked]


def test_an_anime_keeps_its_season_even_when_vstream_says_season_one():
    # vStream écrit « saison 1 » quand le site ne donne que le numéro de l'épisode.
    show = _folder('[S02] L\'Attaque des Titans (VF)', sSeason='2')
    good = _folder('L\'Attaque des Titans S01E05', sSeason='1', sEpisode='5')
    other = _folder('L\'Attaque des Titans S01E06', sSeason='1', sEpisode='6')
    tree = {vstream.CAT_ANIMES: [show], show['path']: [other, good], good['path']: [_link('bon')],
            other['path']: [_link('mauvais')]}
    work = crawler.Work('episode', 'L\'Attaque des Titans', season=2, episode=5, anime=True)
    assert _find(work, tree) == ['bon']
    # Le dossier de la saison 1 n'est pas pris pour la saison 2.
    first = _folder('[S01] L\'Attaque des Titans (VF)', sSeason='1')
    assert _find(work, dict(tree, **{vstream.CAT_ANIMES: [first], first['path']: [good]})) == []


def test_an_absolute_episode_number_is_found():
    show = _folder('One Piece (VOSTFR)')
    good = _folder('One Piece S01E1071', sSeason='1', sEpisode='1071')
    tree = {vstream.CAT_ANIMES: [show], show['path']: [good], good['path']: [_link('bon')]}
    assert _find(crawler.Work('episode', 'One Piece', season=21, episode=1071, anime=True), tree) == ['bon']


def test_an_episode_called_by_its_name_is_found_by_its_address():
    show = _folder('Breaking Bad')
    pilot = _folder('Pilote', siteUrl='resolve?tmdb=1396&type=tv&season=1&episode=1&tid=2')
    third = _folder('Episode 3', sSeason='1', sEpisode='3', siteUrl='resolve?type=tv&season=2&episode=3')
    tree = {vstream.CAT_SERIES: [show], show['path']: [pilot, third], pilot['path']: [_link('pilote')],
            third['path']: [_link('troisieme')]}
    assert _find(crawler.Work('episode', 'Breaking Bad', season=1, episode=1), tree) == ['pilote']
    assert _find(crawler.Work('episode', 'Breaking Bad', season=2, episode=3), tree) == ['troisieme']


def test_a_number_of_the_title_is_not_its_year():
    for title, year in (('Blade Runner 2049', 2017), ('2012', 2009), ('Wonder Woman 1984', 2020),
                        ('2001 : L\'Odyssée de l\'espace', 1968), ('1917', 2019)):
        work = crawler.Work('movie', title, year=year)
        for item in (_folder(title), _folder('%s (%d)' % (title, year)), _folder(title, sYear=str(year))):
            assert crawler.pick_results(work, [item]), item['label']
        assert not crawler.pick_results(work, [_folder('%s (%d)' % (title, year - 30))])
    assert textmatch.find_year('Dune (2021)') == 2021


def test_two_shows_with_the_same_title_are_not_mixed():
    live = _folder('One Piece', sTmdbId='111110')
    anime = _folder('One Piece', sTmdbId='37854')
    work = crawler.Work('episode', 'One Piece', tmdb='37854', season=1, episode=5, anime=True)
    assert crawler.pick_results(work, [live, anime]) == [anime]
    assert crawler.pick_results(work, [_folder('One Piece', sTmdbId='0')])      # site sans identifiant
    assert work.search_cats()[0] == vstream.CAT_ANIMES                          # sites d'animés d'abord


def test_the_other_category_is_searched_when_the_first_has_no_link():
    empty, good = _folder('Naruto', path='plugin://a'), _folder('Naruto S01E02', path='plugin://b',
                                                               sSeason='1', sEpisode='2')
    show = _folder('Naruto', path='plugin://c')
    tree = {vstream.CAT_SERIES: [empty], vstream.CAT_ANIMES: [show], 'plugin://a': [], 'plugin://c': [good],
            'plugin://b': [_link('bon')]}
    assert _find(crawler.Work('episode', 'Naruto', season=1, episode=2), tree) == ['bon']


def test_a_long_title_is_searched_again_without_its_subtitle():
    work = crawler.Work('episode', 'Demon Slayer: Kimetsu no Yaiba', season=1, episode=1, anime=True)
    assert [t for t, _ in work.searches()] == ['Demon Slayer: Kimetsu no Yaiba'] * 2 + ['Demon Slayer'] * 2
    assert len(crawler.Work('movie', 'Dune').searches()) == 1
    assert len(crawler.Work('movie', 'M : le maudit').searches()) == 1          # titre court trop vague


def test_titles_that_look_like_a_menu_entry_are_opened():
    show = _folder('Search Party')
    season = _folder('S01 Search Party', sSeason='1')
    episode = _folder('Search Party S01E01', sSeason='1', sEpisode='1')
    tree = {vstream.CAT_SERIES: [show], show['path']: [_folder('Page suivante >>>'), season],
            season['path']: [episode], episode['path']: [_link('bon')]}
    assert _find(crawler.Work('episode', 'Search Party', season=1, episode=1), tree) == ['bon']


def test_the_same_title_written_differently():
    same = textmatch.title_similarity
    for ours, theirs in ((u'L\u2019Odyss\xe9e', "L'Odyss\xe9e"), (u'Alien\xb3', 'Alien 3'), (u'C\u0153ur', 'Coeur'),
                         ('Deadpool & Wolverine', 'Deadpool and Wolverine'), ('Rocky II', 'Rocky 2 VF'),
                         ("Avatar : La Voie de l'eau", "Avatar 2 : La Voie de l'eau"), ('1923', 'S01 1923')):
        assert same(ours, theirs, numbers=ours != '1923') >= 0.9, ours
    # … et les suites restent d'autres films.
    for ours, theirs in (('Dune', 'Dune 2'), ('Toy Story 2', 'Toy Story 4'), ('Rocky II', 'Rocky III'),
                         ('Retour vers le futur', 'Retour vers le futur 2'), ('Alien', u'Alien\xb3')):
        assert same(ours, theirs, numbers=True) < crawler.MIN_SIMILARITY, ours


def test_special_episodes_keep_their_season():
    assert crawler.Work('episode', 'Dark', season='0', episode='1').season == 0
    assert crawler.Work('episode', 'Dark', season=0, episode=1).season == 0
    assert crawler.Work('movie', 'Dark').season is None


def test_a_torrent_of_the_next_episode_is_refused():
    info = {'kind': 'episode', 'show': 'Jujutsu Kaisen', 'season': 2, 'episode': 7}
    def reason(name):
        return torrents.analyse({'name': name}, info).get('reason', torrents.analyse({'name': name}, info))
    ok = reason('[SubsPlease] Jujutsu Kaisen S2 - 07 (1080p)')
    bad = reason('[SubsPlease] Jujutsu Kaisen S2 - 08 (1080p)')
    assert ok != bad


# --- Listes TV ----------------------------------------------------------------------------------------

def test_options_written_before_extinf_are_kept():
    text = '#EXTM3U\n#KODIPROP:inputstream=inputstream.adaptive\n#EXTINF:-1,A\nhttp://a\n#EXTINF:-1,B\nhttp://b\n'
    first, second = iptv.parse_m3u(text)
    assert first['extras'] == ['#KODIPROP:inputstream=inputstream.adaptive'] and second['extras'] == []


def test_whole_headers_and_names_reach_the_player(tmp_path):
    agent = 'Mozilla/5.0 (X11; Linux) Chrome/120'
    path = str(tmp_path / 'tv.m3u')
    iptv.write_m3u([{'name': 'La "8", ON', 'url': 'http://a', 'attrs': {},
                     'extras': ['#EXTVLCOPT:http-user-agent=' + agent, '#EXTVLCOPT:http-referrer=https://b/']}], path)
    text = open(path, encoding='utf-8').read()
    assert '#KODIPROP:http-user-agent=%s\n' % agent in text        # IPTV Simple coupait #EXTVLCOPT à l'espace
    assert '#EXTVLCOPT:http-referrer=https://b/\n' in text
    assert text.splitlines()[1].endswith(',La \'8\', ON')
    channel = iptv.parse_m3u(text)[0]
    assert iptv.channel_headers(channel)[1] == {'User-Agent': agent, 'Referer': 'https://b/'}   # testée pareil
