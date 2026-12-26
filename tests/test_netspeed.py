# -*- coding: utf-8 -*-
"""Débit de la connexion sur l'écran de recherche des liens (2.18.0) : mesure de la réception et
de l'envoi, note générale, infographie du skin.  python3 -m pytest tests"""
import os
import re

from test_player_features import _fake_kodi_modules
from test_tv_update import _Home

_fake_kodi_modules()

from raketa import kodi, netspeed  # noqa: E402

ROOT = os.path.join(os.path.dirname(__file__), '..')
TEXTS = {33439: 'measuring…', 33440: 'too slow', 33441: 'enough for %s', 33442: 'too slow for your minimum (%s)',
         33443: 'Excellent', 33444: 'Good', 33445: 'Fair', 33446: 'Weak', 33447: 'Very weak'}


class _Clock(object):
    def __init__(self, now=1000.0):
        self.now = now

    def __call__(self):
        return self.now


class _Response(object):
    """Réponse HTTP factice : chaque lecture fait avancer l'horloge selon le débit voulu."""

    def __init__(self, clock, chunks, mbps, wait=0.2):
        self.clock, self.chunks, self.mbps = clock, list(chunks), mbps
        self.clock.now += wait                   # ouverture de connexion et premier octet

    def read(self, size):
        if not self.chunks:
            return b''
        data = self.chunks.pop(0)
        self.clock.now += len(data) * 8.0 / (self.mbps * 1e6)
        return data

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def _setup(monkeypatch, enabled=True, min_quality=2):
    home = _Home()
    monkeypatch.setattr(kodi, 'HOME', home)
    monkeypatch.setattr(kodi, 'T', lambda i: TEXTS.get(i, str(i)))
    monkeypatch.setattr(kodi, 'setting_bool', lambda key, default=False: enabled if key == 'net_speed' else default)
    monkeypatch.setattr(kodi, 'setting_int', lambda key, default=0: min_quality if key == 'min_quality' else default)
    monkeypatch.setattr(kodi, 'log', lambda *a, **k: None)
    monkeypatch.setattr(netspeed, 'decimal_mark', lambda: ',')
    return home


# --- Mesure de la réception -------------------------------------------------------------

def test_download_speed_ignores_connection_opening_and_slow_start():
    clock = _Clock()
    chunks = [b'x' * 32768] * 64                 # 2 Mo
    opener = lambda request, timeout: _Response(clock, chunks, mbps=8.0, wait=0.5)
    mbps, opening = netspeed.measure('https://speed.example/__down', opener=opener, clock=clock)
    assert abs(mbps - 8.0) < 0.01                # 0,5 s d'ouverture non comptées
    assert 530 <= opening <= 534                 # premier paquet de 32 Ko compris


def test_download_stops_after_its_time_budget():
    clock = _Clock()
    seen = []

    class Slow(_Response):
        def read(self, size):
            seen.append(size)
            return _Response.read(self, size)

    opener = lambda request, timeout: Slow(clock, [b'x' * 32768] * 64, mbps=0.5)
    mbps, _ = netspeed.measure('https://speed.example/__down', opener=opener, clock=clock)
    assert len(seen) < 10                        # 2,5 s à 0,5 Mbit/s : environ 160 Ko, pas 2 Mo
    assert abs(mbps - 0.5) < 0.05


def test_download_sends_range_and_gives_nothing_when_too_little_arrives():
    clock = _Clock()
    asked = []

    def opener(request, timeout):
        asked.append(request.get_header('Range'))
        return _Response(clock, [b'x' * 1000], mbps=5.0)

    assert netspeed.measure('https://speed.example/x', opener=opener, clock=clock) == (None, None)
    assert asked == ['bytes=0-%d' % (netspeed.MAX_BYTES - 1)]


# --- Mesure de l'envoi -----------------------------------------------------------------

