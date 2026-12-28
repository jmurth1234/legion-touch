# SPDX-License-Identifier: GPL-3.0-only
"""Tests of what the controller service decides, without KWin, Steam or InputPlumber.

    python -m unittest discover -s controller/tests
"""
from datetime import datetime
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from time import sleep
import unittest
from unittest import mock

import dbus
import psutil
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import focus
from focus import appid, classify, GameLog, NO_WINDOW, Window
import inputplumber
import pin
import reconnect
import steam_context
import switch

DESKTOP = inputplumber.DESKTOP_PROFILE.read_text()


class TemporaryFolder(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)


class AppIds(unittest.TestCase):
    def test_forms(self):
        for value, expected in (("440", 440), (440, 440), ("-2147483648", 0x80000000), (str(0x9abcdef0 << 32 | 0x02000000), 0x9abcdef0),
                                (None, 0), ("", 0), ("steam", 0), ("-99999999999", 0)):
            with self.subTest(value=value):
                self.assertEqual(appid(value), expected)


class GameLogs(TemporaryFolder):
    def log(self, *lines, late=0):
        """Writes the lines as Steam does, `late` seconds after this process started."""
        path = self.folder / "log.txt"
        written = datetime.fromtimestamp(psutil.Process().create_time() + late).strftime("%Y-%m-%d %H:%M:%S")
        with path.open("a") as log:
            log.writelines(f"[{written}] {line}\n" for line in lines)
        return GameLog(path)

    def test_process_of_a_game(self):
        me = os.getpid()
        self.assertEqual(self.log(f"AppID 440 adding PID {me} as a tracked process").lookup(me), 440)

    def test_process_that_is_gone(self):
        me = os.getpid()
        self.assertEqual(self.log(f"AppID 440 adding PID {me} as", f"AppID 440 no longer tracking PID {me}, exit").lookup(me), 0)

    def test_game_that_is_gone(self):
        me = os.getpid()
        self.assertEqual(self.log(f"AppID 440 adding PID {me} as", "Remove 440 from running list").lookup(me), 0)

    def test_reused_process_number(self):
        me = os.getpid()
        self.log(f"AppID 440 adding PID {me} as", late=-60)
        log = self.log("AppID 570 adding PID 1 as")  # a newer line about another process changes nothing
        self.assertIsNone(log.lookup(me))

    def test_new_lines(self):
        me = os.getpid()
        log = self.log("nothing yet")
        self.assertIsNone(log.lookup(me))
        self.log(f"AppID 570 adding PID {me} as")
        self.assertEqual(log.lookup(me), 570)

    def test_no_log(self):
        with mock.patch("builtins.print") as output:
            self.assertIsNone(GameLog(self.folder / "missing").lookup(os.getpid()))
        output.assert_not_called()

    def test_log_that_cannot_be_read(self):
        log = GameLog(self.folder)  # a folder is not a log
        with mock.patch("builtins.print") as output:
            self.assertEqual([log.lookup(1), log.lookup(1)], [None, None])
        output.assert_called_once()


