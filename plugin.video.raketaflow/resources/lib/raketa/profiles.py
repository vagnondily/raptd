# -*- coding: utf-8 -*-
"""Profils « Qui regarde ? » et profil Enfants.

Chaque profil a sa propre reprise (« Continuer à regarder »), ses listes, sa file « À suivre »
et son historique de recherche. Le premier profil garde les fichiers d'origine.
Un profil Enfants ne montre que des films, séries et animés pour enfants (genres TMDB
Familial / Enfants, films classés tous publics), sans TV, replay, sites vStream ni réglages.
Un code à 4 chiffres peut protéger un profil : on ne peut pas y entrer depuis le profil Enfants
sans le connaître.
"""
import json
import os
import re
import shutil
import time
import unicodedata

MAIN = 'main'
MAX_PROFILES = 5
COLORS = ('FF2EC4B6', 'FFE63946', 'FFF4A261', 'FF8E7DFF', 'FF3A86FF', 'FFFFBE0B')

# Genres TMDB (noms français et anglais, sans accents) : enfants, et ceux à écarter.
KID_GENRES = {'familial', 'family', 'enfants', 'kids'}
ADULT_GENRES = {'horreur', 'horror', 'crime', 'thriller', 'guerre', 'war', 'war politics',
                'guerre politique', 'mystere', 'mystery', 'drame', 'drama', 'soap', 'feuilleton', 'reality',
                'realite', 'telerealite', 'news', 'actualites', 'talk'}
KID_SAFE_KINDS = ('movie', 'show', 'season', 'episode')


def _fold(text):
    text = unicodedata.normalize('NFKD', text or '').encode('ascii', 'ignore').decode('ascii').lower()
    return re.sub(r'\s+', ' ', re.sub(r'[^a-z0-9]+', ' ', text)).strip()


def _genres(entry):
    genres = entry.get('genre') or []
    if isinstance(genres, str):
        genres = re.split(r'\s*[/,|]\s*', genres)
    return set(_fold(g) for g in genres if g)


def kid_friendly(entry):
    """Titre montrable à un enfant : genre Familial ou Enfants, sans genre « adulte ».

    Animation ne suffit pas : « South Park » et « Big Mouth » en sont aussi.
    Sans genre connu, le titre est écarté (mieux vaut trop prudent)."""
    genres = _genres(entry)
    return entry.get('kind') in KID_SAFE_KINDS and bool(genres & KID_GENRES) and not genres & ADULT_GENRES


def kid_filter(entries, rated=False):
    """rated : films d'une recherche TMDB déjà limitée aux tous publics ; un dessin animé y passe donc sans
    autre genre. Jamais une série : TMDB n'a pas d'âge pour elles."""
    def rated_cartoon(entry):
        genres = _genres(entry)
        return entry.get('kind') == 'movie' and 'animation' in genres and not genres & ADULT_GENRES
    return [e for e in entries if kid_friendly(e) or (rated and rated_cartoon(e))]


def initial(name):
    name = (name or '?').strip()
    return name[:1].upper() if name else '?'


class Profiles(object):
    """profiles.json : [{'id', 'name', 'color', 'kids', 'pin'}]. Le profil principal existe toujours."""

    def __init__(self, path, default_name='Moi'):
        self.path = path
        self.default_name = default_name

    def all(self):
        try:
            with open(self.path, 'r', encoding='utf-8') as handle:
                items = json.load(handle)
        except (IOError, OSError, ValueError):
            items = []
        items = [p for p in items if isinstance(p, dict) and p.get('id')]
        if not any(p['id'] == MAIN for p in items):
            items.insert(0, {'id': MAIN, 'name': self.default_name, 'color': 0, 'kids': False, 'pin': ''})
        return items

    def _save(self, items):
        from .store import temp_name
        tmp = temp_name(self.path)
        with open(tmp, 'w', encoding='utf-8') as handle:
            json.dump(items, handle)
        os.replace(tmp, self.path) if hasattr(os, 'replace') else os.rename(tmp, self.path)

    def get(self, pid):
        return next((p for p in self.all() if p['id'] == pid), None)

    def add(self, name, kids=False):
        items = self.all()
        if len(items) >= MAX_PROFILES:
            return None
        used = set(p.get('color', 0) for p in items)
        color = next((i for i in range(len(COLORS)) if i not in used), len(items) % len(COLORS))
        pid = 'p%d' % int(time.time() * 1000 % 10 ** 10)
        while any(p['id'] == pid for p in items):
            pid += 'x'
        profile = {'id': pid, 'name': (name or '').strip()[:20] or self.default_name, 'color': color,
                   'kids': bool(kids), 'pin': ''}
        items.append(profile)
        self._save(items)
        return profile

    def update(self, pid, **fields):
        items = self.all()
        for profile in items:
            if profile['id'] == pid:
                profile.update(fields)
        self._save(items)

    def remove(self, pid):
        if pid == MAIN:
            return False
        items = self.all()
        kept = [p for p in items if p['id'] != pid]
        if len(kept) == len(items):
            return False
        self._save(kept)
        return True


