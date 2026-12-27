# -*- coding: utf-8 -*-
"""Guide TV allégé pour les petites box.

Un guide XMLTV public couvre des centaines de chaînes sur une ou deux semaines (souvent des
dizaines de Mo). IPTV Simple le relit en entier à chaque démarrage de la TV : sur une Mi Box, le
gestionnaire PVR semble alors bloqué. On garde seulement les chaînes de la liste filtrée et les
programmes des prochains jours, dans un petit fichier local.

Lecture en flux (iterparse) : la mémoire reste faible même pour un très gros guide.
"""
import calendar
import gzip
import io
import os
import re
import time
import unicodedata
import xml.etree.ElementTree as ET

from .store import temp_name

_TIME = re.compile(r'^\s*(\d{12})(\d{2})?\d*\s*([+-]\d{4})?')      # secondes parfois absentes
_SPACES = re.compile(r'[^a-z0-9]+')
ASIDE = '.names'                 # chaînes reconnues à leur seul nom, en attendant la fin du guide


def norm_name(name):
    """« TV5Monde Info HD » et « tv5monde info » désignent la même chaîne."""
    name = (name or '').lower()
    name = re.sub(r'\b(hd|fhd|uhd|sd|4k|\d{3,4}p)\b', ' ', name)
    return _SPACES.sub('', name)


def near_name(name):
    """Comme norm_name, sans confondre deux vraies chaînes : « Sport1 » et « Sport1+ », « 5 » et « 5 канал »."""
    name = unicodedata.normalize('NFKC', name or '').lower()             # (« TF1 ᴴᴰ » : « tf1 hd »)
    name = re.sub(r'\b(hd|fhd|uhd|sd|4k|\d{3,4}p)\b\+?', ' ', name)
    return re.sub(r'[^\w+]|_', '', name)


def parse_time(text):
    """« 20261213094500 +0100 » -> secondes UTC (None si illisible)."""
    match = _TIME.match(text or '')
    if not match:
        return None
    try:
        stamp = calendar.timegm(time.strptime(match.group(1) + (match.group(2) or '00'), '%Y%m%d%H%M%S'))
    except ValueError:
        return None
    offset = match.group(3)
    if offset:
        sign = -1 if offset[0] == '-' else 1
        stamp -= sign * (int(offset[1:3]) * 3600 + int(offset[3:5]) * 60)
    return stamp


def open_source(source, timeout=60, opener=None):
    """Flux binaire du guide (adresse web ou fichier local), décompressé s'il est en .gz."""
    if source.lower().startswith(('http://', 'https://')):
        if opener is None:
            from urllib.request import Request, urlopen
            raw = urlopen(Request(source, headers={'User-Agent': 'Mozilla/5.0 Kodi'}), timeout=timeout)
        else:
            raw = opener(source)
    else:
        raw = open(source, 'rb')
    stream = io.BufferedReader(raw) if not hasattr(raw, 'peek') else raw
    if stream.peek(2)[:2] == b'\x1f\x8b':
        return gzip.GzipFile(fileobj=stream)
    return stream


CUT_SHORT = (3, 5)               # expat : rien à lire, ou fichier coupé avant la fin
_DECLARED = re.compile(br'^\s*<\?xml[^>]*encoding=["\']([A-Za-z0-9._-]+)["\']')
_ENTITY = re.compile(r'&(?:#(\d+);|#[xX]([0-9a-fA-F]+);|([A-Za-z][A-Za-z0-9]*);)?')
_CONTROL = re.compile('[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]')


def _entity(match):
    """« & » seul, « &nbsp; », « &#31; » : ce que la norme refuse, et que les guides contiennent quand même."""
    decimal, hexa, name = match.groups()
    if name:
        if name in ('amp', 'lt', 'gt', 'quot', 'apos'):
            return match.group()
        import html
        text = html.unescape(match.group())
        return '&amp;%s;' % name if text.startswith('&') else html.escape(text)      # (« &LT; » donne « < »)
    if decimal or hexa:
        code = int(decimal) if decimal else int(hexa, 16)
        good = code in (9, 10, 13) or 32 <= code < 0xd800 or 0xe000 <= code < 0xfffe or 0x10000 <= code < 0x110000
        return match.group() if good else ''
    return '&amp;'


