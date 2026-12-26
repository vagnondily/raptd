# -*- coding: utf-8 -*-
"""Langue du son choisie pendant la lecture (vidéo « MULTI ») : gardée pour ce titre, ses relances et les
épisodes suivants de la série.

Avant la 2.25.2, le choix ne durait que le temps de la vidéo : après une coupure, un changement de lien ou
l'épisode suivant, elle repartait dans la langue d'office, et il fallait tout refaire.

Kodi choisit lui-même la piste à l'ouverture, d'après son réglage « Langue audio préférée ». Raketa Flow y
met la langue choisie juste avant d'ouvrir le titre (la bonne piste joue dès la première image, sans saut),
puis remet le réglage de l'utilisateur. La première moitié n'a pas besoin de Kodi.
"""
import re
import time

MAX_AGE = 180 * 24 * 3600         # s : une série reprise après quelques mois garde sa langue
KEEP = 300                        # titres retenus
FRENCH = 'fre'
# Codes d'une même langue, tels que les donnent les fichiers (ISO 639-1, 639-2/B et 639-2/T).
_SAME = {'fr': 'fre', 'fra': 'fre', 'frm': 'fre', 'en': 'eng', 'ja': 'jpn', 'es': 'spa', 'de': 'ger', 'deu': 'ger',
         'it': 'ita', 'pt': 'por', 'ar': 'ara', 'ko': 'kor', 'zh': 'chi', 'zho': 'chi', 'ru': 'rus', 'mg': 'mlg',
         'hi': 'hin', 'tr': 'tur', 'nl': 'dut', 'nld': 'dut', 'pl': 'pol', 'sv': 'swe', 'da': 'dan', 'fi': 'fin',
         'no': 'nor', 'nb': 'nor', 'el': 'gre', 'ell': 'gre', 'cs': 'cze', 'ces': 'cze', 'ro': 'rum', 'ron': 'rum',
         'he': 'heb', 'th': 'tha', 'vi': 'vie', 'uk': 'ukr', 'hu': 'hun', 'id': 'ind', 'ta': 'tam', 'te': 'tel'}
UNKNOWN = ('', 'und', 'unk', 'mis', 'zxx', 'mul')


def code(language):
    """Code court d'une langue : « fr », « fra », « fr-FR » et « fre » donnent « fre » ; '' : inconnue.
    (Le lecteur de Kodi rend « fr\\0 » pour certains flux : elle s'affichait « Inconnue ».)"""
    found = (language or '').replace('\x00', '').strip().lower().replace('_', '-').partition('-')[0]
    return '' if found in UNKNOWN else _SAME.get(found, found)


_SPOKEN = {'fre': ('french', 'français', 'francais', 'truefrench', 'vf', 'vff', 'vfq', 'vfi'),
           'eng': ('english', 'anglais'), 'jpn': ('japanese', 'japonais'), 'spa': ('spanish', 'espagnol', 'español'),
           'kor': ('korean', 'coréen'), 'ger': ('german', 'allemand'), 'ita': ('italian', 'italien')}


def spoken(name):
    """Langue d'une piste d'après son nom (« French », « VF »), quand le flux ne la dit pas autrement."""
    words = re.split(r'[\W_]+', (name or '').lower())
    return next((lang for lang, known in _SPOKEN.items() if set(words) & set(known)), '')


def _name(stream):
    return ' '.join((stream.get('name') or '').replace('\x00', '').lower().split())


def has(streams, language):
    return any(code(s.get('language')) == code(language) for s in streams or [])


def pick(streams, choice, current=None):
    """Numéro de la piste à mettre pour respecter le choix, ou None (déjà la bonne, ou absente de la vidéo)."""
    wanted = code((choice or {}).get('lang'))
    fitting = [s for s in streams or [] if wanted and code(s.get('language')) == wanted and s.get('index') is not None]
    if not fitting:
        return None
    named = [s for s in fitting if choice.get('name') and _name(s) == choice['name']]      # VFF et VFQ, par exemple
    if any(s['index'] == current for s in named or fitting):
        return None
    clear = [s for s in fitting if not s.get('isimpaired')]          # jamais l'audiodescription d'office
    return (named or clear or fitting)[0]['index']


def entry_for(stream, now):
    return dict((k, v) for k, v in (('lang', code(stream.get('language'))), ('name', _name(stream)),
                                    ('at', int(now))) if v)


def trimmed(entries, now):
    """Sans les choix trop vieux, et les plus récents seulement."""
    fresh = [(k, v) for k, v in entries.items() if isinstance(v, dict) and now - (v.get('at') or 0) < MAX_AGE]
    fresh.sort(key=lambda one: -(one[1].get('at') or 0))
    return dict(fresh[:KEEP])


# --- Avec Kodi --------------------------------------------------------------------------------------

SETTING = 'locale.audiolanguage'
FORCED = 'raketa.voice'                # langue mise dans Kodi pour un titre ('' : celle de l'utilisateur)
REOPENING = 'raketa.voice.reopen'     # titre en train d'être rouvert dans une autre langue : il n'est pas fini
CHANGED = 'raketa.voice.at'            # piste changée depuis le panneau : le service laisse la vidéo recharger


