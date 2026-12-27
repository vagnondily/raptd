# -*- coding: utf-8 -*-
"""Calage du son : un seul décalage pour toutes les vidéos et toutes les chaînes TV.

Sur une box Android, le son peut arriver en retard sur l'image (enceinte Bluetooth, barre de
son, sortie audio de la TV) : le retard est le même partout, il se règle donc une fois pour
toutes. Kodi, lui, garde un décalage par fichier : le service remet le nôtre à chaque début de
lecture (vidéo, TV, Elementum).

Sens du décalage (Kodi 21, RenderManager) : une valeur positive retarde l'image, donc le son
arrive plus tôt par rapport à elle. Un son en retard se rattrape avec une valeur positive.
"""
import os
import threading
import time

import xbmc

from . import kodi, netspeed
from .kodi import T

SETTING = 'audio_offset_ms'
STEP_MS = 25                    # Kodi n'accepte que des multiples de 0,025 s
LIMIT_MS = 2000
TUNE_VERSION = '1'              # réglages audio de Kodi posés une fois par version de ce module
DEFAULT_SOUNDSKIN = 'resource.uisounds.kodi'


def clamp(ms):
    try:
        ms = float(ms)
    except (TypeError, ValueError):
        ms = 0
    ms = int(round(ms / STEP_MS)) * STEP_MS
    return max(-LIMIT_MS, min(LIMIT_MS, ms))


def offset_ms():
    return clamp(kodi.setting(SETTING) or 0)


def save(ms):
    kodi.set_setting(SETTING, str(clamp(ms)))


def describe(ms):
    """« Son 0,25 s plus tôt » / « Son 0,1 s plus tard » / « Son à l'heure »."""
    ms = clamp(ms)
    if not ms:
        return T(33148)
    text = ('%.3f' % (abs(ms) / 1000.0)).rstrip('0').rstrip('.').replace('.', netspeed.decimal_mark())
    return (T(33149) if ms > 0 else T(33150)) % text


def video_player_id():
    for active in kodi.jsonrpc('Player.GetActivePlayers', {}) or []:
        if active.get('type') == 'video':
            return active.get('playerid')
    return None


def set_live(ms):
    """Applique un décalage à la lecture en cours. False s'il n'y a pas de vidéo ou si Kodi refuse
    (lecteur pas encore prêt, vidéo lancée dans la liste de lecture musique…)."""
    player_id = video_player_id()
    if player_id is None:
        return False
    offset = clamp(ms) / 1000.0
    for pid in [player_id] + [p for p in (1, 0) if p != player_id]:
        if kodi.jsonrpc('Player.SetAudioDelay', {'playerid': pid, 'offset': offset}) is not None:
            return True
    return False


# Valeur essayée dans la fenêtre de calage. Sa vidéo de test recommence toutes les 10 s : le service y voit une
# nouvelle lecture et remettait le calage gardé, alors que l'écran affichait toujours la valeur essayée.
TRYING = 'raketa.calibrating'


def trying(ms):
    kodi.HOME.setProperty(TRYING, str(clamp(ms)))
    return set_live(ms)


def apply_to_player(attempts=6, wait=None):
    """Début d'une lecture : le calage gardé remplace celui que Kodi a pu mémoriser pour ce fichier.
    Réessaie quelques fois : juste au démarrage, le lecteur peut encore refuser."""
    for attempt in range(max(1, attempts)):
        tried = kodi.HOME.getProperty(TRYING)             # (relu à chaque essai : une flèche a pu le changer)
        ms = clamp(tried) if tried else offset_ms()
        wanted = ms / 1000.0
        current = kodi.jsonrpc('Player.GetAudioDelay', {}) or {}
        if abs(float(current.get('offset', 0.0) or 0.0) - wanted) < 0.001:
            return attempt > 0
        if video_player_id() is None:
            return False
        if set_live(ms):
            kodi.log('Calage du son appliqué : %+d ms' % ms)
            return True
        if attempt + 1 < attempts:
            (wait or (lambda: time.sleep(0.5)))()
    kodi.log('Calage du son : Kodi a refusé de l’appliquer à cette lecture', xbmc.LOGWARNING)
    return False


def apply_soon():
    """Depuis le service : sans bloquer le suivi de la lecture pendant les nouveaux essais."""
    def run():
        try:
            apply_to_player()
        except Exception as error:
            kodi.log('Calage du son : %s' % error, xbmc.LOGWARNING)
    worker = threading.Thread(target=run)
    worker.daemon = True
    worker.start()


# --- Sortie audio de Kodi ------------------------------------------------------------------------

def _get(key):
    return (kodi.jsonrpc('Settings.GetSettingValue', {'setting': key}) or {}).get('value')


def _put(key, value):
    kodi.jsonrpc('Settings.SetSettingValue', {'setting': key, 'value': value})


def _always_value():
    """Valeur « Toujours » de « Garder le périphérique audio actif » (la plus grande de la liste)."""
    found = kodi.jsonrpc('Settings.GetSettings', {'level': 'expert',
                                                  'filter': {'section': 'system', 'category': 'audio'}}) or {}
    for setting in found.get('settings') or []:
        if setting.get('id') == 'audiooutput.streamsilence':
            values = [o.get('value') for o in setting.get('options') or [] if isinstance(o.get('value'), int)]
            return max(values) if values else None
    return None


