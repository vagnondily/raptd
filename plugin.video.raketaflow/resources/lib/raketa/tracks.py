# -*- coding: utf-8 -*-
"""Panneau « Audio et sous-titres » du lecteur.

Trois colonnes : la langue audio, les sous-titres (dont « Désactivés » et « Chercher en ligne »),
puis les réglages (décalages audio et sous-titres, taille des sous-titres, image, infos techniques).
"""
import re

import xbmc

from . import kodi

T = kodi.T

# Noms de langues lisibles (les flux n'ont souvent qu'un code ISO 639-2).
LANGUAGES = {
    'fre': (32820, 'French'), 'fra': (32820, 'French'), 'fr': (32820, 'French'),
    'eng': (32821, 'English'), 'en': (32821, 'English'),
    'jpn': (32822, 'Japanese'), 'ja': (32822, 'Japanese'),
    'spa': (32823, 'Spanish'), 'es': (32823, 'Spanish'),
    'ger': (32824, 'German'), 'deu': (32824, 'German'), 'de': (32824, 'German'),
    'ita': (32825, 'Italian'), 'it': (32825, 'Italian'),
    'por': (32826, 'Portuguese'), 'pt': (32826, 'Portuguese'),
    'ara': (32827, 'Arabic'), 'ar': (32827, 'Arabic'),
    'kor': (32828, 'Korean'), 'ko': (32828, 'Korean'),
    'chi': (32829, 'Chinese'), 'zho': (32829, 'Chinese'), 'zh': (32829, 'Chinese'),
    'rus': (32830, 'Russian'), 'ru': (32830, 'Russian'),
    'mlg': (32831, 'Malagasy'), 'mg': (32831, 'Malagasy'),
    'hin': (32832, 'Hindi'), 'hi': (32832, 'Hindi'),
    'tur': (32833, 'Turkish'), 'tr': (32833, 'Turkish'),
    'dut': (32834, 'Dutch'), 'nld': (32834, 'Dutch'), 'nl': (32834, 'Dutch'),
}
CHANNELS = {1: '1.0', 2: '2.0', 3: '2.1', 6: '5.1', 7: '6.1', 8: '7.1'}
CODECS = {'eac3': 'Dolby Digital+', 'ac3': 'Dolby Digital', 'dca': 'DTS', 'dts': 'DTS', 'truehd': 'Dolby TrueHD',
          'aac': 'AAC', 'mp3': 'MP3', 'opus': 'Opus', 'flac': 'FLAC', 'ass': 'ASS', 'ssa': 'SSA',
          'subrip': 'SRT', 'srt': 'SRT', 'webvtt': 'WebVTT', 'pgs': 'PGS', 'hdmv_pgs_subtitle': 'PGS',
          'dvd_subtitle': 'VobSub', 'mov_text': 'Texte'}

# Réglages de la 3e colonne : (clé, texte, commande Kodi lancée une fois le panneau fermé).
SETTINGS = [
    ('audiodelay', 32810, 'raketa:audiosync'),
    ('subdelay', 32811, 'action:subtitledelay'),
    ('substyle', 32813, 'raketa:substyle'),
    ('submore', 32835, 'ActivateWindow(OSDSubtitleSettings)'),
    ('audiomore', 32814, 'ActivateWindow(OSDAudioSettings)'),
    ('video', 32815, 'ActivateWindow(OSDVideoSettings)'),
    ('info', 32816, 'ActivateWindow(PlayerProcessInfo)'),
]


def language_name(code, fallback=''):
    """« fre » → « Français » (dans la langue de l'interface), sinon le nom anglais de Kodi."""
    code = (code or '').replace('\x00', '').strip().lower()      # (« fr\0 » dans certains flux)
    known = LANGUAGES.get(code) or LANGUAGES.get(code.split('-')[0])
    if known:
        return T(known[0]) or known[1]
    if code and code not in ('und', 'unk', 'mis', 'zxx'):
        try:
            name = xbmc.convertLanguage(code, xbmc.ENGLISH_NAME)
        except Exception:      # noqa: BLE001 - code inconnu de Kodi
            name = ''
        if name:
            return name
    return fallback or T(32817)


