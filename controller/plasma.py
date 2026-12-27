#!/usr/bin/env python3
"""Give the Legion Go controller to the game in front, and use it as a mouse otherwise.

Reports the window in front to switch.py, which does the actual switching.
"""
from pathlib import Path
import sys

import dbus
import dbus.service
from gi.repository import GioUnix

HERE = Path(__file__).resolve().parent
import focus
import switch

KWIN = "org.kde.KWin"
SCRIPT = "legion-controller-window"


def is_game(desktop):
    try:
        info = GioUnix.DesktopAppInfo.new(desktop.removesuffix(".desktop") + ".desktop") if desktop else None
    except TypeError:  # no such app
        return False
    return bool(info) and "Game" in (info.get_categories() or "").split(";")


class PlasmaFocus(focus.Focus):
    def __init__(self, changed):
        self.bus = dbus.SessionBus()
        self.changed = changed
        self.window = self.x = self.cached = None
        self.locked = self.overview = False
        self.next_x = self.until = 0
        self.games = focus.GameLog()
        self.owner = ""
        dbus.service.Object.__init__(self, self.bus, "/local/Legion/Controller")
        self.name = dbus.service.BusName(focus.SERVICE, bus=self.bus, do_not_queue=True)
        self.bus.add_signal_receiver(self.lock, "ActiveChanged", "org.freedesktop.ScreenSaver", path="/ScreenSaver")
        try:
            self.locked = bool(self.bus.get_object("org.freedesktop.ScreenSaver", "/ScreenSaver", introspect=False)
                               .GetActive(dbus_interface="org.freedesktop.ScreenSaver", timeout=2))
        except dbus.DBusException:
            pass
        self.bus.watch_name_owner(KWIN, self.kwin_changed)

    def kwin_changed(self, owner):
        """Loads the script that reports windows whenever KWin starts, and when this does."""
        self.owner = str(owner)
        self.window = None
        if owner:
            try:
                kwin = dbus.Interface(self.bus.get_object(KWIN, "/Scripting", introspect=False), "org.kde.kwin.Scripting")
                kwin.unloadScript(SCRIPT)
                number = kwin.loadScript(str(HERE / "report-window.js"), SCRIPT)
                self.bus.get_object(KWIN, f"/Scripting/Script{number}", introspect=False).run(
                    dbus_interface="org.kde.kwin.Script")
            except dbus.DBusException as error:
                print(f"Could not load the window script: {error}")
        self.changed()

    @dbus.service.method(focus.SERVICE, in_signature="issb", out_signature="", sender_keyword="sender")
    def Focus(self, pid, wm, desktop, game, sender=None):
        if sender != self.owner:
            raise dbus.exceptions.DBusException("Only KWin may report focus")
        if self.window is None:
            print("KWin reports windows.")
        self.window = (int(pid), str(wm), str(desktop), is_game(str(desktop)))
        self.changed()


if __name__ == "__main__":
    switch.main(PlasmaFocus, manual_switch=False)