class Windows(TemporaryFolder):
    def setUp(self):
        super().setUp()
        self.games = mock.Mock()
        self.games.lookup.return_value = None

    def classify(self, *window):
        return classify(Window(*window), self.games)

    def child(self, **environment):
        process = subprocess.Popen(["sleep", "30"], env={**os.environ, **environment})
        self.addCleanup(process.wait)
        self.addCleanup(process.kill)
        while not psutil.Process(process.pid).environ():
            sleep(0.01)  # until the kernel has filled it in
        return process.pid

    def test_desktop(self):
        self.assertEqual(classify(NO_WINDOW, self.games), (False, 0))

    def test_ordinary_app(self):
        self.assertEqual(self.classify(self.child(), "org.kde.dolphin", "org.kde.dolphin"), (False, 0))

    def test_steam_class(self):
        self.assertEqual(self.classify(0, "steam_app_440", ""), (True, 440))
        self.assertEqual(self.classify(0, "", "steam_app_440.desktop"), (True, 440))

    def test_game_that_steam_does_not_know(self):
        self.assertEqual(self.classify(0, "steam_app_default", ""), (True, 0))
        self.games.lookup.return_value = 2789567361  # but Steam's log can still say which it is
        for name in ("steam_app_default", "steam_app_0"):
            self.assertEqual(self.classify(self.child(), name, ""), (True, 2789567361))

    def script(self, name, interpreter="/usr/bin/env python3"):
        script = self.folder / name
        script.write_text(f"#!{interpreter}\nimport time\ntime.sleep(30)\n")
        script.chmod(0o755)
        process = subprocess.Popen([script])
        self.addCleanup(process.wait)
        self.addCleanup(process.kill)
        while psutil.Process(process.pid).cmdline()[-1:] != [str(script)] or psutil.Process(process.pid).name() == name:
            sleep(0.01)  # until env has started Python
        return process.pid

    def test_launchers_in_python(self):
        for name, expected in (("umu-run", True), ("lutris-wrapper", True), ("editor", False)):
            with self.subTest(name=name):
                self.assertEqual(self.classify(self.script(name), "game", ""), (expected, 0))

    def test_command_lines(self):
        for command, expected in ((["Z:\\games\\Game.exe"], True), (["C:\\windows\\explorer.exe", "/desktop"], False),
                                  (["C:\\windows\\system32\\notepad.exe", "a.txt"], False), (["winecfg.exe"], False),
                                  (["/usr/bin/python3.14", "-u", "/usr/bin/umu-run", "a.exe"], True), (["bash", "-l"], False),
                                  (["/usr/bin/shotcut", "/home/me/gamescope-demo.mlt"], False),
                                  (["lutris-wrapper: My game"], True), (["kate", "umu-run.log"], False), ([], False)):
            with self.subTest(command=command):
                process = mock.Mock()
                process.cmdline.return_value, process.name.return_value = command, "main"
                self.assertEqual(focus.is_launcher(process), expected)

    def test_steam_itself(self):
        self.assertEqual(self.classify(0, "steam", "steam"), (True, 0))
        self.assertEqual(self.classify(0, "", "com.valvesoftware.Steam"), (True, 0))
        self.assertEqual(self.classify(0, "", "steam.desktop"), (True, 0))

    def test_environment(self):
        self.assertEqual(self.classify(self.child(SteamAppId="570"), "game", ""), (True, 570))

    def test_log(self):
        self.games.lookup.return_value = 730
        self.assertEqual(self.classify(self.child(), "game", ""), (True, 730))

    def test_program_that_outlives_its_game(self):
        self.games.lookup.return_value = 0
        self.assertEqual(self.classify(self.child(SteamAppId="570"), "browser", ""), (False, 0))

    def test_game_category(self):
        with mock.patch.object(focus, "is_game", return_value=True):
            self.assertEqual(self.classify(self.child(), "supertux", "supertux"), (True, 0))

    def test_gamescope(self):
        script = self.folder / "gamescope-wl"
        script.write_text("#!/bin/sh\nsleep 30 & echo $!; wait\n")
        script.chmod(0o755)
        launcher = subprocess.Popen([script], stdout=subprocess.PIPE, text=True)
        self.addCleanup(launcher.wait)
        self.addCleanup(launcher.stdout.close)
        self.addCleanup(launcher.kill)
        game = int(launcher.stdout.readline())
        self.addCleanup(os.kill, game, 9)
        self.assertEqual(self.classify(game, "game", ""), (True, 0))

    def test_closed_process(self):
        self.assertEqual(self.classify(2**22 + 1, "gone", ""), (False, 0))


