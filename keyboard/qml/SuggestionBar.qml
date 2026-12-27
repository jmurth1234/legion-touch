// SPDX-FileCopyrightText: 2026 Jessica Murthick
// SPDX-License-Identifier: GPL-2.0-only OR GPL-3.0-only
import QtQuick
import org.kde.plasma.keyboard
import org.kde.plasma.keyboard.lib as PlasmaKeyboard

// Undo, redo and paste, and up to three words, above the keys
Item {
    id: bar
    required property InputListenerItem listener

    Row {
        x: bar.width * 0.0145
        height: parent.height
        Repeater {
            model: [
                { name: "undo", shapes: '<path d="M10 6L4 12l6 6M4.5 12H20a6.5 6.5 0 0 1 0 13h-5"/>', act: () => bar.listener.undo() },
                { name: "redo", shapes: '<path d="M22 6l6 6-6 6M27.5 12H12a6.5 6.5 0 0 0 0 13h5"/>', act: () => bar.listener.redo() },
                { name: "paste", shapes: '<path d="M19 27a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V13a2 2 0 0 1 2-2h3"/><rect x="12" y="5" width="15" height="19" rx="2.5"/><path d="M17 5a2.5 2.5 0 0 1 5 0"/>', act: () => bar.listener.paste() }
            ]
            delegate: Item {
                required property var modelData
                width: bar.width * 0.0425
                height: bar.height
                Accessible.role: Accessible.Button
                Accessible.name: modelData.name
                Accessible.onPressAction: modelData.act()
                Rectangle {
                    anchors.fill: parent
                    anchors.margins: 3
                    radius: 10
                    color: PlasmaKeyboard.BreezeConstants.normalKeyBackgroundColor
                    visible: press.pressed
                }
                LineDrawing { shapes: parent.modelData.shapes }
                MouseArea {
                    id: press
                    anchors.fill: parent
                    onClicked: parent.modelData.act()
                }
            }
        }
    }

    Row {
        id: words
        x: bar.width * 0.164
        width: bar.width * 0.67
        height: parent.height

        Repeater {
            model: 3
            delegate: Item {
                id: suggestion
                required property int index
                readonly property string word: bar.listener.suggestions[index] ?? ""
                readonly property bool preferred: bar.listener.preferredSuggestion === index
                width: words.width / 3
                height: words.height

                Accessible.role: Accessible.Button
                Accessible.name: word
                Accessible.onPressAction: bar.listener.chooseSuggestion(word)

                Rectangle {
                    anchors.fill: parent
                    anchors.margins: 4
                    radius: 10
                    color: PlasmaKeyboard.BreezeConstants.normalKeyBackgroundColor
                    visible: suggestion.word !== "" && (tap.pressed || suggestion.preferred)
                }
                Text {
                    anchors.fill: parent
                    anchors.margins: 8
                    horizontalAlignment: Text.AlignHCenter
                    verticalAlignment: Text.AlignVCenter
                    elide: Text.ElideMiddle
                    // Quotes: what you typed, if it would otherwise be corrected
                    text: suggestion.index === 0 && bar.listener.preferredSuggestion > 0 ? "“" + suggestion.word + "”" : suggestion.word
                    color: PlasmaKeyboard.BreezeConstants.keyTextColor
                    font.family: PlasmaKeyboard.BreezeConstants.fontFamily
                    font.pixelSize: 19
                }
                Rectangle {
                    anchors.right: parent.right
                    anchors.verticalCenter: parent.verticalCenter
                    width: 1
                    height: parent.height * 0.55
                    color: PlasmaKeyboard.BreezeConstants.keyTextColor
                    opacity: 0.25
                    visible: suggestion.index < 2 && bar.listener.suggestions.length > 0
                }
                MouseArea {
                    id: tap
                    anchors.fill: parent
                    enabled: suggestion.word !== ""
                    // The bar may change while the finger is down
                    property string pressedWord
                    onPressed: pressedWord = suggestion.word
                    onClicked: bar.listener.chooseSuggestion(pressedWord)
                }
            }
        }
    }
}
