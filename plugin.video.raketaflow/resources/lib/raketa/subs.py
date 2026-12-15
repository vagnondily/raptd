# -*- coding: utf-8 -*-
"""Sous-titres automatiques : rien à régler, rien à chercher.

Au début de chaque vidéo (lancée par Raketa Flow ou par une autre extension) :

- l'audio est déjà dans ta langue : pas de sous-titres, sauf les « forcés » (passages étrangers) ;
- sinon : les sous-titres de la vidéo dans ta langue, s'il y en a ;
- sinon : recherche en ligne avec a4kSubtitles (OpenSubtitles, Podnapisi, SubDL, SubSource,
  Addic7ed, BSPlayer), et le premier fichier qui se télécharge est chargé.

Une version « VOSTFR » a déjà ses sous-titres incrustés dans l'image : on n'en ajoute pas.
La recherche passe par le protocole des extensions de sous-titres de Kodi (le même que la
fenêtre « Chercher des sous-titres »), donc sans dépendre du code interne d'a4kSubtitles.
"""
try:
    from urllib.parse import urlencode, urlsplit, parse_qs
except ImportError:                       # Python 2
    from urllib import urlencode          # noqa: F401
    from urlparse import urlsplit, parse_qs  # noqa: F401

A4K = 'service.subtitles.a4ksubtitles'
AUTO, ALWAYS, NEVER = 0, 1, 2

# Langue de l'interface -> (nom anglais utilisé par Kodi et a4kSubtitles, codes des pistes)
LANGS = {
    'fr': ('French', ('fre', 'fra', 'fr', 'fre-fr', 'fr-fr', 'fr-ca', 'fre-ca')),
    'en': ('English', ('eng', 'en', 'en-us', 'en-gb')),
}
FALLBACK = {'fr': 'en', 'en': 'fr'}
UNKNOWN = ('', 'und', 'unk', 'mis', 'zxx', 'mul', 'qaa')
MAX_TRIES = 5                             # fichiers essayés avant d'abandonner

# Réglages d'a4kSubtitles posés par Raketa Flow : tous les fournisseurs, et c'est Raketa Flow
# qui déclenche la recherche (a4k seul mettrait des sous-titres français sur un film en VF).
A4K_PROVIDERS = ('addic7ed', 'bsplayer', 'opensubtitles', 'opensubtitles_quick', 'podnadpisi', 'subdl',
                 'subsource')
A4K_ACCOUNTS = (('subs_os_user', 'opensubtitles.username'), ('subs_os_pass', 'opensubtitles.password'),
                ('subs_subdl_key', 'subdl.apikey'), ('subs_subsource_key', 'subsource.apikey'))


def norm(code):
    return (code or '').strip().lower().replace('_', '-')


def codes(lang):
    return LANGS.get(lang, LANGS['fr'])[1]


def english_name(lang):
    return LANGS.get(lang, LANGS['fr'])[0]


def is_lang(code, lang):
    code = norm(code)
    return code in codes(lang) or code.split('-')[0] in codes(lang)


def audio_in(lang, audio_code, source_lang=''):
    """L'audio est-il dans la langue de l'interface ? True, False, ou None si on ne sait pas."""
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


def provider(url):
    """« opensubtitles » → « OpenSubtitles » pour le message."""
    try:
        name = parse_qs(urlsplit(url).query).get('service_name', [''])[0]
    except (ValueError, AttributeError):
        name = ''
    known = {'opensubtitles': 'OpenSubtitles', 'opensubtitles_quick': 'OpenSubtitles', 'podnadpisi': 'Podnapisi',
             'subdl': 'SubDL', 'subsource': 'SubSource', 'addic7ed': 'Addic7ed', 'bsplayer': 'BSPlayer'}
    return known.get(name, name.capitalize())


def pick_results(items, lang, fallback=True):
    """Résultats d'a4kSubtitles à essayer, dans l'ordre : ta langue, puis la 2e langue."""
    wanted = [english_name(lang)]
    if fallback:
        wanted.append(english_name(FALLBACK.get(lang, 'en')))
    ordered = []
    for name in wanted:
        ordered.extend(i for i in items or [] if (i.get('label') or '').strip() == name and i.get('file'))
    return ordered[:MAX_TRIES]


# --- Partie Kodi ------------------------------------------------------------------------------

def _kodi():
    import xbmc
    from . import kodi
    return xbmc, kodi


def ui_lang():
    from . import kodi
    return 'en' if (kodi.get_setting('ui_language') or 'fr') == 'en' else 'fr'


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

    def __init__(self):
        self.token = 0
        self.found = {}                    # vidéo -> fichier déjà téléchargé (changement de qualité)
        self.player = None                 # celui du service (créé dans son fil principal)

    def _player(self):
        """Jamais de xbmc.Player() dans le fil de recherche : celui du service, sinon (panneau du
        lecteur, fil principal de l'extension) un nouveau."""
        if self.player is not None:
            return self.player
        import xbmc
        return xbmc.Player()

    def start(self, info=None):
        import threading
        self.token += 1
        threading.Thread(target=self._run, args=(self.token, info or {})).start()

    def _stale(self, token, filename):
        xbmc, _kodi_mod = _kodi()
        if token != self.token:
            return True
        player = self._player()
        try:
            return not player.isPlayingVideo() or player.getPlayingFile() != filename
        except RuntimeError:
            return True

    def _run(self, token, info):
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
        lang = ui_lang()
        props = tracks.state()
        audio = (props.get('currentaudiostream') or {}).get('language', '')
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
        elif action == 'search' and kodi.setting_bool('subs_online', True):
            self.search(token, filename, lang)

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
        lang = lang or ui_lang()
        language = tracks.language_name(codes(lang)[0])
        if not kodi.has_addon(A4K):
            if tell:
                kodi.notify(T(32739), ms=6000)
            return False
        known = self.found.get(filename)
        if known and not tell:
            import xbmcvfs
            if xbmcvfs.exists(known):
                player.setSubtitles(known)
                return True
        fallback = kodi.setting_bool('subs_fallback', True)
        if tell:
            kodi.notify(T(32738), ms=2500)
        configure_a4k()
        listing = kodi.jsonrpc('Files.GetDirectory', {'directory': search_url(lang, fallback), 'media': 'files'}) or {}
        results = pick_results(listing.get('files'), lang, fallback)
        kodi.log('Sous-titres en ligne : %d résultats utilisables sur %d'
                 % (len(results), len(listing.get('files') or [])))
        for result in results:
            if self._stale(token, filename):
                return False
            got = kodi.jsonrpc('Files.GetDirectory', {'directory': result['file'], 'media': 'files'}) or {}
            paths = [f.get('file') for f in got.get('files') or [] if f.get('file')]
            if not paths or self._stale(token, filename):
                continue
            player.setSubtitles(paths[0])
            player.showSubtitles(True)
            self.found[filename] = paths[0]
            shown = language if result.get('label') == english_name(lang) else \
                tracks.language_name(codes(FALLBACK.get(lang, 'en'))[0])
            kodi.notify(T(32736) % (shown, provider(result['file'])), ms=4000)
            kodi.log('Sous-titres chargés : %s (%s)' % (paths[0], provider(result['file'])))
            return True
        if not self._stale(token, filename):
            kodi.notify(T(32737) % language, ms=4000)
        return False


AUTO_SUBS = Auto()