class Mended(object):
    """Un guide que son lecteur refuse, relu en réparant ce qui est mal écrit (caractères interdits, « & » seuls,
    lettres dans un autre codage que celui annoncé). Rend toujours de l'UTF-8."""
    encoding = 'utf-8'

    def __init__(self, stream):
        import codecs
        self.stream, self.left = stream, ''
        self.first = stream.read(65536)
        if self.first[:2] not in (b'\xff\xfe', b'\xfe\xff'):
            self.first = self.first.lstrip(b'\xef\xbb\xbf \t\r\n')     # (ligne vide avant « <?xml » : refusée par la norme)
        found = _DECLARED.match(self.first)
        name = found.group(1).decode('ascii') if found else 'utf-8'
        if self.first[:2] in (b'\xff\xfe', b'\xfe\xff'):
            name = 'utf-16'
        elif name.lower().replace('_', '-').startswith('utf-16'):
            name = 'utf-8'                       # (annoncé, mais « <?xml » se lit lettre à lettre)
        try:
            decoder = codecs.getincrementaldecoder(name)
        except LookupError:
            decoder = codecs.getincrementaldecoder('utf-8')
        self.decode = decoder('replace').decode

    def read(self, size=-1):
        while True:
            got, self.first = self.first or self.stream.read(65536), b''
            text = self.left + self.decode(got, not got)
            self.left = ''
            if got:
                cut = text.rfind('&', max(0, len(text) - 40))      # (« &am » … « p; » : coupé entre deux morceaux)
                if cut >= 0 and ';' not in text[cut:]:
                    text, self.left = text[:cut], text[cut:]
            out = _CONTROL.sub('', _ENTITY.sub(_entity, text)).encode('utf-8', 'ignore')
            if out or not got:
                return out


def slim(stream, channel_ids, channel_names, out_path, days=3, now=None, rename=None, should_stop=None, spoken=None):
    """Écrit dans out_path les chaînes voulues (par tvg-id, sinon par nom) et leurs programmes
    entre maintenant - 2 h et maintenant + days jours. Renvoie (chaînes, programmes) gardés.

    rename : {tvg-id du guide ou nom réduit: tvg-id de la liste} (voir channel_map) ; une chaîne
    trouvée par son nom prend l'identifiant de la liste, sinon la TV ne la relierait pas au guide.
    spoken : {nom réduit: [noms exacts]} des chaînes sans tvg-id (voir exact_names).
    should_stop : une vidéo démarre ou Kodi s'arrête -> InterruptedError (fichier final intact)."""
    # Fichier temporaire propre à chaque écriture : l'analyse des chaînes et le guide du jour peuvent le
    # refaire en même temps (deux scripts de Kodi), et leurs lignes se mélangeaient dans un guide illisible.
    temp = temp_name(out_path)
    try:
        channels, programmes = _write_slim(stream, channel_ids, channel_names, temp, days, now, rename, should_stop,
                                           spoken or {})
        if channels:                     # sinon (source en panne, page d'erreur) : le guide d'avant reste
            os.replace(temp, out_path)
    finally:
        for left in (temp, temp + ASIDE):
            try:
                os.remove(left)
            except OSError:
                pass
    return channels, programmes