# --- Côté Kodi -----------------------------------------------------------------------------------

def store():
    from . import kodi
    return Profiles(kodi.profile_path('profiles.json'), kodi.T(33100))


def active_id():
    from . import kodi
    pid = kodi.HOME.getProperty('raketa.profile.id') or kodi.setting('profile_id', '') or MAIN
    return pid


def active():
    profiles = store()
    return profiles.get(active_id()) or profiles.get(MAIN)


def is_kids():
    from . import kodi
    flag = kodi.HOME.getProperty('raketa.kids')
    if flag:
        return flag == '1'
    profile = active()
    return bool(profile and profile.get('kids'))


def publish():
    """Propriétés lues par le skin : nom, couleur, initiale, mode Enfants."""
    from . import kodi
    profiles = store().all()
    profile = active()
    home = kodi.HOME
    home.setProperty('raketa.profile.id', profile['id'])
    home.setProperty('raketa.profile.name', profile['name'])
    home.setProperty('raketa.profile.initial', initial(profile['name']))
    home.setProperty('raketa.profile.color', COLORS[profile.get('color', 0) % len(COLORS)])
    home.setProperty('raketa.profile.label', profile['name'] if len(profiles) > 1 else kodi.T(33101))
    home.setProperty('raketa.kids', '1' if profile.get('kids') else '')
    try:
        from . import downloads
        downloads.publish()
    except Exception as error:
        kodi.log('Profil : téléchargements %s' % error)
    try:
        publish_ask()
    except Exception as error:
        kodi.log('Profil : question au démarrage %s' % error)


ASK_SKIN = 'raketa_profile_ask'         # réglage du skin : « Qui regarde ? » s'ouvre au démarrage
DONE = 'raketa.profile.done'            # démarrage : le profil est choisi (ou pas de question)


def asks_at_startup():
    from . import kodi
    return len(store().all()) > 1 and kodi.setting_bool('profile_ask', True)


def publish_ask():
    """Le skin sait, avant même que le service démarre, que « Qui regarde ? » va s'ouvrir :
    l'écran d'ouverture attend ce choix au lieu de montrer l'accueil. Sur une Mi Box 2, le service
    démarre parfois après 10 s : l'accueil s'ouvrait, on cliquait sur un film, et la question
    arrivait par-dessus (Kodi pouvait se bloquer)."""
    import xbmc
    ask = asks_at_startup()
    if ask != bool(xbmc.getCondVisibility('Skin.HasSetting(%s)' % ASK_SKIN)):
        xbmc.executebuiltin(('Skin.SetBool(%s)' if ask else 'Skin.Reset(%s)') % ASK_SKIN)


def _publish_ask_safely():
    """Le skin doit savoir tout de suite qu'un profil a été ajouté ou supprimé (audit 2.20.1) :
    sinon l'accueil s'ouvrait avant « Qui regarde ? » au démarrage suivant d'une Mi Box 2."""
    try:
        publish_ask()
    except Exception as error:
        from . import kodi
        kodi.log('Profils, question au démarrage : %s' % error)


def _ask_pin(profile):
    import xbmcgui
    from .kodi import T
    if not profile.get('pin'):
        return True
    for _ in range(3):
        code = xbmcgui.Dialog().numeric(0, T(33102) % profile['name'], bHiddenInput=True)
        if not code:
            return False
        if code == profile['pin']:
            return True
        xbmcgui.Dialog().notification(profile['name'], T(33103), time=2000, sound=False)
    return False


def switch(pid, startup=False, checked=False):
    """Passe au profil pid (code demandé s'il en a un), puis recharge l'accueil. checked : le code
    vient d'être donné."""
    import xbmc
    from . import kodi
    profile = store().get(pid)
    if not profile:
        return False
    if (pid != active_id() or startup) and not checked:
        if not _ask_pin(profile) and not (startup and pid == active_id() and not profile.get('pin')):
            return False
    if pid != active_id():
        from . import player
        if player.background_search():
            player.stop_background_search()       # le film cherché pour l'autre personne partait dans ce profil
    kodi.set_setting('profile_id', pid)
    kodi.HOME.setProperty('raketa.profile.id', pid)
    publish()
    kodi.log('Profil actif : %s%s' % (profile['name'], ' (enfants)' if profile.get('kids') else ''))
    refresh_rows()
    if startup and xbmc.getCondVisibility('Window.IsActive(startup)'):
        # Au démarrage, l'accueil s'ouvre une fois ses rangées préparées pour ce profil
        # (écran d'ouverture) : rien à recharger ici.
        return True
    # L'accueil reprend ses rangées (celles du profil Enfants si besoin) : le skin a un bouton
    # caché (9099) dont le focus fait la même chose qu'« Accueil » dans le menu.
    xbmc.executebuiltin('ActivateWindow(Home)')
    reload_home()
    return True


