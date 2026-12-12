# -*- coding: utf-8 -*-
import xbmc
import xbmcgui


def main():
    dialog = xbmcgui.Dialog()
    if dialog.yesno(
        "VStream Flow est installé",
        "Le skin est installé. VStream et IPTV se configurent séparément dans Réglages faciles.\n\n"
        "Pour VStream, ajoute la source https://kodi-vstream.github.io/repo/ puis installe son dépôt Kodi. DNSPython est facultatif.",
        yeslabel="Ouvrir les réglages",
        nolabel="Plus tard",
    ):
        xbmc.executebuiltin("ActivateWindow(InterfaceSettings)")


main()
