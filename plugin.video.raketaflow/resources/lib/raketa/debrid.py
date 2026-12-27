# -*- coding: utf-8 -*-
"""Comptes premium : Real-Debrid, AllDebrid, Premiumize, TorBox et Debrid-Link.

Rien ne change tant qu'aucun compte n'est connecté. Avec un compte :
- les sources d'un hébergeur pris en charge passent devant à qualité et langue égales, et ne sont
  plus écartées (1fichier, Uptobox… ne sont lents que sans compte) ;
- au lancement, le lien de l'hébergeur est « débridé » : lecture directe, rapide et sans pub ;
- Real-Debrid, AllDebrid et Debrid-Link sont aussi transmis à vStream, qui s'en sert partout.

Connexion sans clavier pour Real-Debrid et AllDebrid : un code s'affiche, on le tape sur son
téléphone. Pour les autres, on colle la clé API de son compte.
"""
import json
import time

try:
    from urllib.error import HTTPError
    from urllib.parse import urlencode, urlsplit
    from urllib.request import Request, urlopen
except ImportError:  # pragma: no cover
    from urllib import urlencode
    from urllib2 import HTTPError, Request, urlopen
    from urlparse import urlsplit

USER_AGENT = 'RaketaFlow/2.2 (Kodi)'
AGENT = 'raketaflow'
RD_CLIENT_ID = 'X245A4XAIBGVM'      # identifiant public de Real-Debrid pour les applis open source
RD_OAUTH = 'https://api.real-debrid.com/oauth/v2/'
RD_API = 'https://api.real-debrid.com/rest/1.0/'
AD_API = 'https://api.alldebrid.com/v4/'
AD_API_41 = 'https://api.alldebrid.com/v4.1/'
PM_API = 'https://www.premiumize.me/api/'
TB_API = 'https://api.torbox.app/v1/api/'
DL_API = 'https://debrid-link.com/api/v2/'
HOSTS_MAX_AGE = 24 * 3600
# Noms d'hébergeurs de vStream qui ne ressemblent pas à leur domaine.
ALIASES = {'onefichier': '1fichier', 'uptostream': 'uptobox', 'ddownload': 'ddownload',
           'turbobit': 'turbobit', 'rapidgator': 'rapidgator', 'uploaded': 'uploaded'}


# --- Accès réseau et réglages (remplaçables dans les tests) --------------------------------

def _request(method, url, data=None, headers=None, timeout=12):
    """(code HTTP, JSON) ; les réponses d'erreur des API sont aussi du JSON."""
    from . import kodi
    if kodi.stopping():
        raise IOError('Kodi s\'arrête : compte premium vu plus tard')   # (pas 12 s de plus)
    body = urlencode(data).encode('utf-8') if data is not None else None
    request = Request(url, data=body, headers=dict({'User-Agent': USER_AGENT, 'Accept': 'application/json'},
                                                   **(headers or {})))
    request.get_method = lambda: method
    try:
        response = urlopen(request, timeout=timeout)
        status = response.getcode()
    except HTTPError as error:
        response, status = error, error.code
    try:
        raw = response.read(4 * 1024 * 1024)
    finally:
        response.close()
    try:
        return status, json.loads(raw.decode('utf-8')) if raw else {}
    except ValueError:
        return status, {}


http = _request


def _reachable(status, data):
    """Serveur en panne ou trop sollicité (5xx, 429, page d'erreur qui n'est pas du JSON) : ce n'est
    pas un refus de la clé. L'appelant garde le compte et réessaie plus tard."""
    if status == 429 or status >= 500 or (status >= 400 and not data):
        raise IOError('service injoignable (HTTP %s)' % status)


class _Settings(object):
    """Réglages cachés de l'add-on (jetons, clés, nom du compte)."""

    def get(self, key):
        from . import kodi
        return kodi.get_setting(key)

    def put(self, key, value):
        from . import kodi
        kodi.set_setting(key, value or '')


settings = _Settings()


