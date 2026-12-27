"""Audit 2.18.4 : un test par défaut corrigé (TV, mode tactile, débit, bande-annonce de la page,
lecture, service). Voir docs/AUDIT-2.18.4.md."""
import io
import os
import sys
import threading
import zipfile

import pytest

sys.path.insert(0, os.path.dirname(__file__))
import test_elementum  # noqa: E402,F401  (modules xbmc* factices)
del test_elementum
import test_tv_update  # noqa: E402
from raketa import (crashwatch, downloads, episodes, iptv, iptvkodi, kodi, netspeed, perf, player,  # noqa: E402
                    service, sources, stall, sync, torrents, updater)

ROOT = os.path.join(os.path.dirname(__file__), '..')
LIB = os.path.join(ROOT, 'plugin.video.raketaflow', 'resources', 'lib', 'raketa')
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import iptv_clean  # noqa: E402

iptv_clean.PAUSE = 0              # (pas d'attente entre deux essais dans les tests)


def _source(*parts):
    with open(os.path.join(*parts), encoding='utf-8') as handle:
        return handle.read()


# --- TV ----------------------------------------------------------------------------------------------

def test_a_failed_guide_download_keeps_the_light_guide_and_says_whether_to_retry(tmp_path, monkeypatch):
    # D1 : un guide injoignable remplaçait le guide allégé par l'adresse du gros guide complet (lent
    # sur une petite box) et l'analyse le marquait « fait ». Maintenant GuideFailed, l'ancien reste.
    monkeypatch.setattr(kodi, 'log', lambda *a, **k: None)
    monkeypatch.setattr(kodi, 'set_activity', lambda *a, **k: None)
    light = tmp_path / 'guide.xml'
    monkeypatch.setattr(iptvkodi, '_guide_path', lambda: str(light))
    from raketa import epgslim

    def unreachable(url, timeout=60):
        raise IOError('injoignable')
    monkeypatch.setattr(epgslim, 'open_source', unreachable)
    with pytest.raises(iptvkodi.GuideFailed) as failed:
        iptvkodi.prepare_guide('https://epg.example/guide.xml.gz', '#EXTM3U\n')
    assert failed.value.retry is True
    assert iptvkodi._guide_or('https://epg.example/guide.xml.gz') == 'https://epg.example/guide.xml.gz'
    light.write_text('<tv/>')
    assert iptvkodi._guide_or('https://epg.example/guide.xml.gz') == str(light)    # l'ancien guide allégé

    class _Stream(object):
        def close(self):
            pass
    monkeypatch.setattr(epgslim, 'open_source', lambda url, timeout=60: _Stream())
    monkeypatch.setattr(epgslim, 'slim', lambda *a, **k: (0, 0))
    with pytest.raises(iptvkodi.GuideFailed) as failed:
        iptvkodi.prepare_guide('https://epg.example/guide.xml.gz', '#EXTM3U\n')
    assert failed.value.retry is False                     # aucune de nos chaînes : pas de nouvel essai


def _tv(name, url, country='', height=720):
    attrs = {'tvg-country': country} if country else {}
    return {'name': name, 'url': url, 'attrs': attrs, 'probe': {'ok': True, 'height': height}}


def test_a_homonym_without_country_never_replaces_the_malagasy_channel():
    # D2 : « TVM » sans pays, plus nette, prenait la place de TVM Madagascar dans la liste.
    mg = _tv('TVM', 'http://mg.example/tvm.m3u8', 'MG', height=480)
    other = _tv('TVM', 'http://other.example/tvm.m3u8', '', height=1080)
    assert iptv.select([mg, other]) == [mg]
    assert iptv.select([other, mg]) == [mg]                  # dans les deux ordres
    malta = _tv('TVM', 'http://mt.example/tvm.m3u8', 'MT')
    assert len(iptv.select([mg, malta])) == 2                # deux pays connus : deux chaînes


