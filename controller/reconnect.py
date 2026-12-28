# SPDX-License-Identifier: GPL-3.0-only
"""Gives a game its controller back when it lost it while the device slept.

The built-in controller drops out and returns around waking, sometimes more than a minute later.
A game can let go of the virtual controller then and never open it again, although presses still
reach that controller. Replugging the virtual controller makes the game look again. A game that
kept its controller is left alone, because replugging can make it pause.
"""
import os
from pathlib import Path
from time import monotonic, time

import dbus
from gi.repository import GLib
import inputplumber
import psutil

VIRTUAL = "28de"  # Valve: InputPlumber's Steam Deck controller, and the pads Steam makes from it
STEAM = ("steam", "steamwebhelper", "steamwebhelper.sh", "gameoverlayui")
SETTLE_S = 5  # without the built-in controller changing
UNPLUGGED_S = 2
TRIES = 2


def virtual_pads():
    """The device files of the controllers that games can read."""
    pads = set()
    for vendor in Path("/sys/class/input").glob("event*/device/id/vendor"):
        try:
            if vendor.read_text().strip() == VIRTUAL:
                pads.add("/dev/input/" + vendor.parts[4])
        except OSError:  # it has just gone
            pass
    for uevent in Path("/sys/class/hidraw").glob("*/device/uevent"):
        try:
            if f":0000{VIRTUAL.upper()}:" in uevent.read_text():
                pads.add("/dev/" + uevent.parts[4])
        except OSError:
            pass
    return pads


def open_files(pid):
    try:
        files = list(Path(f"/proc/{pid}/fd").iterdir())
    except OSError:  # it has ended, or does not let others look
        return
    for file in files:
        try:
            yield os.readlink(file)
        except OSError:
            pass


def in_use(pads):
    """Whether a program of the user other than Steam has one of the controllers open."""
    for process in psutil.process_iter(["name", "uids"]):
        name, uids = process.info["name"], process.info["uids"]
        if uids and uids.real == os.getuid() and name.lower() not in STEAM and any(file in pads for file in open_files(process.pid)):
            return True
    return False


def is_older_game(pid, since):
    """Whether the window is a game from before that time. A newer one has found the new controller by itself."""
    try:
        process = psutil.Process(pid)
        return process.name().lower() not in STEAM and process.create_time() <= since
    except (psutil.Error, ValueError):
        return False


class Reconnect:
    def __init__(self, bus, plug):
        """plug(False) takes the virtual controller away, and plug(True) gives it back."""
        self.plug = plug
        self.changed = None  # when the controller last did, or None if there is nothing to look at
        self.since = 0
        self.tries = 0
        self.unplugged = None
        bus.add_signal_receiver(self.sleep, "PrepareForSleep", "org.freedesktop.login1.Manager",
                                bus_name="org.freedesktop.login1")
        bus.add_signal_receiver(self.device_added, "InterfacesAdded", inputplumber.OBJECT_MANAGER,
                                bus_name=inputplumber.SERVICE)

    def sleep(self, starting):
        if not starting:
            self.expect()

    def device_added(self, path, _interfaces):
        # The virtual controllers are announced here too, and replugging must not start another round
        kind, _, name = str(path).rpartition("/")
        folder = {"event": "/dev/input/", "hidraw": "/dev/"}.get(name.rstrip("0123456789"))
        if kind.endswith("/devices/source") and folder and folder + name not in virtual_pads():
            self.expect()

    def expect(self):
        self.changed, self.since, self.tries = monotonic(), time(), 0

    def check(self, window):
        """Call this regularly while a game may be in front."""
        if self.changed is None or self.unplugged or not window or monotonic() - self.changed < SETTLE_S:
            return
        if not is_older_game(window.pid, self.since):
            return
        pads = virtual_pads()
        if not pads:
            return
        if in_use(pads):
            print("The game has its controller back." if self.tries else "The game kept its controller.")
            self.changed = None
        elif self.tries >= TRIES:
            print("The game did not open the controller again.")
            self.changed = None
        else:
            self.tries += 1
            print("The game lost its controller, reconnecting it.")
            self.unplugged = GLib.timeout_add_seconds(UNPLUGGED_S, self.plug_in)
            self.plug(False)

    def plug_in(self):
        """Returns whether to try again, as GLib's timers expect."""
        try:
            self.plug(True)
        except dbus.DBusException as error:
            print(f"Could not reconnect the controller, retrying: {error}")
            return GLib.SOURCE_CONTINUE
        self.unplugged = None
        self.changed = monotonic()  # the game needs a moment before the next look
        return GLib.SOURCE_REMOVE

    def close(self):
        if self.unplugged:
            GLib.source_remove(self.unplugged)
            self.plug_in()