def _base(domain):
    """« www.1fichier.com » -> « 1fichier » : on compare les noms, pas les extensions."""
    parts = [p for p in (domain or '').lower().split('.') if p]
    if parts and parts[0] == 'www':
        parts = parts[1:]
    if len(parts) >= 2:
        return parts[-2]
    return parts[0] if parts else ''


def domain_of(url):
    try:
        return (urlsplit(url).hostname or '').lower()
    except ValueError:
        return ''


# --- Fournisseurs ------------------------------------------------------------------------

class Provider(object):
    key = ''
    name = ''
    site = ''              # page où se connecter / trouver sa clé
    device = False         # connexion par code à taper sur le téléphone
    vstream = None         # (réglage « premium », réglage du jeton) dans vStream
    free = False           # un compte gratuit débride quand même quelques hébergeurs

    def secret(self):
        return settings.get(self.key + '_token')

    def connected(self):
        return bool(self.secret())

    def disconnect(self):
        for suffix in ('_token', '_refresh', '_expires', '_client_id', '_client_secret', '_user'):
            settings.put(self.key + suffix, '')

    def set_key(self, value):
        settings.put(self.key + '_token', (value or '').strip())

    def headers(self):
        return {'Authorization': 'Bearer ' + self.secret()}

    # À définir par chaque fournisseur
    def account(self):
        """{'user', 'premium' (bool), 'until' (texte AAAA-MM-JJ ou '')} ou None si la clé est refusée."""
        raise NotImplementedError

    def hosts(self):
        raise NotImplementedError

    def unrestrict(self, link):
        raise NotImplementedError


def _date(timestamp):
    try:
        timestamp = int(float(timestamp))
    except (TypeError, ValueError):
        return ''
    return time.strftime('%Y-%m-%d', time.localtime(timestamp)) if timestamp > 0 else ''


class RealDebrid(Provider):
    key, name, site, device = 'rd', 'Real-Debrid', 'https://real-debrid.com/device', True
    vstream = ('hoster_realdebrid_premium', 'hoster_realdebrid_token')

    def start(self):
        _, data = http('GET', RD_OAUTH + 'device/code?' + urlencode({'client_id': RD_CLIENT_ID,
                                                                      'new_credentials': 'yes'}))
        if not data.get('device_code'):
            return None
        return {'code': data['user_code'], 'url': data.get('verification_url') or self.site,
                'direct': data.get('direct_verification_url', ''), 'interval': int(data.get('interval') or 5),
                'expires_in': int(data.get('expires_in') or 600), 'state': data['device_code']}

    def poll(self, state):
        _, creds = http('GET', RD_OAUTH + 'device/credentials?' + urlencode({'client_id': RD_CLIENT_ID,
                                                                             'code': state}))
        if not creds.get('client_secret'):
            return False
        settings.put('rd_client_id', creds.get('client_id', ''))
        settings.put('rd_client_secret', creds['client_secret'])
        return self._token(state)

    def _token(self, code):
        _, token = http('POST', RD_OAUTH + 'token', {
            'client_id': settings.get('rd_client_id'), 'client_secret': settings.get('rd_client_secret'),
            'code': code, 'grant_type': 'http://oauth.net/grant_type/device/1.0'})
        if not token.get('access_token'):
            return False
        settings.put('rd_token', token['access_token'])
        settings.put('rd_refresh', token.get('refresh_token', ''))
        settings.put('rd_expires', str(int(time.time() + int(token.get('expires_in') or 3600) - 600)))
        try:
            push_to_vstream()       # vStream reçoit le nouveau jeton tout de suite (l'ancien expire)
        except Exception as error:
            _log('Comptes premium (vStream) : %s' % error)
        return True

    def refresh(self, force=False, margin=0):
        """Le jeton de Real-Debrid expire : on le renouvelle avant (service, `margin` secondes
        d'avance) ou après un refus."""
        if not settings.get('rd_refresh') or not settings.get('rd_client_secret'):
            return False
        try:
            expires = float(settings.get('rd_expires') or 0)
        except ValueError:
            expires = 0
        if not force and time.time() + margin < expires:
            return False
        return self._token(settings.get('rd_refresh'))

    def _call(self, method, path, data=None):
        self.refresh()
        status, result = http(method, RD_API + path, data, self.headers())
        if status == 401 and self.refresh(force=True):
            status, result = http(method, RD_API + path, data, self.headers())
        return status, result

    def account(self):
        status, user = self._call('GET', 'user')
        _reachable(status, user)
        if status != 200 or not isinstance(user, dict):
            return None
        return {'user': user.get('username', ''), 'premium': user.get('type') == 'premium',
                'until': (user.get('expiration') or '')[:10]}

    def hosts(self):
        _, domains = http('GET', RD_API + 'hosts/domains')
        return domains if isinstance(domains, list) else []

    def unrestrict(self, link):
        _, data = self._call('POST', 'unrestrict/link', {'link': link})
        return data.get('download') if isinstance(data, dict) else None


