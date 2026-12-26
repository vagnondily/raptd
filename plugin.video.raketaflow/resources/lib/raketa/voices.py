# -*- coding: utf-8 -*-
"""Langue du son choisie pendant la lecture (vidéo « MULTI ») : gardée pour ce titre, ses relances et les
épisodes suivants de la série.

Avant la 2.25.2, le choix ne durait que le temps de la vidéo : après une coupure, un changement de lien ou
l'épisode suivant, elle repartait dans la langue d'office, et il fallait tout refaire.

Kodi choisit lui-même la piste à l'ouverture, d'après son réglage « Langue audio préférée ». Raketa Flow y
met la langue choisie juste avant d'ouvrir le titre (la bonne piste joue dès la première image, sans saut),
puis remet le réglage de l'utilisateur. La première moitié n'a pas besoin de Kodi.
"""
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


def before_open(info):
    """Juste avant d'ouvrir une vidéo : Kodi prendra d'office la piste choisie pour ce titre."""
    from . import kodi
    try:
        wanted = choice(info).get('lang')
        name = _english(wanted) if wanted else ''
        if not name:
            restore()
            return
        now = _setting()
        if not now:
            return
        if now == name:
            if _base().get('forced') == name:        # gardée d'un arrêt brutal : elle sert encore cette fois
                kodi.HOME.setProperty(FORCED, name)
            return
        if not kodi.HOME.getProperty(FORCED):
            _base().set('base', now)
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
        if base and now == box.get('forced') and not _set(base):       # (changée entre-temps par l'utilisateur :
            return False                                               # sa nouvelle langue reste)
        for name in ('base', 'forced'):
            box.pop(name)
        kodi.HOME.clearProperty(FORCED)
        return bool(base)
    except Exception as error:
        kodi.log('Langue du son : %s' % error)
        return False