class Categories(unittest.TestCase):
    def test_is_game(self):
        for app, categories, expected in (
            ("supertux2", "Game;ArcadeGame;", True),
            ("org.libretro.RetroArch", "Game;Emulator;", True),
            ("org.kde.dolphin", "Qt;KDE;System;FileTools;FileManager;", False),
            ("org.kde.kpat", "Qt;KDE;Game;CardGame;", False),
            ("org.kde.kmines", "Qt;KDE;Game;LogicGame;", False),
            ("com.play0ad.zeroad", "Game;StrategyGame;", False),
            ("net.lutris.Lutris", "Game;", False),
            ("org.prismlauncher.PrismLauncher", "Game;ActionGame;AdventureGame;Simulation;", False),
            ("com.heroicgameslauncher.hgl", "Game;", False),
            ("io.itch.itch", "Game;", False),
            ("witchblast", "Game;ActionGame;", True),
            ("nothing", None, False),
        ):
            with self.subTest(app=app), mock.patch.object(focus.GioUnix, "DesktopAppInfo") as info:
                info.new.return_value.get_categories.return_value = categories
                self.assertEqual(focus.is_game(app), expected)

    def test_app_that_is_not_installed(self):
        self.assertFalse(focus.is_game("not-installed"))


class Resolve(unittest.TestCase):
    """What the window in front, the lock screen and Steam lead to together."""

    def setUp(self):
        self.focus = focus.Focus.__new__(focus.Focus)  # without a bus
        self.focus.window, self.focus.locked, self.focus.kwin = Window(1, "app", "app"), False, ":1.5"
        self.focus.classified, self.focus.until, self.focus.games = None, 0, None
        self.focus.changed = mock.Mock()
        self.classify = mock.patch.object(focus, "classify", return_value=(False, 0)).start()
        self.addCleanup(mock.patch.stopall)
        self.steam = mock.Mock(pid=None)
        self.steam.mode.return_value = "gamepad"

    def test_app(self):
        self.assertEqual(self.focus.resolve(self.steam), ("desktop", 0))
        self.steam.pid = 5
        self.assertEqual(self.focus.resolve(self.steam), ("steam-desktop", 0))

    def test_game(self):
        self.classify.return_value = (True, 440)
        self.assertEqual(self.focus.resolve(self.steam), ("desktop", 0))  # nothing could read the gamepad
        self.steam.pid = 5
        self.assertEqual(self.focus.resolve(self.steam), ("gamepad", 440))

    def test_steam_from_flatpak(self):
        self.classify.return_value = (True, 0)
        for wm_class, running, expected in (("steam_app_440", True, "gamepad"), ("com.valvesoftware.Steam", True, "gamepad"),
                                            ("steam_app_440", False, "desktop"),  # from Heroic, for example
                                            ("steam_app_default", True, "desktop"), ("gamescope", True, "desktop")):
            with self.subTest(wm_class=wm_class, running=running), mock.patch.object(focus, "steam_is_running", return_value=running):
                self.focus.window, self.focus.classified = Window(1, wm_class, ""), None
                self.assertEqual(self.focus.resolve(self.steam), (expected, 0))

    def test_looks_for_steam_only_if_it_must(self):
        self.classify.return_value = (True, 440)
        self.focus.window, self.steam.pid = Window(1, "steam_app_440", ""), 5
        with mock.patch.object(focus, "steam_is_running") as search:
            self.assertEqual(self.focus.resolve(self.steam), ("gamepad", 440))
        search.assert_not_called()

    def test_finds_steam_among_the_processes(self):
        def process(name, uid=None):
            return mock.Mock(info={"name": name, "uids": mock.Mock(real=os.getuid() if uid is None else uid)})
        for processes, expected in (([process("bash"), process("steam")], True), ([process("steam.exe")], False),
                                    ([process("steam", uid=os.getuid() + 1)], False)):
            with mock.patch.object(focus.psutil, "process_iter", return_value=processes):
                self.assertEqual(focus.steam_is_running(), expected)

    def test_lock_screen_over_a_game(self):
        self.classify.return_value = (True, 440)
        self.focus.locked = True
        self.assertEqual(self.focus.resolve(self.steam), ("desktop", 0))

    def test_follows_steam_until_kwin_reports(self):
        self.focus.window = None
        self.assertEqual(self.focus.resolve(self.steam), ("gamepad", 0))

    def test_looks_again_later(self):
        for now, times in ((10, 1), (11, 1), (12.5, 2)):
            with mock.patch.object(focus, "monotonic", return_value=now):
                self.focus.resolve(self.steam)
            self.assertEqual(self.classify.call_count, times)

    def test_only_kwin_may_report(self):
        with self.assertRaises(dbus.exceptions.DBusException):
            self.focus.Focus(2, "game", "game", sender=":1.6")
        self.assertEqual(self.focus.window.pid, 1)
        self.focus.Focus(2, "game", "game", sender=":1.5")
        self.assertEqual(self.focus.window, Window(2, "game", "game"))

    def test_script_that_does_not_load(self):
        scripting = mock.patch.object(self.focus, "scripting", side_effect=dbus.DBusException("busy")).start()
        with mock.patch.object(focus.GLib, "timeout_add_seconds") as later, mock.patch("builtins.print"):
            self.focus.kwin_changed(":1.7")
            later.assert_called_once()
            self.assertTrue(self.focus.load_script(":1.7"))
            scripting.side_effect = None
            self.focus.bus = mock.Mock()
            scripting.return_value.loadScript.return_value = -1
            self.assertTrue(self.focus.load_script(":1.7"))
            scripting.return_value.loadScript.return_value = 3
            self.assertFalse(self.focus.load_script(":1.7"))
            self.assertFalse(self.focus.load_script(":1.5"))  # that KWin is gone


