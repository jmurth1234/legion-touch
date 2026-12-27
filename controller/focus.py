# SPDX-License-Identifier: GPL-3.0-only
"""Finds out which window is in front, and whether the controller belongs to it."""
from datetime import datetime
import os
from pathlib import Path
import re
from time import monotonic
from typing import NamedTuple

import dbus
import dbus.service
from gi.repository import GioUnix, GLib
import psutil

SERVICE = "local.Legion.Controller"
OBJECT = "/local/Legion/Controller"
KWIN = "org.kde.KWin"
SCRIPT = "legion-controller-window"
SAVER = "org.freedesktop.ScreenSaver"
# Steam writes the processes of each game here. It is asked first, and the environment of the process second,
# because games can clear their environment, and other programs started from a game keep it.
GAME_LOG = Path.home() / ".steam/steam/logs/gameprocess_log.txt"
LOG_TAIL = 2_000_000  # bytes to read of it, as it can grow large
STARTED_S = 2  # the log has whole seconds, so a line can seem to be older than its process
RETRY_S = 3  # after KWin refused the script
TRACK = re.compile(rb"^\[([-0-9]+ [:0-9]+)\] .*AppID (-?\d+) (adding|no longer tracking) PID (\d+)")
REMOVE = re.compile(rb"Remove (-?\d+) from running list")
STEAM_CLASS = re.compile(r"steam_app_(.+)", re.IGNORECASE)  # "steam_app_default" for games that Steam does not know
STEAM_PROCESSES = ("steam", "steamwebhelper")
GAME_LAUNCHERS = ("gamescope", "umu-run", "lutris-wrapper")  # the start of the name: gamescope is also gamescope-wl
INTERPRETER = re.compile(r"python[\d.]*|bash|sh")
# Windows programs that come with Wine. keyboard/src/games.cpp has the same list.
WINE = {"services.exe", "explorer.exe", "winedevice.exe", "plugplay.exe", "svchost.exe", "rpcss.exe",
        "tabtip.exe", "conhost.exe", "wineboot.exe", "start.exe", "steam.exe",
        "winecfg.exe", "regedit.exe", "notepad.exe", "wordpad.exe", "msiexec.exe", "control.exe", "taskmgr.exe",
        "winefile.exe", "uninstaller.exe", "iexplore.exe", "winhlp32.exe"}
# These say that they are games, but need a mouse. keyboard/src/games.cpp has the same list.
LAUNCHERS = re.compile(r"steam|lutris|heroic|faugus|goverlay|bottles|protontricks|protonplus|pupgui|"
                       r"prismlauncher|minigalaxy|cartridges|\bitch\b", re.IGNORECASE)
MOUSE_GAMES = {"BoardGame", "CardGame", "LogicGame", "StrategyGame"}
STEAM_WINDOWS = ("steam", "steamwebhelper", "com.valvesoftware.steam")
CONTROLLER_APPS = (*STEAM_WINDOWS, "gamescope")


class Window(NamedTuple):
    pid: int
    wm_class: str
    desktop: str


NO_WINDOW = Window(0, "", "")  # the desktop or a panel is in front


def appid(value):
    """The number of a Steam app from any of the forms Steam writes it in, or 0."""
    try:
        value = int(value)
    except (ValueError, TypeError):
        return 0
    if value > 0xffffffff:
        value >>= 32  # a game ID, which has the app ID in its high half
    return value & 0xffffffff if -0x80000000 <= value <= 0xffffffff else 0


