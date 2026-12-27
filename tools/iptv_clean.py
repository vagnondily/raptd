#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Liste IPTV propre de Raketa Flow, refaite chaque jour par GitHub (.github/workflows/iptv-clean.yml).

Lit les listes publiques de iptv/sources.json, retire les chaînes payantes (iptv/blocklist.txt),
teste chaque chaîne avec le même code que la box (raketa.iptv), garde celles qui marchent, sans
doublon, rangées comme sur la box (Madagascar en tête), et écrit dans --out :
  raketa-clean.m3u   toutes les chaînes qui marchent
  raketa-mg.m3u      seulement Madagascar
  raketa-tested.json chaque chaîne testée (empreinte de son adresse) : morte, ou qualité si elle
                     marche. La box ne reteste pas ces chaînes quand elles sont dans ses listes.
  report.json        chiffres, sources, chaînes malgaches trouvées ou absentes, directs YouTube officiels
  README.md          la même chose, à lire sur GitHub

Chaque chaîne porte raketa-checked="AAAA-MM-JJ" : la box sait qu'elle a déjà été testée et
peut la publier tout de suite, sans tout retester (réglage « Retester la liste Raketa Flow »).

Les directs YouTube officiels (plugin://…?a=yt_live, iptv/sources/madagascar-officiel.m3u) sont toujours
gardés : la box demande l'adresse du direct au moment du clic. Le rapport dit seulement s'ils émettaient.

Usage : python3 tools/iptv_clean.py --out out [--workers 48] [--timeout 10] [--max 4000]
"""
import argparse
import calendar
import csv
import io
import json
import os
import re
import sys
import time
import unicodedata

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'plugin.video.raketaflow', 'resources', 'lib'))

from raketa import iptv, iptvorg, ytlive  # noqa: E402

RAW = 'https://raw.githubusercontent.com/vagnondily/raptd/iptv-list/'


def plain(text):
    """Minuscules, sans accents, « + » gardé (Canal+, Ciné+)."""
    text = unicodedata.normalize('NFKD', text or '').encode('ascii', 'ignore').decode('ascii')
    return re.sub(r'\s+', ' ', text.lower()).strip()


def load_blocklist(path):
    patterns = []
    with io.open(path, encoding='utf-8') as handle:
        for line in handle:
            line = line.strip()
            if line and not line.startswith('#'):
                patterns.append(re.compile(line))
    return patterns


def blocked(channel, patterns):
    """Chaîne payante ? Le nom affiché, tvg-name et tvg-id (« CanalPlus.fr », « beINSports1.qa »)
    sont vérifiés."""
    attrs = channel.get('attrs') or {}
    names = (channel.get('name', ''), attrs.get('tvg-name', ''), attrs.get('tvg-id', '').split('@')[0])
    return any(p.search(plain(n)) for p in patterns for n in names if n)


def load_reference(path):
    """Chaînes malgaches connues (CSV : nom, pays, catégorie, langue, réseau, site)."""
    rows = []
    if not os.path.exists(path):
        return rows
    with io.open(path, encoding='utf-8-sig') as handle:
        for row in csv.DictReader(handle):
            name = (row.get('Channel Name') or '').strip()
            if name:
                rows.append({'name': name, 'category': (row.get('Category') or '').strip(),
                             'network': (row.get('Network') or '').strip()})
    return rows


PAUSE = 20                            # s entre deux essais
TRIES = 3


def again(read):
    """Relit ce qui n'a pas répondu (une panne d'une minute faisait perdre toute une source jusqu'au lendemain).
    « Cette page n'existe pas » est une vraie réponse."""
    for turn in range(TRIES):
        try:
            return read()
        except Exception as error:
            if turn == TRIES - 1 or getattr(error, 'code', 0) == 404:
                raise
            time.sleep(PAUSE)


def read_source(source, root=ROOT, load=iptv.load_playlist):
    """Texte M3U d'une source : son adresse, sinon sa copie locale (« file »)."""
    error = ''
    if source.get('url'):
        def once():
            text = load(source['url'], timeout=30)
            # Une page web qui parle de M3U contient aussi « #EXTINF » : on veut de vraies chaînes.
            if not iptv.parse_m3u(text, source.get('name', '')):
                raise ValueError('pas une liste M3U')
            return text
        try:
            return again(once), 'url', ''
        except Exception as exc:          # une source en panne ne bloque pas les autres
            error = str(exc)[:120]
    if source.get('file'):
        path = os.path.join(root, source['file'])
        if os.path.exists(path):
            with io.open(path, encoding='utf-8-sig') as handle:
                return handle.read(), 'file', error
    return '', '', error or 'aucune adresse'


# Domaines en .tv, .io… : utilisés partout, ils ne disent rien du pays.
_GENERIC_TLDS = {'tv', 'io', 'me', 'fm', 'ly', 'to', 'cc', 'ws', 'gg', 'la', 'ai', 'sh', 'su', 'co', 'am', 'nu',
                 'is', 'eu', 'us'}


def url_country(url):
    """Pays du serveur d'après son domaine (« stream.tvm.co.mz » -> « mz »), sinon ''."""
    host = re.sub(r'^[a-z]+://', '', (url or '').lower()).split('/')[0].split(':')[0]
    last = host.rsplit('.', 1)[-1] if '.' in host else ''
    return last if len(last) == 2 and last.isalpha() and last not in _GENERIC_TLDS else ''


def url_host(url):
    return re.sub(r'^[a-z]+://', '', (url or '').lower()).split('/')[0].split(':')[0]


def host_countries(channels):
    """Pays déclarés des chaînes de chaque serveur : « rta-tv.akamaized.net » -> {'af'} (RTA Education)."""
    found = {}
    for channel in channels:
        country = iptvorg.country_of(channel)
        host = url_host(channel.get('url'))
        if country and host:
            found.setdefault(host, set()).add(country)
    return found


def load_homonyms(path):
    """Clés des chaînes malgaches dont le nom existe ailleurs (RTA, TVM…), voir le fichier."""
    if not path or not os.path.exists(path):
        return set()
    with io.open(path, encoding='utf-8') as handle:
        return set(iptv.channel_key(line.strip()) for line in handle
                   if line.strip() and not line.startswith('#'))


def is_madagascar(channel, mg_keys, hosts=None, homonyms=(), source_country=''):
    """Même nom qu'une chaîne du CSV et rien qui désigne un autre pays (TVM du Mozambique, RTA
    d'Afghanistan…). Pour un nom qui existe aussi ailleurs, il faut une preuve qu'elle est malgache."""
    key = iptv.channel_key(channel['name'])
    if key not in mg_keys:
        return False
    country = iptvorg.country_of(channel)
    if country and country != 'mg':
        return False
    where = url_country(channel.get('url'))
    if where and where != 'mg':
        return False
    on_host = (hosts or {}).get(url_host(channel.get('url'))) or set()
    if len(on_host) == 1 and 'mg' not in on_host:
        return False                  # serveur d'un seul autre pays (un serveur partagé ne prouve rien)
    if key in homonyms:
        # Un serveur partagé entre plusieurs pays ne prouve rien : seulement un serveur malgache.
        return 'mg' in (country, where, source_country) or on_host == {'mg'}
    return True


def collect(config, patterns, reference, read=read_source, homonyms=()):
    """Chaînes de toutes les sources, sans adresse en double ni chaîne payante."""
    mg_keys = dict((iptv.channel_key(r['name']), r['name']) for r in reference)
    channels, seen, report, removed, guides = [], set(), [], [], []
    for source in config['sources']:
        text, origin, error = read(source)
        found = iptv.parse_m3u(text, source['name']) if text else []
        guides += [g for g in iptvorg.header_epg(text) if g not in guides]
        added = 0
        for channel in found:
            if channel['url'] in seen:
                continue
            if iptv.official(channel) and not source.get('official'):
                continue              # seules nos listes, tenues à la main, donnent des directs YouTube
            seen.add(channel['url'])
            if not iptv.official(channel) and blocked(channel, patterns):
                removed.append(channel['name'])
                continue
            channel.setdefault('attrs', {})
            channel['_source_country'] = (source.get('country') or '').lower()
            channels.append(channel)
            added += 1
        report.append({'name': source['name'], 'url': source.get('url', ''), 'read_from': origin,
                       'error': error if not origin or origin == 'file' else '',
                       'channels': len(found), 'added': added})
    # Pays : une fois toutes les listes lues, pour voir les autres chaînes du même serveur.
    hosts = host_countries(channels)
    for channel in channels:
        attrs, source_country = channel['attrs'], channel.pop('_source_country', '')
        if is_madagascar(channel, mg_keys, hosts, homonyms, source_country):
            attrs['tvg-country'] = 'MG'
        elif not iptv.channel_country(channel):
            on_host = hosts.get(url_host(channel.get('url'))) or set()
            country = (url_country(channel.get('url')) or (list(on_host)[0] if len(on_host) == 1 else '')
                       or source_country)
            if country:
                attrs['tvg-country'] = country.upper()
    return channels, report, sorted(set(removed), key=str.lower), guides


def squeezed(name):
    """« Real TV » et « RealTV » -> « realtv »."""
    return re.sub(r'[^a-z0-9+]', '', plain(name))


def official_lives(channels, check=ytlive.live_state):
    """Directs YouTube officiels de la liste : en direct cette nuit ('yes', 'no'), ou 'unknown' si YouTube
    n'a pas répondu au serveur de GitHub. Un simple relevé : aucun n'est retiré."""
    found = []
    for channel in channels:
        if iptv.official(channel):
            channel_id = iptv.yt_live_id(channel['url'])
            try:
                state = check(channel_id)
            except Exception:
                state = 'unknown'
            found.append({'name': channel['name'], 'id': channel_id, 'live': state,
                          'always': (channel.get('attrs') or {}).get('raketa-live') == 'always'})
    return found


def madagascar_status(kept, reference, patterns):
    """Chaînes du CSV : trouvées dans la liste, absentes, ou payantes (jamais ajoutées)."""
    local = [c for c in kept if iptvorg.country_of(c) == 'mg']
    keys = set(iptv.channel_key(c['name']) for c in local)
    # « Real TV Madagascar » est la « Real TV » du CSV : son tvg-id (RealTV.mg) le dit.
    ids = set(squeezed(re.sub(r'\.mg$', '', (c.get('attrs') or {}).get('tvg-id', '').split('@')[0]))
              for c in local) - {''}
    found, missing, pay = [], [], []
    for row in reference:
        if blocked({'name': row['name']}, patterns) or 'canal+' in plain(row['network']):
            pay.append(row['name'])
        elif iptv.channel_key(row['name']) in keys or squeezed(row['name']) in ids:
            found.append(row['name'])
        else:
            missing.append(row['name'])
    unique = lambda names: sorted(set(names), key=str.lower)
    return {'found': unique(found), 'missing': unique(missing), 'pay_excluded': unique(pay)}


def proven(stats):
    """Chaînes gardées parce que leur flux marche : sans les directs YouTube, gardés quoi qu'il arrive."""
    return int(stats.get('kept') or 0) - int(stats.get('official') or 0)


def readme(report):
    stats = report['stats']
    lines = [
        '# Liste TV Raketa Flow',
        '',
        'Chaînes **gratuites et diffusées publiquement**, testées le %s (UTC) par GitHub.' % report['date'],
        'Les chaînes payantes (bouquet Canal+, beIN, DAZN…) ne sont jamais ajoutées, même si une liste',
        'publique les contient.',
        '',
        '| Liste | Adresse |',
        '| --- | --- |',
        '| Toutes les chaînes | %sraketa-clean.m3u |' % RAW,
        '| Madagascar seulement | %sraketa-mg.m3u |' % RAW,
        '',
        '**%d chaînes qui marchent** sur %d testées (%d dans les listes, %d payantes retirées)%s.' % (
            proven(stats), stats['tested'], stats['total_in_sources'], len(report['pay_removed']),
            ', et %d directs officiels sur YouTube' % stats['official'] if stats.get('official') else ''),
        '',
        'Qualité : %s.' % (', '.join('%s %d' % (q, n) for q, n in sorted(stats['by_quality'].items())) or '—'),
        '',
        'Testées depuis les serveurs de GitHub (Europe ou États-Unis) : une chaîne réservée à un pays peut',
        'marcher ici et pas chez vous, ou l\'inverse. Sur la box, le réglage « Retester la liste Raketa Flow »',
        'refait les tests depuis chez vous.',
        '',
        '`raketa-tested.json` garde le résultat de chaque chaîne testée (empreinte de son adresse) : la box',
        'ne reteste pas les chaînes mortes de ses propres listes, sauf celles de Madagascar et ses chaînes',
        'principales ★.',
        '',
        '## Madagascar',
        '',
        'Trouvées (%d) : %s' % (len(report['madagascar']['found']), ', '.join(report['madagascar']['found']) or '—'),
        '',
        'Pas de flux gratuit qui marche aujourd\'hui (%d) : %s' % (
            len(report['madagascar']['missing']), ', '.join(report['madagascar']['missing']) or '—'),
        '',
        'Payantes, jamais ajoutées : %s' % (', '.join(report['madagascar']['pay_excluded']) or '—'),
        '',
    ]
    if report.get('official'):
        says = {'yes': 'oui', 'no': 'non'}
        lines += ['### Directs officiels sur YouTube', '',
                  'Toujours gardés, jamais testés comme un flux : la box demande l\'adresse du direct à YouTube au',
                  'moment du clic.', '', '| Chaîne | Diffuse | En direct cette nuit |', '| --- | --- | --- |']
        lines += ['| %s | %s | %s |' % (c['name'], '24 h/24' if c['always'] else 'à certaines heures',
                                        says.get(c['live'], 'YouTube n\'a pas répondu')) for c in report['official']]
        lines.append('')
    lines += ['## Groupes', '']
    lines += ['- %s : %d' % (group, count) for group, count in report['groups']]
    lines += ['', '## Sources', '', '| Liste | Chaînes | Ajoutées | Lue depuis | Erreur |', '| --- | --- | --- | --- | --- |']
    for source in report['sources']:
        lines.append('| %s | %d | %d | %s | %s |' % (
            source['name'], source['channels'], source['added'],
            {'url': 'adresse', 'file': 'copie locale'}.get(source['read_from'], '—'), source['error'] or ''))
    lines += ['', 'Faite par `tools/iptv_clean.py` (branche main). Ne pas modifier cette branche à la main :',
              'elle est remplacée à chaque passage.', '']
    return '\n'.join(lines)


def group_counts(channels):
    counts, order = {}, []
    for channel in channels:
        group = channel.get('group') or ''
        if group not in counts:
            order.append(group)
            counts[group] = 0
        counts[group] += 1
    return [[g, counts[g]] for g in order]


def build(config, patterns, reference, out, workers=48, timeout=10, limit=None, today=None,
          read=read_source, test=None, log=print, homonyms=None, live=ytlive.live_state, worked=None):
    today = today or time.strftime('%Y-%m-%d', time.gmtime())
    favourites = config.get('favourite_countries') or ['mg']
    lang = config.get('lang') or 'fr'
    if homonyms is None:
        homonyms = load_homonyms(os.path.join(ROOT, 'iptv', 'madagascar-homonyms.txt'))
    channels, sources, removed, guides = collect(config, patterns, reference, read=read, homonyms=homonyms)
    log('%d chaînes dans les listes, %d payantes retirées' % (len(channels), len(removed)))
    limit = config.get('max_test', 4000) if limit is None else limit
    # Celles qui marchaient hier d'abord : au-delà du plafond, ce sont les autres qui attendent.
    ordered, skipped = iptvorg.test_order(channels, favourites, lang, limit,
                                          worked=worked_before() if worked is None else worked)
    if skipped:
        log('%d chaînes laissées de côté (plafond : %d)' % (len(skipped), limit))
    lives = official_lives(ordered, live)
    for channel in ordered:
        if iptv.official(channel):
            channel['probe'] = iptv.probe(channel)       # sans réseau : jamais testé comme un flux
    step = max(1, len(ordered) // 20)
    iptv.probe_all(ordered, timeout=timeout, workers=workers, test=test,
                   progress=lambda done, total: log('  %d/%d testées' % (done, total)) if done % step == 0 else None)
    home = [c for c in ordered if iptvorg.country_of(c) in favourites and not iptv.official(c)]
    unlucky = [c for c in home if not (c.get('probe') or {}).get('ok')]
    if unlucky:
        # Les chaînes du pays favori sont peu nombreuses et loin d'ici : une mauvaise minute ne les retire pas.
        for channel in unlucky:
            channel.pop('probe', None)
        iptv.probe_all(unlucky, timeout=timeout * 2, workers=4, test=test)
    kept = iptv.select(ordered, min_height=0, keep_unknown=True, dedupe=True)
    kept = iptvorg.organize(kept, 'category', favourites, lang)
    for channel in kept:
        channel['attrs']['raketa-checked'] = today
        channel['attrs'].pop('m3upp-share', None)
    # Guide TV : seulement celui choisi dans sources.json. Celui d'une source peut être celui d'un
    # autre pays (guide américain de 100 Mo) : trop lourd et inutile sur une petite box.
    epg = config.get('epg', '')
    os.makedirs(out, exist_ok=True)
    mg = [c for c in kept if iptvorg.country_of(c) == 'mg']
    # Chaîne du pays favori muette pour GitHub : réservée à son pays, peut-être. Écrite sans « raketa-checked » : la
    # box la teste elle-même, et ne la montre que si elle marche chez elle. (Pas une adresse qui n'existe plus.)
    names = set(iptv.channel_key(c['name']) for c in kept if iptvorg.country_of(c) in favourites)
    unsure = [c for c in home if iptv.channel_key(c['name']) not in names
              and (iptv.refused(c.get('probe') or {}) or iptv.network_failure(c.get('probe') or {'ok': True})
                   or str((c.get('probe') or {}).get('error')) == '451')]
    iptv.write_m3u(kept + unsure, os.path.join(out, 'raketa-clean.m3u'), epg)
    iptv.write_m3u(mg + [c for c in unsure if iptvorg.country_of(c) == 'mg'], os.path.join(out, 'raketa-mg.m3u'), epg)
    tested = iptv.tested_index([c for c in ordered if not iptv.official(c)], today)
    with io.open(os.path.join(out, 'raketa-tested.json'), 'w', encoding='utf-8') as handle:
        json.dump(tested, handle, separators=(',', ':'))
    stats = iptv.summary([c for c in ordered if not iptv.official(c)], kept)
    stats['official'] = len([c for c in kept if iptv.official(c)])
    stats['total_in_sources'] = len(channels)
    stats['not_tested'] = len(skipped)
    report = {'date': today, 'time': int(time.time()), 'stats': stats, 'sources': sources, 'epg': epg,
              'pay_removed': removed, 'groups': group_counts(kept),
              'madagascar': madagascar_status(kept, reference, patterns), 'official': lives,
              'urls': {'all': RAW + 'raketa-clean.m3u', 'mg': RAW + 'raketa-mg.m3u',
                       'tested': RAW + 'raketa-tested.json'}}
    with io.open(os.path.join(out, 'report.json'), 'w', encoding='utf-8') as handle:
        json.dump(report, handle, ensure_ascii=False, indent=1)
    with io.open(os.path.join(out, 'README.md'), 'w', encoding='utf-8') as handle:
        handle.write(readme(report))
    log('%d chaînes gardées (%d Madagascar) -> %s' % (len(kept), len(mg), out))
    return report


def worked_before(url=RAW + 'raketa-tested.json'):
    """Empreintes des chaînes qui marchaient dans la liste publiée (vide si elle est illisible)."""
    try:
        return set(json.loads(iptv.load_playlist(url, timeout=30)).get('alive') or ())
    except Exception:
        return set()


MIN_SHARE = 0.6                       # part de la liste d'avant en dessous de laquelle on ne publie pas
MIN_SHARE_DAYS = 3                    # … sauf si la liste publiée a déjà plus de 3 jours


def previous_report(url=RAW + 'report.json'):
    """Rapport de la liste publiée ({} si aucune, None s'il est illisible aujourd'hui)."""
    try:
        return again(lambda: json.loads(iptv.load_playlist(url, timeout=30)))
    except Exception as error:
        return {} if getattr(error, 'code', 0) == 404 else None


def too_small(report, before, today=None):
    """Nuit ratée (sources en panne, réseau de GitHub coupé) : la liste a perdu presque la moitié de ses
    chaînes d'un coup. Celle d'avant reste publiée ; après 3 jours, la nouvelle passe quand même."""
    if proven(report['stats']) >= MIN_SHARE * proven((before or {}).get('stats') or {}):
        return False
    try:
        day = calendar.timegm(time.strptime(before.get('date') or '', '%Y-%m-%d'))
        now = calendar.timegm(time.strptime(today or report['date'], '%Y-%m-%d'))
    except ValueError:
        return False
    return now - day < MIN_SHARE_DAYS * 86400


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('--out', default='out')
    parser.add_argument('--config', default=os.path.join(ROOT, 'iptv', 'sources.json'))
    parser.add_argument('--blocklist', default=os.path.join(ROOT, 'iptv', 'blocklist.txt'))
    parser.add_argument('--reference', default=os.path.join(ROOT, 'iptv', 'madagascar-channels.csv'))
    parser.add_argument('--workers', type=int, default=48)
    parser.add_argument('--timeout', type=int, default=10)
    parser.add_argument('--max', type=int, default=None, help='chaînes testées au plus')
    args = parser.parse_args(argv)
    with io.open(args.config, encoding='utf-8') as handle:
        config = json.load(handle)
    report = build(config, load_blocklist(args.blocklist), load_reference(args.reference), args.out,
                   workers=args.workers, timeout=args.timeout, limit=args.max)
    before = previous_report()
    if before is None:
        # Sans lui, une nuit ratée passerait pour une bonne liste.
        print('Rapport publié illisible : la liste publiée reste, prochain passage.')
        return 1
    if too_small(report, before):
        print('Seulement %d chaînes (%d dans la liste publiée) : la liste publiée reste.'
              % (report['stats']['kept'], before['stats']['kept']))
        return 1
    # Les directs YouTube sont là même quand GitHub n'a rien pu tester : ils ne font pas une liste.
    return 0 if proven(report['stats']) > 0 else 1


if __name__ == '__main__':
    sys.exit(main())
