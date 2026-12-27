// SPDX-FileCopyrightText: 2021 The Qt Company Ltd.
// SPDX-FileCopyrightText: 2026 Jessica Murthick
// SPDX-License-Identifier: LicenseRef-Qt-Commercial OR GPL-3.0-only
// Changed in 2026 for Legion Touch, from src/layouts/fallback/symbols.qml in plasma-keyboard 6.8.4
// The iPad's two symbol pages.
import QtQuick
import QtQuick.VirtualKeyboard
import QtQuick.VirtualKeyboard.Components

KeyboardLayoutLoader {
    id: pages
    property bool more
    onVisibleChanged: if (!visible) more = false
    sourceComponent: more ? second : first

    component Symbols: Repeater {
        delegate: Key {
            required property var modelData
            text: modelData[0]
            alternativeKeys: modelData
        }
    }
    component MoreKey: Key {
        displayText: pages.more ? "123" : "#+="
        functionKey: true
        highlighted: true
        keyPanelDelegate: keyboard.style ? keyboard.style.symbolKeyPanel : undefined
        onClicked: pages.more = !pages.more
    }
    component Page: KeyboardLayout {
        id: page
        property var rows
        readonly property real unit: width / 11.19
        keyWeight: unit
        KeyboardRow {
            Symbols { model: page.rows[0] }
            BackspaceKey { weight: page.unit * 1.19 }
        }
        KeyboardRow {
            FillerKey { weight: page.unit * 0.4 }
            Symbols { model: page.rows[1] }
            EnterKey { weight: page.unit * 1.79 }
        }
        KeyboardRow {
            MoreKey { weight: page.unit }
            Symbols { model: page.rows[2] }
            MoreKey { weight: page.unit * 1.19 }
        }
        KeyboardRow {
            SymbolModeKey {
                weight: page.unit * 1.07
                displayText: "ABC"
            }
            Key {
                weight: page.unit * 1.065
                key: Qt.Key_Tab
                functionKey: true
                keyPanelDelegate: keyboard.style ? keyboard.style.tabKeyPanel : undefined
            }
            SpaceKey {
                weight: page.unit * 5.855
                highlighted: false
            }
            SymbolModeKey {
                weight: page.unit * 1.6
                displayText: "ABC"
            }
            Key {
                weight: page.unit * 1.6
                key: Qt.Key_Launch1
                functionKey: true
                keyPanelDelegate: keyboard.style ? keyboard.style.hideKeyPanel : undefined
            }
        }
    }
    Component {
        id: first
        Page {
            rows: [["1½¼", "2²", "3³", "4", "5", "6", "7", "8", "9", "0°"],
                   ["@", "#", "£$€¥¢", "&§", "*", "(", ")", "'‘’`", "\"“”«»"],
                   ["%", "-–—_", "+±", "=≠", "/\\", ";", ":", ",!", ".?…"]]
        }
    }
    Component {
        id: second
        Page {
            rows: [["1", "2", "3", "4", "5", "6", "7", "8", "9", "0"],
                   ["$", "€", "¥", "_", "^", "[", "]", "{", "}"],
                   ["§", "|", "~", "`", "\\", "<", ">", "!", "?"]]
        }
    }
}