class AllDebrid(Provider):
    key, name, site, device = 'ad', 'AllDebrid', 'https://alldebrid.com/pin/', True
    vstream = ('hoster_alldebrid_premium', 'hoster_alldebrid_token')

    def _get(self, path, params=None, auth=True):
        query = dict({'agent': AGENT}, **(params or {}))
        return http('GET', AD_API + path + '?' + urlencode(query), headers=self.headers() if auth else None)

    def start(self):
        _, data = self._get('pin/get', auth=False)
        data = data.get('data') or {}
        if not data.get('pin'):
            return None
        return {'code': data['pin'], 'url': data.get('base_url') or self.site, 'direct': data.get('user_url', ''),
                'interval': 5, 'expires_in': int(data.get('expires_in') or 600),
                'state': {'pin': data['pin'], 'check': data.get('check', '')}}

    def poll(self, state):
        _, data = http('POST', AD_API_41 + 'pin/check', dict(state, agent=AGENT))
        result = data.get('data') or {}
        if not result:                       # ancienne API
            _, data = self._get('pin/check', state, auth=False)
            result = data.get('data') or {}
        if result.get('activated') and result.get('apikey'):
            settings.put('ad_token', result['apikey'])
            return True
        return False

    def account(self):
        status, data = self._get('user')
        _reachable(status, data)
        user = (data.get('data') or {}).get('user') if isinstance(data, dict) else None
        if data.get('status') != 'success' or not user:
            return None
        return {'user': user.get('username', ''), 'premium': bool(user.get('isPremium')),
                'until': _date(user.get('premiumUntil')), 'trial': bool(user.get('isTrial'))}

    def hosts(self):
        _, data = self._get('hosts/domains', auth=False)
        data = data.get('data') or {}
        return list(data.get('hosts') or []) + list(data.get('streams') or [])

    def unrestrict(self, link):
        _, data = self._get('link/unlock', {'link': link})
        result = data.get('data') or {}
        return result.get('link') if data.get('status') == 'success' and not result.get('delayed') else None


class Premiumize(Provider):
    key, name, site = 'pm', 'Premiumize', 'https://www.premiumize.me/account'

    def account(self):
        status, data = http('GET', PM_API + 'account/info?' + urlencode({'apikey': self.secret()}))
        _reachable(status, data)
        if data.get('status') != 'success':
            return None
        until = data.get('premium_until') or 0
        return {'user': str(data.get('customer_id', '')), 'premium': bool(until and until > time.time()),
                'until': _date(until)}

    def hosts(self):
        _, data = http('GET', PM_API + 'services/list?' + urlencode({'apikey': self.secret()}))
        return list(data.get('directdl') or [])

    def unrestrict(self, link):
        _, data = http('POST', PM_API + 'transfer/directdl', {'src': link, 'apikey': self.secret()})
        files = data.get('content') or []
        if data.get('status') != 'success' or not files:
            return None
        best = max(files, key=lambda f: int(f.get('size') or 0))
        return best.get('link') or best.get('stream_link')