NO_DIALOG = 9999


def reload_home(tries=30):
    """Recharge les rangées de l'accueil pour le profil actif.

    Le bouton caché 9099 de l'accueil refait « Accueil » (rangées Enfants ou non). Kodi ignore le
    changement de focus tant qu'une fenêtre est encore devant (« Qui regarde ? » qui se ferme, code) :
    on attend qu'elle soit partie, puis on vérifie que les rangées ont bien été reposées."""
    import xbmc
    import xbmcgui
    from . import kodi
    monitor = kodi.monitor()
    before = kodi.HOME.getProperty('raketa.r1.path')
    kodi.HOME.clearProperty('raketa.r1.path')      # reposée par l'accueil : preuve que c'est fait
    for _ in range(tries):
        if monitor.abortRequested():
            return False
        if xbmcgui.getCurrentWindowId() == 10000 and xbmcgui.getCurrentWindowDialogId() == NO_DIALOG \
                and not xbmc.getCondVisibility('Window.IsActive(DialogBusy.xml)'):
            xbmc.executebuiltin('SetFocus(9099)')
            for _ in range(5):
                monitor.waitForAbort(0.1)
                if kodi.HOME.getProperty('raketa.r1.path'):
                    return True
        else:
            monitor.waitForAbort(0.2)
    if not kodi.HOME.getProperty('raketa.r1.path'):
        kodi.HOME.setProperty('raketa.r1.path', before)
    kodi.log('Profil : accueil non rechargé (une fenêtre reste ouverte)', xbmc.LOGWARNING)
    return False


def refresh_rows():
    """Rangées personnelles du nouveau profil : Continuer, À suivre, listes, Parce que…"""
    import threading
    from . import kodi, lists, player
    try:
        player.bump_continue_row()
        lists.publish()
    except Exception as error:
        kodi.log('Profil : rangées %s' % error)

    def later():
        try:
            from . import discover, recommend, taste
            recommend.publish_because()
            discover.publish_saga(recommend.because_source())
            taste.publish()
        except Exception as error:
            kodi.log('Profil : rangées %s' % error)
    threading.Thread(target=later).start()


PICKING = 'raketa.profile.picking'      # « Qui regarde ? » ouvert : l'accueil attend le choix


def choose(startup=False):
    """Fenêtre « Qui regarde ? »."""
    from . import kodi
    if startup:
        kodi.HOME.setProperty(PICKING, '1')
    try:
        _choose(startup)
    finally:
        kodi.HOME.clearProperty(PICKING)
        _publish_ask_safely()


def _owner_ok():
    """Au démarrage, personne n'est encore identifié : ajouter ou modifier un profil demande le
    code du profil principal (sinon un enfant créerait un profil adulte sans code)."""
    return _ask_pin(store().get(MAIN) or {})


def _choose(startup=False):
    from . import windows
    profiles = store().all()
    if startup and len(profiles) < 2:
        publish()
        return
    owner = not startup               # hors démarrage : le profil actif a déjà été ouvert
    while True:
        window = windows.ProfilesScreen.create(profiles=profiles, current=active_id())
        window.doModal()
        result = window.result
        del window
        if result in ('manage', 'add') and not owner:
            if not _owner_ok():
                continue
            owner = True
        if result == 'manage':
            manage(owner_ok=startup)
            profiles = store().all()
            continue
        if result == 'add':
            add(owner_ok=startup)
            profiles = store().all()
            continue
        if result and result not in ('cancel',):
            if switch(result, startup=startup):
                return
            continue                # mauvais code : la fenêtre revient
        if startup:
            # Retour au démarrage = garder le profil actif : son code est demandé s'il en a un
            # (sinon Retour ouvrirait un profil protégé sans code).
            current = active()
            if current.get('pin') and not _ask_pin(current):
                continue
            publish()
        return


def add(owner_ok=False):
    import xbmcgui
    from . import kodi
    from .kodi import T
    profiles = store()
    if len(profiles.all()) >= MAX_PROFILES:
        kodi.notify(T(33104) % MAX_PROFILES, ms=3000)
        return None
    if active().get('kids') and not owner_ok and not _ask_pin(profiles.get(MAIN) or {}):
        return None                 # le profil Enfants ne crée pas de profil adulte sans le code
    name = xbmcgui.Dialog().input(T(33105))
    if not name:
        return None
    kids = xbmcgui.Dialog().yesno(kodi.NAME, T(33106) % name, nolabel=T(33107), yeslabel=T(33108))
    profile = profiles.add(name, kids)
    _publish_ask_safely()           # 2 profils : « Qui regarde ? » avant l'accueil au prochain démarrage
    if profile and kids:
        main = profiles.get(MAIN)
        if main and not main.get('pin') and xbmcgui.Dialog().yesno(kodi.NAME, T(33109) % main['name']):
            _set_pin(MAIN)
    return profile