def test_upload_speed_cancels_connection_time_with_two_sends():
    clock = _Clock()
    sizes = []

    def opener(request, timeout):
        sizes.append(len(request.data))
        clock.now += 0.3 + len(request.data) * 8.0 / 4e6       # 0,3 s d'ouverture, puis 4 Mbit/s
        return _Response(clock, [b'ok'], mbps=1000.0, wait=0)

    mbps = netspeed.measure_up('https://speed.example/__up', 512 * 1024, opener=opener, clock=clock,
                               random=lambda n: b'\0' * n)
    assert sizes[0] == 64 * 1024
    assert 2 * 64 * 1024 <= sizes[1] <= 512 * 1024
    assert abs(mbps - 4.0) < 0.01


def test_upload_stays_short_on_a_slow_uplink():
    # Audit 2.18.1 : le gros envoi suit la vitesse du petit (environ 1 s), au lieu de 2 Mo
    # envoyés à 0,5 Mbit/s (32 s) pendant que la recherche des liens se fait.
    clock = _Clock()
    sizes = []

    def opener(request, timeout):
        sizes.append(len(request.data))
        clock.now += 0.1 + len(request.data) * 8.0 / 0.5e6
        return _Response(clock, [b'ok'], mbps=1000.0, wait=0)

    mbps = netspeed.measure_up('https://speed.example/__up', 2 * 1024 * 1024, opener=opener, clock=clock,
                               random=lambda n: b'\0' * n)
    assert sizes == [64 * 1024, 128 * 1024]                  # jamais moins de 2 fois le petit
    assert clock.now - 1000.0 < 4.0
    assert abs(mbps - 0.5) < 0.01


def test_upload_on_a_fast_link_is_big_enough_to_measure():
    # La connexion (0,45 s) ne compte pas : à 100 Mbit/s, le gros envoi garde sa taille maximale
    # (2.18.1 avant correction : 145 Ko seulement, envoi mesuré à 14 Mbit/s au lieu de 100).
    clock = _Clock()
    sizes = []

    def opener(request, timeout):
        sizes.append(len(request.data))
        clock.now += 0.45 + len(request.data) * 8.0 / 100e6
        return _Response(clock, [b'ok'], mbps=1000.0, wait=0)

    mbps = netspeed.measure_up('https://speed.example/__up', 1024 * 1024, opener=opener, clock=clock,
                               random=lambda n: b'\0' * n, opening=0.45)
    assert sizes == [64 * 1024, 1024 * 1024]
    assert abs(mbps - 100.0) < 0.5


def test_upload_never_goes_above_its_maximum():
    clock = _Clock()
    sizes = []

    def opener(request, timeout):
        sizes.append(len(request.data))
        clock.now += 0.001 + len(request.data) * 8.0 / 500e6
        return _Response(clock, [b'ok'], mbps=1000.0, wait=0)

    netspeed.measure_up('https://speed.example/__up', 512 * 1024, opener=opener, clock=clock,
                        random=lambda n: b'\0' * n)
    assert sizes == [64 * 1024, 512 * 1024]


def test_measure_uses_a_clock_that_never_jumps():
    import inspect
    import time
    for function in (netspeed.measure, netspeed.measure_up):
        assert inspect.signature(function).parameters['clock'].default is time.monotonic


def test_upload_size_follows_download_speed():
    assert netspeed.upload_size(1.0) == 128 * 1024
    assert netspeed.upload_size(6.0) == 512 * 1024
    assert netspeed.upload_size(20.0) == 1024 * 1024
    assert netspeed.upload_size(200.0) == 2 * 1024 * 1024


# --- Note générale ------------------------------------------------------------------------

def test_rating_bars_and_quality_hint(monkeypatch):
    _setup(monkeypatch)
    assert [netspeed.bars(v) for v in (0.8, 2.0, 4.0, 8.0, 40.0)] == [0, 1, 2, 3, 4]
    assert netspeed.describe(8.0, 720) == ('Good', 'enough for 1080p', False, 3)
    assert netspeed.describe(0.8, 0) == ('Very weak', 'too slow', False, 0)
    # 2 Mbit/s avec une qualité minimale 1080p : trop juste, en orange
    assert netspeed.describe(2.0, 1080) == ('Weak', 'too slow for your minimum (1080p)', True, 1)


def test_numbers_use_the_language_decimal_mark():
    assert netspeed.number(4.24, ',') == '4,2 Mbit/s'
    assert netspeed.number(4.24, '.') == '4.2 Mbit/s'
    assert netspeed.number(123.6, ',') == '124 Mbit/s'


