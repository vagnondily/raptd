# -*- coding: utf-8 -*-
"""Défauts trouvés à l'audit (2.5.1) : chacun a son test."""
import os
import sys
import threading

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'plugin.video.raketaflow', 'resources', 'lib'))
sys.path.insert(0, os.path.dirname(__file__))

import pytest  # noqa: E402

from raketa import downloads, store as store_mod, suggest, profiles  # noqa: E402
from test_premium import _Server  # noqa: E402


# --- Fichiers JSON -------------------------------------------------------------------------------

def test_jsondict_pop_returns_the_removed_value(tmp_path):
    data = store_mod.JsonDict(str(tmp_path / 'q.json'))
    data.set('a', {'n': 1})
    assert data.pop('a') == {'n': 1}
    assert data.pop('a') is None and data.pop('a', 'x') == 'x'
    assert data.all() == {}


def test_concurrent_writers_keep_every_key(tmp_path):
    data = store_mod.JsonDict(str(tmp_path / 'race.json'))
    errors = []

    def writer(n):
        try:
            for i in range(60):
                data.set('%d-%d' % (n, i), i)
        except Exception as error:          # pragma: no cover - c'est l'échec recherché
            errors.append(error)
    threads = [threading.Thread(target=writer, args=(n,)) for n in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors
    assert len(data.all()) == 6 * 60
    assert not [f for f in os.listdir(str(tmp_path)) if f.endswith('.tmp')]


# --- Téléchargements -----------------------------------------------------------------------------

def _hls_files(segs, total=None):
    count = len(segs) if total is None else total
    playlist = '#EXTM3U\n' + ''.join('#EXTINF:6,\ns%d.ts\n' % i for i in range(count)) + '#EXT-X-ENDLIST\n'
    files = {'/h/index.m3u8': (playlist.encode('utf-8'), 'application/vnd.apple.mpegurl')}
    files.update(('/h/s%d.ts' % i, (segs[i], 'video/mp2t')) for i in range(len(segs)))
    return files


def test_hls_resume_cuts_segments_written_after_the_last_save(tmp_path):
    segs = [os.urandom(40 * 1024) for _ in range(4)]
    server = _Server(_hls_files(segs))
    try:
        store = downloads.Store(str(tmp_path / 'd.json'))
        store.add({'key': 'm1', 'title': 'Film'})
        holder = {}

        def pause_after_three():
            # (2.18.4 : la pause est aussi vue pendant la lecture d'un morceau, pas seulement entre deux)
            return holder['fetcher'].received >= 3 * 40 * 1024
        fetcher = holder['fetcher'] = downloads.Fetcher(store, 'm1', should_pause=pause_after_three)
        fetcher.saved_at = 10 ** 12            # comme si le dernier enregistrement venait d'avoir lieu
        with pytest.raises(InterruptedError):
            fetcher.fetch(server.base + '/h/index.m3u8', str(tmp_path), 'Film', source='src-a')
        entry = store.get('m1')
        assert entry['segment'] == 3 and entry['bytes'] == 3 * 40 * 1024
        # Simule un morceau plus long que ce qui a été noté (segment écrit puis coupure).
        with open(str(tmp_path / 'Film.ts.part'), 'ab') as handle:
            handle.write(b'garbage')
        again = downloads.Fetcher(store, 'm1', should_pause=lambda: False)
        path = again.fetch(server.base + '/h/index.m3u8', str(tmp_path), 'Film', source='src-a')
        assert open(path, 'rb').read() == b''.join(segs)
    finally:
        server.close()


def test_a_new_source_never_continues_another_sources_part(tmp_path):
    first, second = os.urandom(500 * 1024), os.urandom(400 * 1024)
    server = _Server({'/a.mp4': (first, 'video/mp4'), '/b.mp4': (second, 'video/mp4')}, cut_after=200 * 1024)
    try:
        store = downloads.Store(str(tmp_path / 'd.json'))
        store.add({'key': 'm1', 'title': 'Film'})
        fetcher = downloads.Fetcher(store, 'm1', should_pause=lambda: False)
        with pytest.raises((IOError, OSError)):
            fetcher.fetch(server.base + '/a.mp4', str(tmp_path), 'Film', source='site-a')
        assert (tmp_path / 'Film.mp4.part').exists()
        server.cut_after = None
        path = fetcher.fetch(server.base + '/b.mp4', str(tmp_path), 'Film', source='site-b')
        assert open(path, 'rb').read() == second            # pas de mélange des deux vidéos
    finally:
        server.close()


def test_full_disk_stops_instead_of_trying_other_sources(tmp_path, monkeypatch):
    server = _Server({'/v.mp4': (os.urandom(300 * 1024), 'video/mp4')})
    try:
        store = downloads.Store(str(tmp_path / 'd.json'))
        store.add({'key': 'm1', 'title': 'Film'})
        monkeypatch.setattr(downloads, 'free_space', lambda path: 1024)
        fetcher = downloads.Fetcher(store, 'm1', should_pause=lambda: False)
        with pytest.raises(downloads.DiskFull):
            fetcher.fetch(server.base + '/v.mp4', str(tmp_path), 'Film', source='s')
    finally:
        server.close()


def test_drop_parts_removes_every_extension_of_one_title_only(tmp_path):
    for name in ('Film.mp4.part', 'Film.ts.part', 'Film.mkv', 'Film 2.mp4.part'):
        (tmp_path / name).write_bytes(b'x')
    downloads.drop_parts(str(tmp_path), 'Film')
    assert sorted(os.listdir(str(tmp_path))) == ['Film 2.mp4.part', 'Film.mkv']


# --- Listes, reprise, propositions ---------------------------------------------------------------

def test_a_full_list_says_the_title_was_not_added(tmp_path, monkeypatch):
    from raketa import lists
    monkeypatch.setattr(lists, 'MAX_ITEMS', 2)
    box = lists.Lists(str(tmp_path / 'lists.json'))
    assert box.add('Films', {'key': 'a'}) and box.add('Films', {'key': 'b'})
    assert box.add('Films', {'key': 'c'}) is False
    assert [e['key'] for e in box.items('Films')] == ['a', 'b']


def test_kids_keyboard_suggestions_keep_family_titles_only():
    data = {'results': [
        {'media_type': 'movie', 'title': 'Vaiana', 'genre_ids': [16, 10751], 'popularity': 5},
        {'media_type': 'movie', 'title': 'Saw', 'genre_ids': [27, 53], 'popularity': 9},
        {'media_type': 'tv', 'name': 'Bluey', 'genre_ids': [16, 10762], 'popularity': 3}]}
    found = suggest.parse_results(data)
    assert [e['title'] for e in profiles.kid_filter(found)] == ['Vaiana', 'Bluey']


# --- TV en direct --------------------------------------------------------------------------------

from raketa import iptv, iptvorg, epgslim, tvfav, debrid  # noqa: E402


def test_extinf_commas_inside_quotes_or_names_are_kept():
    text = ('#EXTM3U\n#EXTINF:-1 tvg-id="C.fr" group-title="Info,Sport",Canal+, Sport\nhttp://h/c.m3u8\n')
    channel = iptv.parse_m3u(text)[0]
    assert channel['name'] == 'Canal+, Sport'
    assert channel['attrs']['group-title'] == 'Info,Sport'
    marked = tvfav.mark_m3u(text, ['Canal+, Sport'], 'Favoris')
    assert 'group-title="Favoris;Info,Sport",Canal+, Sport' in marked
    ids, names = epgslim.channel_keys(text)
    assert 'Canal+, Sport' in names


def test_channel_headers_reach_every_request_of_the_test():
    channel = {'url': 'http://h/live.m3u8|Referer=https%3A%2F%2Fsite%2F&User-Agent=UA1',
               'extras': ['#KODIPROP:inputstream.adaptive.stream_headers=Origin=https://site&X-Token=abc',
                          '#EXTHTTP:{"Cookie": "a=1"}']}
    base, headers = iptv.channel_headers(channel)
    assert base == 'http://h/live.m3u8'
    assert headers == {'Referer': 'https://site/', 'User-Agent': 'UA1', 'Origin': 'https://site',
                       'X-Token': 'abc', 'Cookie': 'a=1'}


def test_non_http_channels_are_kept_untested():
    for url in ('rtmp://h/live', 'rtsp://h/x', 'udp://@239.0.0.1:1234', 'plugin://plugin.video.x/?a=1'):
        result = iptv.probe({'url': url, 'name': 'X HD'})
        assert result['ok'] and result['kind'] == 'untested', url
    assert iptv.testable('HTTP://H/X.m3u8') and iptv.testable('/storage/x.ts')


def test_same_name_in_two_countries_stays_two_channels():
    def chan(name, tvg_id, height):
        return {'name': name, 'url': 'http://h/%s%s' % (tvg_id, height), 'attrs': {'tvg-id': tvg_id},
                'probe': {'ok': True, 'height': height}}
    kept = iptv.select([chan('TVM', 'TVM.mg@SD', 480), chan('TVM', 'TVM.mt', 720),
                        chan('TVM HD', 'TVM.mg@HD', 1080), chan('TVM', '', 360)])
    assert [(c['attrs']['tvg-id'], c['probe']['height']) for c in kept] == [('TVM.mg@HD', 1080), ('TVM.mt', 720)]


def test_non_latin_names_are_not_all_the_same_channel():
    assert iptv.channel_key(u'الجزيرة') != iptv.channel_key(u'العربية')
    assert iptv.channel_key(u'الجزيرة HD') == iptv.channel_key(u'الجزيرة')
    assert tvfav.key(u'★ TF1 HD') == tvfav.key('TF1 (720p)')


def test_starred_channels_are_tested_first_even_past_the_limit():
    channels = [{'name': 'Chaine %d' % i, 'url': 'u%d' % i, 'attrs': {'tvg-id': 'C%d.us' % i}} for i in range(5)]
    channels.append({'name': 'Ma Chaine HD', 'url': 'fav', 'attrs': {'tvg-id': 'M.us'}})
    tested, skipped = iptvorg.test_order(channels, ['mg'], 'fr', limit=2, favourite_names=[u'★ Ma Chaine'])
    assert tested[0]['url'] == 'fav' and len(tested) == 2


def test_guide_channels_found_by_name_take_the_list_ids(tmp_path):
    import io
    m3u = '#EXTM3U\n#EXTINF:-1 tvg-id="TVM.mg@SD" tvg-name="TVM",TVM\nhttp://h/tvm\n'
    now = 1800000000
    start = '20270115080000 +0000'
    xml = ('<tv><channel id="tvm-madagascar"><display-name>TVM HD</display-name></channel>'
           '<programme channel="tvm-madagascar" start="%s" stop="%s"><title>Journal</title></programme>'
           '<channel id="other"><display-name>Other</display-name></channel></tv>') % (start, start)
    ids, names = epgslim.channel_keys(m3u)
    out = str(tmp_path / 'g.xml')
    count, programmes = epgslim.slim(io.BytesIO(xml.encode('utf-8')), ids, names, out, now=now,
                                     rename=epgslim.channel_map(m3u))
    text = open(out, encoding='utf-8').read()
    assert count == 1 and programmes == 1
    assert 'id="TVM.mg@SD"' in text and 'channel="TVM.mg@SD"' in text and 'tvm-madagascar' not in text


def test_guide_slimming_stops_for_a_video(tmp_path):
    import io
    xml = '<tv>' + ''.join('<channel id="c%d"><display-name>C%d</display-name></channel>' % (i, i)
                           for i in range(5000)) + '</tv>'
    out = str(tmp_path / 'g.xml')
    with pytest.raises(InterruptedError):
        epgslim.slim(io.BytesIO(xml.encode('utf-8')), {'c1'}, [], out, should_stop=lambda: True)
    assert not os.path.exists(out)


def test_playlist_bom_is_removed(tmp_path):
    path = tmp_path / 'l.m3u'
    path.write_bytes(b'\xef\xbb\xbf#EXTM3U\n#EXTINF:-1,A\nhttp://h/a\n')
    assert iptv.load_playlist(str(path)).startswith('#EXTM3U')


# --- Comptes premium -----------------------------------------------------------------------------

class _Memory(object):
    def __init__(self, **values):
        self.values = dict(values)

    def get(self, key):
        return self.values.get(key, '')

    def put(self, key, value):
        self.values[key] = value or ''


def test_real_debrid_token_is_renewed_before_the_next_maintenance(monkeypatch):
    import time
    memory = _Memory(rd_refresh='R', rd_client_secret='S', rd_client_id='C', rd_token='OLD',
                     rd_expires=str(int(time.time() + 3600)))
    monkeypatch.setattr(debrid, 'settings', memory)
    pushed = []
    monkeypatch.setattr(debrid, 'push_to_vstream', lambda *a: pushed.append(memory.get('rd_token')))
    monkeypatch.setattr(debrid, 'http', lambda *a, **k: (200, {'access_token': 'NEW', 'expires_in': 86400}))
    rd = debrid.RealDebrid()
    assert rd.refresh() is False                      # pas encore expiré
    assert rd.refresh(margin=debrid.REFRESH_MARGIN)  # mais expirerait avant le prochain entretien
    assert memory.get('rd_token') == 'NEW' and pushed == ['NEW']


class _VSettings(object):
    def __init__(self):
        self.values = {}

    def setSetting(self, key, value):
        self.values[key] = value


def _kodi_module():
    from test_player_features import _fake_kodi_modules
    _fake_kodi_modules()
    from raketa import kodi as module
    return module


def test_turning_vstream_sharing_off_takes_the_premium_key_back(monkeypatch):
    # Avant : couper « Transmettre les comptes à vStream » laissait la clé dans vStream.
    _kodi = _kodi_module()
    memory = _Memory(rd_token='TOKEN')
    monkeypatch.setattr(debrid, 'settings', memory)
    monkeypatch.setattr(debrid, '_read_hosts', dict)
    share = ['true']
    monkeypatch.setattr(_kodi, 'setting_bool', lambda key, default=False: share[0] == 'true' if key == 'debrid_vstream' else default)
    rd = debrid.PROVIDERS[0]
    monkeypatch.setattr(type(rd), 'connected', lambda self: True)
    monkeypatch.setattr(type(rd), 'secret', lambda self: 'TOKEN')
    vstream = _VSettings()
    debrid.push_to_vstream(vstream)
    premium, token = rd.vstream
    assert vstream.values[token] == 'TOKEN' and vstream.values[premium] == 'true'
    share[0] = 'false'
    debrid.push_to_vstream(vstream)
    assert vstream.values[token] == '' and vstream.values[premium] == 'false'
    assert memory.get(rd.key + '_pushed') == ''


def test_the_vstream_sharing_option_is_applied_once_when_changed(monkeypatch):
    memory = _Memory()
    monkeypatch.setattr(debrid, 'settings', memory)
    _kodi = _kodi_module()
    share = [True]
    monkeypatch.setattr(_kodi, 'setting_bool', lambda key, default=False: share[0] if key == 'debrid_vstream' else default)
    calls = []
    monkeypatch.setattr(debrid, 'push_to_vstream', lambda *a: calls.append(1))
    assert debrid.follow_vstream_option() and not debrid.follow_vstream_option()
    share[0] = False
    assert debrid.follow_vstream_option() and len(calls) == 2


# --- Service -------------------------------------------------------------------------------------

from raketa import gate  # noqa: E402


def test_a_retaken_slot_is_not_freed_by_its_old_holder(tmp_path, monkeypatch):
    folder = str(tmp_path / 'slots')
    slow = gate.Slot(folder, places=1, wait=0.1)
    assert slow.acquire()
    # L'appel lent dépasse STALE_AFTER : un autre reprend la place.
    old = os.path.getmtime(slow.path) - gate.STALE_AFTER - 5
    os.utime(slow.path, (old, old))
    fresh = gate.Slot(folder, places=1, wait=0.1)
    assert fresh.acquire()
    slow.release()                                   # ne doit pas libérer la place de « fresh »
    third = gate.Slot(folder, places=1, wait=0.1, sleep=lambda s: None)
    assert not third.acquire()
    fresh.release()
    assert third.acquire()


def test_own_iptv_simple_list_is_recognised():
    mine = ('<settings><setting id="kodi_addon_instance_name">Raketa TV</setting>'
            '<setting id="m3uPath">/x.m3u</setting></settings>')
    theirs = '<settings><setting id="m3uUrl">http://provider/list.m3u</setting></settings>'
    empty = '<settings><setting id="m3uUrl" /><setting id="m3uPath" /></settings>'
    assert not iptv.own_list_in([mine, empty], 'Raketa TV')
    assert iptv.own_list_in([mine, theirs], 'Raketa TV')


# --- Chaîne de lecture ---------------------------------------------------------------------------

from raketa import textmatch, crawler, sources  # noqa: E402


def test_sequel_numbers_are_different_films():
    sim = textmatch.title_similarity
    assert sim('Toy Story 2', 'Toy Story 4 (2019) VF', numbers=True) == 0.0
    assert sim('John Wick 4', 'John Wick 2', numbers=True) == 0.0
    assert sim('Dune', 'Dune 2 VOSTFR', numbers=True) < crawler.MIN_SIMILARITY
    assert sim('Toy Story 2', 'Toy Story 2 [1080p] (1999)', numbers=True) == 1.0
    assert sim('Arcane', 'Arcane - Saison 2 VF') == 1.0          # « saison 2 » n'est pas un numéro de titre


def test_titles_made_of_a_year_or_a_tag_can_be_found():
    sim = textmatch.title_similarity
    assert sim('2012', '2012 (2009) VF', numbers=True) == 1.0
    assert sim('1984', '1984 VOSTFR') == 1.0
    assert sim('Cam', 'Cam (2018) VOSTFR') == 1.0


def _item(label):
    return {'label': label, 'folder': True, 'path': 'plugin://v/?t=%s' % label, 'params': {}}


def test_exact_title_wins_over_spin_offs_and_navigation_like_titles_stay():
    work = crawler.Work('episode', 'The Walking Dead', season=1, episode=1)
    picked = crawler.pick_results(work, [_item('Fear the Walking Dead'), _item('The Walking Dead')])
    assert [i['label'] for i in picked] == ['The Walking Dead']
    searching = crawler.Work('movie', 'Searching', year=2018)
    assert [i['label'] for i in crawler.pick_results(searching, [_item('Searching (2018)'),
                                                                 _item('Page suivante')])] == ['Searching (2018)']


def test_title_words_do_not_decide_language_or_quality():
    french = sources.analyse('The French Dispatch (VO) Uqload', {'sLang': 'VO'}, 'The French Dispatch', 'The French Dispatch')
    assert french['lang'] == 'vo'
    dual = sources.analyse('Dual Uqload', {}, 'Dual', 'Dual')
    assert dual['lang'] is None
    web = sources.analyse("Charlotte's Web Uqload", {}, "Charlotte's Web", "Charlotte's Web")
    assert web['height'] is None
    folder = sources.analyse('Uqload', {}, 'Dune VF 1080p', 'Dune')
    assert folder['lang'] == 'vf' and folder['height'] == 1080      # les dossiers complètent


def test_search_threads_stop_once_the_result_is_returned():
    import time
    calls = []
    lock = threading.Lock()

    hoster = {'site': 'cHosterGui', 'function': 'play'}

    def lister(path):
        with lock:
            calls.append(path)
        if 'globalSearch' in path:
            return [dict(_item('Dune'), path='plugin://v/?r=%d' % i) for i in range(6)]
        time.sleep(0.1)
        n = len(calls)
        # Un lien SD (sous le minimum : jamais « assez bon ») et un dossier de plus à fouiller.
        return [{'label': 'Dune 360p Uqload', 'folder': False, 'path': 'plugin://h/?n=%d' % n, 'params': hoster},
                {'label': 'Dossier', 'folder': True, 'path': path + '/d%d' % n, 'params': {}}]
    work = crawler.Work('movie', 'Dune')
    ranked, _, _ = crawler.find_sources(work, lister, sources.Prefs(min_quality=2), soft_budget=0.2,
                                        hard_budget=0.3, parallel=3)
    assert ranked
    after = len(calls)
    time.sleep(0.8)
    assert len(calls) <= after + 3            # au plus l'appel en cours de chaque fil


def test_old_star_group_is_replaced():
    # L'ancien groupe « ⭐ Favoris » (carré vide à l'écran) disparaît au profit du nouveau nom.
    from raketa import tvfav
    text = '#EXTM3U\n#EXTINF:-1 group-title="⭐ Favoris;Infos",RTA\nhttp://r\n#EXTINF:-1 group-title="⭐ Favoris",TVM\nhttp://t\n'
    out = tvfav.mark_m3u(text, ['TVM'], '★ Favoris')
    assert '⭐' not in out
    assert 'group-title="★ Favoris",TVM' in out
    assert 'group-title="Infos",RTA' in out