def _set_pin(pid):
    import xbmcgui
    from . import kodi
    from .kodi import T
    first = xbmcgui.Dialog().numeric(0, T(33110), bHiddenInput=True)
    if not first:
        return False
    if len(first) != 4 or not first.isdigit():
        kodi.notify(T(33111), ms=3000)
        return False
    again = xbmcgui.Dialog().numeric(0, T(33112), bHiddenInput=True)
    if again != first:
        kodi.notify(T(33113), ms=3000)
        return False
    store().update(pid, pin=first)
    kodi.notify(T(33114), ms=2500)
    return True


def manage(owner_ok=False):
    """Gérer les profils : ajouter, renommer, Enfants oui/non, code, couleur, supprimer."""
    before = active()
    before = (before.get('id'), bool(before.get('kids')))
    _manage(owner_ok)
    after = active()
    if after.get('id') == before[0] and bool(after.get('kids')) != before[1]:
        _reload_for_kids()


def _reload_for_kids():
    """Profil actif passé en Enfants (ou l'inverse) : l'accueil gardait les rangées d'avant, alors que
    le menu avait déjà changé."""
    import threading
    import xbmc
    from . import kodi
    refresh_rows()
    if xbmc.getCondVisibility('Window.IsActive(startup)'):
        return                      # démarrage : l'accueil n'est pas encore ouvert
    # À part : « Qui regarde ? » ou les réglages sont encore devant, l'accueil attend leur fermeture.
    kodi.monitor()
    threading.Thread(target=reload_home, args=(300,)).start()


def _manage(owner_ok):
    import xbmcgui
    from . import kodi
    from .kodi import T
    while True:
        profiles = store().all()
        labels = ['%s%s%s' % (p['name'], '  ·  ' + T(33115) if p.get('kids') else '',
                               '  ·  ' + T(33116) if p.get('pin') else '') for p in profiles]
        if len(profiles) < MAX_PROFILES:
            labels.append('+ ' + T(33117))
        picked = xbmcgui.Dialog().select(T(33118), labels)
        if picked < 0:
            return
        if picked >= len(profiles):
            add(owner_ok=owner_ok)
            continue
        profile = profiles[picked]
        if active().get('kids') and not owner_ok:
            if not _ask_pin(store().get(MAIN) or {}):
                return              # depuis le profil Enfants : code du profil principal demandé
            owner_ok = True
        # Un profil protégé ne se modifie (ni ne se supprime) qu'avec son code.
        unlocked = not profile.get('pin') or profile['id'] == active_id()
        if not unlocked:
            if not _ask_pin(profile):
                continue
            unlocked = True
        actions = [('rename', T(33119)), ('kids', T(33120) if not profile.get('kids') else T(33121)),
                   ('pin', T(33122) if not profile.get('pin') else T(33123)), ('color', T(33124))]
        if profile['id'] != MAIN:
            actions.append(('delete', T(33125)))
        choice = xbmcgui.Dialog().select(profile['name'], [label for _, label in actions])
        if choice < 0:
            continue
        action = actions[choice][0]
        if action == 'rename':
            name = xbmcgui.Dialog().input(T(33105), profile['name'])
            if name:
                store().update(profile['id'], name=name.strip()[:20])
        elif action == 'kids':
            store().update(profile['id'], kids=not profile.get('kids'))
        elif action == 'pin':
            if profile.get('pin'):
                if (unlocked and profile['id'] != active_id()) or _ask_pin(profile):
                    store().update(profile['id'], pin='')
                    kodi.notify(T(33126), ms=2500)
            else:
                _set_pin(profile['id'])
        elif action == 'color':
            store().update(profile['id'], color=(profile.get('color', 0) + 1) % len(COLORS))
        elif action == 'delete':
            current = active_id() == profile['id']
            # Supprimer le profil actif ramène au profil principal : son code d'abord (sinon la
            # suppression ouvrirait le profil principal sans code).
            main_ok = not current or _ask_pin(store().get(MAIN) or {})
            if main_ok and xbmcgui.Dialog().yesno(kodi.NAME, T(33127) % profile['name']):
                if store().remove(profile['id']):
                    folder = os.path.dirname(kodi.profile_path('profiles', profile['id'], 'x'))
                    shutil.rmtree(folder, ignore_errors=True)
                    _publish_ask_safely()   # un seul profil : plus de question au démarrage
                    if current:
                        switch(MAIN, checked=True)
                        continue
        if profile['id'] == active_id():
            publish()
