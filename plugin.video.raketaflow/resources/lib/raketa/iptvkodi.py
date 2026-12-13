# -*- coding: utf-8 -*-
"""TV en direct dans Kodi : analyse des 6 listes, liste filtrée, réglage d'IPTV Simple."""
import json
import os
import re
import time

import xbmc
import xbmcgui
import xbmcvfs

from . import iptv, iptvorg, kodi
from .kodi import T

SLOTS = 6
PVR_ID = 'pvr.iptvsimple'
INSTANCE_NAME = 'Raketa TV'
MIN_HEIGHTS = (0, 480, 720, 1080)
ORGANIZE = ('category', 'country', 'source')


def _paths():
    return (kodi.profile_path('iptv', 'raketa.m3u'), kodi.profile_path('iptv', 'report.json'))


def configured_sources():
    sources = []
    for slot in range(1, SLOTS + 1):
        url = kodi.setting('iptv_url%d' % slot).strip()
        if url and kodi.setting_bool('iptv_on%d' % slot, True):
            name = kodi.setting('iptv_name%d' % slot).strip() or T(32600) % slot
            sources.append((name, url))
    return sources


def last_scan_age():
    _, report_path = _paths()
    try:
        with open(report_path, 'r', encoding='utf-8') as handle:
            return time.time() - json.load(handle).get('time', 0)
    except (IOError, OSError, ValueError):
        return None


def iptv_scan(background=False):
    sources = configured_sources()
    if not sources:
        if not background and xbmcgui.Dialog().yesno(
                kodi.NAME, T(32601)):
            iptv_pick()
        return False
    monitor = xbmc.Monitor()
    if background:
        dialog = xbmcgui.DialogProgressBG()
        dialog.create(kodi.NAME, T(32602))
        cancelled = monitor.abortRequested
    else:
        dialog = xbmcgui.DialogProgress()
        dialog.create(kodi.NAME, T(32603))
        cancelled = lambda: dialog.iscanceled() or monitor.abortRequested()  # noqa: E731

    def update(pct, text):
        if background:
            dialog.update(pct, kodi.NAME, text)
        else:
            dialog.update(pct, text)

    channels, errors, guides = [], [], []
    for index, (name, url) in enumerate(sources):
        update(int(5 * index / len(sources)), T(32604) % name)
        try:
            text = iptv.load_playlist(url, timeout=25)
            guides += [g for g in iptvorg.header_epg(text) if g not in guides]
            found = iptv.parse_m3u(text, name)
            channels.extend(found)
        except Exception as error:
            errors.append('%s : %s' % (name, str(error)[:80]))
        if cancelled():
            break
    seen, unique = set(), []
    for channel in channels:
        if channel['url'] not in seen:
            seen.add(channel['url'])
            unique.append(channel)
    total = len(unique)

    def progress(done, count):
        update(5 + int(90 * done / max(1, count)), T(32605) % (done, count))

    iptv.probe_all(unique, timeout=max(3, kodi.setting_int('iptv_timeout', 8)),
                   workers=max(1, kodi.setting_int('iptv_workers', 6)), progress=progress, should_stop=cancelled)
    stopped = cancelled()
    min_height = MIN_HEIGHTS[min(3, max(0, kodi.setting_int('iptv_min_quality', 0)))]
    kept = iptv.select([c for c in unique if 'probe' in c], min_height=min_height,
                       keep_unknown=kodi.setting_bool('iptv_keep_unknown', True),
                       dedupe=kodi.setting_bool('iptv_dedupe', True))
    dialog.close()
    if stopped and not background:
        if not xbmcgui.Dialog().yesno(kodi.NAME, T(32606) % (sum(1 for c in unique if 'probe' in c), total)):
            return False
    if not kept:
        xbmcgui.Dialog().ok(kodi.NAME, T(32607) % '[CR]'.join(errors[:5]))
        return False

    kept = arrange(kept)
    m3u_path, report_path = _paths()
    epg = kodi.setting('iptv_epg').strip() or (guides[0] if guides else '')
    iptv.write_m3u(kept, m3u_path, epg)
    stats = iptv.summary(unique, kept)
    report = {
        'time': int(time.time()), 'stats': stats, 'errors': errors, 'epg': epg, 'guides': guides,
        'groups': _group_counts(kept),
        'sources': [{'name': n, 'url': u} for n, u in sources],
        'failed': [{'name': c['name'], 'source': c['source'], 'error': c['probe'].get('error', '')}
                   for c in unique if 'probe' in c and not c['probe'].get('ok')][:300],
    }
    with open(report_path, 'w', encoding='utf-8') as handle:
        json.dump(report, handle, ensure_ascii=False)
    configure_pvr(m3u_path, epg)
    quality = ', '.join('%d %s' % (n, q) for q, n in sorted(stats['by_quality'].items()))
    kodi.notify(T(32608) % (stats['kept'], stats['total'], quality), ms=6000)
    return True


def iptv_report():
    _, report_path = _paths()
    try:
        with open(report_path, 'r', encoding='utf-8') as handle:
            report = json.load(handle)
    except (IOError, OSError, ValueError):
        xbmcgui.Dialog().ok(kodi.NAME, T(32609))
        return
    stats = report['stats']
    lines = [
        T(32610) % time.strftime('%d/%m/%Y %H:%M', time.localtime(report['time'])),
        T(32611) % stats['total'],
        T(32612) % stats['working'],
        T(32613) % stats['kept'],
        T(32614) % ', '.join('%s %d' % (q, n) for q, n in sorted(stats['by_quality'].items())),
        T(32615) % (report.get('epg') or T(32616)),
    ]
    if report.get('groups'):
        lines += ['', T(32617)] + ['  • %s : %d' % (g, n) for g, n in report['groups']]
    lines += ['', T(32618)] + ['  • %s' % s['name'] for s in report.get('sources', [])]
    if report.get('errors'):
        lines += ['', T(32619)] + ['  • %s' % e for e in report['errors']]
    if report.get('failed'):
        lines += ['', T(32620)]
        lines += ['  • %s (%s) : %s' % (f['name'], f['source'], f['error'] or T(32621))
                  for f in report['failed']]
    xbmcgui.Dialog().textviewer(T(32622), '\n'.join(lines))