class Updates(unittest.TestCase):
    def test_goes_on_after_an_unexpected_error(self):
        switcher = switch.Switcher.__new__(switch.Switcher)
        switcher.focus = mock.Mock()
        with mock.patch.object(switcher, "update", side_effect=ValueError), mock.patch.object(switch.GLib, "timeout_add") as later:
            self.assertRaises(ValueError, switcher.check)
        later.assert_called_once_with(switch.CHECK_MS, switcher.check)

    def started(self):
        with mock.patch.multiple(switch, dbus=mock.DEFAULT, Focus=mock.DEFAULT, Pin=mock.DEFAULT, SteamContext=mock.DEFAULT), \
                mock.patch.object(switch.inputplumber, "Profiles"):
            return switch.Switcher()

    def test_each_step_of_closing_runs(self):
        switcher = self.started()
        for failing in (switcher.profiles.load, switcher.focus.close, switcher.pin.close):
            with self.subTest(failing=failing):
                failing.side_effect = OSError
                self.assertRaises(OSError, switcher.close)
                switcher.profiles.load.assert_called_once_with("gamepad")
                switcher.focus.close.assert_called_once()
                switcher.pin.close.assert_called_once()
                for step in (switcher.profiles.load, switcher.focus.close, switcher.pin.close):
                    step.reset_mock(side_effect=True)

    def test_loads_again_when_the_device_changes(self):
        switcher = self.started()
        with mock.patch.object(switch.GLib, "timeout_add") as later:
            switcher.mode = "desktop"
            switcher.device_added("/path", {"something.else": {}})
            self.assertEqual(switcher.mode, "desktop")
            for _ in range(2):  # the second one waits for the same update
                switcher.device_added("/path", {switch.inputplumber.COMPOSITE: {}})
            self.assertIsNone(switcher.mode)
            later.assert_called_once_with(switch.SETTLE_MS, switcher.dispatch)
        switcher.mode = "desktop"
        switcher.properties_changed("", {"ProfileName": "x"}, [])
        self.assertEqual(switcher.mode, "desktop")
        switcher.properties_changed("", {}, ["SourceDevicePaths"])
        self.assertIsNone(switcher.mode)
        with mock.patch.object(switcher, "update") as update:
            self.assertFalse(switcher.dispatch())
        update.assert_called_once()
        self.assertIsNone(switcher.pending)

    def test_each_check_looks_at_the_profile(self):
        switcher = switch.Switcher.__new__(switch.Switcher)
        switcher.focus, switcher.steam, switcher.pin, switcher.profiles = (mock.Mock() for _ in range(4))
        switcher.mode, switcher.error = "desktop", None
        switcher.focus.resolve.return_value = ("desktop", 0)
        with mock.patch.object(switch.GLib, "timeout_add"):
            switcher.check()
        switcher.profiles.load.assert_called_once_with("desktop")

    def test_tries_again_after_an_error(self):
        switcher = switch.Switcher.__new__(switch.Switcher)
        switcher.focus, switcher.steam, switcher.pin, switcher.profiles = (mock.Mock() for _ in range(4))
        switcher.mode, switcher.error = "gamepad", None
        switcher.focus.resolve.return_value = ("desktop", 0)
        switcher.profiles.load.side_effect = dbus.DBusException("not there")
        with mock.patch("builtins.print") as output:
            switcher.update()
            switcher.update()
        output.assert_called_once()
        self.assertIsNone(switcher.mode)
        switcher.profiles.load.side_effect = None
        for _ in range(2):
            switcher.update()
        self.assertEqual(switcher.mode, "desktop")
        self.assertEqual(switcher.profiles.load.call_count, 3)