class GameLog:
    """The app ID of each process that Steam says belongs to a game, and when it said so."""

    def __init__(self, path=GAME_LOG):
        self.path = path
        self.version = None
        self.pids = {}
        self.failed = False

    def lookup(self, pid):
        """The app ID, 0 if Steam said that the process no longer belongs to a game, or None if it said nothing."""
        try:
            stat = self.path.stat()
            version = (stat.st_ino, stat.st_mtime_ns, stat.st_size)
            if version != self.version:
                self.pids = self.read(stat.st_size)
                self.version = version
            self.failed = False
        except FileNotFoundError:  # no game was started yet
            return None
        except OSError as error:
            if not self.failed:
                print(f"Could not read which games Steam started: {error}")
            self.failed = True
            return None
        app, written = self.pids.get(pid, (None, 0))
        # A process that started after its line has reused the number of an old one
        return app if app is not None and psutil.Process(pid).create_time() <= written + STARTED_S else None

    def read(self, size):
        pids = {}
        with self.path.open("rb") as log:
            log.seek(max(0, size - LOG_TAIL))
            for line in log:
                if match := TRACK.search(line):
                    written = datetime.strptime(match[1].decode(), "%Y-%m-%d %H:%M:%S").timestamp()
                    pids[int(match[4])] = (appid(match[2]) if match[3] == b"adding" else 0, written)
                elif match := REMOVE.search(line):
                    gone = appid(match[1])
                    pids = {pid: (0 if app == gone else app, written) for pid, (app, written) in pids.items()}
        return pids


def environment_appid(process):
    try:
        environment = process.environ()
    except (psutil.AccessDenied, OSError):
        return 0
    found = (appid(environment.get(key)) for key in ("SteamAppId", "SteamGameId", "STEAM_COMPAT_APP_ID"))
    return next(filter(None, found), 0)


def own_ancestors(pid):
    """The process and those that started it, as long as they are the user's."""
    process = psutil.Process(pid) if pid > 1 else None
    for _ in range(10):
        if not process or process.pid <= 1 or process.uids().real != os.getuid():
            return
        yield process
        process = process.parent()


def file_name(path):
    return re.split(r"[/\\]", path)[-1].lower()


def is_launcher(process):
    """Whether this process starts games, or is a Windows program."""
    command = process.cmdline() or [""]
    program = file_name(command[0])
    if program.endswith(".exe"):
        return program not in WINE
    if INTERPRETER.fullmatch(program):  # it is the script that counts
        program = next((file_name(part) for part in command[1:] if not part.startswith("-")), program)
    return any(name.startswith(GAME_LAUNCHERS) for name in (process.name().lower(), program))


def classify_process(pid, games):
    """As classify(), from the process of the window and those that started it."""
    launched = False
    for process in own_ancestors(pid):
        name = process.name().lower()
        if name in STEAM_PROCESSES:
            # Steam's own window, or an app without an ID that was started from Steam
            return launched or process.pid == pid, 0
        app = games.lookup(process.pid)
        if app is None:
            app = environment_appid(process)
        if app:
            return True, app
        launched = launched or is_launcher(process)
    return launched, 0


def is_game(desktop):
    """Whether the app says in its .desktop file that it is a game, and is one that a gamepad suits."""
    if LAUNCHERS.search(desktop):
        return False
    try:
        info = GioUnix.DesktopAppInfo.new(desktop + ".desktop") if desktop else None
    except TypeError:  # no such app
        return False
    categories = set((info.get_categories() or "").split(";")) if info else set()
    return "Game" in categories and not categories & MOUSE_GAMES


def steam_is_running():
    """Whether the user runs Steam, also from Flatpak, which does not write its process ID where the other one does."""
    return any(process.info["name"] == "steam" and process.info["uids"] and process.info["uids"].real == os.getuid()
               for process in psutil.process_iter(["name", "uids"]))


def belongs_to_steam(window):
    """Whether the window is Steam or a game of Steam, also of Steam from Flatpak."""
    labels = (window.wm_class.lower(), window.desktop.removesuffix(".desktop").lower())
    if any(label in STEAM_WINDOWS for label in labels):
        return True
    # Heroic and Lutris give their games such a name too, without Steam
    return any(match and appid(match[1]) for match in map(STEAM_CLASS.fullmatch, labels)) and steam_is_running()


