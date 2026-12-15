# -*- coding: utf-8 -*-
"""Sous-titres automatiques : quand en mettre, lesquels, et quels résultats en ligne essayer."""
from raketa import subs


def test_audio_language_from_track_then_from_version_tag():
    assert subs.audio_in('fr', 'fre') is True
    assert subs.audio_in('fr', 'fr-FR') is True
    assert subs.audio_in('fr', 'eng') is False
    assert subs.audio_in('fr', 'und', 'vf') is True          # piste sans langue : on croit l'étiquette
    assert subs.audio_in('fr', '', 'multi') is True
    assert subs.audio_in('fr', '', 'vo') is False
    assert subs.audio_in('fr', '', '') is None
    assert subs.audio_in('en', 'eng') is True
    assert subs.audio_in('en', '', 'vf') is False


def test_french_audio_means_no_subtitles_in_auto_mode():
    assert subs.decide(subs.AUTO, 'fr', 'fre', 'vf', 3) == 'off'
    assert subs.decide(subs.AUTO, 'fr', '', 'vf', None) == 'off'


def test_foreign_audio_uses_the_video_track_then_searches_online():
    assert subs.decide(subs.AUTO, 'fr', 'eng', 'vo', 2) == 'embedded'
    assert subs.decide(subs.AUTO, 'fr', 'jpn', '', None) == 'search'


def test_vostfr_from_a_streaming_site_is_left_alone():
    # Sous-titres incrustés dans l'image : pas de seconde couche.
    assert subs.decide(subs.AUTO, 'fr', '', 'vostfr', None) == 'keep'
    # Un MKV VOSTFR avec une vraie piste française : on l'active.
    assert subs.decide(subs.AUTO, 'fr', 'jpn', 'vostfr', 4) == 'embedded'


def test_unknown_audio_does_nothing_in_auto_mode():
    assert subs.decide(subs.AUTO, 'fr', 'und', '', None) == 'keep'


def test_always_and_never_modes():
    assert subs.decide(subs.ALWAYS, 'fr', 'fre', 'vf', None) == 'search'
    assert subs.decide(subs.ALWAYS, 'fr', 'fre', 'vf', 1) == 'embedded'
    assert subs.decide(subs.NEVER, 'fr', 'eng', 'vo', 1) == 'off'


def test_pick_embedded_prefers_full_subtitles_over_forced_and_sdh():
    streams = [
        {'index': 0, 'language': 'eng', 'name': ''},
        {'index': 1, 'language': 'fre', 'name': 'Forced', 'isforced': True},
        {'index': 2, 'language': 'fre', 'name': 'SDH', 'isimpaired': True},
        {'index': 3, 'language': 'fre', 'name': 'Complets'},
    ]
    assert subs.pick_embedded(streams, 'fr') == 3
    assert subs.pick_embedded(streams, 'fr', forced=True) == 1
    assert subs.pick_embedded(streams[:3], 'fr') == 2
    assert subs.pick_embedded(streams[:1], 'fr') is None
    assert subs.pick_embedded(streams, 'en') == 0


def test_search_url_follows_kodi_subtitle_protocol():
    url = subs.search_url('fr')
    assert url.startswith('plugin://service.subtitles.a4ksubtitles/?action=search&')
    assert 'languages=French%2CEnglish' in url
    assert url.endswith('preferredlanguage=French')
    assert 'English' not in subs.search_url('fr', fallback=False)


def test_results_are_tried_in_my_language_first_then_the_fallback():
    items = [
        {'label': 'English', 'file': 'plugin://a/?action=download&service_name=podnadpisi&x=1'},
        {'label': 'French', 'file': 'plugin://a/?action=download&service_name=opensubtitles&x=2'},
        {'label': 'Spanish', 'file': 'plugin://a/?action=download&service_name=subdl&x=3'},
        {'label': 'French', 'file': 'plugin://a/?action=download&service_name=subdl&x=4'},
    ]
    picked = subs.pick_results(items, 'fr')
    assert [i['file'][-3:] for i in picked] == ['x=2', 'x=4', 'x=1']
    assert len(subs.pick_results(items, 'fr', fallback=False)) == 2
    assert subs.provider(picked[0]['file']) == 'OpenSubtitles'
    assert subs.provider(picked[1]['file']) == 'SubDL'


def test_imdb_id_is_read_from_tmdb_external_ids():
    from raketa import suggest
    assert suggest.parse_imdb({'imdb_id': 'tt0903747', 'tvdb_id': 81189}) == 'tt0903747'
    assert suggest.parse_imdb({'imdb_id': None}) == ''
    assert suggest.parse_imdb({'imdb_id': '12345'}) == ''


def test_every_tmdb_row_tells_vstream_what_to_load():
    # Sans siteUrl, les listes TMDB de vStream interrogent une adresse vide et restent vides.
    from raketa import catalog
    for name, url in catalog.ROWS.items():
        if 'site=themoviedb_org' in url:
            assert 'siteUrl=' in url, name


def test_tmdb_details_give_imdb_and_light_images():
    from raketa import suggest
    found = suggest.parse_details({'poster_path': '/p.jpg', 'backdrop_path': '/b.jpg',
                                   'external_ids': {'imdb_id': 'tt1234567'}})
    assert found['imdb'] == 'tt1234567'
    assert found['art']['poster'] == 'https://image.tmdb.org/t/p/w342/p.jpg'
    assert found['art']['fanart'] == found['art']['landscape'] == 'https://image.tmdb.org/t/p/w780/b.jpg'
    empty = suggest.parse_details({})
    assert empty['imdb'] == '' and empty['art'] == {} and empty['plot'] == '' and 'saga' not in empty
    full = suggest.parse_details({'overview': 'Résumé', 'release_date': '2026-07-29', 'runtime': 132,
                                  'genres': [{'name': 'Action'}, {'name': 'Aventure'}], 'vote_average': 7.46})
    assert (full['plot'], full['year'], full['runtime'], full['genres'], full['rating']) == \
        ('Résumé', '2026', 132, ['Action', 'Aventure'], 7.5)
    show = suggest.parse_details({'first_air_date': '2019-01-01', 'episode_run_time': [45]})
    assert show['year'] == '2019' and show['runtime'] == 45


