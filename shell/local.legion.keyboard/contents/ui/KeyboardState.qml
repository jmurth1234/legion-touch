// SPDX-License-Identifier: GPL-2.0-or-later
import QtQuick
import org.kde.plasma.workspace.dbus as DBus

// Tracks and toggles KWin's on-screen keyboard.
Item {
    id: state

    readonly property bool shown: props.properties.visible === true

    function call(iface, member, args, signature) {
        DBus.SessionBus.asyncCall({
            service: "org.kde.KWin", path: "/VirtualKeyboard",
            iface: iface, member: member, arguments: args, signature: signature
        });
    }

    function toggle() {
        if (shown)
            call("org.freedesktop.DBus.Properties", "Set",
                 [props.iface, "active", new DBus.variant(false)], "(ssv)");
        else {
            // Our keyboard stays hidden while a physical one is attached, unless asked like this
            DBus.SessionBus.asyncCall({
                service: "local.legion.Keyboard", path: "/Keyboard",
                iface: "local.legion.Keyboard", member: "show"
            });
            // Works even if the app never announced its text field
            call(props.iface, "forceActivate", [], "");
        }
    }

    DBus.Properties {
        id: props
        busType: DBus.BusType.Session
        service: "org.kde.KWin"
        path: "/VirtualKeyboard"
        iface: "org.kde.kwin.VirtualKeyboard"
    }

    // KWin announces changes with its own signals, not PropertiesChanged
    DBus.SignalWatcher {
        busType: DBus.BusType.Session
        service: props.service
        path: props.path
        iface: props.iface
        function dbusvisibleChanged() { props.updateAll(); }
        function dbusactiveChanged() { props.updateAll(); }
    }
}