class TorBox(Provider):
    key, name, site = 'tb', 'TorBox', 'https://torbox.app/settings'
    free = True

    def account(self):
        status, data = http('GET', TB_API + 'user/me', headers=self.headers())
        _reachable(status, data)
        user = data.get('data') if isinstance(data, dict) else None
        if status != 200 or not user:
            return None
        return {'user': user.get('email', ''), 'premium': int(user.get('plan') or 0) > 0,
                'until': (user.get('premium_expires_at') or '')[:10]}

    def hosts(self):
        _, data = http('GET', TB_API + 'webdl/hosters', headers=self.headers())
        names = []
        for entry in data.get('data') or []:
            if isinstance(entry, dict):
                names += entry.get('domains') or [entry.get('domain') or entry.get('url') or entry.get('name') or '']
            else:
                names.append(entry)
        return [n for n in names if n]

    def unrestrict(self, link, wait=6.0):
        _, data = http('POST', TB_API + 'webdl/createwebdownload', {'link': link}, self.headers())
        web_id = (data.get('data') or {}).get('webdownload_id')
        if not web_id:
            return None
        deadline = time.time() + wait
        while True:
            _, ready = http('GET', TB_API + 'webdl/requestdl?' + urlencode({'token': self.secret(),
                                                                              'web_id': web_id}))
            if ready.get('success') and ready.get('data'):
                return ready['data']
            if time.time() >= deadline:
                return None
            time.sleep(1.5)


class DebridLink(Provider):
    key, name, site = 'dl', 'Debrid-Link', 'https://debrid-link.com/webapp/apikey'
    vstream = ('hoster_debridlink_premium', 'hoster_debridlink_token')     # (retiré seulement : push_to_vstream)
    free = True

    def account(self):
        status, data = http('GET', DL_API + 'account/infos', headers=self.headers())
        _reachable(status, data)        # panne passagère : la clé est gardée (pas « clé refusée »)
        user = data.get('value') if isinstance(data, dict) else None
        if not isinstance(data, dict) or not data.get('success') or not user:
            return None
        left = int(user.get('premiumLeft') or 0)
        return {'user': user.get('pseudo', ''), 'premium': int(user.get('accountType') or 0) > 0,
                'until': _date(time.time() + left) if left > 0 else ''}

    def hosts(self):
        _, data = http('GET', DL_API + 'downloader/hostnames', headers=self.headers())
        return list(data.get('value') or [])

    def unrestrict(self, link):
        _, data = http('POST', DL_API + 'downloader/add', {'url': link}, self.headers())
        return (data.get('value') or {}).get('downloadUrl') if data.get('success') else None


PROVIDERS = (RealDebrid(), AllDebrid(), Premiumize(), TorBox(), DebridLink())


def provider(key):
    for item in PROVIDERS:
        if item.key == key:
            return item
    return None


def active():
    return [p for p in PROVIDERS if p.connected()]


# --- Abonnement fini (vérifié une fois par jour) ---------------------------------------------

ACCOUNT_EVERY = 86400


def ended(item):
    """Abonnement fini, d'après la dernière réponse du service : ce compte ne débride plus rien. Avant, ses
    hébergeurs (1fichier…) passaient encore les premiers, et échouaient à chaque lancement."""
    return bool(((_read_hosts().get('accounts') or {}).get(item.key) or {}).get('ended'))


def usable():
    return [p for p in active() if not ended(p)]


def _note_account(item, details, now=None):
    """Retient si l'abonnement court encore ; vrai si ça a changé."""
    over = not (item.free or details.get('premium') or details.get('trial'))
    cache = _read_hosts()
    accounts = cache.setdefault('accounts', {})
    before = accounts.get(item.key) or {}
    accounts[item.key] = {'asked': now or time.time(), 'ended': over, 'told': over and bool(before.get('told'))}
    _write_hosts(cache)
    return over != bool(before.get('ended'))