def test_repaired_art_keeps_the_row_order(tmp_path):
    from raketa import store
    s = store.ResumeStore(str(tmp_path / 'r.json'))
    s.update('a', position=100, total=1000)
    before = s.get('a')['updated']
    s.set_art('a', {'fanart': 'f'})
    assert s.get('a')['art'] == {'fanart': 'f'} and s.get('a')['updated'] == before


def test_settings_are_written_from_a_fresh_copy():
    # Un Addon() gardé en mémoire réécrit TOUT le fichier de réglages à chaque setSetting :
    # le service effaçait ainsi les choix faits par l'utilisateur. Toute écriture passe donc
    # par kodi.set_setting, qui relit les réglages juste avant.
    import glob
    import os
    import re
    here = os.path.join(os.path.dirname(__file__), '..', 'plugin.video.raketaflow', 'resources', 'lib', 'raketa')
    offenders = []
    for path in glob.glob(os.path.join(here, '*.py')):
        text = open(path, encoding='utf-8').read()
        if os.path.basename(path) == 'kodi.py':
            text = text.replace('fresh.setSetting(', '')
        if re.search(r'kodi\.ADDON\.setSetting\(|\bADDON\.setSetting\(', text):
            offenders.append(os.path.basename(path))
    assert offenders == []


def test_back_saves_addon_settings():
    import os
    import xml.etree.ElementTree as ET
    path = os.path.join(os.path.dirname(__file__), '..', 'skin.raketaflow', '1080i', 'DialogAddonSettings.xml')
    root = ET.parse(path).getroot()
    controls = {c.get('id'): c for c in root.iter('control') if c.get('id')}
    for cid in ('10', '7', '8', '9', '12', '13', '15', '28', '30'):
        assert controls[cid].findtext('onback') == 'SendClick(28)', cid
    assert controls['29'].findtext('onback') is None if '29' in controls else True


def _a4k_env(monkeypatch, ours, theirs):
    import sys
    import types

    class FakeAddon(object):
        def __init__(self, store):
            self.store = store

        def getSetting(self, key):
            return self.store.get(key, '')

        def setSetting(self, key, value):
            self.store[key] = value

    fake_kodi = types.SimpleNamespace(
        has_addon=lambda addon_id: True,
        setting=lambda key, default='': ours.get(key) or default,
        get_setting=lambda key: ours.get(key, ""),
        set_setting=lambda key, value: ours.__setitem__(key, value),
        ADDON=FakeAddon(ours), log=lambda *a: None)
    monkeypatch.setattr(subs, '_kodi', lambda: (None, fake_kodi))
    monkeypatch.setitem(sys.modules, 'xbmcaddon', types.SimpleNamespace(Addon=lambda addon_id: FakeAddon(theirs)))


def test_a_cleared_subtitle_account_is_cleared_in_a4k_too(monkeypatch):
    # Avant : effacer la clé dans Raketa Flow la laissait dans a4kSubtitles.
    ours, theirs = {'subs_subdl_key': 'KEY1'}, {'subsource.apikey': 'THEIRS'}
    _a4k_env(monkeypatch, ours, theirs)
    assert subs.follow_accounts()
    assert theirs['subdl.apikey'] == 'KEY1'
    assert not subs.follow_accounts()                   # rien de changé : rien de refait
    ours['subs_subdl_key'] = ''
    assert subs.follow_accounts()
    assert theirs['subdl.apikey'] == ''
    assert theirs['subsource.apikey'] == 'THEIRS'        # saisi dans a4kSubtitles : gardé
    assert 'KEY1' not in ours.get('a4k_pushed', '')      # pas de copie de la clé, une empreinte


def test_subtitle_providers_are_turned_on_once_only(monkeypatch):
    import sys
    import types
    ours = {}
    theirs = {}

    class FakeAddon(object):
        def __init__(self, store):
            self.store = store

        def getSetting(self, key):
            return self.store.get(key, '')

        def setSetting(self, key, value):
            self.store[key] = value

    fake_kodi = types.SimpleNamespace(
        has_addon=lambda addon_id: True,
        setting=lambda key, default='': ours.get(key) or default,
        get_setting=lambda key: ours.get(key, ""),
        set_setting=lambda key, value: ours.__setitem__(key, value),
        ADDON=FakeAddon(ours), log=lambda *a: None)
    monkeypatch.setattr(subs, '_kodi', lambda: (None, fake_kodi))
    monkeypatch.setitem(sys.modules, 'xbmcaddon', types.SimpleNamespace(Addon=lambda addon_id: FakeAddon(theirs)))

    subs.configure_a4k()
    first = subs.A4K_PROVIDERS[0]
    assert all(theirs['%s.enabled' % name] == 'true' for name in subs.A4K_PROVIDERS)
    theirs['%s.enabled' % first] = 'false'          # l'utilisateur coupe un fournisseur
    subs.configure_a4k()                             # démarrage suivant
    assert theirs['%s.enabled' % first] == 'false'
    assert theirs['general.auto_search'] == 'false'