def test_a_shared_server_does_not_make_a_homonym_malagasy():
    # D3 : un serveur partagé par plusieurs pays « prouvait » qu'un homonyme (TVM, RTA) était malgache.
    channel = {'name': 'TVM', 'url': 'http://shared.example/live/tvm.m3u8', 'attrs': {}}
    hosts = {'shared.example': {'mg', 'mz', 'fr'}}
    keys = {iptv.channel_key('TVM'): 'TVM'}
    homonyms = {iptv.channel_key('TVM')}
    assert not iptv_clean.is_madagascar(channel, keys, hosts, homonyms)
    assert iptv_clean.is_madagascar(channel, keys, {'shared.example': {'mg'}}, homonyms)
    assert iptv_clean.is_madagascar(channel, keys, hosts, homonyms, source_country='mg')


# --- Mode tactile et rangées Elementum ------------------------------------------------------------

def test_the_touch_rail_can_be_used_with_a_remote_too():
    # D4 : la barre tactile (Retour, Accueil, Rechercher, Menu) n'avait aucun haut/bas : avec une
    # télécommande (box en mode tactile, souris), on ne pouvait pas passer d'un bouton à l'autre.
    xml = _source(ROOT, 'skin.raketaflow', '1080i', 'Includes_Sections.xml')
    for button, down in (('9093', '9094'), ('9094', '9095')):
        start = xml.index('<control type="button" id="%s">' % button)
        block = xml[start:xml.index('</control>', start)]
        assert '<ondown>%s</ondown>' % down in block
    start = xml.index('<control type="button" id="9095">')
    assert '<onup>9094</onup>' in xml[start:xml.index('</control>', start)]
    assert '<onright>5950</onright>' in xml                  # vers la grille de l'accueil tactile


def test_elementum_rows_wake_elementum_and_are_reloaded_with_wrapped_addresses(monkeypatch):
    # D5 : les rangées Elementum passent par a=browse&u=<adresse encodée> : le test cherchait
    # l'adresse brute, ni le réveil d'Elementum ni le rechargement des rangées ne se faisaient.
    assert 'a=elementum_wake' in _source(ROOT, 'skin.raketaflow', '1080i', 'Includes_Sections.xml')
    from urllib.parse import quote
    wrapped = 'plugin://plugin.video.raketaflow/?a=browse&w=1&u=' + quote(
        'plugin://plugin.video.elementum/movies/trakt/trending', safe='')
    body = _source(LIB, 'perf.py')
    body = body[body.index('def reload_elementum_rows'):]
    body = body[:body.index('\ndef ', 1)]
    assert 'unquote(path)' in body
    assert perf.ELEMENTUM in perf.unquote(wrapped)


# --- Débit de la connexion -----------------------------------------------------------------------

class _Home(object):
    def __init__(self):
        self.values = {}

    def getProperty(self, key):
        return self.values.get(key, '')

    def setProperty(self, key, value):
        self.values[key] = value

    def clearProperty(self, key):
        self.values.pop(key, None)


def test_the_first_full_measure_stops_when_the_search_screen_closes(monkeypatch):
    # A1 : la première mesure complète (2 Mo reçus, 2 Mo envoyés) n'avait aucun arrêt : un lien
    # trouvé tout de suite démarrait pendant qu'elle prenait encore le réseau.
    home = _Home()
    monkeypatch.setattr(kodi, 'HOME', home)
    stops = []

    def run(light=False, stop=None, upload=True):
        stops.append(stop)
    netspeed._live_loop(True, run=run, nap=lambda seconds, grace=0.0: False)
    assert stops and stops[0] is not None
    assert stops[0]() is False                               # 2 s de grâce : l'écran s'ouvre juste après


