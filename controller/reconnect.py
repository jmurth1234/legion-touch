"""Give a game its controller back when it lost it while the device slept.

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
import psutil

SERVICE = "org.shadowblip.InputPlumber"
VIRTUAL = "28de"  # Valve: InputPlumber's Steam Deck controller, and the pads Steam makes from it
SETTLE = 5  # seconds without the built-in controller changing
UNPLUGGED = 2
TRIES = 2
STEAM = ("steam", "steamwebhelper", "steamwebhelper.sh", "gameoverlayui")


def virtual_pads():
    """Device files of the controllers that games can read."""
    pads = set()
    for vendor in Path("/sys/class/input").glob("event*/device/id/vendor"):
        try:
            if vendor.read_text().strip() == VIRTUAL:
                pads.add("/dev/input/" + vendor.parts[4])
        except OSError:
            pass
    for uevent in Path("/sys/class/hidraw").glob("*/device/uevent"):
        try:
            if f":0000{VIRTUAL.upper()}:" in uevent.read_text():
                pads.add("/dev/" + uevent.parts[4])
        except OSError:
            pass
    return pads


def in_use(pads):
    """Whether anything other than Steam itself has one of the controllers open."""
    for proc in psutil.process_iter(["name", "uids"]):
        if not proc.info["uids"] or proc.info["uids"].real != os.getuid() or proc.info["name"].lower() in STEAM:
            continue
        try:
            with os.scandir(f"/proc/{proc.pid}/fd") as files:
                for file in files:
                    try:
                        if os.readlink(file.path) in pads:
                            return True
                    except OSError:
                        pass
        except OSError:
            pass
    return False


class Reconnect:
    def __init__(self, bus, replug):
        """replug(True) unplugs the virtual controller, and replug(False) plugs it back in."""
        self.replug = replug
        self.changed = self.since = None
        self.tries = 0
        self.unplugged = None
        bus.add_signal_receiver(self.sleep, "PrepareForSleep", "org.freedesktop.login1.Manager",
                                bus_name="org.freedesktop.login1")
        bus.add_signal_receiver(self.device_added, "InterfacesAdded", "org.freedesktop.DBus.ObjectManager",
                                bus_name=SERVICE)

    def sleep(self, starting):
        if not starting:
            self.expect()

    def device_added(self, path, interfaces):
        # The virtual controllers are announced here too, and replugging must not start another round
        kind, _, name = str(path).rpartition("/")
        file = {"event": "/dev/input/", "hidraw": "/dev/"}.get(name.rstrip("0123456789"))
        if kind.endswith("/devices/source") and file and file + name not in virtual_pads():
            self.expect()

    def expect(self):
        self.changed, self.since, self.tries = monotonic(), time(), 0

    def check(self, window):
        """Call regularly while a game may be in front."""
        if self.changed is None or self.unplugged or not window or monotonic() - self.changed < SETTLE:
            return
        try:
            game = psutil.Process(window[0])
            # Steam's own windows are no game, and a game started since then found the new controller
            if game.name().lower() in STEAM or game.create_time() > self.since:
                return
        except (psutil.Error, ValueError):
            return
        pads = virtual_pads()
        if not pads:
            return
        if in_use(pads):
            print("The game has its controller after the interruption."
                  if not self.tries else "The game has its controller back.")
            self.changed = None
        elif self.tries >= TRIES:
            print("The game did not open the controller again.")
            self.changed = None
        else:
            self.tries += 1
            print("The game lost its controller, reconnecting it.")
            self.replug(True)
            self.unplugged = GLib.timeout_add_seconds(UNPLUGGED, self.plug_in)

    def plug_in(self):
        self.unplugged = None
        self.replug(False)
        self.changed = monotonic()  # give the game a moment before looking again
        return GLib.SOURCE_REMOVE

    def close(self):
        if self.unplugged:
            GLib.source_remove(self.unplugged)
            self.plug_in()
