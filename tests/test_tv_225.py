# -*- coding: utf-8 -*-
"""Tests 2.25 (sans Kodi) : listes de l'utilisateur jamais perdues, réglages TV appliqués sans analyse,
guide jamais abîmé, chaînes payantes françaises.  python3 -m pytest tests"""
import io
import json
import os
import sys
import threading
import time
import xml.etree.ElementTree as ET

import pytest

sys.path.insert(0, os.path.dirname(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import iptv_clean  # noqa: E402
from test_tv_update import _Box, CLEAN, TEXTS, TODAY  # noqa: E402
from raketa import epgslim, iptv, iptvkodi, iptvorg, kodi, service, store, tvfav, tvtools  # noqa: E402

iptv_clean.PAUSE = 0              # (pas d'attente entre deux essais dans les tests)

PUBLISH = tvtools.publish                 # la vraie : _Box en met une fausse
MG = iptvkodi.RAKETA_LIST_BASE + 'raketa-mg.m3u'
OWN = 'http://perso/liste.m3u'


class _Bar(object):
    def create(self, *args):
        pass

    update = close = create


class _Monitor(object):
    def abortRequested(self):
        return False

    def waitForAbort(self, seconds):
        time.sleep(0.005)
        return False


class _Dialog(object):
    asked = []

    def yesno(self, heading, text, **kwargs):
        self.asked.append(text)
        return False


class _Text(str):
    """Texte de Kodi factice : reçoit n'importe quel nombre de valeurs."""

    def __mod__(self, values):
        try:
            return str.__mod__(self, values)
        except TypeError:
            return '%s %s' % (str(self), values)


class _Tv(_Box):
    """La box de test_tv_update, avec de vraies analyses (seuls les flux et Kodi sont factices)."""

    def __init__(self, tmp_path, monkeypatch, **settings):
        _Box.__init__(self, tmp_path, monkeypatch, **settings)
        self.texts = dict(TEXTS)
        self.texts.update({32600: 'Liste %d', 33185: 'Liste Raketa Flow', 33183: 'Toutes', 33184: 'Madagascar',
                           32608: '%d sur %d (%s)', 32607: 'Aucune chaîne %s'})
        self.dead, self.heights, self.probed = set(), {}, []
        _Dialog.asked = self.asked = []
        monkeypatch.setattr(iptvkodi, 'T', lambda number: _Text(self.texts.get(number, '<%d>' % number)))
        monkeypatch.setattr(tvtools, 'publish', PUBLISH)
        monkeypatch.setattr(kodi, 'T', iptvkodi.T)
        monkeypatch.setattr(kodi, 'set_activity', lambda text='': None)
        monkeypatch.setattr(kodi, 'set_setting', self.settings.__setitem__)
        monkeypatch.setattr(kodi, 'monitor', _Monitor)
        monkeypatch.setattr(kodi, 'playing', lambda: False)
        monkeypatch.setattr(kodi, 'has_addon', lambda addon: True)
        monkeypatch.setattr(iptvkodi, 'tv_gate', lambda: False)
        monkeypatch.setattr(iptvkodi, '_pvr_uses', lambda *a: True)
        monkeypatch.setattr(iptvkodi, '_light', lambda: False)
        monkeypatch.setattr(iptvkodi, '_memory_tight', lambda *a: False)
        monkeypatch.setattr(iptvkodi, 'network_check', lambda *a, **k: (lambda: True))
        monkeypatch.setattr(iptvkodi.xbmcgui, 'DialogProgressBG', _Bar, raising=False)
        monkeypatch.setattr(iptvkodi.xbmcgui, 'Dialog', _Dialog, raising=False)
        monkeypatch.setattr(iptv, 'probe', self.probe)

    def probe(self, channel, timeout=8):
        url = channel['url']
        self.probed.append(url)
        ok = url not in self.dead
        return {'ok': ok, 'height': self.heights.get(url, 720) if ok else None, 'bandwidth': 0, 'speed': 1,
                'latency': 250, 'speed_ratio': 3.0, 'error': '' if ok else '404'}

    def github(self, version, clean, mg=(), sources=(), alive=()):
        """Ce que GitHub publie : listes [(nom, adresse, pays)], rapport, chaînes testées."""
        for address, channels in ((CLEAN, clean), (MG, mg)):
            self.online[address] = '#EXTM3U\n' + ''.join(
                '#EXTINF:-1 tvg-country="%s" raketa-checked="%s" raketa-quality="HD" group-title="Info",%s\n%s\n'
                % (country, TODAY, name, url) for name, url, country in channels)
        self.online[iptvkodi.RAKETA_REPORT] = json.dumps({
            'date': TODAY, 'time': version, 'madagascar': {'found': ['TVM']},
            'sources': [{'url': url, 'read_from': 'url', 'channels': 5} for url in sources]})
        self.online[iptvkodi.RAKETA_TESTED] = json.dumps({
            'date': TODAY, 'dead': [], 'alive': dict((iptv.url_key(url), 720) for url in alive)})

    def own(self, *channels, **options):
        """La liste de l'utilisateur : (nom, adresse)."""
        self.online[options.get('address', OWN)] = '#EXTM3U\n' + ''.join(
            '#EXTINF:-1 tvg-country="%s" group-title="Sport",%s\n%s\n' % ((options.get('country', ''),) + channel)
            for channel in channels)

    def note(self, **fields):
        """Écrit dans le rapport de la dernière analyse."""
        report = dict(json.loads(self.report.read_text(encoding='utf-8')), **fields)
        self.report.write_text(json.dumps(report), encoding='utf-8')

    def scan(self):
        return iptvkodi.iptv_scan(background=True)

    def names(self):
        return [c['name'] for c in iptv.parse_m3u(self.tv())]

    def urls(self):
        return [c['url'] for c in iptv.parse_m3u(self.tv())]

    def groups(self):
        return [c['attrs']['group-title'] for c in iptv.parse_m3u(self.tv())]

    def forget_addresses(self):
        """own.json d'avant la 2.25 : sans l'adresse de la liste de chaque chaîne."""
        path = iptvkodi._own_path()
        with open(path, encoding='utf-8') as handle:
            data = json.load(handle)
        for channel in data['channels']:
            channel.pop('source_url', None)
        with open(path, 'w', encoding='utf-8') as handle:
            json.dump(data, handle)


@pytest.fixture
def box(tmp_path, monkeypatch):
    return _Tv(tmp_path, monkeypatch)


# --- « Madagascar seulement » et liste ajoutée par l'utilisateur ------------------------------------

@pytest.mark.parametrize('choice', ['0', '1'])
def test_a_list_added_by_the_user_shows_its_channels_whatever_the_raketa_list(box, choice):
    france = iptvorg.url('countries', 'fr')
    channels = [('Arte', 'http://fr/1'), ('LCP', 'http://fr/2')]
    box.settings.update(iptv_raketa=choice, iptv_url1=france, iptv_name1='iptv-org · France')
    tvm = ('TVM', 'http://gh/tvm', 'MG')
    box.github(1000, [tvm] + [(name, url, 'FR') for name, url in channels], mg=[tvm], sources=[france],
               alive=[url for _, url in channels])
    box.own(*channels, address=france)
    assert box.scan() is True
    assert sorted(box.names()) == ['Arte', 'LCP', 'TVM']
    assert box.probed == []                               # déjà testées par GitHub : pas retestées ici
    assert bool(box.read_report()['covered']) is (choice == '0')


# --- Liste renommée, Kodi en anglais ----------------------------------------------------------------

@pytest.mark.parametrize('old_file', [False, True])
def test_a_renamed_list_keeps_its_channels(box, old_file):
    box.settings['iptv_name1'] = ''                       # « Liste 1 »
    box.own(('Ma chaîne', 'http://perso/1'))
    box.github(1000, [('LCP', 'http://gh/lcp', 'FR')])
    assert box.scan() is True and sorted(box.names()) == ['LCP', 'Ma chaîne']
    if old_file:
        box.forget_addresses()
    box.settings.update(iptv_name1='Papa', iptv_organize='2')
    box.github(2000, [('LCP', 'http://gh/lcp', 'FR')])
    assert iptvkodi.quick_update() is True
    assert sorted(box.names()) == ['LCP', 'Ma chaîne'] and 'Papa' in box.groups()
    box.settings['iptv_name1'] = ''
    box.texts[32600] = 'Playlist %d'                      # Kodi passe en anglais
    for version in (3000, 4000):
        box.github(version, [('LCP', 'http://gh/lcp', 'FR')])
        iptvkodi.quick_update()
        assert sorted(box.names()) == ['LCP', 'Ma chaîne'] and 'Playlist 1' in box.groups()


@pytest.mark.parametrize('old_file', [False, True])
def test_only_the_channels_of_a_list_switched_off_leave(box, old_file):
    other = 'http://perso/autre.m3u'
    box.settings.update(iptv_url2=other, iptv_name2='')
    box.own(('Une', 'http://perso/1'))
    box.own(('Deux', 'http://perso/2'), address=other)
    box.github(1000, [('LCP', 'http://gh/lcp', 'FR')])
    assert box.scan() is True and sorted(box.names()) == ['Deux', 'LCP', 'Une']
    if old_file:
        box.forget_addresses()
    box.settings.update(iptv_on1='false', iptv_name2='Maman')     # l'une éteinte, l'autre renommée
    box.github(2000, [('LCP', 'http://gh/lcp', 'FR')])
    assert iptvkodi.quick_update() is True and sorted(box.names()) == ['Deux', 'LCP']


def test_a_list_renamed_then_down_on_the_day_of_the_scan_keeps_its_channels(box):
    box.own(('Ma chaîne', 'http://perso/1'))
    box.github(1000, [('LCP', 'http://gh/lcp', 'FR')])
    assert box.scan() is True
    box.settings['iptv_name1'] = 'Papa'
    del box.online[OWN]
    assert box.scan() is True and sorted(box.names()) == ['LCP', 'Ma chaîne']
    own = iptvkodi.load_own()
    assert [(c['source'], c['source_url']) for c in own] == [('Papa', OWN)]


# --- Chaîne à soi morte sur cette box ---------------------------------------------------------------

def test_a_dead_channel_of_my_list_gives_way_to_the_github_address(box):
    box.own(('Arte HD', 'http://perso/arte'), country='FR')
    box.heights['http://perso/arte'] = 1080               # meilleure que celle de GitHub : elle est choisie
    box.github(1000, [('Arte', 'http://gh/arte', 'FR'), ('LCP', 'http://gh/lcp', 'FR')])
    assert box.scan() is True and 'http://perso/arte' in box.urls()
    assert iptvkodi.note_dead_here({'name': 'Arte HD', 'url': 'http://perso/arte', 'attrs': {}}) is True
    assert box.names() == ['LCP']
    assert iptvkodi.quick_update() is True
    assert sorted(box.urls()) == ['http://gh/arte', 'http://gh/lcp']
    assert [c['url'] for c in iptvkodi.load_own()] == ['http://perso/arte']      # revient dans 3 jours


def test_a_starred_channel_of_my_list_stays_even_after_a_failure(box, monkeypatch):
    box.own(('Ma star', 'http://perso/star'))
    box.github(1000, [('LCP', 'http://gh/lcp', 'FR')])
    assert box.scan() is True
    store._write(iptvkodi._dead_path(), {'dead': {iptv.url_key('http://perso/star'): time.time()}})
    tvfav.favourites().toggle('Ma star')
    box.github(2000, [('LCP', 'http://gh/lcp', 'FR')])
    iptvkodi.quick_update()
    assert 'http://perso/star' in box.urls()


# --- Chaînes payantes françaises --------------------------------------------------------------------

PAY = [('Paris Premiere (720p)', 'ParisPremiere.fr'), ('Teva (720p)', 'Teva.fr'),
       ('Serie Club (720p)', 'SerieClub.fr'), ('TCM Cinema (1080p)', 'TCMCinema.fr'),
       ('Warner TV (France)', 'WarnerTV.fr'), ('13eme Rue (1080p)', '13emeRue.fr'),
       ('MTV (France) (720p)', 'MTV.fr'), ('Comedy Central (France) HD (720p)', 'ComedyCentral.fr'),
       ('Nicktoons (France) (720p)', 'Nicktoons.fr'), ('TV Breizh (720p)', 'TVBreizh.fr'),
       ('Ushuaia TV (720p)', 'UshuaiaTV.fr'), ('Histoire TV (720p)', 'HistoireTV.fr'),
       ("Toute l'Histoire (720p)", 'ToutelHistoire.fr'), ('Science & Vie TV (720p)', 'ScienceVieTV.fr'),
       ('AB1 (720p)', 'AB1.fr'), ('Mangas (720p)', 'Mangas.fr'), ('Crime District (540p)', 'CrimeDistrict.fr'),
       ('Action (540p)', 'Action.fr'), ('Animaux (720p)', 'Animaux.fr'), ('Chasse & Peche (540p)', 'ChassePeche.fr'),
       ('Automoto la chaine (720p)', 'Automotolachaine.fr'), ('TiJi (France) (1080p)', 'TiJi.fr'),
       ('M6 Music (1080p)', 'M6Music.fr'), ('Mezzo (1080p)', 'Mezzo.fr'), ('RTL9 (720p)', 'RTL9.lu'),
       ('MCM Top (France) (1080p)', 'MCMTop.fr')]
FREE = [('TF1 (1080p)', 'TF1.fr'), ('TF1 Series Films (1080p)', 'TF1SeriesFilms.fr'), ('M6 HD (1080p)', 'M6.fr'),
        ('W9 (1080p)', 'W9.fr'), ('6ter (720p)', '6ter.fr'), ('Gulli (1080p)', 'Gulli.fr'), ('NRJ 12', 'NRJ12.fr'),
        ('TMC (1080p)', 'TMC.fr'), ('TFX (1080p)', 'TFX.fr'), ('C Star (1080p)', 'CStar.fr'),
        ('CNews (1080p)', 'CNews.fr'), ('RMC Story (1080p)', 'RMCStory.fr'), ('Arte', 'Arte.fr'),
        ('France 24', 'France24.fr'), ('TV5 Monde (1080p)', 'TV5Monde.fr'), ('TV5MONDE Chefs', 'TV5MONDEChefs.fr'),
        ('MTV Lebanon (1080p)', 'MTVLebanon.lb'), ('Canal 13', 'Canal13.cl'), ('True History', 'TrueHistory.uk'),
        ('Pluto TV Animaux', 'PlutoTVAnimaux.de'), ('Pluto TV Histoire (720p)', 'PlutoTVHistoire.de'),
        ('Cine Action by Pluto TV', 'CineActionbyPlutoTV.de'), ('MTV CLASSICS', 'MTVCLASSICS.de'),
        ('Action Hollywood Movies', 'ActionHollywoodMovies.us'), ('Boing', 'Boing.es'), ('Melody (720p)', 'Melody.fr'),
        ('Comedy Central', 'ComedyCentral.de'), ('Comedy Central South Park', 'ComedyCentralSouthPark.us'),
        ('Comedy Central Animation', 'ComedyCentralAnimation.us'), ('NickToons', 'NickToons.au'),
        ('Warner TV', 'WarnerTV.it'), ('TVM', 'TVM.mg'), ('Viva Madagascar', 'VivaMadagascar.mg'),
        ('Real TV Madagascar', 'RealTV.mg')]


def test_french_pay_channels_are_out_and_the_free_ones_stay():
    patterns = iptv_clean.load_blocklist(os.path.join(ROOT, 'iptv', 'blocklist.txt'))

    def blocked(name, tvg_id):
        return iptv_clean.blocked({'name': name, 'attrs': {'tvg-id': tvg_id + '@SD'}}, patterns)
    assert [name for name, tvg_id in PAY if not blocked(name, tvg_id)] == []
    assert [name for name, tvg_id in FREE if blocked(name, tvg_id)] == []


# --- Toutes les chaînes d'une liste sont mortes -----------------------------------------------------

def test_a_list_whose_channels_are_all_dead_is_not_tested_every_hour(box, monkeypatch):
    channels = [('Chaîne %d' % i, 'http://perso/%d' % i) for i in range(40)]
    box.settings['iptv_raketa'] = '2'                     # seulement la liste de l'utilisateur
    box.own(*channels)
    assert box.scan() is True and len(box.names()) == 40
    report = box.read_report()
    box.note(time=report['time'] - 90000)                 # hier
    box.dead = set(url for _, url in channels)            # l'abonnement est fini
    del box.probed[:]
    for _hour in range(4):
        service._maybe_scan_tv()
    assert len(box.probed) == 40 and len(box.names()) == 40       # testées une fois, TV d'avant gardée
    assert sum(1 for text in box.notified if text.startswith('Aucune chaîne')) == 1
    assert box.read_report()['time'] == report['time'] - 90000    # la dernière bonne analyse reste datée
    assert box.scan() is False and len(box.probed) == 80          # demandée par l'utilisateur : elle part
    later = time.time() + iptvkodi.FAILED_WAIT + 60
    assert iptvkodi.failed_lately() is True and iptvkodi.failed_lately(later) is False
    # Une autre liste : analysée tout de suite, et l'échec est oublié.
    box.settings['iptv_url2'] = 'http://perso/autre.m3u'
    box.own(('Neuve', 'http://perso/neuve'), address='http://perso/autre.m3u')
    service._maybe_scan_tv()
    assert box.names() == ['Neuve'] and not os.path.exists(iptvkodi._failed_path())


def test_a_first_scan_without_any_channel_waits_too(box):
    box.settings['iptv_raketa'] = '2'
    box.own(('Une', 'http://perso/1'))
    box.dead = {'http://perso/1'}
    service._maybe_scan_tv()
    service._maybe_scan_tv()
    assert box.probed == ['http://perso/1'] and iptvkodi.last_scan_age() is None


# --- Réglages changés : appliqués sans analyse ------------------------------------------------------

def _two_lists(box):
    box.own(('Arte SD', 'http://perso/arte'), ('Ma chaîne', 'http://perso/1'))
    box.heights['http://perso/arte'] = 480
    box.github(1000, [('Arte', 'http://gh/arte', 'FR'), ('TVM', 'http://gh/tvm', 'MG')])
    assert box.scan() is True
    del box.probed[:]


@pytest.mark.parametrize('how', ['service', 'bouton'])
def test_changed_tv_settings_are_applied_without_testing_anything(box, how):
    apply = service._maybe_scan_tv if how == 'service' else iptvkodi.check_now
    _two_lists(box)
    before = box.tv()
    apply()
    assert box.tv() == before                             # rien de changé : rien n'est refait
    box.settings['iptv_organize'] = '1'
    apply()
    assert 'France' in box.groups()                       # rangées par pays
    box.settings.update(iptv_organize='0', iptv_favourite='fr')
    apply()
    assert box.names()[0] == 'Arte'                       # la France d'abord
    box.settings['iptv_dedupe'] = 'false'
    apply()
    assert 'http://perso/arte' in box.urls()              # le doublon écarté revient, sans test
    box.settings['iptv_min_quality'] = '2'
    apply()
    assert 'http://perso/arte' not in box.urls() and 'http://perso/1' in box.urls()
    box.settings['iptv_min_quality'] = '0'
    apply()
    assert 'http://perso/arte' in box.urls()              # 480p de nouveau accepté
    assert box.probed == [] and box.asked == []
    if how == 'bouton':
        assert box.notified[-1].startswith('Mises à jour')
        apply()
        assert box.notified[-1].startswith('Déjà à jour')


def test_an_update_of_raketa_flow_does_not_rebuild_every_tv(box, monkeypatch):
    _two_lists(box)
    report = box.read_report()
    del report['settings']                                # rapport d'avant la 2.25
    box.report.write_text(json.dumps(report), encoding='utf-8')
    rebuilt = []
    monkeypatch.setattr(iptvkodi, 'quick_update', lambda force=False, **k: rebuilt.append(force))
    service._maybe_scan_tv()
    assert rebuilt == [False] and box.read_report()['settings']['dedupe'] is True
    box.settings['iptv_dedupe'] = 'false'
    service._maybe_scan_tv()
    assert rebuilt == [False, True]


def test_without_the_raketa_list_a_changed_setting_makes_a_scan_due(box):
    box.settings['iptv_raketa'] = '2'
    box.own(('Une', 'http://perso/1'), ('Deux', 'http://perso/2'))
    box.heights['http://perso/2'] = 480
    assert box.scan() is True and len(box.names()) == 2
    del box.probed[:]
    service._maybe_scan_tv()
    assert box.probed == []
    box.settings['iptv_min_quality'] = '2'
    service._maybe_scan_tv()
    assert len(box.probed) == 2 and box.names() == ['Une']


def test_the_button_offers_a_scan_when_the_lists_changed(box):
    _two_lists(box)
    box.settings['iptv_url2'] = 'http://perso/autre.m3u'
    assert iptvkodi.check_now() is False
    assert box.asked == ['<33538>'] and not box.notified[-1].startswith('Déjà à jour')
    box.settings.update(iptv_url2='', iptv_raketa='1')    # Madagascar seulement : pris tout de suite
    box.github(1000, [], mg=[('TVM', 'http://gh/tvm', 'MG')])
    assert iptvkodi.check_now() is True
    assert 'http://gh/arte' not in box.urls() and 'http://gh/tvm' in box.urls() and len(box.asked) == 2


@pytest.mark.parametrize('how', ['service', 'bouton'])
def test_a_new_guide_address_is_followed_without_touching_the_channels(box, monkeypatch, how):
    _two_lists(box)
    before, stop = box.tv(), []
    box.settings['iptv_epg'] = 'http://guide/epg.xml'
    if how == 'service':
        service._maybe_scan_tv()
    else:
        assert iptvkodi.check_now() is False and box.notified[-1] == '<33539>'
    report = box.read_report()
    assert report['epg'] == 'http://guide/epg.xml' and report['guide_retry'] is True
    assert box.tv() == before and box.probed == []
    monkeypatch.setattr(iptvkodi, 'prepare_guide', lambda epg, text, should_stop=None: stop.append(epg) or 'guide')
    assert iptvkodi.refresh_guide_if_due() is True and stop == ['http://guide/epg.xml']
    assert box.read_report()['guide_retry'] is False


def test_a_guide_removed_from_the_settings_is_not_read_any_more(box, monkeypatch):
    monkeypatch.setattr(iptvkodi, 'prepare_guide', lambda epg, text, should_stop=None: 'guide' if epg else '')
    box.settings['iptv_epg'] = 'http://guide/epg.xml'
    _two_lists(box)
    assert 'http://guide/epg.xml' in box.tv().splitlines()[0]
    channels = box.names()
    box.settings['iptv_epg'] = ''
    box.home.clearProperty(iptvkodi.TV_RELOAD)
    service._maybe_scan_tv()
    assert box.tv().splitlines()[0] == '#EXTM3U' and box.names() == channels      # l'en-tête aussi
    assert iptvkodi.current_guide() == '' and box.home.getProperty(iptvkodi.TV_RELOAD)


def test_a_guide_without_any_of_our_channels_is_not_downloaded_every_hour(box, monkeypatch):
    _two_lists(box)
    box.note(epg='http://guide/autre.xml', guide_retry=True)
    tries = []

    def prepare(epg, text, should_stop=None):
        tries.append(epg)
        raise iptvkodi.GuideFailed('aucune chaîne', retry=False)
    monkeypatch.setattr(iptvkodi, 'prepare_guide', prepare)
    assert iptvkodi.refresh_guide_if_due() is False and iptvkodi.refresh_guide_if_due() is False
    assert len(tries) == 1


# --- Deux écritures du guide en même temps ----------------------------------------------------------

def _guide(channels, programmes):
    now = time.time()

    def at(seconds):
        return time.strftime('%Y%m%d%H%M%S +0000', time.gmtime(now + seconds))
    lines = ['<channel id="C%d"><display-name>C%d</display-name></channel>' % (i, i) for i in range(channels)]
    lines += ['<programme channel="C%d" start="%s" stop="%s"><title>%s</title></programme>'
              % (i, at(k * 60), at(k * 60 + 60), 'x' * 300) for i in range(channels) for k in range(programmes)]
    return ('<?xml version="1.0"?><tv>%s</tv>' % ''.join(lines)).encode('utf-8')


class _Turns(io.BytesIO):
    """Flux lu petit à petit, chacun son tour avec l'autre écriture."""

    def __init__(self, data, mine, other):
        io.BytesIO.__init__(self, data)
        self.mine, self.other = mine, other

    def read(self, size=-1):
        self.mine.wait(2)
        self.mine.clear()
        block = io.BytesIO.read(self, 16384)
        self.other.set()
        return block


def test_two_guides_written_at_once_stay_readable(tmp_path):
    out, errors = str(tmp_path / 'guide.xml'), []
    first, second = threading.Event(), threading.Event()
    first.set()

    def write(count, mine, other):
        try:
            epgslim.slim(_Turns(_guide(20, 30), mine, other), ['C%d' % i for i in range(count)], [], out)
        except Exception as error:
            errors.append(repr(error))
        finally:
            other.set()
    threads = [threading.Thread(target=write, args=(20, first, second)),
               threading.Thread(target=write, args=(7, second, first))]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(30)
    assert errors == []
    count = len(ET.parse(out).getroot().findall('channel'))
    assert count in (7, 20) and os.listdir(str(tmp_path)) == ['guide.xml']


def test_an_interrupted_guide_leaves_nothing_behind(tmp_path):
    out = tmp_path / 'guide.xml'
    out.write_text('<tv>ancien</tv>', encoding='utf-8')
    with pytest.raises(InterruptedError):
        epgslim.slim(io.BytesIO(_guide(20, 110)), ['C1'], [], str(out), should_stop=lambda: True)
    with pytest.raises(ET.ParseError):
        epgslim.slim(io.BytesIO(b'<tv><channel>'), ['C1'], [], str(out))
    assert out.read_text(encoding='utf-8') == '<tv>ancien</tv>' and os.listdir(str(tmp_path)) == ['guide.xml']


def test_the_guide_of_the_day_leaves_the_place_to_a_scan(box, monkeypatch):
    _two_lists(box)
    box.note(epg='http://guide/epg.xml', guide_retry=True)
    seen = []

    def prepare(epg, text, should_stop=None):
        seen.append(should_stop())
        box.home.setProperty(iptvkodi.SCAN_BEAT, str(time.time()))        # une analyse démarre
        seen.append(should_stop())
        box.home.clearProperty(iptvkodi.SCAN_BEAT)
        box.note(time=12345)                                              # … et finit entre-temps
        return 'guide'
    monkeypatch.setattr(iptvkodi, 'prepare_guide', prepare)
    assert iptvkodi.refresh_guide_if_due(should_stop=lambda: False) is True
    report = box.read_report()
    assert seen == [False, True] and report['time'] == 12345 and report['guide_retry'] is False


# --- En-têtes demandés par une liste ----------------------------------------------------------------

def _written(tmp_path, extras, **options):
    path = str(tmp_path / 'raketa.m3u')
    text = '#EXTM3U\n#EXTINF:-1,Une\n%s\nhttp://perso/1.m3u8\n' % '\n'.join(extras)
    tested = iptv.parse_m3u(text)[0]
    iptv.write_m3u([dict(tested)], path, **options)
    with open(path, encoding='utf-8') as handle:
        return tested, handle.read(), path


def test_headers_of_the_test_are_given_to_the_player(tmp_path):
    header = '#EXTHTTP:{"User-Agent":"MyApp/1.0 (TV)","Referer":"https://site.example/","Cookie":"a=1"}'
    tested, text, path = _written(tmp_path, [header])
    assert '#KODIPROP:http-user-agent=MyApp/1.0 (TV)\n' in text
    assert '#KODIPROP:http-referrer=https://site.example/\n' in text
    again = iptv.parse_m3u(text)[0]
    assert again['url'] == 'http://perso/1.m3u8'          # l'adresse ne change pas : choix et ★ gardés
    assert iptv._extra_headers(again) == iptv._extra_headers(tested)
    iptv.write_m3u([again], path)                         # liste reprise un autre jour : pas de doublon
    with open(path, encoding='utf-8') as handle:
        assert handle.read().count('#KODIPROP') == 2


def test_a_referer_with_one_r_is_rewritten_for_iptv_simple(tmp_path):
    for line in ('#EXTVLCOPT:http-referer=https://site.example/', '#KODIPROP:http-referer=https://site.example/'):
        assert '\n#KODIPROP:http-referrer=https://site.example/\n' in _written(tmp_path, [line])[1]


def test_headers_for_inputstream_adaptive_go_in_its_own_options(tmp_path):
    extras = ['#KODIPROP:inputstream=inputstream.adaptive', '#EXTHTTP:{"User-Agent":"My App","Origin":"https://a.b"}']
    text = _written(tmp_path, extras)[1]
    for name in ('manifest_headers', 'stream_headers'):
        assert '#KODIPROP:inputstream.adaptive.%s=Origin=https%%3A%%2F%%2Fa.b&User-Agent=My%%20App\n' % name in text
    assert 'http-user-agent' not in text
    # Module absent de cet appareil : lecteur normal de Kodi, avec l'en-tête qu'il comprend.
    text = _written(tmp_path, extras, missing_modules=('inputstream.adaptive',))[1]
    assert '#KODIPROP:http-user-agent=My App\n' in text and 'inputstream.adaptive' not in text


def test_ordinary_options_are_written_as_before(tmp_path):
    for lines in (['#EXTVLCOPT:http-user-agent=VLC/3', '#EXTVLCOPT--http-reconnect=true', '#EXTVLCOPT:program=2',
                   '#KODIPROP:inputstream=inputstream.ffmpegdirect', '#EXTVLCOPT:http-referrer=https://a.b/'],
                  ['#EXTHTTP:pas du json', '#EXTVLCOPT--http-reconnect=true'],
                  # Celui qu'IPTV Simple lit déjà l'emporte, comme pendant le test.
                  ['#EXTVLCOPT:http-user-agent=VLC/3', '#EXTHTTP:{"User-Agent":"Autre"}']):
        text = _written(tmp_path, lines)[1]
        assert text.splitlines()[2:] == lines + ['http://perso/1.m3u8']