def check_accounts(now=None):
    """Une fois par jour et par compte. Réseau coupé ou clé refusée : rien ne change."""
    now = now or time.time()
    for item in active():
        asked = ((_read_hosts().get('accounts') or {}).get(item.key) or {}).get('asked') or 0
        if -60 < now - asked < ACCOUNT_EVERY:
            continue
        try:
            details = item.account()
        except Exception as error:
            _log('Compte %s : %s' % (item.name, error))
            continue
        if details is not None and _note_account(item, details, now) and ended(item):
            _log('%s : abonnement premium fini' % item.name)
    _tell_ended()


def _tell_ended():
    """Dit une fois, et pas pendant une vidéo."""
    from . import kodi
    cache = _read_hosts()
    for item in active():
        entry = (cache.get('accounts') or {}).get(item.key) or {}
        if entry.get('ended') and not entry.get('told') and not kodi.playing():
            entry['told'] = True
            _write_hosts(cache)
            kodi.notify(kodi.T(33534).replace('%s', item.name), ms=8000)


# --- Hébergeurs pris en charge (gardés 24 h) -------------------------------------------------

def _hosts_path():
    from . import kodi
    return kodi.profile_path('debrid_hosts.json')


def _read_hosts():
    try:
        with open(_hosts_path()) as handle:
            return json.load(handle)
    except (IOError, OSError, ValueError):
        return {}


def _write_hosts(cache):
    try:
        from .store import _write
        _write(_hosts_path(), cache)         # (fichier temporaire puis remplacé : jamais lu à moitié)
    except (IOError, OSError):
        pass


def supported_names(refresh=False, now=None):
    """{nom d'hébergeur (« 1fichier »…): [comptes qui le débrident]} pour les comptes connectés."""
    providers = usable()
    if not providers:
        return {}
    now = now or time.time()
    cache = _read_hosts()
    changed = False
    names = {}
    for item in providers:
        entry = cache.get(item.key) or {}
        if refresh or not entry.get('names') or now - entry.get('time', 0) > HOSTS_MAX_AGE:
            try:
                fresh = sorted(set(_base(d) for d in item.hosts() if d))
            except Exception:       # réseau : on garde l'ancienne liste
                fresh = []
            if fresh:
                entry = {'time': now, 'names': fresh}
                cache[item.key] = entry
                changed = True
        for name in entry.get('names') or []:
            names.setdefault(name, []).append(item.key)
    if changed:
        _write_hosts(cache)
    return names


def host_name(candidate):
    """Nom à comparer pour une source : domaine du lien, sinon nom d'hébergeur donné par vStream."""
    name = _base(domain_of(candidate.get('media_url') or ''))
    if not name:
        name = (candidate.get('host') or '').lower().replace(' ', '')
        name = ALIASES.get(name, name)
    return name


def unrestrict(candidate, names=None):
    """Lien direct d'une source par un compte qui prend son hébergeur en charge, sinon None."""
    link = (candidate.get('media_url') or '').split('|')[0]
    if not link.startswith('http'):
        return None
    names = supported_names() if names is None else names
    keys = names.get(host_name(candidate)) or []
    for item in [p for p in usable() if p.key in keys]:
        try:
            direct = item.unrestrict(link)
        except Exception as error:
            _log('%s : %s' % (item.name, error))
            direct = None
        if direct:
            _log('Lien débridé par %s : %s' % (item.name, domain_of(link)))
            return direct
    return None


def _log(message):
    try:
        from . import kodi
        kodi.log(message)
    except Exception:
        pass


# --- vStream et entretien --------------------------------------------------------------------

