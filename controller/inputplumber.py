# SPDX-License-Identifier: GPL-3.0-only
"""Loads the desktop or the gamepad profile into InputPlumber."""
from pathlib import Path
import tomllib

import dbus
import yaml

SERVICE = "org.shadowblip.InputPlumber"
ROOT = "/org/shadowblip/InputPlumber"
COMPOSITE = "org.shadowblip.Input.CompositeDevice"
TARGET = "org.shadowblip.Input.Target"
OBJECT_MANAGER = "org.freedesktop.DBus.ObjectManager"
DEVICE = "Lenovo Legion Go"  # the later models have other controls
GAMEPAD_PROFILE = "/usr/share/inputplumber/profiles/default.yaml"
# SteamOS's list of what InputPlumber must present for this device. With another gamepad here, Steam and SteamOS would
# each undo the other's choice.
PLATFORM_CONFIG = Path("/usr/share/steamos-manager/devices/legion-go-series.toml")
DESKTOP_PROFILE = Path(__file__).with_name("desktop.yaml")
DESKTOP_NAME = "Legion Go Desktop"  # as in the file
STEAM_DESKTOP_NAME = DESKTOP_NAME + " (Steam open)"
STEAM_BUTTONS = ("Guide", "QuickAccess", "QuickAccess2")


def capability_event(capability):
    """The source event of a capability such as Gamepad:Button:South, or None if it is not a control of the gamepad."""
    device, _, rest = capability.partition(":")
    kind, _, name = rest.partition(":")
    kind = kind.lower()
    if device != "Gamepad" or not name or ":" in name:
        return None
    if kind == "button":
        return {"gamepad": {kind: name}}
    return {"gamepad": {kind: {"name": name}}} if kind in ("axis", "trigger", "dial") else None


def event_key(event):
    """What an event is about, without details such as a dead zone."""
    device, control = next(iter(event.items()))
    kind, name = next(iter(control.items()))
    if device != "gamepad":
        return str(event)
    return kind, name["name"] if isinstance(name, dict) else name


def steam_desktop_yaml(desktop_yaml, capabilities):
    """The desktop profile for when Steam is open, which has its own bindings for the desktop.

    InputPlumber passes on whatever a profile leaves out, and Steam would act on it a second time.
    """
    profile = yaml.safe_load(desktop_yaml)
    profile["name"] = STEAM_DESKTOP_NAME
    mapping = profile["mapping"]
    covered = {event_key(entry["source_event"]) for entry in mapping}

    def add(name, source, targets):
        if event_key(source) not in covered:
            mapping.append({"name": name, "source_event": source, "target_events": targets})

    # Steam's gamepad takes the right pad too, which would give a second pointer.
    # desktop.yaml drops its presses already.
    for touch in ({"motion": {}}, {"button": "Touch"}):
        add("Trackpad", {"touchpad": {"name": "RightPad", "touch": touch}},
            [{"touchpad": {"name": "CenterPad", "touch": touch}}])
    for event in filter(None, map(capability_event, map(str, capabilities))):
        name = event_key(event)[1]
        if name not in STEAM_BUTTONS:
            add("Reserve " + name, event, [])
    return yaml.safe_dump(profile, sort_keys=False)


def desktop_presses(desktop_yaml):
    """The keys and mouse buttons that the desktop profile can press, as InputPlumber writes them."""
    for entry in yaml.safe_load(desktop_yaml)["mapping"]:
        for target in entry["target_events"]:
            if "keyboard" in target:
                yield f"Keyboard:{target['keyboard']}"
            elif "button" in target.get("mouse", {}):
                yield f"Mouse:Button:{target['mouse']['button']}"


class Profiles:
    def __init__(self, bus):
        self.bus = bus
        self.reserved = {}  # the controls that each device had when its profile for an open Steam was made
        config = tomllib.loads(PLATFORM_CONFIG.read_text())
        self.gamepad_targets = config["inputplumber"]["target_devices"]
        self.desktop_targets = list(dict.fromkeys([*self.gamepad_targets, "touchpad"]))

    def load(self, mode):
        """Loads the profile for "gamepad", "desktop" or "steam-desktop"."""
        root = self.bus.get_object(SERVICE, ROOT, introspect=False)
        objects = root.GetManagedObjects(dbus_interface=OBJECT_MANAGER)
        for path, interfaces in objects.items():
            info = interfaces.get(COMPOSITE, {})
            if info.get("Name") != DEVICE:
                continue
            device = dbus.Interface(self.bus.get_object(SERVICE, path, introspect=False), COMPOSITE)
            if mode == "gamepad":
                self.load_gamepad(device, info)
            else:
                self.load_desktop(device, path, info, objects, mode)

    def plug(self, plugged):
        """Takes the virtual gamepad away from Steam and the games, or gives it back."""
        targets = self.gamepad_targets if plugged else [t for t in self.gamepad_targets if t in ("keyboard", "mouse")]
        root = self.bus.get_object(SERVICE, ROOT, introspect=False)
        for path, interfaces in root.GetManagedObjects(dbus_interface=OBJECT_MANAGER).items():
            if interfaces.get(COMPOSITE, {}).get("Name") == DEVICE:
                device = dbus.Interface(self.bus.get_object(SERVICE, path, introspect=False), COMPOSITE)
                device.SetTargetDevices(dbus.Array(targets, signature="s"))

    def load_gamepad(self, device, info):
        if info.get("ProfileName") in (DESKTOP_NAME, STEAM_DESKTOP_NAME):
            device.SetTargetDevices(self.gamepad_targets)
            device.LoadProfilePath(GAMEPAD_PROFILE)
            # What is held now, such as the trigger that clicked on the game, would stay pressed:
            # InputPlumber passes on its release as one of the gamepad.
            for event in desktop_presses(DESKTOP_PROFILE.read_text()):
                device.SendEvent(event, dbus.Boolean(False, variant_level=1))
            print("Loaded the gamepad profile.")

    def load_desktop(self, device, path, info, objects, mode):
        name = info.get("ProfileName")
        ours = name in (DESKTOP_NAME, STEAM_DESKTOP_NAME)
        if not ours and info.get("ProfilePath") != GAMEPAD_PROFILE:
            return  # the user has loaded a profile of their own
        wanted = STEAM_DESKTOP_NAME if mode == "steam-desktop" else DESKTOP_NAME
        controls = set(map(str, info["Capabilities"])) if mode == "steam-desktop" else set()
        if name != wanted or not controls <= self.reserved.get(path, set()):
            profile = DESKTOP_PROFILE.read_text()
            if mode == "steam-desktop":
                profile = steam_desktop_yaml(profile, controls)
            device.LoadProfileFromYaml(profile)
            if mode == "steam-desktop":
                self.reserved[path] = controls
            print(f"Loaded {wanted}.")
        targets = (objects.get(target, {}).get(TARGET, {}) for target in info["TargetDevices"])
        if "touchpad" not in [target.get("DeviceType") for target in targets]:
            device.SetTargetDevices(self.desktop_targets)
