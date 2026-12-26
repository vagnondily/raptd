# -*- coding: utf-8 -*-
"""Sous-titres automatiques : rien à régler, rien à chercher.

Au début de chaque vidéo (lancée par Raketa Flow ou par une autre extension) :

- l'audio est déjà en français : pas de sous-titres, sauf les « forcés » (passages étrangers) ;
- sinon : les sous-titres français de la vidéo, s'il y en a ;
- sinon : recherche en ligne avec a4kSubtitles (OpenSubtitles, Podnapisi, SubDL, SubSource,
  Addic7ed, BSPlayer), et le premier fichier français qui se télécharge est chargé ;
- sinon : l'anglais, de la même façon (celui de la vidéo, puis en ligne).

Français puis anglais, quelle que soit la langue des menus (réglage « Langues des sous-titres » pour
l'inverse). Avant la 2.23.1, une box aux menus en anglais cherchait l'anglais d'abord.

Une version « VOSTFR » a déjà ses sous-titres incrustés dans l'image : on n'en ajoute pas.
La recherche passe par l'API d'a4kSubtitles (son mode prévu pour les autres extensions) : rien ne
s'affiche pendant qu'elle cherche (2.16.6 ; avant, a4kSubtitles ouvrait sa fenêtre « Searching… »
au milieu de la vidéo). Elle tourne dans un appel de l'extension lancé par le service (a=subsearch),
jamais dans un fil du service : a4kSubtitles y crée des xbmc.Player. Sans API (vieille version),
on repasse par le protocole des extensions de sous-titres de Kodi, avec sa fenêtre.
"""
try:
    from urllib.parse import urlencode, urlsplit, parse_qs
except ImportError:                       # Python 2
    from urllib import urlencode          # noqa: F401
    from urlparse import urlsplit, parse_qs  # noqa: F401

import json

A4K = 'service.subtitles.a4ksubtitles'
AUTO, ALWAYS, NEVER = 0, 1, 2

# Langue des sous-titres -> (nom anglais utilisé par Kodi et a4kSubtitles, codes des pistes)
LANGS = {
    'fr': ('French', ('fre', 'fra', 'fr', 'fre-fr', 'fr-fr', 'fr-ca', 'fre-ca')),
    'en': ('English', ('eng', 'en', 'en-us', 'en-gb')),
}
FALLBACK = {'fr': 'en', 'en': 'fr'}
UNKNOWN = ('', 'und', 'unk', 'mis', 'zxx', 'mul', 'qaa')
MAX_TRIES = 5                             # fichiers essayés par langue avant d'abandonner
SUBS_JOB = 'raketa.subs.job'              # recherche demandée par le service : clé, vidéo, langue
SUBS_FOUND = 'raketa.subs.found'          # dernier fichier trouvé : [vidéo, fichier]
API_MODE_ENV = 'A4KSUBTITLES_API_MODE'
PROVIDER_NAMES = {'opensubtitles': 'OpenSubtitles', 'opensubtitles_quick': 'OpenSubtitles',
                  'podnadpisi': 'Podnapisi', 'subdl': 'SubDL', 'subsource': 'SubSource',
                  'addic7ed': 'Addic7ed', 'bsplayer': 'BSPlayer'}

# Réglages d'a4kSubtitles posés par Raketa Flow : tous les fournisseurs, et c'est Raketa Flow
# qui déclenche la recherche (a4k seul mettrait des sous-titres français sur un film en VF).
A4K_PROVIDERS = ('addic7ed', 'bsplayer', 'opensubtitles', 'opensubtitles_quick', 'podnadpisi', 'subdl',
                 'subsource')
A4K_ACCOUNTS = (('subs_os_user', 'opensubtitles.username'), ('subs_os_pass', 'opensubtitles.password'),
                ('subs_subdl_key', 'subdl.apikey'), ('subs_subsource_key', 'subsource.apikey'))


def norm(code):
    return (code or '').replace('\x00', '').strip().lower().replace('_', '-')     # (« fr\0 » dans certains flux)


def codes(lang):
    return LANGS.get(lang, LANGS['fr'])[1]


def english_name(lang):
    return LANGS.get(lang, LANGS['fr'])[0]


def is_lang(code, lang):
    code = norm(code)
    return code in codes(lang) or code.split('-')[0] in codes(lang)