def push_to_vstream(vstream_settings=None):
    """Real-Debrid et AllDebrid connectés ici le sont aussi dans vStream.

    Pas Debrid-Link : vStream 4.3.4 lui parle par une ancienne adresse et ne revient jamais à l'hébergeur
    quand le compte ne débride pas un lien ; plus aucune source ne démarrait. Raketa débride ces liens
    elle-même. (La clé donnée par une ancienne version est reprise ci-dessous.)"""
    from . import kodi
    share = kodi.setting_bool('debrid_vstream', True)
    if vstream_settings is None:
        if not kodi.has_addon('plugin.video.vstream'):
            return 0
        if not share and not any(settings.get(item.key + '_pushed') == 'true' for item in PROVIDERS):
            return 0
        import xbmcaddon
        vstream_settings = xbmcaddon.Addon('plugin.video.vstream')
    count = 0
    for item in PROVIDERS:
        if not item.vstream:
            continue
        premium, token = item.vstream
        give = share and item.key != 'dl' and item.connected() and not ended(item)
        if give:
            vstream_settings.setSetting(premium, 'true')
            vstream_settings.setSetting(token, item.secret())
            count += 1
        elif settings.get(item.key + '_pushed') == 'true':
            # Compte retiré ici, ou partage avec vStream coupé : retiré aussi là-bas (avant, couper
            # le partage laissait la clé dans vStream).
            vstream_settings.setSetting(premium, 'false')
            vstream_settings.setSetting(token, '')
        settings.put(item.key + '_pushed', 'true' if give else '')
    return count


def follow_vstream_option():
    """« Transmettre les comptes à vStream » changé : appliqué tout de suite (appelé par le service
    toutes les 15 s, ne coûte qu'une lecture de réglage quand rien n'a changé)."""
    from . import kodi
    wanted = 'true' if kodi.setting_bool('debrid_vstream', True) else 'false'
    if settings.get('vstream_share_applied') == wanted:
        return False
    settings.put('vstream_share_applied', wanted)
    push_to_vstream()
    return True


REFRESH_MARGIN = 4 * 3600      # plus que l'intervalle d'entretien du service (3 h)
SOON = 15 * 60                 # renouvelé au moins 15 min avant l'expiration


def next_maintain(default, now=None):
    """Délai avant le prochain entretien : `default`, ou plus tôt si le jeton Real-Debrid expire avant.

    Real-Debrid donne des jetons d'environ une heure : sans ça, vStream gardait un jeton périmé
    pendant presque tout l'intervalle de 3 h entre deux entretiens."""
    if not settings.get('rd_refresh') or not settings.get('rd_client_secret'):
        return default
    try:
        expires = float(settings.get('rd_expires') or 0)
    except ValueError:
        return default
    left = expires - (now or time.time()) - SOON
    return max(300, min(default, left))


def maintain():
    """Appelé par le service toutes les quelques heures : jeton Real-Debrid, vStream, hébergeurs."""
    publish_status()
    if not active():
        return
    try:
        # Renouvelé s'il expire avant le prochain entretien, que le service place juste avant
        # l'expiration (next_maintain) : jamais d'écart où vStream garde un jeton périmé.
        PROVIDERS[0].refresh(margin=SOON + 120)
        check_accounts()
        push_to_vstream()
        supported_names()
        publish_status()
    except Exception as error:
        _log('Comptes premium : %s' % error)


# --- Écrans (réglages) -----------------------------------------------------------------------

def manage():
    """Liste des comptes : connecter, vérifier ou retirer."""
    import xbmcgui
    from . import kodi
    from .kodi import T
    while True:
        labels = []
        for item in PROVIDERS:
            if item.connected():
                labels.append('%s  —  [COLOR FF35D0E0]%s[/COLOR]' % (
                    item.name, ended(item) and T(33535) or T(32901)))
            else:
                labels.append('%s  —  %s' % (item.name, T(32902)))
        choice = xbmcgui.Dialog().select(T(32900), labels)
        if choice < 0:
            break
        item = PROVIDERS[choice]
        if not item.connected():
            connect(item)
            continue
        action = xbmcgui.Dialog().select(item.name, [T(32903), T(32904)])
        if action == 0:
            show_account(item)
        elif action == 1 and xbmcgui.Dialog().yesno(item.name, T(32905)):
            item.disconnect()
            push_to_vstream()
            supported_names()
            kodi.notify(T(32906) % item.name)