def _box():
    from . import kodi, store
    return store.JsonDict(kodi.user_path('voices.json'))


def _base():
    """Réglage de l'utilisateur, gardé pendant que Kodi en a un autre."""
    from . import kodi, store
    return store.JsonDict(kodi.profile_path('voice_base.json'))


def _key(info):
    info = info or {}
    return 'show:' + info['show_key'] if info.get('show_key') else info.get('key') or ''


def choice(info):
    """Ce que l'utilisateur a choisi pour ce titre (ou sa série) : {'lang', 'name', 'at'}, {} : rien."""
    key = _key(info)
    if not key:
        return {}
    try:
        found = _box().get(key)
    except Exception:
        return {}
    if not isinstance(found, dict) or time.time() - (found.get('at') or 0) >= MAX_AGE:
        return {}
    return found


def note(info, stream):
    """La piste que l'utilisateur vient de choisir. True : retenue."""
    from . import kodi, store
    key, entry = _key(info), entry_for(stream or {}, time.time())
    if not key or not entry.get('lang'):
        return False
    try:
        box = _box()
        with store.locked(box.path):
            entries = trimmed(box.all(), time.time())
            entries[key] = entry
            store._write(box.path, entries)
    except Exception as error:                  # box pleine : la piste change quand même
        kodi.log('Langue du son : %s' % error)
        return False
    kodi.log('Langue du son retenue : %s (%s)' % (entry['lang'], key))
    return True


def follow_link(info, lang):
    """Lien choisi à la main : s'il n'a pas la langue retenue, elle ne l'est plus (VF : le français à la place)."""
    from . import kodi, linkpref
    before = choice(info).get('lang')
    if linkpref.speaks(lang, before) is not False:
        return
    if before != FRENCH:
        note(info, {'language': FRENCH})
        return
    try:
        _box().pop(_key(info))
    except Exception as error:
        kodi.log('Langue du son : %s' % error)


def _english(language):
    """« jpn » → « Japanese », le nom que le réglage de Kodi attend ('' : langue que Kodi ne connaît pas)."""
    import xbmc
    try:
        return xbmc.convertLanguage(language, xbmc.ENGLISH_NAME) or ''
    except Exception:
        return ''


def usual():
    """Code de la langue réglée par l'utilisateur dans Kodi ('' : « d'origine », « celle de la vidéo »…)."""
    import xbmc
    try:
        return code(xbmc.convertLanguage(_base().get('base') or _setting() or '', xbmc.ISO_639_2))
    except Exception:
        return ''


def _setting():
    from . import kodi
    return (kodi.jsonrpc('Settings.GetSettingValue', {'setting': SETTING}) or {}).get('value')


def _set(value):
    from . import kodi
    return kodi.jsonrpc('Settings.SetSettingValue', {'setting': SETTING, 'value': value}) is not None


def _write_down():
    """Kodi écrit ses réglages (il ne le fait pas pour un réglage changé par une extension) : la langue d'un titre,
    écrite à la fermeture de la vidéo, devenait celle de tout le reste au démarrage suivant."""
    import xbmc
    xbmc.executebuiltin('Skin.SetBool(raketa_saved)')


def before_open(info):
    """Juste avant d'ouvrir une vidéo : Kodi prendra d'office la piste choisie pour ce titre."""
    from . import kodi
    try:
        wanted = choice(info).get('lang')
        name = _english(wanted) if wanted else ''
        if not name:
            restore(at_start=not kodi.HOME.getProperty(FORCED))      # (Kodi coupé net pendant un autre titre)
            return
        now = _setting()
        if not now:
            return
        if now == name:
            if _base().get('forced') == name:        # gardée d'un arrêt brutal : elle sert encore cette fois
                kodi.HOME.setProperty(FORCED, name)
            return
        noted = _base()
        if not kodi.HOME.getProperty(FORCED) and not (noted.get('base') and noted.get('forced') == now):
            noted.set('base', now)
        _base().set('forced', name)
        if _set(name):
            kodi.HOME.setProperty(FORCED, name)
    except Exception as error:                  # jamais gênant pour la lecture
        kodi.log('Langue du son : %s' % error)


def after_restart():
    """Kodi s'est arrêté pendant un titre : il a gardé la langue de ce titre."""
    from . import kodi
    return False if kodi.HOME.getProperty(FORCED) else restore(at_start=True)


def restore(at_start=False):
    """Kodi retrouve la langue réglée par l'utilisateur. at_start : après un arrêt brutal de Kodi aussi."""
    from . import kodi
    if not at_start and not kodi.HOME.getProperty(FORCED):
        return False
    try:
        box = _base()
        base, now = box.get('base'), _setting() if box.get('base') else None
        if base and not now:
            return False                         # Kodi pas prêt : au prochain passage
        if base and now == box.get('forced'):    # (changée entre-temps par l'utilisateur : la sienne reste)
            if not _set(base):
                return False
            _write_down()
        for name in ('base', 'forced'):
            box.pop(name)
        kodi.HOME.clearProperty(FORCED)
        return bool(base)
    except Exception as error:
        kodi.log('Langue du son : %s' % error)
        return False