class SteamLogs(TemporaryFolder):
    OPENED = ("Local Device Found", "  Product:   Legion Go Controller", "device opened for index 0.")

    def setUp(self):
        super().setUp()
        self.log = self.folder / "controller.txt"
        self.log.write_text("")
        self.pid = mock.patch.object(steam_context, "steam_pid", return_value=os.getpid()).start()
        mock.patch.object(steam_context, "CONTROLLER_LOG", self.log).start()
        self.addCleanup(mock.patch.stopall)
        self.steam = steam_context.SteamContext()

    def write(self, *lines, date="2999-01-01 10:00:00"):
        with self.log.open("a") as log:
            log.writelines(f"[{date}] {line}\n" for line in lines)

    def activate(self, app, controller=0):
        return f"Queueing activation for controller: {controller} app: {app}"

    def test_without_steam(self):
        self.pid.return_value = None
        self.assertEqual(self.steam.mode(), "desktop")

    def test_layouts(self):
        self.write(*self.OPENED, self.activate(413080))
        self.assertEqual(self.steam.mode(), "steam-desktop")
        self.write(self.activate(440))
        self.assertEqual(self.steam.mode(), "gamepad")

    def test_log_that_is_missing(self):
        self.log.unlink()
        with mock.patch("builtins.print") as output:
            self.assertEqual([self.steam.mode(), self.steam.mode()], ["gamepad"] * 2)
        output.assert_called_once()

    def test_other_controller(self):
        self.write(*self.OPENED, self.activate(440), self.activate(413080, controller=1))
        self.assertEqual(self.steam.mode(), "gamepad")

    def test_lines_from_before_steam_started(self):
        self.write(*self.OPENED, self.activate(413080), date="2000-01-01 10:00:00")
        self.assertEqual(self.steam.mode(), "gamepad")

    def test_unfinished_line(self):
        self.write(*self.OPENED, self.activate(440))
        with self.log.open("a") as log:
            log.write("[2999-01-01 10:00:01] " + self.activate(41308))
        self.assertEqual(self.steam.mode(), "gamepad")
        with self.log.open("a") as log:
            log.write("0\n")
        self.assertEqual(self.steam.mode(), "steam-desktop")


