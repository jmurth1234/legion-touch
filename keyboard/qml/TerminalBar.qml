// SPDX-FileCopyrightText: 2026 Jessica Murthick
// SPDX-License-Identifier: GPL-2.0-only OR GPL-3.0-only
import QtQuick
import org.kde.plasma.keyboard
import org.kde.plasma.keyboard.lib as PlasmaKeyboard

// In a terminal, the keys that phones and tablets leave out
Row {
    id: terminalBar
    required property InputListenerItem listener
    leftPadding: 3
    rightPadding: 3

    Repeater {
        id: terminalKeys
        model: [
            { label: "esc", key: Qt.Key_Escape }, { label: "tab", key: Qt.Key_Tab },
            { label: "ctrl", modifier: 4 }, { label: "alt", modifier: 8 },
            { shapes: '<path d="M26 16H6M14 8l-8 8 8 8"/>', key: Qt.Key_Left, name: "left", repeats: true },
            { shapes: '<path d="M16 6v20M8 18l8 8 8-8"/>', key: Qt.Key_Down, name: "down", repeats: true },
            { shapes: '<path d="M16 26V6M8 14l8-8 8 8"/>', key: Qt.Key_Up, name: "up", repeats: true },
            { shapes: '<path d="M6 16h20M18 8l8 8-8 8"/>', key: Qt.Key_Right, name: "right", repeats: true },
            { label: "|", text: "|" }, { label: "~", text: "~" }, { label: "/", text: "/" }, { label: "-", text: "-" },
            { shapes: '<path d="M19 27a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V13a2 2 0 0 1 2-2h3"/><rect x="12" y="5" width="15" height="19" rx="2.5"/><path d="M17 5a2.5 2.5 0 0 1 5 0"/>', name: "paste", paste: true }
        ]
        delegate: Item {
            id: terminalKey
            required property var modelData
            readonly property bool held: !!modelData.modifier && (listener.modifiers & modelData.modifier) !== 0
            width: (terminalBar.width - 6) / terminalKeys.count
            height: terminalBar.height
            Accessible.role: Accessible.Button
            Accessible.name: modelData.label ?? modelData.name
            Accessible.onPressAction: act()
            function act() {
                if (modelData.key)
                    listener.pressKey(modelData.key);
                else if (modelData.modifier)
                    listener.modifiers ^= modelData.modifier;
                else if (modelData.text)
                    listener.insertText(modelData.text);
                else
                    listener.paste();
            }
            Rectangle {
                anchors.fill: parent
                anchors.leftMargin: 5
                anchors.rightMargin: 5
                anchors.topMargin: 5
                anchors.bottomMargin: 1
                radius: 9
                color: terminalKey.held ? PlasmaKeyboard.BreezeConstants.keyTextColor
                     : terminalPress.pressed ? PlasmaKeyboard.BreezeConstants.normalKeyPressedBackgroundColor
                                             : PlasmaKeyboard.BreezeConstants.normalKeyBackgroundColor
                LineDrawing {
                    visible: !!terminalKey.modelData.shapes
                    width: 23
                    shapes: terminalKey.modelData.shapes ?? ""
                }
                Text {
                    anchors.centerIn: parent
                    text: terminalKey.modelData.label ?? ""
                    color: terminalKey.held ? PlasmaKeyboard.BreezeConstants.keyboardBackgroundColor : PlasmaKeyboard.BreezeConstants.keyTextColor
                    font.family: PlasmaKeyboard.BreezeConstants.fontFamily
                    font.pixelSize: 19
                }
            }
            MouseArea {
                id: terminalPress
                anchors.fill: parent
                onPressed: terminalKey.act()
            }
            Timer {
                running: terminalPress.pressed && !!terminalKey.modelData.repeats
                repeat: true
                interval: 400
                onRunningChanged: interval = 400
                onTriggered: { interval = 50; terminalKey.act() }
            }
        }
    }
}