def test_a_failed_live_round_keeps_the_last_good_figures(monkeypatch):
    # A6 : une petite mesure ratée (1,5 s) effaçait une bonne mesure et affichait « non mesuré ».
    home = _Home()
    monkeypatch.setattr(kodi, 'HOME', home)
    monkeypatch.setattr(kodi, 'log', lambda *a, **k: None)
    home.setProperty(netspeed.DOWN_PROP, '12.0')
    home.setProperty(netspeed.UP_PROP, '3.0')
    home.setProperty(netspeed.AT_PROP, '100')
    urls = []

    def down(url):
        urls.append(url)
        return None, None
    netspeed._run(down_fn=down, up_fn=lambda url, size: 1.0, clock=lambda: 200.0, light=True)
    assert home.getProperty(netspeed.DOWN_PROP) == '12.0' and home.getProperty(netspeed.UP_PROP) == '3.0'
    assert home.getProperty(netspeed.FAIL_PROP) == ''
    assert len(urls) == 1 and 'cloudflare' in urls[0]          # pas de repli sur GitHub en direct
    netspeed._run(down_fn=lambda url: (None, None), up_fn=lambda url, size: 1.0, clock=lambda: 300.0)
    assert home.getProperty(netspeed.DOWN_PROP) == '' and home.getProperty(netspeed.FAIL_PROP)   # mesure complète : « non mesuré »


def test_an_old_upload_is_measured_again_and_its_age_is_its_own(monkeypatch):
    # A5 : les petites mesures rafraîchissaient l'heure de la mesure : l'envoi affiché pouvait dater
    # de plusieurs heures. Il a maintenant sa propre heure, et il est remesuré dès la première fois.
    home = _Home()
    monkeypatch.setattr(kodi, 'HOME', home)
    monkeypatch.setattr(netspeed, 'enabled', lambda: True)
    home.setProperty(netspeed.DOWN_PROP, '12.0')
    home.setProperty(netspeed.UP_PROP, '3.0')
    home.setProperty(netspeed.AT_PROP, '1000')
    home.setProperty(netspeed.UP_AT_PROP, '1000')
    assert netspeed.last(now=1100)[1] == 3.0
    assert netspeed.last(now=1000 + netspeed.SHOW_FOR + 1)[1] is None   # trop ancien : « — »
    home.setProperty(netspeed.AT_PROP, '5000')               # petite mesure récente de la réception
    assert netspeed.up_age(now=5001) == 4001
    calls = []

    def run(light=False, stop=None, upload=True):
        calls.append(upload)
    left = iter([True, True, False])
    netspeed._live_loop(False, run=run, nap=lambda seconds, grace=0.0: next(left), up_first=True)
    assert calls == [True, False]                            # l'envoi d'abord, puis au rythme normal


def test_the_upload_has_no_live_figure_and_its_time_is_noted(monkeypatch):
    # A7 : le chiffre « du moment » de l'envoi comptait les octets mis en mémoire par le système, pas
    # encore partis : il montait très haut puis retombait.
    home = _Home()
    monkeypatch.setattr(kodi, 'HOME', home)
    monkeypatch.setattr(kodi, 'log', lambda *a, **k: None)
    body = _source(LIB, 'netspeed.py')
    body = body[body.index('def _run('):body.index('def live_running(')]
    assert "_show('netup'" not in body
    netspeed._run(down_fn=lambda url: (20.0, 30), up_fn=lambda url, size: 5.0, clock=lambda: 700.0)
    assert home.getProperty(netspeed.UP_PROP) == '5.000' and home.getProperty(netspeed.UP_AT_PROP) == '700.000'


# --- Lecture ---------------------------------------------------------------------------------------

def test_every_elementum_fallback_passes_a_state(monkeypatch):
    # B1 : Retour pendant la mise en mémoire d'un torrent, après une recherche passée en arrière-plan,
    # n'était pas vu : le torrent retenu était oublié (sur toutes les box), puis un autre titre partait.
    body = _source(LIB, 'player.py')
    calls = [line.strip() for line in body.splitlines() if 'try_elementum(-1' in line]
    assert calls and all('state=' in call for call in calls)


