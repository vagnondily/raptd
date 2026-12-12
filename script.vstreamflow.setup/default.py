# -*- coding: utf-8 -*-
import xbmc
import xbmcgui


def main():
    dialog = xbmcgui.Dialog()
    if dialog.yesno(
        "VStream Flow est prêt",
        "Le skin et les composants de base sont installés.\n\n"
        "Ouvrir les réglages d’interface pour activer VStream Flow ?",
        yeslabel="Ouvrir les réglages",
        nolabel="Plus tard",
    ):
        xbmc.executebuiltin("ActivateWindow(InterfaceSettings)")


main()