# --- Valeurs de l'écran ------------------------------------------------------------------

def test_screen_values_while_measuring_then_with_results(monkeypatch):
    home = _setup(monkeypatch)
    home.setProperty(netspeed.BUSY_PROP, '1000')
    values = netspeed.loading_values(now=1001)
    assert values['net'] == 'measuring…' and values['netdown'] == values['netup'] == u'…'
    # réception mesurée, envoi encore en cours
    home.setProperty(netspeed.DOWN_PROP, '12.4')
    home.setProperty(netspeed.AT_PROP, '1002')
    values = netspeed.loading_values(now=1003)
    assert values['net'] == 'Good'
    assert values['netdown'] == '12 Mbit/s' and values['netup'] == u'…' and values['netbars'] == '3'
    # tout est mesuré
    home.clearProperty(netspeed.BUSY_PROP)
    home.setProperty(netspeed.UP_PROP, '3.14')
    values = netspeed.loading_values(now=1004)
    assert values['netup'] == '3,1 Mbit/s' and values['nethint'] == 'enough for 1080p' and values['netwarn'] == ''


def test_screen_values_without_upload_old_measure_or_setting_off(monkeypatch):
    home = _setup(monkeypatch)
    home.setProperty(netspeed.DOWN_PROP, '2.0')
    home.setProperty(netspeed.AT_PROP, '1000')
    values = netspeed.loading_values(now=1100)
    assert values['netup'] == u'—' and values['netwarn'] == '1'     # 720p minimum : trop juste
    assert netspeed.loading_values(now=1000 + netspeed.SHOW_FOR + 1)['net'] == ''
    _setup(monkeypatch, enabled=False)
    assert set(netspeed.loading_values(now=1100).values()) == {''}


def test_live_measures_fully_only_when_the_last_measure_is_old(monkeypatch):
    # 2.18.2 : le débit est mesuré en direct pendant toute la recherche ; la mesure complète du
    # début n'a lieu que si la dernière a plus de 10 min (sinon elle s'affiche tout de suite).
    home = _setup(monkeypatch)
    started = []
    assert netspeed.live(now=1000, start=started.append, run='job')
    assert started == ['job'] and home.getProperty(netspeed.BUSY_PROP) == '1000.000'
    assert not netspeed.live(now=1005, start=started.append)            # déjà en cours
    home.clearProperty(netspeed.BUSY_PROP)
    home.clearProperty(netspeed.LIVE_PROP)
    home.setProperty(netspeed.DOWN_PROP, '9')
    home.setProperty(netspeed.AT_PROP, '1000')
    assert netspeed.live(now=1000 + netspeed.FRESH - 1, start=started.append)
    assert home.getProperty(netspeed.BUSY_PROP) == ''                  # mesure récente : affichée telle quelle
    home.clearProperty(netspeed.LIVE_PROP)
    assert netspeed.live(now=1000 + netspeed.FRESH + 1, start=started.append)
    assert home.getProperty(netspeed.BUSY_PROP) != ''
    # Un fil mort depuis longtemps (Kodi tué) ne bloque pas la mesure suivante.
    assert netspeed.live(now=1000 + netspeed.FRESH + 100, start=started.append)
    _setup(monkeypatch, enabled=False)
    assert not netspeed.live(now=5000, start=started.append)


def test_run_falls_back_to_github_and_always_clears_busy(monkeypatch):
    home = _setup(monkeypatch)
    home.setProperty('raketa.loading.title', 'Dune')          # écran de recherche affiché
    home.setProperty(netspeed.BUSY_PROP, '1000')
    urls = []

    def down(url):
        urls.append(url)
        if 'cloudflare' in url:
            raise OSError('blocked')
        return 6.0, 150

    def up(url, size):
        raise OSError('no upload')

    netspeed._run(down_fn=down, up_fn=up, clock=lambda: 1001.0)
    assert urls == [netspeed.DOWN_URL % netspeed.MAX_BYTES, netspeed.FALLBACK_URL]
    assert home.getProperty(netspeed.BUSY_PROP) == ''
    assert home.getProperty('raketa.loading.netdown') == '6,0 Mbit/s'
    assert home.getProperty('raketa.loading.netup') == u'—'

    def broken(url):
        raise RuntimeError('boom')

    home.setProperty(netspeed.BUSY_PROP, '2000')
    netspeed._run(down_fn=broken, up_fn=up, clock=lambda: 2001.0)
    assert home.getProperty(netspeed.BUSY_PROP) == ''