def test_torrents_below_the_minimum_quality_do_not_stop_the_vstream_search():
    # B2 : épisode précédent lu en torrent, suite seulement en 480p en torrent : le 480p partait
    # alors que vStream avait la suite en 1080p (qualité minimale 1080p).
    assert not player.has_good([{'below_min': True}, {'below_min': True}])
    assert player.has_good([{'below_min': True}, {}])
    assert not player.has_good([])
    body = _source(LIB, 'player.py')
    # (2.25.2 : has_good(), parmi ceux qui ont la langue choisie à la main pour la série)
    assert body.count('if not _fits_series(torrent_list, next_info, True) and not should_stop():') == 1
    assert body.count('if not instant and not _fits_series(torrent_list, work_info, True) and not cancelled():') == 1


def test_lowering_the_quality_always_comes_back_to_the_playing_source(monkeypatch):
    # B3 : avec 4 sources plus légères ou plus, la source qui jouait n'était jamais réessayée (seuls
    # les 5 premiers essais sont faits) : la vidéo s'arrêtait et on revenait à l'accueil.
    from raketa import adaptive
    ranked = [{'path': 'p%d' % i, 'height': 480} for i in range(6)] + [{'path': 'now', 'height': 1080}]

    class _Cache(object):
        def get(self, key, age):
            return {'ranked': ranked}
    monkeypatch.setattr(player, 'source_cache', lambda: _Cache())
    monkeypatch.setattr(player, 'without_bad', lambda cands, key: list(cands))
    monkeypatch.setattr(adaptive, 'lower_choice', lambda cands, current, unknown, *a: cands[0])
    monkeypatch.setattr(kodi, 'notify', lambda *a, **k: None)
    monkeypatch.setattr(kodi, 'log', lambda *a, **k: None)
    monkeypatch.setattr(player, 'T', lambda number: '%s')
    monkeypatch.setattr(player.xbmc, 'Player', lambda: type('P', (), {'getTime': lambda self: 120.0})())
    tried = []
    monkeypatch.setattr(player, 'play_candidates', lambda handle, cands, info, position, **more: tried.append(cands) or True)
    monkeypatch.setattr(player, '_playing_info', lambda: {'key': 'k'})
    assert player.switch_quality({'key': 'k', 'source': 'now', 'title': 'Film'}, 'down')
    order = [c['path'] for c in tried[0]]
    assert order[0] == 'p0' and order.index('now') <= 2


def test_the_network_check_ignores_elementums_local_server_and_torrents_relaunch_as_torrents(monkeypatch):
    # B4 : Elementum sert ses torrents sur 127.0.0.1 : la box le joignait sans Internet, donc
    # « réseau revenu » tout de suite, 3 essais ratés, et plus rien après. Et le torrent était
    # relancé comme un lien (30 s) au lieu d'un torrent (quelques minutes).
    assert stall.hosts_of(['http://127.0.0.1:65220/files/film.mkv', 'http://localhost:8080/x']) == []
    assert stall.hosts_of(['https://cdn.example.org/v.mp4']) == [('cdn.example.org', 443)]
    tried = []
    assert not stall.online([], connect=lambda target, timeout: tried.append(target) or 1 / 0,
                            should_stop=lambda: len(tried) >= 1)
    assert len(tried) == 1                                   # Kodi s'arrête : pas le serveur suivant
    played = []
    monkeypatch.setattr(player, '_play_torrents',
                        lambda handle, entries, info, start, state=None: played.append((entries, info)) or True)
    monkeypatch.setattr(player, 'source_cache', lambda: type('C', (), {'get': lambda self, k, a: None})())
    monkeypatch.setattr(player, 'set_loading', lambda *a, **k: None)
    monkeypatch.setattr(kodi, 'notify', lambda *a, **k: None)
    monkeypatch.setattr(kodi, 'log', lambda *a, **k: None)
    monkeypatch.setattr(player, 'T', lambda number: '%s')
    entry = {'play': 'plugin://plugin.video.elementum/play?uri=magnet', 'hash': 'abc'}
    info = {'key': 'k', 'title': 'Film', 'source': 'http://127.0.0.1:65220/f.mkv', 'torrent': entry}
    assert player.reconnect(info, 300)
    entries, work_info = played[0]
    assert entries[0] is entry and 'torrent' not in work_info and 'source' not in work_info


