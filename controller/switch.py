from pathlib import Path
from signal import SIGINT, SIGTERM
import tomllib

import dbus
from dbus.mainloop.glib import DBusGMainLoop
from gi.repository import Gio, GLib, GLibUnix
import yaml

from focus import Focus
from pin import Pin
from reconnect import Reconnect
from steam_context import CONTROLLER_LOG, SteamContext


SERVICE = "org.shadowblip.InputPlumber"
ROOT = "/org/shadowblip/InputPlumber"
COMPOSITE = "org.shadowblip.Input.CompositeDevice"
OBJECT_MANAGER = "org.freedesktop.DBus.ObjectManager"
GAMEPAD_PROFILE = "/usr/share/inputplumber/profiles/default.yaml"
PLATFORM_CONFIG = Path("/usr/share/steamos-manager/devices/legion-go-series.toml")
DESKTOP_NAME = "Legion Go GNOME Desktop"
STEAM_DESKTOP_NAME = DESKTOP_NAME + " (Steam open)"
PROFILE = Path(__file__).with_name("gnome-controller.yaml")


def steam_desktop_yaml(master, capabilities):
    profile = yaml.safe_load(master)
    profile["name"] = STEAM_DESKTOP_NAME
    bindings = profile["mapping"]
    sources = [entry["source_event"] for entry in bindings]
    # Route the pad only to GNOME's virtual touchpad. The Steam Deck target
    # accepts RightPad too, and would otherwise generate a second pointer.
    for event in ({"motion": {}}, {"button": "Press"}, {"button": "Touch"}):
        source = {"touchpad": {"name": "RightPad", "touch": event}}
        if source not in sources:
            target = {"touchpad": {"name": "CenterPad", "touch": event}}
            bindings.append({"name": "GNOME trackpad", "source_event": source, "target_events": [target]})
    # InputPlumber passes unmapped events through. Keep Steam's menu buttons
    # available but prevent its separate desktop bindings from firing as well.
    for cap in capabilities:
        parts = cap.split(":")
        if len(parts) != 3 or parts[0] != "Gamepad":
            continue
        kind, name = parts[1].lower(), str(parts[2])
        if name in ("Guide", "QuickAccess", "QuickAccess2"):
            continue
        if kind == "button":
            source = {"gamepad": {kind: name}}
            covered = source in sources
        elif kind in ("axis", "trigger", "dial"):
            source = {"gamepad": {kind: {"name": name}}}
            covered = any(s.get("gamepad", {}).get(kind, {}).get("name") == name for s in sources)
        else:
            continue
        if not covered:
            bindings.append({"name": "Reserve " + name, "source_event": source, "target_events": []})
    return yaml.safe_dump(profile, sort_keys=False)