def test_failed_measure_says_not_measured_instead_of_old_figures(monkeypatch):
    # Audit 2.18.1 : internet coupé, l'ancienne mesure ne restait pas affichée comme si elle était neuve.
    TEXTS[33448] = 'not measured'
    home = _setup(monkeypatch)
    home.setProperty('raketa.loading.title', 'Dune')
    netspeed._run(down_fn=lambda url: (20.0, 100), up_fn=lambda url, size: 5.0, clock=lambda: 1000.0)
    assert home.getProperty('raketa.loading.netdown') == '20 Mbit/s'

    def down(url):
        raise OSError('offline')

    home.setProperty(netspeed.BUSY_PROP, '%.3f' % 1700.0)
    netspeed._run(down_fn=down, up_fn=down, clock=lambda: 1700.0)
    assert home.getProperty(netspeed.BUSY_PROP) == ''
    values = netspeed.loading_values(now=1701.0)
    assert values['net'] == 'not measured'
    assert values['netdown'] == values['netup'] == netspeed.NONE and values['netbars'] == '0'
    assert netspeed.last(now=1701.0) == (None, None, None)
    # Après une heure, plus rien n'est affiché ; une mesure réussie efface l'échec.
    assert netspeed.loading_values(now=1700.0 + netspeed.SHOW_FOR + 1)['net'] == ''
    netspeed._run(down_fn=lambda url: (8.0, 100), up_fn=lambda url, size: 2.0, clock=lambda: 1800.0)
    assert not netspeed.failed_recently(now=1801.0)
    assert netspeed.loading_values(now=1801.0)['netdown'] == '8,0 Mbit/s'


def test_screen_not_touched_when_search_screen_is_closed(monkeypatch):
    home = _setup(monkeypatch)
    netspeed._run(down_fn=lambda url: (5.0, 100), up_fn=lambda url, size: 1.0, clock=lambda: 10.0)
    assert not any(key.startswith('raketa.loading.') for key in home.props)


# --- Lecteur, skin, réglage --------------------------------------------------------------

def _read(*parts):
    with open(os.path.join(ROOT, *parts), encoding='utf-8') as handle:
        return handle.read()


def test_player_shows_and_clears_the_speed_and_measures_before_the_search():
    source = _read('plugin.video.raketaflow', 'resources', 'lib', 'raketa', 'player.py')
    keys = re.search(r"LOADING_KEYS = \(([^)]*)\)", source).group(1)
    for key in netspeed.KEYS:
        assert "'%s'" % key in keys                       # clear_loading les retire aussi
    assert 'values.update(netspeed.loading_values())' in source
    # le débit en direct part à l'ouverture de l'écran, seulement quand une vraie recherche commence
    body = source[source.index('def set_loading('):source.index('def step_of(')]
    assert body.index('netspeed.live()') < body.index('netspeed.loading_values()')
    assert 'if measure:' in body and "measure=False" in body
    # 2.18.4 : pas au lancement d'un lien connu, d'un épisode suivant, d'un changement de source ni
    # d'un fichier téléchargé (2 Mo reçus et envoyés pris à la vidéo qui démarre) : seulement à la
    # recherche des liens et à la recherche de torrents.
    measured = re.findall(r"set_loading\(([^\n]*measure=True[^\n]*)\)", source)
    assert len(measured) == 2
    assert any('T(32309)' in call for call in measured) and any('T(33312)' in call for call in measured)
    assert 'netspeed.refresh(' not in source


