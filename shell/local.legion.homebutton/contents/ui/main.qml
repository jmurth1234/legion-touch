// SPDX-License-Identifier: GPL-2.0-or-later
import QtQuick
import org.kde.kirigami as Kirigami
import org.kde.plasma.plasmoid
import org.kde.plasma.workspace.dbus as DBus

PlasmoidItem {
    id: root

    toolTipMainText: i18n("Apps")
    preferredRepresentation: fullRepresentation
    Plasmoid.icon: Plasmoid.configuration.icon
    Plasmoid.onActivated: showGrid()

    // The app grid is the desktop itself; the legion-windows KWin script moves windows out of the way.
    function showGrid() {
        DBus.SessionBus.asyncCall({
            service: "org.kde.kglobalaccel", path: "/component/kwin",
            iface: "org.kde.kglobalaccel.Component", member: "invokeShortcut",
            arguments: [new DBus.string("legion-show-home")], signature: "(s)"
        });
    }

    fullRepresentation: MouseArea {
        id: button
        hoverEnabled: true
        implicitWidth: height
        onClicked: root.showGrid()
        Accessible.name: root.toolTipMainText
        Accessible.role: Accessible.Button
        Kirigami.Icon {
            anchors.fill: parent
            source: Plasmoid.configuration.icon
            active: button.containsMouse
        }
    }
}