def main(focus_class=Focus, manual_switch=True):
    steam = SteamContext()
    steam_targets = tomllib.loads(PLATFORM_CONFIG.read_text())["inputplumber"]["target_devices"]
    desktop_targets = list(dict.fromkeys([*steam_targets, "touchpad"]))
    DBusGMainLoop(set_as_default=True)
    bus = dbus.SystemBus()
    loop = GLib.MainLoop()
    last_state = None
    loaded_version = None

    def set_profile(mode, reload_layout=False):
        root = bus.get_object(SERVICE, ROOT, introspect=False)
        devices = root.GetManagedObjects(dbus_interface=OBJECT_MANAGER)
        for path, interfaces in devices.items():
            info = interfaces.get(COMPOSITE, {})
            if info.get("Name") != "Lenovo Legion Go":
                continue
            device = dbus.Interface(bus.get_object(SERVICE, path, introspect=False), COMPOSITE)
            name = info.get("ProfileName")
            desktop_active = name in (DESKTOP_NAME, STEAM_DESKTOP_NAME)
            if mode == "gamepad":
                if desktop_active:
                    device.SetTargetDevices(steam_targets)
                    device.LoadProfilePath(GAMEPAD_PROFILE)
                    print("Restored the default gamepad profile.")
                continue
            if not desktop_active and info.get("ProfilePath") != GAMEPAD_PROFILE:
                continue
            desired = STEAM_DESKTOP_NAME if mode == "steam-desktop" else DESKTOP_NAME
            if name != desired or reload_layout:
                desktop_yaml = PROFILE.read_text()
                if mode == "steam-desktop":
                    desktop_yaml = steam_desktop_yaml(desktop_yaml, info["Capabilities"])
                device.LoadProfileFromYaml(desktop_yaml)
                print(f"Loaded {desired}.")
            current_targets = {
                devices.get(target, {}).get("org.shadowblip.Input.Target", {}).get("DeviceType")
                for target in info["TargetDevices"]
            }
            if "touchpad" not in current_targets:
                device.SetTargetDevices(desktop_targets)

    def replug(unplug):
        """Takes the virtual controller away, or gives it back."""
        root = bus.get_object(SERVICE, ROOT, introspect=False)
        for path, interfaces in root.GetManagedObjects(dbus_interface=OBJECT_MANAGER).items():
            if interfaces.get(COMPOSITE, {}).get("Name") == "Lenovo Legion Go":
                targets = [t for t in steam_targets if t in ("keyboard", "mouse")] if unplug else steam_targets
                dbus.Interface(bus.get_object(SERVICE, path, introspect=False), COMPOSITE).SetTargetDevices(
                    dbus.Array(targets, signature="s"))

    reconnect = Reconnect(bus, replug)
    pin = Pin()
    pending = None

    def schedule(*_):
        nonlocal pending
        if not pending:
            pending = GLib.timeout_add(85, dispatch)

    def dispatch():
        nonlocal pending
        pending = None
        update()
        return GLib.SOURCE_REMOVE

    focus = focus_class(schedule)
    settings_dir = Path.home() / ".local/share/gnome-shell/extensions/wide-osk@local/schemas"
    settings = None
    if manual_switch and (settings_dir / "gschemas.compiled").exists():
        source = Gio.SettingsSchemaSource.new_from_directory(str(settings_dir), None, False)
        schema = source.lookup("local.legion.handheld", False)
        if schema:
            settings = Gio.Settings.new_full(schema, None, None)
            settings.connect("changed::controller", schedule)

    def update():
        nonlocal last_state, loaded_version
        try:
            mode, aid = focus.resolve(steam)
            override = settings.get_string("controller") if settings else "auto"
            if override == "desktop":
                mode, aid = ("steam-desktop" if steam.pid else "desktop"), 0
            elif override == "gamepad" and not focus.locked:
                mode = "gamepad"
            pin.sync(steam, aid)
            state = (mode, PROFILE.stat().st_mtime_ns)
            if state != last_state:
                reload_layout = loaded_version != state[1]
                set_profile(state[0], reload_layout)
                loaded_version = state[1]
                last_state = state
            if mode == "gamepad":
                reconnect.check(focus.window)
        except (OSError, yaml.YAMLError, dbus.DBusException) as error:
            print(f"Could not update the controller profile: {error}")
        return GLib.SOURCE_CONTINUE

    def device_added(path, interfaces):
        nonlocal last_state
        if COMPOSITE in interfaces:
            last_state = None

    def targets_changed(interface, changed, invalidated):
        nonlocal last_state
        if "TargetDevices" in changed or "TargetDevices" in invalidated:
            last_state = None

    bus.add_signal_receiver(device_added, signal_name="InterfacesAdded",
                            dbus_interface=OBJECT_MANAGER, bus_name=SERVICE, path=ROOT)
    bus.add_signal_receiver(targets_changed, signal_name="PropertiesChanged", arg0=COMPOSITE,
                            dbus_interface=dbus.PROPERTIES_IFACE, bus_name=SERVICE)
    # Most context changes are signalled immediately. The timer also covers
    # Steam starting, exiting, and replacing a monitored log file.
    log_monitor = Gio.File.new_for_path(str(CONTROLLER_LOG)).monitor_file(Gio.FileMonitorFlags.NONE, None)
    log_monitor.set_rate_limit(40)
    log_monitor.connect("changed", schedule)
    for sig in (SIGTERM, SIGINT):
        GLibUnix.signal_add(GLib.PRIORITY_DEFAULT, sig, lambda *_: loop.quit())
    def poll():
        update()
        GLib.timeout_add(2000 if focus.window is not None else 300, poll)
        return GLib.SOURCE_REMOVE

    GLib.timeout_add(300, poll)
    try:
        update()
        loop.run()
    finally:
        pin.close()
        reconnect.close()
        if bus.name_has_owner(SERVICE):
            set_profile("gamepad")


if __name__ == "__main__":
    main()