def clean_name(name, codec=''):
    """Kodi ajoute « - AC3 5.1 » au nom de la piste : on garde seulement le titre donné par la vidéo."""
    name = (name or '').replace('\x00', '').strip()
    if ' - ' in name:
        name = name.split(' - ')[0].strip()
    codec = (codec or '').lower()
    if codec and name.lower().startswith(codec):
        return ''
    return name


def describe_audio(stream):
    """(« Français », « Dolby Digital 5.1 · VF ») pour la liste audio."""
    title = language_name(stream.get('language'), stream.get('name'))
    details = [CODECS.get((stream.get('codec') or '').lower(), (stream.get('codec') or '').upper())]
    details.append(CHANNELS.get(stream.get('channels') or 0, ''))
    name = clean_name(stream.get('name'), stream.get('codec'))
    if name and name.lower() not in title.lower():
        details.append(name)
    if stream.get('isimpaired'):
        details.append(T(32818))
    return title, '  ·  '.join(d for d in details if d)


def describe_subtitle(stream):
    title = language_name(stream.get('language'), stream.get('name'))
    details = []
    name = clean_name(stream.get('name'), stream.get('codec'))
    if name and name.lower() not in title.lower():
        details.append(name)
    if stream.get('isforced'):
        details.append(T(32819))
    if stream.get('isimpaired'):
        details.append(T(32818))
    codec = (stream.get('codec') or '').lower()
    if codec in CODECS:
        details.append(CODECS[codec])
    return title, '  ·  '.join(details)


def player_id():
    """Identifiant du lecteur vidéo actif (souvent 1, mais pas toujours)."""
    for active in kodi.jsonrpc('Player.GetActivePlayers') or []:
        if active.get('type') == 'video':
            return active.get('playerid', 1)
    return 1


def state(playerid=None):
    playerid = player_id() if playerid is None else playerid
    props = kodi.jsonrpc('Player.GetProperties', {
        'playerid': playerid,
        'properties': ['audiostreams', 'currentaudiostream', 'subtitles', 'currentsubtitle', 'subtitleenabled'],
    }) or {}
    delay = kodi.jsonrpc('Player.GetAudioDelay') or {}
    props['audiodelay'] = delay.get('offset', 0.0)
    props['subdelay'] = parse_delay(xbmc.getInfoLabel('Player.SubtitleDelay'))
    props['playerid'] = playerid
    return props


def parse_delay(text):
    """« 0.300 s » ou « -1,5 s » (Player.SubtitleDelay) → 0.3 / -1.5 ; 0 si illisible."""
    found = re.search(r'-?\d+(?:[.,]\d+)?', text or '')
    try:
        return float(found.group(0).replace(',', '.')) if found else 0.0
    except ValueError:
        return 0.0


def format_delay(seconds):
    from . import netspeed
    seconds = float(seconds or 0)
    text = ('%+.3f' % seconds).rstrip('0').rstrip('.').replace('.', netspeed.decimal_mark())
    return T(32809) if abs(seconds) < 0.0005 else text + ' s'


def audio_rows(props, elsewhere=False):
    """elsewhere : une dernière ligne, « Autre langue… », cherche un autre lien pendant que la vidéo continue."""
    current = (props.get('currentaudiostream') or {}).get('index')
    rows = []
    for stream in props.get('audiostreams') or []:
        title, details = describe_audio(stream)
        rows.append({'label': title, 'label2': details, 'index': stream.get('index'),
                     'selected': stream.get('index') == current})
    if elsewhere:
        rows.append({'label': T(33544), 'label2': T(33545), 'index': 'source', 'selected': False})
    return rows


def subtitle_rows(props):
    enabled = props.get('subtitleenabled')
    current = (props.get('currentsubtitle') or {}).get('index')
    rows = [{'label': T(32807), 'label2': '', 'index': 'off', 'selected': not enabled}]
    for stream in props.get('subtitles') or []:
        title, details = describe_subtitle(stream)
        rows.append({'label': title, 'label2': details, 'index': stream.get('index'),
                     'selected': bool(enabled) and stream.get('index') == current})
    from . import subs
    language = language_name(subs.codes(subs.languages()[0])[0])
    rows.append({'label': T(32746) % language, 'label2': T(32808), 'index': 'auto', 'selected': False})
    rows.append({'label': T(32747), 'label2': T(32754), 'index': 'search', 'selected': False})
    return rows