def audio_in(lang, audio_code, source_lang=''):
    """L'audio est-il dans la langue voulue ? True, False, ou None si on ne sait pas."""
    code = norm(audio_code)
    if code and code.split('-')[0] not in UNKNOWN:
        return is_lang(code, lang)
    tag = (source_lang or '').lower()
    if lang == 'fr':
        if tag in ('vf', 'multi'):
            return True
        if tag in ('vostfr', 'vo'):
            return False
    elif tag == 'vf':
        return False
    return None


def decide(mode, lang, audio_code, source_lang, embedded):
    """'off' (masquer, sauf forcés), 'embedded' (piste de la vidéo), 'search' (en ligne) ou 'keep'."""
    if mode == NEVER:
        return 'off'
    if mode == AUTO:
        if lang == 'fr' and (source_lang or '').lower() == 'vostfr' and not is_lang(audio_code, 'fr'):
            # Sur les sites de streaming, les sous-titres d'une VOSTFR sont incrustés dans l'image ;
            # un fichier MKV (torrent) les a souvent en piste : on l'active alors.
            return 'embedded' if embedded is not None else 'keep'
        same = audio_in(lang, audio_code, source_lang)
        if same is True:
            return 'off'
        if same is None:
            return 'keep'                                  # on ne sait pas : on laisse Kodi faire
    return 'embedded' if embedded is not None else 'search'


def _is_forced(stream):
    name = (stream.get('name') or '').lower()
    return bool(stream.get('isforced')) or 'forced' in name or 'forcé' in name


def pick_embedded(streams, lang, forced=False):
    """Index de la meilleure piste de sous-titres de la vidéo dans la langue voulue, ou None."""
    best = None
    for stream in streams or []:
        if not is_lang(stream.get('language'), lang) or _is_forced(stream) != forced:
            continue
        if best is None or (best.get('isimpaired') and not stream.get('isimpaired')):
            best = stream
    return None if best is None else best.get('index')


def search_url(lang, fallback=True):
    names = [english_name(lang)]
    if fallback:
        names.append(english_name(FALLBACK.get(lang, 'en')))
    return 'plugin://%s/?%s' % (A4K, urlencode([('action', 'search'), ('languages', ','.join(names)),
                                                 ('preferredlanguage', names[0])]))


def provider_name(name):
    name = name or ''
    return PROVIDER_NAMES.get(name, name.capitalize())


def provider(url):
    """« opensubtitles » → « OpenSubtitles » pour le message."""
    try:
        name = parse_qs(urlsplit(url).query).get('service_name', [''])[0]
    except (ValueError, AttributeError):
        name = ''
    return provider_name(name)


def api_items(rows):
    """Lignes de l'API d'a4kSubtitles → même forme que la liste du protocole Kodi (label = langue)."""
    items = []
    for row in rows or []:
        if isinstance(row, dict) and row.get('action_args') is not None:
            items.append({'label': row.get('lang') or '', 'file': 'a4k-api', 'row': row,
                          'provider': provider_name(row.get('service_name'))})
    return items


def pick_results(items, lang, fallback=True):
    """Résultats d'a4kSubtitles à essayer, dans l'ordre : la 1re langue, puis la 2e."""
    wanted = [english_name(lang)]
    if fallback:
        wanted.append(english_name(FALLBACK.get(lang, 'en')))
    ordered = []
    for name in wanted:
        ordered.extend([i for i in items or [] if (i.get('label') or '').strip() == name
                        and i.get('file')][:MAX_TRIES])
    return ordered


# --- Partie Kodi ------------------------------------------------------------------------------

def _kodi():
    import xbmc
    from . import kodi
    return xbmc, kodi


def languages():
    """Langues des sous-titres, dans l'ordre : français puis anglais, sauf choix contraire."""
    from . import kodi
    return ('en', 'fr') if kodi.setting_int('subs_first', 0) == 1 else ('fr', 'en')


def _digest(value):
    """Empreinte courte : sait si a4kSubtitles a encore notre valeur, sans en garder une copie."""
    import hashlib
    return hashlib.sha256(value.encode('utf-8')).hexdigest()[:16] if value else ''


def accounts_fingerprint():
    _xbmc, kodi = _kodi()
    return _digest('\n'.join(kodi.get_setting(ours).strip() for ours, _theirs in A4K_ACCOUNTS))


