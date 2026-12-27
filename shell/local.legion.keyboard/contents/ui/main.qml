// SPDX-License-Identifier: GPL-2.0-or-later
import QtQuick
import org.kde.kirigami as Kirigami
import org.kde.plasma.core as PlasmaCore
import org.kde.plasma.workspace.dbus as DBus
import org.kde.plasma.plasmoid

PlasmoidItem {
    id: root

    toolTipMainText: keyboard.shown ? i18n("Hide keyboard") : i18n("Show keyboard")
    preferredRepresentation: fullRepresentation // no popup, which would take focus from the text field
    Plasmoid.onActivated: keyboard.toggle()

    KeyboardState { id: keyboard }

    // An auto-hidden panel shows itself while one of its widgets wants attention.
    // The KWin script presses this shortcut on a swipe up from the bottom edge.
    Plasmoid.status: dockTimer.running ? PlasmaCore.Types.NeedsAttentionStatus : PlasmaCore.Types.ActiveStatus
    Timer {
        id: dockTimer
        interval: 3000
    }
    DBus.SignalWatcher {
        busType: DBus.BusType.Session
        service: "org.kde.kglobalaccel"
        path: "/component/kwin"
        iface: "org.kde.kglobalaccel.Component"
        function dbusglobalShortcutPressed(component, action, timestamp) {
            if (String(action) === "legion-show-dock") // a D-Bus wrapper, not a plain string
                dockTimer.restart();
        }
    }

    fullRepresentation: MouseArea {
        id: button
        hoverEnabled: true
        implicitWidth: height
        onClicked: keyboard.toggle()
        Accessible.name: root.toolTipMainText
        Accessible.role: Accessible.Button
        Kirigami.Icon {
            anchors.fill: parent
            source: keyboard.shown ? "input-keyboard-virtual-hide-symbolic" : "input-keyboard-virtual-show-symbolic"
            active: button.containsMouse
        }
    }
}