def test_skin_infographic_at_the_bottom_of_the_search_screen():
    xml = _read('skin.raketaflow', '1080i', 'Custom_1182_RaketaLoading.xml')
    for key in ('net', 'netdown', 'netup', 'netbars'):
        assert 'raketa.loading.%s)' % key in xml or 'raketa.loading.%s),' % key in xml
    top = re.search(r'<left>120</left><top>(\d+)</top>\s*<visible>!String.IsEmpty\(Window\(Home\)'
                    r'\.Property\(raketa\.loading\.net\)\) \+ [^<]*loading\.simple\)\)</visible>', xml)
    assert top and 960 < int(top.group(1)) < 1020           # en bas, sous la ligne d'état
    # 2.18.3 : une seule ligne discrète (petite police, sans titres « Général / Réception / Envoi »),
    # sans point « EN DIRECT »
    strip = xml[top.start():xml.index('<include content="RaketaOrbit">')]
    assert '<height>32</height>' in strip and 'font13_semi' not in strip and 'font12' not in strip
    assert '$LOCALIZE[' not in strip and 'raketa.net.live' not in xml
    includes = _read('skin.raketaflow', '1080i', 'Includes.xml')
    assert 'name="RaketaNetRating"' in includes and 'name="RaketaNetColor"' in includes


def test_setting_and_texts_exist():
    settings = _read('plugin.video.raketaflow', 'resources', 'settings.xml')
    assert '<setting id="net_speed" type="bool" label="33438" default="true" />' in settings
    plugin = _read('tools', 'i18n', 'plugin.tsv')
    for string_id in range(33438, 33449):
        assert re.search(r'^%d\t' % string_id, plugin, re.M)
    assert plugin.count('%s') >= 2


# --- En direct (2.18.2) : les chiffres bougent pendant la recherche ------------------------

def test_download_gives_the_speed_of_the_moment_and_stops_when_the_screen_closes():
    clock = _Clock()
    seen = []
    chunks = [b'x' * netspeed.CHUNK] * 200

    def opener(request, timeout):
        return _Response(clock, chunks, mbps=8.0)

    mbps, _ = netspeed.measure('https://speed.example/x', opener=opener, clock=clock, progress=seen.append)
    assert len(seen) >= 4 and all(abs(value - 8.0) < 0.5 for value in seen[1:])
    assert abs(mbps - 8.0) < 0.1
    # écran fermé : on s'arrête au paquet suivant
    clock2 = _Clock()
    reads = []

    def opener2(request, timeout):
        response = _Response(clock2, [b'x' * netspeed.CHUNK] * 200, mbps=8.0)
        original = response.read
        response.read = lambda size: reads.append(1) or original(size)
        return response

    netspeed.measure('https://speed.example/x', opener=opener2, clock=clock2, stop=lambda: len(reads) >= 3)
    assert len(reads) == 3


def test_upload_shows_its_speed_while_sending_and_keeps_its_size():
    clock = _Clock()
    seen = []
    sizes = []

    def opener(request, timeout):
        body = request.data
        sizes.append(len(body))
        if hasattr(body, 'read'):              # lu par morceaux, comme http.client
            assert request.get_header('Content-length') == str(len(body))
            while True:
                block = body.read(8192)
                if not block:
                    break
                clock.now += len(block) * 8.0 / 4e6
        else:
            clock.now += 0.3 + len(body) * 8.0 / 4e6
        return _Response(clock, [b'ok'], mbps=1000.0, wait=0)

    mbps = netspeed.measure_up('https://speed.example/__up', 512 * 1024, opener=opener, clock=clock,
                               random=lambda n: b'\0' * n, opening=0.3, progress=seen.append)
    assert sizes[0] == 64 * 1024 and sizes[1] > 256 * 1024
    assert seen and all(abs(value - 4.0) < 0.6 for value in seen)
    assert mbps > 0


def test_light_round_keeps_the_upload_shown_and_uses_small_budgets(monkeypatch):
    home = _setup(monkeypatch)
    home.setProperty('raketa.loading.title', 'Dune')
    home.setProperty(netspeed.UP_PROP, '7.0')
    urls, sizes, shown_up = [], [], []

    def down(url):
        urls.append(url)
        shown_up.append(home.getProperty(netspeed.UP_PROP))
        return 30.0, 80

    def up(url, size):
        sizes.append(size)
        shown_up.append(home.getProperty('raketa.loading.netup'))
        return 9.0

    netspeed._run(down_fn=down, up_fn=up, clock=lambda: 2000.0, light=True, upload=False)
    assert urls == [netspeed.DOWN_URL % netspeed.MAX_BYTES] and sizes == []   # réception seule
    assert home.getProperty('raketa.loading.netdown') == '30 Mbit/s'
    assert home.getProperty('raketa.loading.netup') == '7,0 Mbit/s'           # l'ancien envoi reste
    netspeed._run(down_fn=down, up_fn=up, clock=lambda: 2010.0, light=True)
    assert sizes == [netspeed.upload_size(30.0)]          # même envoi que la mesure complète
    assert shown_up == ['7.0', '7.0', '7,0 Mbit/s']      # l'ancien envoi reste affiché pendant ce temps
    assert home.getProperty('raketa.loading.netup') == '9,0 Mbit/s'