def follow_accounts():
    """Comptes de sous-titres changés dans les réglages : recopiés tout de suite (appelé toutes les
    15 s par le service ; avant, seulement au démarrage suivant de Kodi)."""
    _xbmc, kodi = _kodi()
    if kodi.setting('a4k_accounts_seen') == accounts_fingerprint():
        return False
    return configure_a4k()


def configure_a4k():
    """Tous les fournisseurs actifs, comptes recopiés, recherche pilotée par Raketa Flow."""
    xbmc, kodi = _kodi()
    if not kodi.has_addon(A4K):
        return False
    try:
        import xbmcaddon
        addon = xbmcaddon.Addon(A4K)
    except RuntimeError:                   # extension désactivée
        return False
    wanted = {'general.auto_search': 'false', 'general.auto_download': 'false'}
    # Chaque fournisseur n'est allumé qu'une fois : si l'utilisateur en coupe un ensuite
    # dans a4kSubtitles, on ne le rallume pas au démarrage suivant.
    done = [name for name in kodi.setting('a4k_done', '').split(',') if name]
    fresh = [name for name in A4K_PROVIDERS if name not in done]
    for name in fresh:
        wanted['%s.enabled' % name] = 'true'
    import json
    try:
        pushed = json.loads(kodi.setting('a4k_pushed') or '{}')
    except ValueError:
        pushed = {}
    before = dict(pushed)
    for ours, theirs in A4K_ACCOUNTS:
        value = kodi.get_setting(ours).strip()
        if value:
            wanted[theirs] = value
            pushed[theirs] = _digest(value)
        elif pushed.get(theirs):
            # Effacé dans Raketa Flow : effacé aussi dans a4kSubtitles, seulement si c'est encore la
            # valeur que Raketa Flow y avait mise (un compte saisi dans a4kSubtitles est gardé).
            try:
                if _digest(addon.getSetting(theirs).strip()) == pushed[theirs]:
                    wanted[theirs] = ''
            except RuntimeError:
                pass
            pushed.pop(theirs)
    if pushed != before:
        kodi.set_setting('a4k_pushed', json.dumps(pushed, sort_keys=True))
    kodi.set_setting('a4k_accounts_seen', accounts_fingerprint())
    changed = 0
    for key, value in wanted.items():
        try:
            if addon.getSetting(key) != value:
                addon.setSetting(key, value)
                changed += 1
        except RuntimeError:
            pass
    if fresh:
        kodi.set_setting('a4k_done', ','.join(done + fresh))
    if changed:
        kodi.log('a4kSubtitles réglé (%d valeurs)' % changed)
    return True


