"""GNOME focus bridge and compatibility for the session before first login."""
import os
from pathlib import Path
import re
from time import monotonic

import dbus
import dbus.service
import psutil

SERVICE = "local.Legion.Controller"
SHELL = "org.gnome.Shell"
LOG = Path.home() / ".steam/steam/logs/gameprocess_log.txt"
TRACK = re.compile(rb'AppID (-?\d+) (adding|no longer tracking) PID (\d+)')
REMOVE = re.compile(rb'Remove (-?\d+) from running list')
CLASS = re.compile(r'steam_app_(-?\d+)(?:\.desktop)?', re.I)


def appid(value):
    try:
        value = int(value)
        if value > 0xffffffff:
            value >>= 32
        if -0x80000000 <= value <= 0xffffffff:
            return value & 0xffffffff
    except (ValueError, TypeError):
        pass
    return 0


class GameLog:
    def __init__(self):
        self.version = None
        self.pids = {}

    def lookup(self, pid):
        try:
            st = LOG.stat()
            version = (st.st_ino, st.st_mtime_ns, st.st_size)
            if self.version != version:
                pids = {}
                with LOG.open('rb') as f:
                    f.seek(max(0, st.st_size - 2_000_000))
                    for line in f:
                        if m := TRACK.search(line):
                            key = int(m[3])
                            if m[2] == b'adding':
                                pids[key] = appid(m[1])
                            else:
                                pids.pop(key, None)
                        elif m := REMOVE.search(line):
                            gone = appid(m[1])
                            pids = {p: a for p, a in pids.items() if a != gone}
                self.version, self.pids = version, pids
            if pid in self.pids and psutil.Process(pid).create_time() <= st.st_mtime + 2:
                return self.pids[pid]
        except (OSError, psutil.Error):
            pass
        return 0


def classify(focus, games):
    """Return (give controller to game/Steam, Steam app ID or zero)."""
    pid, wm, desktop, game = focus
    if not pid and not wm and not desktop:
        return False, 0
    for label in (wm, desktop):
        if m := CLASS.fullmatch(label):
            return True, appid(m[1])
    try:
        proc = psutil.Process(pid) if pid > 0 else None
        for depth in range(10):
            if not proc or proc.pid <= 1 or proc.uids().real != os.getuid():
                break
            name = proc.name().lower()
            if name in ('steam', 'steamwebhelper', 'steamwebhelper.sh'):
                if depth == 0:
                    return True, 0
                break
            if aid := games.lookup(proc.pid):
                return True, aid
            try:
                env = proc.environ()
                for key in ('SteamAppId', 'SteamGameId', 'STEAM_COMPAT_APP_ID'):
                    if aid := appid(env.get(key)):
                        return True, aid
            except (psutil.AccessDenied, OSError):
                pass
            if name in ('gamescope', 'umu-run'):
                game = True
            proc = proc.parent()
    except (psutil.Error, OSError):
        pass
    return bool(game or wm.lower() in ('steam', 'steamwebhelper', 'gamescope')
                or desktop.lower() in ('steam.desktop', 'com.valvesoftware.steam.desktop')), 0


class Focus(dbus.service.Object):
    def __init__(self, changed):
        self.bus = dbus.SessionBus()
        self.changed = changed
        self.window = None
        self.locked = self.overview = False
        self.x = None
        self.next_x = 0
        self.games = GameLog()
        self.cached = None
        self.until = 0
        self.owner = str(self.bus.get_name_owner(SHELL)) if self.bus.name_has_owner(SHELL) else ''
        super().__init__(self.bus, '/local/Legion/Controller')
        self.bus.add_signal_receiver(self.shell_changed, 'NameOwnerChanged',
            'org.freedesktop.DBus', bus_name='org.freedesktop.DBus', arg0=SHELL)
        self.bus.add_signal_receiver(self.lock, 'ActiveChanged', 'org.gnome.ScreenSaver',
                                     bus_name='org.gnome.ScreenSaver')
        self.bus.add_signal_receiver(self.properties, 'PropertiesChanged',
            'org.freedesktop.DBus.Properties', bus_name=SHELL, arg0=SHELL)
        try:
            self.locked = bool(self.bus.get_object('org.gnome.ScreenSaver', '/org/gnome/ScreenSaver',
                introspect=False).GetActive(dbus_interface='org.gnome.ScreenSaver', timeout=1))
            self.overview = bool(self.bus.get_object(SHELL, '/org/gnome/Shell', introspect=False).Get(
                SHELL, 'OverviewActive', dbus_interface='org.freedesktop.DBus.Properties', timeout=1))
        except dbus.DBusException:
            pass
        self.name = dbus.service.BusName(SERVICE, bus=self.bus, do_not_queue=True)

    def shell_changed(self, name, old, new):
        self.owner = str(new)
        self.window = None
        self.changed()

    def lock(self, active):
        self.locked = bool(active)
        self.changed()

    def properties(self, iface, values, invalidated):
        if 'OverviewActive' in values:
            self.overview = bool(values['OverviewActive'])
            self.changed()

    @dbus.service.method(SERVICE, in_signature='issb', out_signature='', sender_keyword='sender')
    def Focus(self, pid, wm, desktop, game, sender=None):
        if sender != self.owner:
            raise dbus.exceptions.DBusException('Only GNOME Shell may report focus')
        if self.window is None and pid >= 0:
            print('GNOME focus bridge connected.')
        self.window = (int(pid), str(wm), str(desktop), bool(game)) if pid >= 0 else None
        self.changed()

    @dbus.service.method(SERVICE, in_signature='', out_signature='b')
    def HasFocusBridge(self):
        """Report transport health without revealing the focused application."""
        return bool(self.owner) and self.window is not None

    def xwindow(self):
        if not os.environ.get('DISPLAY') or monotonic() < self.next_x:
            return None
        try:
            from Xlib.display import Display
            if self.x is None:
                self.x = Display()
                self.active, self.pid = [self.x.intern_atom(a) for a in ('_NET_ACTIVE_WINDOW', '_NET_WM_PID')]
            win = self.x.screen().root.get_full_property(self.active, 0)
            if win and win.value[0]:
                w = self.x.create_resource_object('window', win.value[0])
                pid = w.get_full_property(self.pid, 0)
                wm = (w.get_wm_class() or ('', ''))[-1]
                if wm or pid:
                    return int(pid.value[0]) if pid else 0, wm, '', False
        except Exception:
            self.x = None
            self.next_x = monotonic() + 3
        return None

    def resolve(self, steam):
        mode = steam.mode()
        desktop = 'steam-desktop' if steam.pid else 'desktop'
        if self.locked or (self.window is None and self.overview):
            return desktop, 0
        window = self.window if self.window is not None else self.xwindow()
        if window is None:
            # The old log-based behaviour remains available before Shell loads the extension.
            return mode, 0
        if window != self.cached or monotonic() >= self.until:
            self.result = classify(window, self.games)
            self.cached = window
            self.until = monotonic() + 2
        pad, aid = self.result
        return ('gamepad' if pad else desktop), (aid if steam.pid else 0)