def tune_output(light=False, force=False):
    """Sortie audio prête en permanence (pas de son qui démarre en retard ni de clic qui traîne),
    rééchantillonnage léger sur une petite box, et sons de navigation selon le réglage.

    Posé une fois (ou à la demande) : un choix fait ensuite dans les réglages de Kodi est gardé."""
    changes = []
    fresh = force or kodi.setting('audio_tuned') != TUNE_VERSION
    if fresh:
        kodi.set_setting('keepalive_applied', '')
    changes += apply_keepalive(fresh=fresh)
    if fresh:
        if light and _get('audiooutput.processquality') == 30:
            _put('audiooutput.processquality', 20)
            changes.append('rééchantillonnage rapide')
        kodi.set_setting('audio_tuned', TUNE_VERSION)
    changes += apply_nav_sounds()
    if changes:
        kodi.log('Son : %s' % ', '.join(changes))
    return changes


KODI_STREAMSILENCE = 1            # valeur de Kodi : sortie gardée active 1 minute


def apply_keepalive(fresh=False):
    """« Garder la sortie audio prête » : posé quand on l'active, et l'ancienne valeur de Kodi
    remise quand on le coupe (avant, le couper ne changeait plus rien). Seul un changement de ce
    réglage agit : un choix fait ensuite dans les réglages de Kodi est gardé."""
    wanted = kodi.setting_bool('audio_keepalive', True)
    flag = 'true' if wanted else 'false'
    applied = kodi.setting('keepalive_applied')
    if applied == flag:
        return []
    if not applied and wanted and not fresh and kodi.setting('audio_tuned') == TUNE_VERSION:
        kodi.set_setting('keepalive_applied', flag)    # déjà posé par une version précédente
        return []
    current = _get('audiooutput.streamsilence')
    always = _always_value()
    if current is None or always is None:
        return []
    kodi.set_setting('keepalive_applied', flag)
    if wanted and current != always:
        kodi.set_setting('keepalive_prev', str(current))
        _put('audiooutput.streamsilence', always)
        return ['sortie audio toujours prête']
    if not wanted and current == always:
        previous = kodi.setting('keepalive_prev')
        value = int(previous) if previous.lstrip('-').isdigit() and int(previous) != always \
            else KODI_STREAMSILENCE
        _put('audiooutput.streamsilence', value)
        return ['sortie audio rendue à Kodi']
    return []


def apply_nav_sounds():
    """Les « clics » de l'interface passent par la même sortie audio : avec une enceinte en retard
    ils arrivent après l'appui. Coupés par défaut, ils reviennent si on les active."""
    wanted = kodi.setting_bool('nav_sounds', False)
    if kodi.setting('nav_sounds_applied') == ('true' if wanted else 'false'):
        return []                   # déjà posé : un changement fait ensuite dans Kodi est gardé
    current = _get('lookandfeel.soundskin')
    if current is None:
        return []
    kodi.set_setting('nav_sounds_applied', 'true' if wanted else 'false')
    if not wanted and current:
        kodi.set_setting('nav_soundskin', current)
        _put('lookandfeel.soundskin', '')
        return ['sons de navigation coupés']
    if wanted and not current:
        _put('lookandfeel.soundskin', kodi.setting('nav_soundskin') or DEFAULT_SOUNDSKIN)
        return ['sons de navigation remis']
    return []


# --- Fenêtre de calage --------------------------------------------------------------------------

def test_clip():
    return os.path.join(kodi.ADDON.getAddonInfo('path'), 'resources', 'media', 'synctest.mp4')


def _start_test(monitor):
    """Vidéo de test (flash blanc + bip à chaque seconde), jouée en boucle."""
    xbmc.Player().play(test_clip())
    for _ in range(100):
        if xbmc.getCondVisibility('Player.HasVideo') and xbmc.getCondVisibility('Player.Playing'):
            break
        if monitor.waitForAbort(0.1):
            return False
    else:
        return False
    player_id = video_player_id()
    if player_id is not None:
        kodi.jsonrpc('Player.SetRepeat', {'playerid': player_id, 'repeat': 'one'})
    return True


def calibrate(test=None):
    """Fenêtre « Calage du son » par-dessus la vidéo en cours, ou par-dessus la vidéo de test
    s'il n'y a rien à l'écran. OK garde le réglage pour tout, Retour remet l'ancien."""
    from . import windows
    monitor = kodi.monitor()
    if test is None:
        test = not xbmc.getCondVisibility('Player.HasVideo')
    if test and not _start_test(monitor):
        kodi.notify(T(33157), ms=4000)
        return None
    before = offset_ms()
    trying(before)
    try:
        dialog = windows.AudioSyncDialog.create(value=before)
        dialog.doModal()
        value, keep = dialog.value, dialog.result == 'keep'
        del dialog
        if keep:
            save(value)
            kodi.notify(T(33156) % describe(value), ms=3500)
            kodi.log('Calage du son gardé : %+d ms' % clamp(value))
        else:
            set_live(before)
    finally:
        kodi.HOME.clearProperty(TRYING)
    if test:
        player_id = video_player_id()
        if player_id is not None:
            kodi.jsonrpc('Player.SetRepeat', {'playerid': player_id, 'repeat': 'off'})
        kodi.stop_player()
    return clamp(value) if keep else None


def maintain():
    """Entretien du service : réglages de sortie posés une fois, sons de navigation suivis."""
    from . import perf
    return tune_output(light=perf.light_mode())