def test_a_downloaded_file_reported_bad_is_not_played_again(monkeypatch):
    # B6 : « Mauvaise source » sur un fichier téléchargé : il repartait à chaque lancement.
    from raketa import downloads as dl
    monkeypatch.setattr(dl, 'local_file', lambda key: '/sdcard/Film.mkv')
    monkeypatch.setattr(player, 'bad_sources', lambda key: {'/sdcard/Film.mkv'})
    monkeypatch.setattr(kodi, 'setting_bool', lambda name, default=False: False)
    monkeypatch.setattr(player, 'resume_store', lambda: type('S', (), {'get': lambda self, k: {}})())
    assert player._instant_source('movie:1') is None
    monkeypatch.setattr(player, 'bad_sources', lambda key: set())
    assert player._instant_source('movie:1')['path'] == '/sdcard/Film.mkv'


def test_a_remembered_link_no_longer_allowed_by_the_settings_is_not_relaunched(monkeypatch):
    # B7 : qualité maximale baissée (Mi Box 2) ou versions filmées en salle refusées : « Continuer »
    # relançait quand même le lien 4K ou CAM retenu.
    monkeypatch.setattr(player, 'prefs_from_settings', lambda *a: sources.Prefs(max_quality=0, block_cam=True))
    assert not player._allowed_here({'cam': True, 'height': 720})
    assert player._allowed_here({'height': 720})
    saved = {'last_source': 'plugin://vstream/cam', 'last_source_info': {'cam': True, 'height': 720}}
    monkeypatch.setattr(player, 'resume_store', lambda: type('S', (), {'get': lambda self, k: saved})())
    from raketa import downloads as dl
    monkeypatch.setattr(dl, 'local_file', lambda key: '')
    monkeypatch.setattr(player, 'bad_sources', lambda key: set())
    monkeypatch.setattr(player, '_shared_link', lambda key, pref=None: None)
    monkeypatch.setattr(kodi, 'setting_bool', lambda name, default=False: True)
    assert player._instant_source('movie:1') is None
    body = _source(LIB, 'player.py')
    assert "and _allowed_here(mine, 'vo')" in body and 'not _allowed_here(remembered_info)' in body


@pytest.mark.parametrize('name, season, episode, wrong', [
    ('[SubsPlease] Show - 07 (1080p) [ABC].mkv', 1, 5, True),
    ('[SubsPlease] Show - 05 (1080p)', 1, 5, False),
    ('[SubsPlease] Show - 05v2 (720p)', 1, 5, False),
    ('[Erai-raws] Show - 01 ~ 12 [1080p]', 1, 5, False),
    ('Show - 19 [1080p]', 2, 7, False),                 # numéro depuis le début de la série
    ('Show - 03 [1080p]', 2, 7, True),
    ('Show S01E05 1080p', 1, 5, False),
    ('Show - 2023 1080p', 1, 5, False),                 # une année, pas un épisode
])
def test_anime_torrents_of_another_episode_are_rejected(name, season, episode, wrong):
    # B8 : « [SubsPlease] Titre - 07 » passait pour l'épisode 5 (et pouvait être retenu et partagé).
    flat = sources._without_title(name, 'Show')
    assert torrents._wrong_episode(flat, season, episode, name) is wrong


def test_no_next_episode_is_guessed_when_the_season_cannot_be_read(monkeypatch):
    # B9 : liste de la saison illisible : la suite devenait S(n+1)É1 et la fin de la saison était sautée.
    monkeypatch.setattr(episodes, 'season_items', lambda tmdb, show, season, anime=False:
                        [] if season == 1 else [{'episode': 1, 'season': 2}])
    monkeypatch.setattr(episodes, 'season_numbers', lambda tmdb, show: [1, 2])
    assert episodes.next_for({'kind': 'episode', 'tmdb': '9', 'show': 'Série', 'season': 1, 'episode': 4}) is None


