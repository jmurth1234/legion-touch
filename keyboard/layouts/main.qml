// SPDX-FileCopyrightText: 2021 The Qt Company Ltd.
// SPDX-FileCopyrightText: 2026 Jessica Murthick
// SPDX-License-Identifier: LicenseRef-Qt-Commercial OR GPL-3.0-only
// Changed in 2026 for Legion Touch, from src/layouts/fallback/main.qml in plasma-keyboard 6.8.4
// The iPad's keyboard arrangement.
import QtQuick
import QtQuick.VirtualKeyboard
import QtQuick.VirtualKeyboard.Components

KeyboardLayout {
    id: layout
    inputMode: InputEngine.InputMode.Latin
    // One letter key; every row adds up to 11.19 of them
    readonly property real unit: width / 11.19
    keyWeight: unit

    // Shift pressed by hand, rather than the automatic capital at the start of a sentence
    property bool shiftPressed: false
    Connections {
        target: InputContext
        function onShiftActiveChanged() {
            if (!InputContext.shiftActive)
                layout.shiftPressed = false
        }
    }
    component Shift: ShiftKey {
        highlighted: !InputContext.shiftActive
        onClicked: layout.shiftPressed = InputContext.shiftActive && !InputContext.capsLockActive
    }

    // Letter, then long-press choices, then what Shift types if not the capital.
    // The choice after the letter is also typed by flicking down.
    component Letters: Repeater {
        delegate: Key {
            required property var modelData
            text: layout.shiftPressed && modelData[2] ? modelData[2] : modelData[0]
            alternativeKeys: modelData[1]
            smallTextVisible: true
        }
    }

    KeyboardRow {
        Letters {
            model: [["q", "q1"], ["w", "w2"], ["e", "êëèée3"], ["r", "ŕřr4"],
                    ["t", "ţŧťt5"], ["y", "ÿýy6"], ["u", "űūũûüùúu7"], ["i", "îïīĩìíi8"], ["o", "œøõôöòóo9"], ["p", "p0"]]
        }
        BackspaceKey { weight: layout.unit * 1.19 }
    }
    KeyboardRow {
        FillerKey { weight: layout.unit * 0.4 }
        Letters {
            model: [["a", "äåãâàáa@"], ["s", "šşśs#"], ["d", "đďd£"], ["f", "f&"], ["g", "ġģĝğg*"],
                    ["h", "h("], ["j", "j)"], ["k", "k'"], ["l", "ĺłľl\""]]
        }
        EnterKey { weight: layout.unit * 1.79 }
    }
    KeyboardRow {
        Shift { weight: layout.unit }
        Letters {
            model: [["z", "žżźz%"], ["x", "x-"], ["c", "çċčćc+"], ["v", "v="], ["b", "b/"], ["n", "ņńňñn;"], ["m", "m:"],
                    [",", ",!", "!"], [".", ".?", "?"]]
        }
        Shift { weight: layout.unit * 1.19 }
    }
    KeyboardRow {
        SymbolModeKey {
            weight: layout.unit * 1.07
            displayText: ".?123"
        }
        // The keyboard program itself acts on the Launch keys
        Key {
            weight: layout.unit * 1.065
            key: Qt.Key_Launch0
            functionKey: true
            keyPanelDelegate: keyboard.style ? keyboard.style.emojiKeyPanel : undefined
        }
        ChangeLanguageKey {
            weight: layout.unit
            visible: enabled
        }
        SpaceKey {
            weight: layout.unit * 5.855
            highlighted: false
        }
        SymbolModeKey {
            weight: layout.unit * 1.6
            displayText: ".?123"
        }
        Key {
            weight: layout.unit * 1.6
            key: Qt.Key_Launch1
            functionKey: true
            keyPanelDelegate: keyboard.style ? keyboard.style.hideKeyPanel : undefined
        }
    }
}