def subtitle_state(props):
    """« Affichés : Français » ou « Désactivés », en tête de la colonne des sous-titres."""
    current = props.get('currentsubtitle') or {}
    if not props.get('subtitleenabled') or not current or not props.get('subtitles'):
        return T(32748)
    title, _details = describe_subtitle(current)
    return T(32749) % title


def setting_rows(props):
    rows = []
    for key, string_id, _command in SETTINGS:
        label2 = format_delay(props.get(key)) if key in ('audiodelay', 'subdelay') else ''
        rows.append({'label': T(string_id), 'label2': label2, 'index': key, 'selected': False})
    return rows


COMMANDS = dict((key, command) for key, _string_id, command in SETTINGS)
COMMANDS['subsearch'] = 'ActivateWindow(SubtitleSearch)'
COMMANDS['subauto'] = 'raketa:subauto'
COMMANDS['source'] = 'raketa:source'


def command_for(key):
    return 'raketa:' + key if key.startswith('voice:') else COMMANDS.get(key, '')


def offered(props, info):
    """Toutes les langues de la vidéo, même si Kodi n'en a reçu qu'une (links.one_voice)."""
    names, on = info.get('voices') or [], info.get('voice_on') or 0
    if len(names) < 2 or on >= len(names):
        return props
    streams = [dict(name, index='voice:%d' % number) for number, name in enumerate(names)]
    streams[on] = dict(props.get('currentaudiostream') or {}, **streams[on])
    return dict(props, audiostreams=streams, currentaudiostream=streams[on])


def set_audio(playerid, index):
    kodi.jsonrpc('Player.SetAudioStream', {'playerid': playerid, 'stream': int(index)})


def choose_audio(props, index):
    """Langue choisie dans le panneau : changée dans la même vidéo, sans rien chercher, et gardée pour ce
    titre et les épisodes suivants. False : elle jouait déjà (la redemander ferait recharger la vidéo)."""
    from . import player, voices
    streams = props.get('audiostreams') or []
    stream = next((s for s in streams if str(s.get('index')) == str(index)), {})
    info = player._playing_info()
    several = len(set(voices.code(s.get('language')) for s in streams)) > 1
    kept = several and voices.note(info, stream)
    if str((props.get('currentaudiostream') or {}).get('index')) == str(index):
        return False
    set_audio(props.get('playerid', 1), index)
    if info.get('play_url'):                     # (une chaîne, une autre extension : rien à en retenir)
        kodi.HOME.setProperty(voices.CHANGED, voices.code(stream.get('language')) or '?')
    name = language_name(stream.get('language'), stream.get('name'))
    kodi.notify((T(33546) if kept and info.get('kind') == 'episode' else T(33547)).replace('%s', name), ms=4000)
    return True


def set_subtitle(playerid, index):
    if index == 'off':
        kodi.jsonrpc('Player.SetSubtitle', {'playerid': playerid, 'subtitle': 'off'})
    else:
        kodi.jsonrpc('Player.SetSubtitle', {'playerid': playerid, 'subtitle': int(index), 'enable': True})


def open_panel(focus='audio'):
    """Ouvre le panneau ; une action longue (recherche, décalage…) part une fois le panneau fermé."""
    if not xbmc.Player().isPlayingVideo():
        return
    from . import windows
    panel = windows.TracksPanel.create(start=focus)
    panel.doModal()
    command = command_for(panel.result) if isinstance(panel.result, str) else ''
    del panel
    if command:
        xbmc.executebuiltin('Dialog.Close(videoosd)')
        # Attendre que le panneau ait fini de se fermer, sinon c'est lui qui reçoit l'action.
        for _ in range(20):
            if not xbmc.getCondVisibility('Window.IsVisible(videoosd) | Window.IsActive(%s)' % 'DialogBusy.xml'):
                break
            xbmc.sleep(50)
        xbmc.sleep(400)
        if command == 'raketa:substyle':
            subtitle_style()
        elif command == 'raketa:audiosync':
            from . import audiosync
            audiosync.calibrate(test=False)
        elif command == 'raketa:source':
            from . import player
            player.change_source(other_voice=True)
        elif command.startswith('raketa:voice:'):
            from . import player
            player.change_voice(int(command[13:]))
        elif command == 'raketa:subauto':
            from . import subs
            subs.AUTO_SUBS.search(tell=True)
        elif command.startswith('action:'):
            run_slider(command[7:])
        else:
            xbmc.executebuiltin(command)