def _group_counts(channels):
    counts, order = {}, []
    for channel in channels:
        group = channel.get('group') or ''
        if group not in counts:
            order.append(group)
            counts[group] = 0
        counts[group] += 1
    return [(g, counts[g]) for g in order]


def arrange(channels):
    """Bouquet rangé : pays favoris en tête (Madagascar), puis catégories, pays ou listes."""
    mode = ORGANIZE[min(2, max(0, kodi.setting_int('iptv_organize', 0)))]
    favourites = [c for c in kodi.setting('iptv_favourite', 'mg').replace(';', ',').split(',') if c.strip()]
    lang = 'fr' if xbmc.getLanguage(xbmc.ISO_639_1) == 'fr' else 'en'
    return iptvorg.organize(channels, mode, favourites, lang)


def iptv_pick():
    """Ajoute des listes publiques iptv-org (pays, langue, catégorie, région) dans les cases libres."""
    kinds = [('countries', T(32623)), ('languages', T(32624)), ('categories', T(32625)), ('regions', T(32626))]
    dialog = xbmcgui.Dialog()
    kind = dialog.select(T(32627), [label for _, label in kinds])
    if kind < 0:
        return
    kind = kinds[kind][0]
    options = iptvorg.choices(kind)
    picked = dialog.multiselect(T(32628), [label for _, label in options])
    if not picked:
        return
    free = [slot for slot in range(1, SLOTS + 1) if not kodi.setting('iptv_url%d' % slot).strip()]
    added = []
    for index in picked:
        code, label = options[index]
        address = iptvorg.url(kind, code)
        if any(kodi.setting('iptv_url%d' % s).strip() == address for s in range(1, SLOTS + 1)):
            continue
        if not free:
            dialog.ok(kodi.NAME, T(32629))
            break
        slot = free.pop(0)
        kodi.ADDON.setSetting('iptv_name%d' % slot, 'iptv-org · %s' % label)
        kodi.ADDON.setSetting('iptv_url%d' % slot, address)
        kodi.ADDON.setSetting('iptv_on%d' % slot, 'true')
        added.append(label)
    if added and dialog.yesno(kodi.NAME, T(32630) % ', '.join(added)):
        iptv_scan()


def iptv_apply():
    m3u_path, _ = _paths()
    if os.path.exists(m3u_path):
        configure_pvr(m3u_path, kodi.setting('iptv_epg').strip())
        kodi.notify(T(32631))
    else:
        iptv_scan()


def _instance_files(folder):
    files = {}
    if os.path.isdir(folder):
        for name in os.listdir(folder):
            match = re.match(r'instance-settings-(\d+)\.xml$', name)
            if match:
                files[int(match.group(1))] = os.path.join(folder, name)
    return files


def configure_pvr(m3u_path, epg_url):
    """Crée (ou met à jour) une instance « Raketa TV » d'IPTV Simple qui lit la liste filtrée."""
    if not kodi.has_addon(PVR_ID):
        xbmc.executebuiltin('InstallAddon(%s)' % PVR_ID, True)
        if not kodi.has_addon(PVR_ID):
            kodi.notify(T(32632), ms=6000)
            return False
    folder = xbmcvfs.translatePath('special://profile/addon_data/%s/' % PVR_ID)
    if not os.path.isdir(folder):
        os.makedirs(folder)
    files = _instance_files(folder)
    target = None
    for number, path in files.items():
        with open(path, 'r', encoding='utf-8', errors='replace') as handle:
            if '>%s<' % INSTANCE_NAME in handle.read():
                target = path
                break
    if not target:
        target = os.path.join(folder, 'instance-settings-%d.xml' % ((max(files) + 1) if files else 1))
    values = [
        ('kodi_addon_instance_name', INSTANCE_NAME), ('kodi_addon_instance_enabled', 'true'),
        ('m3uPathType', '0'), ('m3uPath', m3u_path), ('m3uCache', 'false'),
        ('startNum', '1'), ('numberByOrder', 'false'),
    ]
    epg_url = (epg_url or '').strip()
    if epg_url and not epg_url.lower().startswith(('http://', 'https://')):
        # Guide XMLTV sur une clé USB ou dans la mémoire de la box : chemin local
        values += [('epgPathType', '0'), ('epgPath', epg_url), ('epgUrl', ''), ('epgCache', 'true')]
    else:
        values += [('epgPathType', '1'), ('epgUrl', epg_url), ('epgPath', ''), ('epgCache', 'true')]
    values.append(('logoFromEpg', '1'))
    body = ['<settings version="2">']
    for key, value in values:
        value = (value or '').replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')
        body.append('    <setting id="%s">%s</setting>' % (key, value) if value else '    <setting id="%s" />' % key)
    body.append('</settings>')
    with open(target, 'w', encoding='utf-8') as handle:
        handle.write('\n'.join(body) + '\n')
    # Redémarrer l'add-on pour qu'il relise ses instances.
    kodi.jsonrpc('Addons.SetAddonEnabled', {'addonid': PVR_ID, 'enabled': False})
    xbmc.sleep(1500)
    kodi.jsonrpc('Addons.SetAddonEnabled', {'addonid': PVR_ID, 'enabled': True})
    kodi.log('IPTV Simple configuré : %s' % target)
    return True