def _write_slim(stream, channel_ids, channel_names, temp, days, now, rename, should_stop, spoken):
    now = time.time() if now is None else now
    first, last = now - 2 * 3600, now + days * 86400
    # Identifiants comparés sans la casse, comme IPTV Simple (« m6.fr » de la liste, « M6.fr » du guide).
    wanted_ids = set(i.lower() for i in channel_ids if i)
    wanted_names = set(n for n in (norm_name(x) for x in channel_names) if n)
    rename = rename or {}
    kept = {}                            # {identifiant du guide: identifiant écrit}
    # Reconnues à leur seul nom : écrites à part, et ajoutées à la fin si l'identifiant exact n'est jamais venu.
    # « Eurosport 1 » d'Allemagne ne doit pas donner ses programmes à celle de France, qui arrive plus loin.
    by_name, claimed, taken = {}, set(), set()
    same, close = {}, {}                 # {nom sans tvg-id: (identifiant écrit, logo)} : nom exact, ou proche
    seen = 0
    channels = programmes = 0

    with open(temp, 'wb') as out, open(temp + ASIDE, 'w+b') as aside:
        out.write(b'<?xml version="1.0" encoding="UTF-8"?>\n<tv generator-info-name="Raketa Flow">\n')
        root = None
        reader = ET.XMLParser(encoding=stream.encoding) if isinstance(stream, Mended) else None
        for event, elem in ET.iterparse(stream, events=('start', 'end'), parser=reader):
            if event == 'start':
                if root is None:
                    root = elem
                continue
            seen += 1
            if should_stop is not None and seen % 2000 == 0 and should_stop():
                raise InterruptedError('guide interrompu')
            tag = elem.tag
            if tag == 'channel':
                cid = elem.get('id', '')
                names = [norm_name(d.text) for d in elem.findall('display-name')]
                exact = cid.lower() in wanted_ids
                if cid not in kept and cid not in by_name and (exact or any(n in wanted_names for n in names)):
                    new_id = rename.get(cid.lower()) if exact else next((rename[n] for n in names if n in rename), '')
                    elem.set('id', new_id or cid)
                    # Chaîne de la liste sans tvg-id : IPTV Simple la relie au guide par son nom exact. « TF1 HD » ne
                    # l'était pas à « TF1 » : reconnue ici, elle restait sans programme sur la TV. Écrit à la fin :
                    # « BBC One », vide, passait avant la vraie « BBC One HD » qui arrive plus loin dans le guide.
                    shown = [d.text or '' for d in elem.findall('display-name')]
                    lower, near = set(name.lower() for name in shown), set(near_name(name) for name in shown)
                    icon = elem.find('icon')
                    for name in set(s for n in names for s in spoken.get(n, ())):
                        found = same if name.lower() in lower else close if near_name(name) in near else None
                        if found is not None:
                            found.setdefault(name, (new_id or cid, '' if icon is None else icon.get('src') or ''))
                    if not exact and new_id:
                        if new_id.lower() not in claimed | taken:
                            claimed.add(new_id.lower())
                            by_name[cid] = new_id
                            _put_aside(aside, new_id, 1, _dump(elem))
                    elif (new_id or cid).lower() not in taken:
                        taken.add((new_id or cid).lower())
                        kept[cid] = new_id or cid
                        out.write(_dump(elem))
                        channels += 1
                root.clear()                 # rien ne s'accumule en mémoire
            elif tag == 'programme':
                cid = elem.get('channel', '')
                new_id = kept.get(cid) or by_name.get(cid)
                if new_id and (cid in kept or new_id.lower() not in taken):
                    start, stop = parse_time(elem.get('start')), parse_time(elem.get('stop'))
                    if start is not None and start <= last and (stop or start) >= first:
                        elem.set('channel', new_id)
                        # Heures réécrites en entier : sans les secondes, IPTV Simple oublie le fuseau.
                        elem.set('start', _stamp(start))
                        if stop is not None:
                            elem.set('stop', _stamp(stop))
                        if cid in kept:
                            out.write(_dump(elem))
                            programmes += 1
                        else:
                            _put_aside(aside, new_id, 0, _dump(elem))
                root.clear()
        aside.seek(0)
        for head in iter(aside.readline, b''):
            size, is_channel, new_id = head.decode('utf-8').rstrip('\n').split(' ', 2)
            data = aside.read(int(size))
            if new_id.lower() not in taken:
                out.write(data)
                channels += int(is_channel)
                programmes += 1 - int(is_channel)
        for name, (new_id, icon) in sorted(dict(close, **same).items()):
            # (IPTV Simple réunit deux « channel » du même identifiant, et laisse celui sans nom utile à la liste)
            again = ET.Element('channel', {'id': new_id})
            ET.SubElement(again, 'display-name').text = name
            if icon:
                ET.SubElement(again, 'icon', {'src': icon})
            out.write(_dump(again))
        out.write(b'</tv>\n')
    return channels, programmes


def _put_aside(handle, new_id, is_channel, data):
    handle.write(('%d %d %s\n' % (len(data), is_channel, ' '.join(new_id.split('\n')))).encode('utf-8') + data)


def _stamp(seconds):
    return time.strftime('%Y%m%d%H%M%S +0000', time.gmtime(seconds))


def _dump(elem):
    elem.tail = None
    return ET.tostring(elem, encoding='unicode').encode('utf-8') + b'\n'


def exact_names(m3u_text):
    """{nom réduit: {noms exacts}} des chaînes de la liste sans tvg-id."""
    from .iptv import split_extinf
    found = {}
    for line in (m3u_text or '').splitlines():
        if line.startswith('#EXTINF') and not re.search(r'tvg-id="[^"]+"', line, re.I):
            name = split_extinf(line)[1]
            if norm_name(name):
                found.setdefault(norm_name(name), set()).add(name)
    return found


def channel_map(m3u_text):
    """{tvg-id court (minuscules) ou nom réduit: tvg-id exact de la liste}, pour renommer les chaînes du guide."""
    from .iptv import split_extinf
    mapping = {}
    for line in (m3u_text or '').splitlines():
        if not line.startswith('#EXTINF'):
            continue
        match = re.search(r'tvg-id="([^"]*)"', line, re.I)
        tvg_id = match.group(1) if match else ''
        if not tvg_id:
            continue
        mapping.setdefault(tvg_id.split('@')[0].lower(), tvg_id)
        match = re.search(r'tvg-name="([^"]*)"', line)
        for name in (match.group(1) if match else '', split_extinf(line)[1]):
            if norm_name(name):
                mapping.setdefault(norm_name(name), tvg_id)
    return mapping


def channel_keys(m3u_text):
    """tvg-id et noms des chaînes d'une liste M3U (celle écrite après l'analyse)."""
    ids, names = set(), set()
    for line in (m3u_text or '').splitlines():
        if not line.startswith('#EXTINF'):
            continue
        match = re.search(r'tvg-id="([^"]*)"', line, re.I)
        if match and match.group(1):
            ids.add(match.group(1))
            ids.add(match.group(1).split('@')[0])          # iptv-org : « TVM.mg@SD » -> « TVM.mg »
        match = re.search(r'tvg-name="([^"]*)"', line)
        if match:
            names.add(match.group(1))
        from .iptv import split_extinf
        names.add(split_extinf(line)[1])
    return ids, names