def run_slider(action, tries=3, wait=30):
    """Ouvre le curseur du lecteur (décalage des sous-titres…). Le curseur n'apparaît que si
    l'action passe par le lecteur (Input.ExecuteAction, pas Action()). Sur une petite box, elle
    peut partir alors qu'une fenêtre se ferme encore et se perdre : on regarde si le curseur
    s'est ouvert, sinon on la renvoie."""
    for _attempt in range(tries):
        kodi.jsonrpc('Input.ExecuteAction', {'action': action})
        for _tick in range(wait):
            xbmc.sleep(50)
            if xbmc.getCondVisibility('Window.IsActive(sliderdialog)'):
                return True
        if not xbmc.Player().isPlayingVideo():
            return False
    kodi.log('Curseur « %s » : pas ouvert après %d essais' % (action, tries))
    return False


# --- Apparence des sous-titres (taille, couleur, fond), appliquée tout de suite -----------

SIZES = [(34, 32840), (42, 32841), (52, 32842), (62, 32843)]
COLORS = [('FFFFFFFF', 32844), ('FFFFFF00', 32845), ('FF2EDEF0', 32846)]
BACKGROUNDS = [(0, 32847), (1, 32848), (2, 32849)]     # contour seul, ombre, bandeau sombre


def _get(setting, default):
    result = kodi.jsonrpc('Settings.GetSettingValue', {'setting': setting}) or {}
    return result.get('value', default)


def _set(setting, value):
    kodi.jsonrpc('Settings.SetSettingValue', {'setting': setting, 'value': value})


def _nearest(options, value):
    try:
        return min(range(len(options)), key=lambda i: abs(options[i][0] - int(value)))
    except (TypeError, ValueError):
        return 1


def _label(options, value, numeric=True):
    if numeric:
        return T(options[_nearest(options, value)][1])
    for option, string_id in options:
        if str(option).upper() == str(value).upper():
            return T(string_id)
    return str(value)


def subtitle_style():
    """Menu : Taille / Couleur / Fond. Retour revient à la vidéo."""
    import xbmcgui
    dialog = xbmcgui.Dialog()
    playing = kodi.playing_video()

    def pick(title, options, now):
        # La vidéo qui s'arrête ferme la liste, et Kodi rend alors la ligne d'avant comme si on l'avait choisie.
        picked = dialog.select(T(title) % '', [T(i) for _v, i in options], preselect=now)
        return None if playing and not kodi.playing_video() else picked

    while True:
        size = _get('subtitles.fontsize', 42)
        color = _get('subtitles.colorpick', 'FFFFFFFF')
        background = _get('subtitles.backgroundtype', 0)
        entries = [T(32836) % _label(SIZES, size), T(32837) % _label(COLORS, color, False),
                   T(32838) % _label(BACKGROUNDS, background)]
        choice = dialog.select(T(32813), entries)
        if choice < 0:
            return
        if choice == 0:
            picked = pick(32836, SIZES, _nearest(SIZES, size))
            if picked is None:
                return
            if picked >= 0:
                _set('subtitles.fontsize', SIZES[picked][0])
        elif choice == 1:
            current = [c for c, _i in COLORS].index(color.upper()) if color.upper() in [c for c, _i in COLORS] else 0
            picked = pick(32837, COLORS, current)
            if picked is None:
                return
            if picked >= 0:
                _set('subtitles.colorpick', COLORS[picked][0])
        else:
            picked = pick(32838, BACKGROUNDS, _nearest(BACKGROUNDS, background))
            if picked is None:
                return
            if picked >= 0:
                _set('subtitles.backgroundtype', BACKGROUNDS[picked][0])
                if BACKGROUNDS[picked][0] == 2:
                    _set('subtitles.bgopacity', 60)
