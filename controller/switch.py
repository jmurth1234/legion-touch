#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Gives the Legion Go controller to the game in front, and makes it a mouse otherwise."""
from signal import SIGINT, SIGTERM

import dbus
from dbus.mainloop.glib import DBusGMainLoop
from focus import Focus
from gi.repository import GLib, GLibUnix
import inputplumber
from pin import Pin
from reconnect import Reconnect
from steam_context import SteamContext
import yaml

SETTLE_MS = 85  # one action, such as closing a game, brings several changes at once
STARTING_MS = 300  # between looks until KWin reports windows
CHECK_MS = 2000  # and after that


class Switcher:
    def __init__(self):
        self.bus = dbus.SystemBus()
        self.steam = SteamContext()
        self.profiles = inputplumber.Profiles(self.bus)
        self.pin = Pin()
        self.reconnect = Reconnect(self.bus, self.profiles.plug)
        self.pending = None
        self.mode = None  # that was loaded, or None to load it again
        self.error = None
        self.focus = Focus(self.schedule)
        self.bus.add_signal_receiver(self.device_added, "InterfacesAdded", inputplumber.OBJECT_MANAGER,
                                     bus_name=inputplumber.SERVICE, path=inputplumber.ROOT)
        self.bus.add_signal_receiver(self.properties_changed, "PropertiesChanged", dbus.PROPERTIES_IFACE,
                                     bus_name=inputplumber.SERVICE, arg0=inputplumber.COMPOSITE)

    def schedule(self, *_):
        if not self.pending:
            self.pending = GLib.timeout_add(SETTLE_MS, self.dispatch)

    def dispatch(self):
        self.pending = None
        self.update()
        return GLib.SOURCE_REMOVE

    def check(self):
        """Nothing signals that Steam has started or stopped, or that a launcher's window now has a game in it.

        Nor that steamos-manager has started again, which takes the touchpad away. So this loads the profile
        each time, which does nothing if all is as it should be.
        """
        self.mode = None
        try:
            self.update()
        finally:  # an unexpected error must not end the checks
            GLib.timeout_add(STARTING_MS if self.focus.window is None else CHECK_MS, self.check)
        return GLib.SOURCE_REMOVE

    def update(self):
        try:
            mode, app = self.focus.resolve(self.steam)
            self.pin.sync(self.steam, app)
            if mode != self.mode:
                self.mode = None  # until all of it has worked
                self.profiles.load(mode)
                self.mode = mode
            if mode == "gamepad":
                self.reconnect.check(self.focus.window)
            self.error = None
        except (OSError, yaml.YAMLError, dbus.DBusException) as error:
            if str(error) != self.error:  # it is tried again at each check
                self.error = str(error)
                print(f"Could not update the controller profile: {error}")

    def device_added(self, _path, interfaces):
        if inputplumber.COMPOSITE in interfaces:
            self.mode = None
            self.schedule()

    def properties_changed(self, _interface, changed, invalidated):
        # The parts of the controller appear one after the other, and each brings more controls
        if "SourceDevicePaths" in {*changed, *invalidated}:
            self.mode = None

    def close(self):
        """The gamepad comes back first, as Steam can take seconds to answer. No step keeps the next from running."""
        try:
            if self.bus.name_has_owner(inputplumber.SERVICE):
                self.reconnect.close()
                self.profiles.load("gamepad")
        finally:
            try:
                self.focus.close()
            finally:
                self.pin.close()


def main():
    DBusGMainLoop(set_as_default=True)
    loop = GLib.MainLoop()
    switcher = Switcher()
    for signal in (SIGTERM, SIGINT):
        GLibUnix.signal_add(GLib.PRIORITY_DEFAULT, signal, loop.quit)
    try:
        switcher.check()
        loop.run()
    finally:
        switcher.close()


if __name__ == "__main__":
    main()
