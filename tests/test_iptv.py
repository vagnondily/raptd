# -*- coding: utf-8 -*-
"""Tests du filtre IPTV avec un petit serveur HLS local (sans Kodi)."""
import functools
import http.server
import os
import sys
import threading

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'plugin.video.raketaflow', 'resources', 'lib'))

from raketa import iptv  # noqa: E402

TS_PACKET = b'\x47' + b'\x00' * 187


def _make_site(root):
    files = {
        # Chaîne 1080p via liste maîtresse
        'fhd/master.m3u8': '#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=800000,RESOLUTION=640x360\nlow.m3u8\n'
                           '#EXT-X-STREAM-INF:BANDWIDTH=4000000,RESOLUTION=1920x1080\nhigh.m3u8\n',
        'fhd/high.m3u8': '#EXTM3U\n#EXT-X-TARGETDURATION:6\n#EXTINF:6.0,\nseg1.ts\n#EXTINF:6.0,\nseg2.ts\n',
        'fhd/seg2.ts': TS_PACKET * 2000,
        # Chaîne SD sans liste maîtresse, nom « (480p) »
        'sd/live.m3u8': '#EXTM3U\n#EXTINF:5,\nchunk.ts\n',
        'sd/chunk.ts': TS_PACKET * 500,
        # Liste vide et segment qui n'est pas de la vidéo
        'empty/live.m3u8': '#EXTM3U\n#EXT-X-TARGETDURATION:6\n',
        'bad/live.m3u8': '#EXTM3U\n#EXTINF:5,\nchunk.ts\n',
        'bad/chunk.ts': b'<html>blocked</html>',
    }
    for name, content in files.items():
        path = os.path.join(root, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'wb') as handle:
            handle.write(content if isinstance(content, bytes) else content.encode())


def _serve(root):
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=root)
    handler.log_message = lambda *args: None
    server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def test_probe_select_and_write(tmp_path):
    _make_site(str(tmp_path))
    server = _serve(str(tmp_path))
    base = 'http://127.0.0.1:%d/' % server.server_address[1]
    playlist = '\n'.join([
        '#EXTM3U',
        '#EXTINF:-1 tvg-id="tvm.mg" tvg-logo="logo.png" group-title="Madagascar",TVM HD',
        base + 'fhd/master.m3u8',
        '#EXTINF:-1 group-title="Madagascar",TVM (480p)',
        base + 'sd/live.m3u8|User-Agent=Test',
        '#EXTINF:-1,Chaine vide',
        base + 'empty/live.m3u8',
        '#EXTINF:-1,Chaine bloquee',
        base + 'bad/live.m3u8',
        '#EXTINF:-1,Chaine morte',
        base + 'missing.m3u8',
        '#EXTINF:-1,France 2',
        base + 'sd/live.m3u8',
        '#EXTINF:-1,France 3',
        base + 'sd/live.m3u8',
    ])
    channels = iptv.parse_m3u(playlist, 'Liste 1')
    assert len(channels) == 7
    iptv.probe_all(channels, timeout=5, workers=3)
    results = {c['name']: c['probe'] for c in channels}
    assert results['TVM HD']['ok'] and results['TVM HD']['height'] == 1080
    assert results['TVM (480p)']['ok'] and results['TVM (480p)']['height'] == 480
    assert not results['Chaine vide']['ok']
    assert not results['Chaine bloquee']['ok']
    assert not results['Chaine morte']['ok']

    kept = iptv.select(channels, min_height=0)
    assert [c['name'] for c in kept] == ['TVM HD', 'France 2', 'France 3']   # doublon TVM fusionné
    hd_only = iptv.select(channels, min_height=720, keep_unknown=False)
    assert [c['name'] for c in hd_only] == ['TVM HD']
    hd_or_unknown = iptv.select(channels, min_height=720)
    assert [c['name'] for c in hd_or_unknown] == ['TVM HD', 'France 2', 'France 3']

    out = tmp_path / 'out.m3u'
    iptv.write_m3u(kept, str(out), epg_url='http://epg.example/guide.xml')
    text = out.read_text()
    assert text.startswith('#EXTM3U url-tvg="http://epg.example/guide.xml"')
    assert 'tvg-chno="1"' in text and 'group-title="Madagascar"' in text and 'raketa-quality="FHD"' in text
    assert iptv.summary(channels, kept)['working'] == 4
    server.shutdown()


def test_channel_key():
    assert iptv.channel_key('TF1 HD') == iptv.channel_key('TF1 (720p)') == 'tf1'
    assert iptv.channel_key('France 2') != iptv.channel_key('France 3')
    assert iptv.channel_key('Arte (1080p) [Geo-blocked]') == 'arte'