# --- Service, mises à jour, partage ------------------------------------------------------------------

def test_long_service_work_stops_with_kodi(monkeypatch):
    # C1 : recherche d'un téléchargement, reconnexion, partage et comptes premium continuaient
    # pendant l'arrêt de Kodi (ou une mise à jour) : Kodi coupait le service au bout de 5 s.
    body = _source(LIB, 'downloads.py')
    assert 'player.find_ranked(work, key, should_stop=should_stop)' in body
    assert "raise InterruptedError('pause')" in body[body.index('def _segment('):]

    class _Stopping(object):
        def abortRequested(self):
            return True
    monkeypatch.setattr(kodi, 'monitor', lambda: _Stopping())
    assert kodi.stopping()
    with pytest.raises(IOError):
        sync._request('GET', 'https://api.github.com/gists')
    from raketa import debrid
    with pytest.raises(IOError):
        debrid._request('GET', 'https://api.real-debrid.com/rest/1.0/user')


def test_a_paused_hls_download_stops_inside_a_segment():
    calls = []

    class _Response(object):
        def read(self, size=-1):
            calls.append(size)
            return b'x' * 1024

        def close(self):
            pass
    original = downloads._open
    downloads._open = lambda url, headers: _Response()
    try:
        fetcher = downloads.Fetcher(None, 'k', lambda: len(calls) >= 3)
        with pytest.raises(InterruptedError):
            fetcher._segment('http://x/1.ts', {})
    finally:
        downloads._open = original
    assert len(calls) == 3                                    # pas un morceau sans fin en mémoire


def test_the_first_install_shares_the_real_monitor_before_its_threads_start():
    # C2 : les fils de l'installation recevaient un moniteur de secours qui ne voit jamais Kodi
    # s'arrêter : l'installation continuait pendant l'arrêt.
    body = _source(LIB, 'setup.py')
    body = body[body.index('def _run_install('):body.index('class InstallJob')]
    assert body.index('kodi.monitor()') < body.index('worker.start()')


def test_a_stall_of_the_trailer_or_the_previous_video_is_not_a_network_cut(monkeypatch):
    # C3 : une bande-annonce qui chargeait mal (ou la vidéo d'avant) faisait prendre l'échec de la
    # vidéo suivante pour une coupure : « Connexion perdue » et 3 relances du même titre.
    watch = stall.FreezeWatch()
    watch.last_stall = 1000.0
    assert watch.stalled_recently(1010.0)
    watch.new_playback()
    assert not watch.stalled_recently(1010.0)
    body = _source(LIB, 'service.py')
    assert 'self.freeze.new_playback()' in body
    assert 'playing = self.player.isPlayingVideo() and not trailer.playing()' in body


def test_a_failed_placement_puts_the_old_addon_back(tmp_path, monkeypatch):
    # C4 : une erreur pendant le remplacement laissait le dossier de l'extension absent.
    addons, temp = tmp_path / 'addons', tmp_path / 'temp'
    (addons / 'skin.raketaflow').mkdir(parents=True)
    (addons / 'skin.raketaflow' / 'addon.xml').write_text('old')
    temp.mkdir()
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w') as package:
        package.writestr('skin.raketaflow/addon.xml', 'new')
    real_rename = os.rename

    def failing(src, dst):
        if src.endswith('.new' + os.sep + 'skin.raketaflow'):
            raise OSError('stockage plein')
        return real_rename(src, dst)
    monkeypatch.setattr(updater.os, 'rename', failing)
    with pytest.raises(OSError):
        updater.place_zip(buffer.getvalue(), 'skin.raketaflow', str(addons), str(temp))
    assert (addons / 'skin.raketaflow' / 'addon.xml').read_text() == 'old'
    assert sorted(p.name for p in addons.iterdir()) == ['skin.raketaflow']
    monkeypatch.setattr(updater.os, 'rename', real_rename)
    updater.place_zip(buffer.getvalue(), 'skin.raketaflow', str(addons), str(temp))
    assert (addons / 'skin.raketaflow' / 'addon.xml').read_text() == 'new'
    assert sorted(p.name for p in addons.iterdir()) == ['skin.raketaflow']