def test_round_stopped_by_a_closed_screen_changes_nothing(monkeypatch):
    home = _setup(monkeypatch)
    home.setProperty(netspeed.DOWN_PROP, '12.0')
    home.setProperty(netspeed.AT_PROP, '100')
    netspeed._run(down_fn=lambda url: (None, None), up_fn=lambda url, size: 1.0, clock=lambda: 200.0,
                  light=True, stop=lambda: True)
    assert home.getProperty(netspeed.DOWN_PROP) == '12.0' and home.getProperty(netspeed.FAIL_PROP) == ''


def test_live_loop_measures_again_while_the_search_screen_is_shown(monkeypatch):
    home = _setup(monkeypatch)
    calls = []
    naps = []
    screen = {'left': 3}

    def run(light=False, stop=None, upload=True):
        calls.append((light, upload))
        assert stop is None or stop() is False

    def nap(seconds, grace=0.0):
        naps.append((seconds, grace))
        screen['left'] -= 1
        if screen['left'] < 0:
            home.clearProperty('raketa.loading.title')
            return False
        home.setProperty('raketa.loading.title', 'Dune')
        return True

    home.setProperty(netspeed.LIVE_PROP, '1')
    netspeed._live_loop(True, run=run, nap=nap)
    # complète, puis en direct tant que l'écran est là ; l'envoi, une fois sur LIVE_UP_EVERY
    assert calls == [(False, True), (True, False), (True, False), (True, True)]
    assert naps[0] == (netspeed.LIVE_EVERY, 0.0)
    assert home.getProperty(netspeed.LIVE_PROP) == ''
    # mesure récente : première petite mesure après LIVE_FIRST s, l'écran pouvant s'ouvrir juste après
    calls[:], naps[:] = [], []
    screen['left'] = 100
    netspeed._live_loop(False, run=run, nap=nap, rounds=3)
    assert [light for light, _ in calls] == [True, True, True]          # jamais plus de rounds
    assert naps[0] == (netspeed.LIVE_FIRST, 2.0)


def test_nap_waits_for_the_screen_then_stops_when_it_closes(monkeypatch):
    home = _setup(monkeypatch)
    clock = _Clock(0.0)

    def sleep(seconds):
        clock.now += seconds
        if clock.now >= 1.0:
            home.setProperty('raketa.loading.title', 'Dune')     # l'écran s'ouvre après 1 s
        if clock.now >= 5.0:
            home.clearProperty('raketa.loading.title')

    assert netspeed._nap(3, sleep=sleep, clock=clock, grace=2.0)
    assert not netspeed._nap(10, sleep=sleep, clock=clock)
    assert clock.now < 6.0
    assert not netspeed._nap(3, sleep=sleep, clock=_Clock(0.0))        # pas d'écran, pas de délai


def test_kodi_volume_bar_stays_hidden_when_raketa_mutes_or_unmutes_the_trailer():
    xml = _read('skin.raketaflow', '1080i', 'DialogVolumeBar.xml')
    assert ('<visible>String.IsEmpty(Window(Home).Property(raketa.trailer.muted)) + '
            'String.IsEmpty(Window(Home).Property(raketa.trailer.unmuting))</visible>') in xml
    assert '<onunload>ClearProperty(raketa.trailer.unmuting,home)</onunload>' in xml
    # pas de pastille « Son coupé » (prise pour la bande-annonce, qui ne part pas toujours)
    assert '$LOCALIZE[' in xml and '31368' not in xml
    assert 'delay="1500" condition="Player.Muted"' in xml