class Auto(object):
    """Décide des sous-titres au début de chaque vidéo (appelé par le service)."""

    def __init__(self, job=''):
        self.token = 0
        self.found = {}                    # vidéo -> fichier déjà téléchargé (changement de qualité)
        self.player = None                 # celui du service (créé dans son fil principal)
        self.job = job                     # clé de la recherche quand on tourne dans a=subsearch

    def _player(self):
        """Jamais de xbmc.Player() dans le fil de recherche : celui du service, sinon (panneau du
        lecteur, fil principal de l'extension) un nouveau."""
        if self.player is not None:
            return self.player
        import xbmc
        return xbmc.Player()

    def start(self, info=None, voice=''):
        """voice : langue du son qui vient d'être choisie (Kodi annonce encore l'ancienne)."""
        import threading
        _xbmc, kodi = _kodi()
        self.token += 1
        kodi.HOME.clearProperty(SUBS_JOB)      # une recherche lancée pour la vidéo d'avant s'arrête
        threading.Thread(target=self._run, args=(self.token, info or {}, voice)).start()

    def _stale(self, token, filename):
        xbmc, kodi = _kodi()
        if self.job:
            if _job_data(kodi).get('key') != self.job:
                return True
        elif token != self.token:
            return True
        player = self._player()
        try:
            return not player.isPlayingVideo() or player.getPlayingFile() != filename
        except RuntimeError:
            return True

    def _run(self, token, info, voice=''):
        xbmc, kodi = _kodi()
        from . import tracks
        if kodi.monitor().waitForAbort(3) or token != self.token:    # Kodi choisit d'abord ses pistes
            return
        player = self._player()
        try:
            filename = player.getPlayingFile() if player.isPlayingVideo() else ''
        except RuntimeError:
            filename = ''
        if not filename or filename.startswith('pvr://') or xbmc.getCondVisibility('VideoPlayer.Content(livetv)'):
            return
        mode = kodi.setting_int('subs_mode', AUTO)
        lang, second = languages()
        props = tracks.state()
        audio = voice or (props.get('currentaudiostream') or {}).get('language', '').replace('\x00', '')
        streams = props.get('subtitles') or []
        embedded = pick_embedded(streams, lang)
        action = decide(mode, lang, audio, info.get('source_lang', ''), embedded)
        kodi.log('Sous-titres : %s (audio « %s », version « %s », %d pistes)'
                 % (action, audio or '?', info.get('source_lang') or '?', len(streams)))
        playerid = props.get('playerid', 1)
        if action == 'off':
            forced = pick_embedded(streams, lang, forced=True)
            if forced is not None:
                tracks.set_subtitle(playerid, forced)
            elif props.get('subtitleenabled'):
                tracks.set_subtitle(playerid, 'off')
        elif action == 'embedded':
            tracks.set_subtitle(playerid, embedded)
        elif action == 'search':
            if self._use_known(filename):
                return
            if kodi.setting_bool('subs_online', True) and kodi.has_addon(A4K):
                self._search_in_job(token, filename, lang)
            else:
                self._embedded_second(second, streams, playerid)

    def _embedded_second(self, lang, streams=None, playerid=None):
        """Rien dans la 1re langue : la piste de la vidéo dans la 2e, s'il y en a une."""
        _xbmc, kodi = _kodi()
        from . import tracks
        if not kodi.setting_bool('subs_fallback', True):
            return False
        if streams is None:
            props = tracks.state()
            streams, playerid = props.get('subtitles'), props.get('playerid', 1)
        index = pick_embedded(streams, lang)
        if index is None:
            return False
        tracks.set_subtitle(playerid, index)
        kodi.log('Sous-titres : piste de la vidéo (%s)' % english_name(lang))
        return True

    def _known(self, filename):
        _xbmc, kodi = _kodi()
        known = self.found.get(filename)
        if not known:
            try:
                video, path = json.loads(kodi.HOME.getProperty(SUBS_FOUND) or '[]')
            except (ValueError, TypeError):
                video, path = '', ''
            known = path if video == filename else ''
        if known:
            import xbmcvfs
            if xbmcvfs.exists(known):
                return known
        return ''

    def _use_known(self, filename):
        """Même vidéo (changement de qualité, reprise) : le fichier déjà trouvé, sans chercher."""
        known = self._known(filename)
        if known:
            self._player().setSubtitles(known)
        return bool(known)

    def _search_in_job(self, token, filename, lang):
        """La recherche tourne dans un appel de l'extension (a=subsearch) : a4kSubtitles y crée des
        xbmc.Player, qui ne doivent pas naître dans un fil du service."""
        import time
        xbmc, kodi = _kodi()
        key = '%d.%d' % (int(time.time() * 1000), token)
        kodi.HOME.setProperty(SUBS_JOB, json.dumps({'key': key, 'file': filename, 'lang': lang}))
        xbmc.executebuiltin('RunPlugin(plugin://%s/?a=subsearch&key=%s)' % (kodi.ADDON_ID, key))

    def search(self, token=None, filename=None, lang=None, tell=False):
        """Recherche en ligne ; tell=True : demandé depuis le lecteur, on dit toujours le résultat."""
        xbmc, kodi = _kodi()
        T = kodi.T
        from . import tracks
        player = self._player()
        if token is None:
            self.token += 1
            token = self.token
        try:
            filename = filename or player.getPlayingFile()
        except RuntimeError:
            return False
        lang = lang or languages()[0]
        second = FALLBACK.get(lang, 'en')
        language = tracks.language_name(codes(lang)[0])
        if not kodi.has_addon(A4K):
            if tell:
                kodi.notify(T(32739), ms=6000)
            return False
        if not tell and self._use_known(filename):
            return True
        fallback = kodi.setting_bool('subs_fallback', True)
        if tell:
            kodi.notify(T(32738), ms=2500)
        configure_a4k()
        api = a4k_api()
        if api is not None:
            items = api_items(_api_search(api, lang, fallback))
        else:
            listing = kodi.jsonrpc('Files.GetDirectory', {'directory': search_url(lang, fallback), 'media': 'files'}) or {}
            items = listing.get('files') or []
        results = pick_results(items, lang, fallback)
        kodi.log('Sous-titres en ligne (%s) : %d résultats utilisables sur %d'
                 % ('API a4kSubtitles' if api is not None else 'protocole Kodi', len(results), len(items)))
        inside = tell                      # la piste de la vidéo dans la 2e langue, regardée une fois
        # (« Trouver des sous-titres » : un autre fichier est voulu, pas la piste déjà là)
        for result in results:
            if self._stale(token, filename):
                return False
            if not inside and result.get('label') != english_name(lang):
                inside = True
                if self._embedded_second(second):
                    return True            # plus sûre qu'un fichier trouvé en ligne : calée sur la vidéo
            if result.get('row') is not None:
                path = _api_download(api, result['row'])
                name = result.get('provider') or ''
            else:
                got = kodi.jsonrpc('Files.GetDirectory', {'directory': result['file'], 'media': 'files'}) or {}
                paths = [f.get('file') for f in got.get('files') or [] if f.get('file')]
                path = paths[0] if paths else ''
                name = provider(result['file'])
            if not path or self._stale(token, filename):
                continue
            player.setSubtitles(path)
            player.showSubtitles(True)
            self.found[filename] = path
            kodi.HOME.setProperty(SUBS_FOUND, json.dumps([filename, path]))
            shown = language if result.get('label') == english_name(lang) else \
                tracks.language_name(codes(second)[0])
            kodi.notify(T(32736) % (shown, name), ms=3000)
            kodi.log('Sous-titres chargés : %s (%s)' % (path, name))
            return True
        if not self._stale(token, filename):
            if not inside and self._embedded_second(second):
                return True
            kodi.notify(T(32737) % language, ms=4000)
        return False