def test_the_session_flag_is_changed_under_a_lock(tmp_path, monkeypatch):
    # C5 : la boucle du service et la surveillance de Kodi figé écrivaient l'état ensemble : un
    # « figé » effacé pouvait revenir, et un arrêt calme passait pour un arrêt brusque.
    path = str(tmp_path / 'session.json')
    crashwatch.write_flag({'running': True, 'frozen': 90}, path)
    seen = []

    def change(data):
        seen.append(crashwatch._FLAG_LOCK._is_owned())
        data.pop('frozen', None)
    crashwatch.update_flag(change, path)
    assert seen == [True] and crashwatch.read_flag(path) == {'running': True}
    assert crashwatch.update_flag(lambda data: False, path) == {'running': True}
    threads = [threading.Thread(target=crashwatch.update_flag,
                                args=(lambda data, i=i: data.update({'n%d' % i: i}), path)) for i in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len(crashwatch.read_flag(path)) == 9               # aucune écriture perdue
    assert not [name for name in os.listdir(str(tmp_path)) if name.endswith('.tmp')]


def test_unlinking_during_a_sync_does_not_bring_the_old_group_back(tmp_path, monkeypatch):
    # C6 : délier pendant une synchronisation du service : les liens et les box de l'ancien partage
    # étaient réécrits, puis envoyés dans le nouveau gist.
    monkeypatch.setattr(kodi, 'profile_path', lambda *parts: str(tmp_path.joinpath(*parts)))
    monkeypatch.setattr(sync, 'publish_state', lambda: None)
    monkeypatch.setattr(sync, 'linked', lambda: True)
    monkeypatch.setattr(sync.settings, 'put', lambda key, value: None)
    sync._save_meta(box='b1')
    sync._save_shared(sync.empty())

    def fetch_remote(etag):
        sync._forget_code()                                 # l'utilisateur délie pendant la lecture du gist
        return dict(sync.empty(), links={'movie:1': {'p': 'x'}}), 'etag'
    monkeypatch.setattr(sync, 'fetch_remote', fetch_remote)
    assert sync.pull(force=True) is False
    assert not os.path.exists(sync._paths()[0])               # rien de l'ancien partage réécrit
    assert sync._meta().get('box') == 'b1' and sync._meta().get('unlinked')


def test_premium_hosts_are_written_through_a_temporary_file():
    # C7 : la liste des hébergeurs premium était réécrite sur place : lue à moitié, elle était vide
    # et chaque compte était redemandé (12 s chacun) au lancement d'une vidéo.
    body = _source(LIB, 'debrid.py')
    assert "_write(_hosts_path(), cache)" in body and "open(_hosts_path(), 'w')" not in body


def test_one_failing_step_does_not_end_the_service(monkeypatch):
    # C8 : une erreur dans tick() (« can't start new thread » sur une box à court de mémoire)
    # arrêtait le service pour le reste de la session.
    monkeypatch.setattr(kodi, 'log', lambda *a, **k: None)
    service.Service._guarded(lambda: 1 / 0)                  # pas d'exception
    body = _source(LIB, 'service.py')
    for step in ('self._guarded(self._watch_freeze)', 'self._guarded(self._watch_skin)', 'self._guarded(self.tick)'):
        assert step in body


def test_the_netspeed_helpers_used_by_the_tests_exist():
    assert test_tv_update and callable(netspeed.up_age) and callable(player._drop_tried_torrents)