class DesktopProfile(unittest.TestCase):
    def mapping(self, *capabilities):
        profile = yaml.safe_load(inputplumber.steam_desktop_yaml(DESKTOP, capabilities))
        self.assertEqual(profile["name"], inputplumber.STEAM_DESKTOP_NAME)
        return profile["mapping"]

    def test_name(self):
        self.assertEqual(yaml.safe_load(DESKTOP)["name"], inputplumber.DESKTOP_NAME)

    def test_reserves_what_is_not_mapped(self):
        mapping = self.mapping("Gamepad:Button:North", "Gamepad:Button:LeftPaddle1", "Gamepad:Axis:LeftStick", "Gamepad:Axis:RightStick",
                               "Gamepad:Trigger:LeftTrigger", "Gamepad:Button:Guide", "Mouse:Motion", "Touchpad:RightPad:Touch:Motion")
        reserved = [entry["source_event"]["gamepad"] for entry in mapping if entry["name"].startswith("Reserve")]
        self.assertEqual(reserved, [{"button": "LeftPaddle1"}, {"axis": {"name": "LeftStick"}}])

    def test_one_entry_for_each_event(self):
        events = [str(entry["source_event"]) for entry in self.mapping("Gamepad:Button:North")]
        self.assertEqual(len(events), len(set(events)))


class LoadProfiles(TemporaryFolder):
    DEVICE, TOUCHPAD = "/device", "/touchpad"

    def setUp(self):
        super().setUp()
        config = self.folder / "device.toml"
        config.write_text('[inputplumber]\ntarget_devices = ["deck-uhid", "keyboard"]\n')
        mock.patch.object(inputplumber, "PLATFORM_CONFIG", config).start()
        self.addCleanup(mock.patch.stopall)
        self.device = mock.Mock()
        mock.patch.object(inputplumber.dbus, "Interface", return_value=self.device).start()
        self.bus = mock.Mock()
        self.profiles = inputplumber.Profiles(self.bus)

    def load(self, mode, name="Default", path=inputplumber.GAMEPAD_PROFILE, touchpad=False, device=inputplumber.DEVICE,
             capabilities=()):
        self.bus.get_object.return_value.GetManagedObjects.return_value = {
            self.DEVICE: {inputplumber.COMPOSITE: {"Name": device, "ProfileName": name, "ProfilePath": path, "Capabilities": capabilities,
                                                   "TargetDevices": [self.TOUCHPAD] if touchpad else []}},
            self.TOUCHPAD: {inputplumber.TARGET: {"DeviceType": "touchpad"}},
        }
        self.profiles.load(mode)
        return [call[0] for call in self.device.method_calls]

    def test_desktop(self):
        self.assertEqual(self.load("desktop"), ["LoadProfileFromYaml", "SetTargetDevices"])
        self.device.SetTargetDevices.assert_called_with(["deck-uhid", "keyboard", "touchpad"])

    def test_already_loaded(self):
        self.assertEqual(self.load("desktop", name=inputplumber.DESKTOP_NAME, path="", touchpad=True), [])

    def test_controls_that_appear_later(self):
        desktop = {"name": inputplumber.STEAM_DESKTOP_NAME, "path": "", "touchpad": True}
        self.assertEqual(self.load("steam-desktop", touchpad=True, capabilities=["Gyroscope:Center"]), ["LoadProfileFromYaml"])
        for capabilities, calls in ((["Gyroscope:Center"], 1), (["Gyroscope:Center", "Gamepad:Button:Start"], 2),
                                    (["Gyroscope:Center", "Gamepad:Button:Start"], 2), (["Gyroscope:Center"], 2)):
            self.assertEqual(len(self.load("steam-desktop", capabilities=capabilities, **desktop)), calls)
        self.assertIn("Reserve Start", self.device.LoadProfileFromYaml.call_args.args[0])

    def test_controls_are_tried_again_after_a_failure(self):
        desktop = {"name": inputplumber.STEAM_DESKTOP_NAME, "path": "", "touchpad": True, "capabilities": ["Gamepad:Button:Start"]}
        self.device.LoadProfileFromYaml.side_effect = dbus.DBusException("no")
        with self.assertRaises(dbus.DBusException):
            self.load("steam-desktop", **desktop)
        self.device.LoadProfileFromYaml.side_effect = None
        self.assertEqual(len(self.load("steam-desktop", **desktop)), 2)

    def test_gamepad(self):
        calls = self.load("gamepad", name=inputplumber.STEAM_DESKTOP_NAME, path="")
        self.assertEqual(calls[:3], ["SetTargetDevices", "LoadProfilePath", "SendEvent"])
        released = [call.args[0] for call in self.device.SendEvent.call_args_list]
        self.assertEqual(released[:3], ["Mouse:Button:Left", "Mouse:Button:Right", "Keyboard:KeyEnter"])
        self.assertEqual(len(released), 12)
        self.assertFalse(any(call.args[1] for call in self.device.SendEvent.call_args_list))
        self.device.SetTargetDevices.assert_called_with(["deck-uhid", "keyboard"])

    def test_leaves_other_profiles_alone(self):
        for mode in ("desktop", "gamepad"):
            with self.subTest(mode=mode):
                self.assertEqual(self.load(mode, name="My own", path="/home/me/own.yaml"), [])

    def test_leaves_other_controllers_alone(self):
        self.assertEqual(self.load("desktop", device="Some gamepad"), [])