def connect(item):
    import xbmcgui
    from . import kodi
    from .kodi import T
    ok = _device_login(item) if item.device else _key_login(item)
    if not ok:
        return False
    _note_account(item, {'premium': True}, now=1)     # autre compte peut-être : revérifié, ici ou à l'entretien
    try:
        details = item.account()
    except Exception as error:          # pas de réseau : la clé reste, vérifiée plus tard
        _log('Compte %s : %s' % (item.name, error))
        xbmcgui.Dialog().ok(item.name, T(32910))
        return False
    if details is None:
        item.disconnect()
        xbmcgui.Dialog().ok(item.name, T(32907))
        return False
    settings.put(item.key + '_user', details.get('user', ''))
    _note_account(item, details)
    push_to_vstream()
    supported_names(refresh=True)
    if not details.get('premium'):
        xbmcgui.Dialog().ok(item.name, T(32908))
    else:
        kodi.notify(T(32909) % item.name, ms=4000)
    return True


def _device_login(item):
    """Code à taper sur le téléphone ; la télécommande garde le bouton Annuler."""
    import xbmc
    import xbmcgui
    from .kodi import T
    try:
        start = item.start()
    except Exception as error:
        _log('Connexion %s : %s' % (item.name, error))
        start = None
    if not start:
        xbmcgui.Dialog().ok(item.name, T(32910))
        return False
    dialog = xbmcgui.DialogProgress()
    url = start['url'].replace('https://', '').rstrip('/')
    dialog.create(item.name, T(32911) % (url, start['code']))
    monitor = xbmc.Monitor()
    begin = time.time()
    try:
        while time.time() - begin < start['expires_in']:
            left = start['expires_in'] - (time.time() - begin)
            dialog.update(int(100 * left / start['expires_in']), T(32911) % (url, start['code']))
            if dialog.iscanceled() or monitor.waitForAbort(start['interval']):
                return False
            try:
                if item.poll(start['state']):
                    return True
            except Exception as error:      # coupure passagère : on redemande au tour suivant
                _log('Connexion %s : %s' % (item.name, error))
    finally:
        dialog.close()
    return False


def _key_login(item):
    import xbmcgui
    from .kodi import T
    if not xbmcgui.Dialog().ok(item.name, T(32912) % item.site.replace('https://', '')):
        return False                         # Retour sur l'explication : pas de clavier derrière
    key = xbmcgui.Dialog().input(T(32913) % item.name)
    if not key.strip():
        return False
    item.set_key(key)
    return True


def show_account(item):
    import xbmcgui
    from .kodi import T
    try:
        details = item.account()
    except Exception as error:
        _log('Compte %s : %s' % (item.name, error))
        xbmcgui.Dialog().ok(item.name, T(32910))
        return
    if details is None:
        xbmcgui.Dialog().ok(item.name, T(32907))
        return
    if _note_account(item, details):              # abonnement renouvelé, ou fini : pris en compte tout de suite
        push_to_vstream()
        publish_status()
    state = T(32914) % details['until'] if details.get('premium') and details.get('until') else (
        T(32915) if details.get('premium') else T(32908))
    count = len([n for n, keys in supported_names().items() if item.key in keys])
    xbmcgui.Dialog().ok(item.name, '%s\n%s\n%s' % (details.get('user', ''), state, T(32916) % count))


def publish_status():
    """« Real-Debrid, AllDebrid » (ou « Aucun compte premium ») sous le bouton des réglages du skin."""
    from . import kodi
    from .kodi import T
    names = ['%s (%s)' % (p.name, T(33535)) if ended(p) and T(33535) else p.name for p in active()]
    kodi.HOME.setProperty('raketa.debrid', ', '.join(names) or T(32931))