def classify(window, games):
    """Returns whether the window gets the controller, and its Steam app ID or 0."""
    if window == NO_WINDOW:
        return False, 0
    desktop = window.desktop.removesuffix(".desktop")
    labels = (window.wm_class, desktop)
    steam = [appid(match[1]) for match in map(STEAM_CLASS.fullmatch, labels) if match]
    if any(steam):
        return True, max(steam)
    try:
        wanted, app = classify_process(window.pid, games)
    except (psutil.Error, OSError):  # it has just closed
        wanted, app = False, 0
    named = any(label.lower() in CONTROLLER_APPS for label in labels)
    return wanted or bool(steam) or named or is_game(desktop), app


class Focus(dbus.service.Object):
    """Follows the window in front through a KWin script, and calls changed() when it is another one."""

    def __init__(self, changed):
        self.bus = dbus.SessionBus()
        self.changed = changed
        self.window = None  # until KWin has reported one
        self.locked = False
        self.games = GameLog()
        self.classified = self.result = None
        self.until = 0
        self.kwin = ""
        super().__init__(self.bus, OBJECT)
        self.name = dbus.service.BusName(SERVICE, bus=self.bus, do_not_queue=True)
        self.bus.add_signal_receiver(self.lock, "ActiveChanged", SAVER, path="/ScreenSaver")
        try:
            saver = self.bus.get_object(SAVER, "/ScreenSaver", introspect=False)
            self.locked = bool(saver.GetActive(dbus_interface=SAVER, timeout=2))
        except dbus.DBusException as error:
            print(f"Could not ask if the screen is locked: {error}")
        self.bus.watch_name_owner(KWIN, self.kwin_changed)

    def lock(self, active):
        self.locked = bool(active)
        self.changed()

    def scripting(self):
        return dbus.Interface(self.bus.get_object(KWIN, "/Scripting", introspect=False), "org.kde.kwin.Scripting")

    def kwin_changed(self, owner):
        """Loads the script that reports windows, now and whenever KWin starts again."""
        self.kwin = str(owner)
        self.window = None
        if owner and self.load_script(self.kwin):
            GLib.timeout_add_seconds(RETRY_S, self.load_script, self.kwin)
        self.changed()

    def load_script(self, owner):
        """Returns whether to try again, as GLib's timers expect."""
        if owner != self.kwin:  # another KWin has started, which has its own call
            return False
        try:
            scripting = self.scripting()
            scripting.unloadScript(SCRIPT)
            number = scripting.loadScript(str(Path(__file__).with_name("report-window.js")), SCRIPT)
            if number < 0:
                raise dbus.DBusException("KWin still has the old one")
            script = self.bus.get_object(KWIN, f"/Scripting/Script{number}", introspect=False)
            script.run(dbus_interface="org.kde.kwin.Script")
        except dbus.DBusException as error:
            print(f"Could not load the window script, retrying later: {error}")
            return True
        return False

    @dbus.service.method(SERVICE, in_signature="iss", out_signature="", sender_keyword="sender")
    def Focus(self, pid, wm_class, desktop, sender=None):
        if sender != self.kwin:
            raise dbus.exceptions.DBusException("Only KWin may report windows")
        self.window = Window(int(pid), str(wm_class), str(desktop))
        self.changed()

    def resolve(self, steam):
        """Returns "gamepad", "desktop" or "steam-desktop", and the Steam app ID in front or 0."""
        steam_mode = steam.mode()
        desktop = "steam-desktop" if steam.pid else "desktop"
        if self.locked:
            return desktop, 0
        if self.window is None:
            return steam_mode, 0
        # A launcher can start a game in the window it already has, so look again now and then
        if self.window != self.classified or monotonic() >= self.until:
            self.result = *classify(self.window, self.games), not steam.pid and belongs_to_steam(self.window)
            self.classified = self.window
            self.until = monotonic() + 2
        wanted, app, of_steam = self.result
        # Only Steam can read the gamepad, so without it a game gets the mouse
        return ("gamepad" if wanted and (steam.pid or of_steam) else desktop), (app if steam.pid else 0)

    def close(self):
        if self.kwin:
            try:
                self.scripting().unloadScript(SCRIPT)
            except dbus.DBusException as error:
                print(f"Could not unload the window script: {error}")