class Reconnects(unittest.TestCase):
    PAD = "/dev/input/event90"

    def setUp(self):
        self.now = 100
        self.plugs = []
        self.used = False
        self.window = Window(os.getpid(), "steam_app_440", "")
        patches = {"monotonic": lambda: self.now, "virtual_pads": lambda: {self.PAD}, "in_use": lambda pads: self.used}
        for name, value in patches.items():
            patch = mock.patch.object(reconnect, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        glib = mock.patch.object(reconnect, "GLib")
        self.glib = glib.start()
        self.addCleanup(glib.stop)
        output = mock.patch("builtins.print")
        output.start()
        self.addCleanup(output.stop)
        self.reconnect = reconnect.Reconnect(mock.Mock(), self.plugs.append)

    def later(self, seconds=10):
        self.now += seconds
        self.reconnect.check(self.window)

    def test_nothing_happens_without_sleep(self):
        self.later()
        self.reconnect.sleep(True)
        self.later()
        self.assertEqual(self.plugs, [])

    def test_game_that_kept_it(self):
        self.used = True
        self.reconnect.sleep(False)
        self.later()
        self.used = False
        self.later()
        self.assertEqual(self.plugs, [])

    def test_game_that_lost_it(self):
        self.reconnect.sleep(False)
        self.later(1)
        self.assertEqual(self.plugs, [])
        self.later()
        self.later()  # nothing more until it is plugged in
        self.assertEqual(self.plugs, [False])
        self.reconnect.plug_in()
        self.used = True
        self.later()
        self.used = False
        self.later()
        self.assertEqual(self.plugs, [False, True])

    def test_game_that_never_opens_it(self):
        self.reconnect.sleep(False)
        for _ in range(5):
            self.later()
            if self.reconnect.unplugged:
                self.reconnect.plug_in()
        self.assertEqual(self.plugs, [False, True] * reconnect.TRIES)

    def test_only_the_built_in_controller_counts(self):
        source = "/org/shadowblip/InputPlumber/devices/source/"
        for name, expected in (("event90", False), ("js1", False), ("input58", False), ("event3", True), ("hidraw1", True)):
            with self.subTest(name=name):
                self.reconnect.changed = None
                self.reconnect.device_added(source + name, {})
                self.assertEqual(self.reconnect.changed is not None, expected)

    def test_windows_that_are_no_older_game(self):
        self.reconnect.sleep(False)
        for window in (None, NO_WINDOW, Window(2 ** 30, "gone", "")):
            self.window = window
            self.later()
        self.window = Window(os.getpid(), "steam_app_440", "")
        self.reconnect.since = 0  # the game started after waking
        self.later()
        self.assertEqual(self.plugs, [])

    def test_tries_again_to_plug_in(self):
        self.reconnect.plug = mock.Mock(side_effect=[None, dbus.DBusException("busy"), None])
        self.reconnect.sleep(False)
        self.later()
        self.assertIs(self.reconnect.plug_in(), self.glib.SOURCE_CONTINUE)
        self.assertIs(self.reconnect.plug_in(), self.glib.SOURCE_REMOVE)

    def test_is_plugged_in_at_the_end(self):
        self.reconnect.sleep(False)
        self.later()
        self.reconnect.close()
        self.reconnect.close()
        self.assertEqual(self.plugs, [False, True])


class Pins(TemporaryFolder):
    def setUp(self):
        super().setUp()
        mock.patch.dict(os.environ, XDG_RUNTIME_DIR=str(self.folder)).start()
        mock.patch.object(pin.GLib, "timeout_add").start()
        self.popen = mock.patch.object(pin.subprocess, "Popen").start()
        self.popen.return_value.poll.return_value = 0
        self.addCleanup(mock.patch.stopall)
        self.steam = mock.Mock(pid=os.getpid(), app=b"440")
        self.pin = pin.Pin()

    def sent(self):
        return [call.args[0][-1].rpartition("/")[2] for call in self.popen.call_args_list]

    def test_sends_each_choice_once(self):
        for app in (440, 440, 0, 0):
            self.pin.sync(self.steam, app)
            if self.pin.process:
                self.pin.poll()
        self.assertEqual(self.sent(), ["440", "0"])

    def test_waits_for_the_last_call(self):
        self.pin.sync(self.steam, 440)
        self.pin.sync(self.steam, 570)
        self.assertEqual(self.sent(), ["440"])
        self.pin.poll()
        self.assertEqual(self.sent(), ["440", "570"])

    def test_waits_after_a_failure(self):
        self.popen.return_value.poll.return_value = 1
        self.pin.sync(self.steam, 440)
        self.pin.poll()
        self.pin.sync(self.steam, 440)
        self.assertEqual(self.sent(), ["440"])
        self.pin.retry = 0
        self.pin.sync(self.steam, 440)
        self.assertEqual(self.sent(), ["440", "440"])

    def test_same_game_after_a_failed_reset(self):
        for app, result in ((440, 0), (0, 124), (440, 0)):
            self.popen.return_value.poll.return_value = result
            self.pin.retry = 0
            self.pin.sync(self.steam, app)
            if self.pin.process:
                self.pin.poll()
        self.assertEqual(self.sent(), ["440", "0", "440"])

    def test_remembers_after_a_restart(self):
        self.pin.sync(self.steam, 440)
        again = pin.Pin()
        again.sync(self.steam, 0)
        self.assertEqual(self.sent(), ["440", "0"])

    def test_sends_again_if_steam_goes_back(self):
        self.steam.app = steam_context.STEAM_DESKTOP
        for now in range(0, 60, 5):
            with mock.patch.object(pin, "monotonic", return_value=now + 100):
                self.pin.sync(self.steam, 440)
                if self.pin.process:
                    self.pin.poll()
        self.assertEqual(self.sent(), ["440"] * 3)  # and then lets Steam have its way

    def test_gives_the_choice_back_at_the_end(self):
        self.pin.sync(self.steam, 440)
        self.pin.poll()
        with mock.patch.object(pin.subprocess, "run", return_value=mock.Mock(returncode=0)) as run:
            self.pin.close()
        self.assertEqual(run.call_args.args[0][-1], "steam://forceinputappid/0")
        self.assertFalse(self.pin.path.exists())

    def test_without_steam(self):
        self.steam.pid = None
        self.pin.sync(self.steam, 440)
        self.assertEqual(self.sent(), [])


if __name__ == "__main__":
    unittest.main()