AUTO_SUBS = Auto()


def _job_data(kodi):
    try:
        data = json.loads(kodi.HOME.getProperty(SUBS_JOB) or '{}')
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def run_search_job(key):
    """a=subsearch : la recherche demandée par le service, dans le fil principal d'un appel de
    l'extension (les xbmc.Player qu'y crée a4kSubtitles y sont sans danger)."""
    _xbmc, kodi = _kodi()
    data = _job_data(kodi)
    if not key or data.get('key') != key or not data.get('file'):
        return False
    finder = Auto(job=key)
    try:
        return finder.search(token=key, filename=data['file'], lang=data.get('lang') or None)
    finally:
        if _job_data(kodi).get('key') == key:
            kodi.HOME.clearProperty(SUBS_JOB)


def a4k_api():
    """L'API d'a4kSubtitles, ou None (extension absente ou coupée, version sans API)."""
    import os
    import sys
    xbmc, kodi = _kodi()
    try:
        import xbmcaddon
        import xbmcvfs
        path = xbmcvfs.translatePath(xbmcaddon.Addon(A4K).getAddonInfo('path'))
        if path and path not in sys.path:
            sys.path.append(path)          # à la fin : ne masque jamais nos propres modules
        from a4kSubtitles import api as a4k     # noqa: E402
        client = a4k.A4kSubtitlesApi()
        # Ses propres bulles (« IMDB ID is not provided »…) ne s'affichent pas : Raketa Flow dit
        # lui-même ce qu'il a trouvé.
        client.core.kodi.notification = lambda *args, **kwargs: None
        return client
    except Exception as error:             # noqa: BLE001 - toute panne : ancien chemin
        kodi.log('API a4kSubtitles indisponible (%s) : recherche par le protocole Kodi' % error,
                 xbmc.LOGWARNING)
        return None
    finally:
        os.environ.pop(API_MODE_ENV, None)   # les appels normaux d'a4kSubtitles restent normaux


def _api_search(api, lang, fallback):
    names = [english_name(lang)]
    if fallback:
        names.append(english_name(FALLBACK.get(lang, 'en')))
    xbmc, kodi = _kodi()
    try:
        return api.search({'languages': ','.join(names), 'preferredlanguage': names[0]}) or []
    except Exception as error:             # noqa: BLE001
        kodi.log('Recherche a4kSubtitles : %s' % error, xbmc.LOGWARNING)
        return []


def _api_download(api, row):
    xbmc, kodi = _kodi()
    try:
        return api.download(row) or ''
    except Exception as error:             # noqa: BLE001
        kodi.log('Téléchargement a4kSubtitles (%s) : %s' % (row.get('service_name'), error), xbmc.LOGWARNING)
        return 
