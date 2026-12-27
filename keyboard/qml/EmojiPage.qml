// SPDX-FileCopyrightText: 2026 Jessica Murthick
// SPDX-License-Identifier: GPL-2.0-only OR GPL-3.0-only
import QtQuick
import org.kde.plasma.keyboard
import org.kde.plasma.keyboard.lib as PlasmaKeyboard

// Emoji, in place of the keys
Item {
    id: emojiPage
    required property InputListenerItem listener
    property bool open: false
    property int category: 0
    property var categories: []
    property var recent: []
    /// The recent ones are not for whoever finds the device locked, or looks on while a password is typed
    readonly property bool showsRecent: recent.length > 0 && !listener.isPrivate && !listener.compact
    onShowsRecentChanged: if (open && !showsRecent && category < 0) show(0)
    onOpenChanged: {
        if (open && categories.length === 0) {
            categories = listener.emojiCategories().map(line => line.split(" "));
        }
        if (open) {
            show(showsRecent ? -1 : 0);
        }
    }
    function show(index) {
        category = index;
        grid.model = index < 0 ? recent : categories[index] ?? [];
        grid.positionViewAtBeginning();
    }
    function insert(emoji) {
        listener.insertText(emoji);
        if (listener.isPrivate) {
            return;
        }
        // Takes effect the next time, so that nothing moves under the finger
        recent = [emoji].concat(recent.filter(e => e !== emoji)).slice(0, 40);
    }

    visible: open

    GridView {
        id: grid
        anchors {
            fill: parent
            leftMargin: 12
            rightMargin: 12
            bottomMargin: tabs.height + 4
        }
        clip: true
        flow: GridView.FlowTopToBottom
        cellHeight: Math.floor(height / 4)
        cellWidth: (width - 1) / 16
        delegate: Item {
            id: cell
            required property string modelData
            width: GridView.view.cellWidth
            height: GridView.view.cellHeight
            Rectangle {
                anchors.fill: parent
                anchors.margins: 3
                radius: 10
                color: PlasmaKeyboard.BreezeConstants.normalKeyBackgroundColor
                visible: pick.pressed
            }
            Text {
                anchors.centerIn: parent
                text: cell.modelData
                font.family: "Noto Color Emoji"
                font.pixelSize: 36
            }
            MouseArea {
                id: pick
                anchors.fill: parent
                onClicked: emojiPage.insert(cell.modelData)
            }
        }
    }

    component PageButton: Rectangle {
        id: button
        default property alias content: holder.data
        property bool selected: false
        property bool flat: true
        signal tapped
        height: parent.height
        radius: 11
        color: area.pressed ? PlasmaKeyboard.BreezeConstants.normalKeyPressedBackgroundColor
             : flat && !selected ? "transparent" : PlasmaKeyboard.BreezeConstants.normalKeyBackgroundColor
        Item { id: holder; anchors.fill: parent }
        property alias held: area.pressed
        MouseArea { id: area; anchors.fill: parent; onClicked: button.tapped() }
    }

    Row {
        id: tabs
        anchors {
            left: parent.left
            right: parent.right
            bottom: parent.bottom
            leftMargin: 9
            rightMargin: 9
            bottomMargin: 6
        }
        height: 66
        spacing: 8
        readonly property int count: emojiPage.categories.length + 1

        PageButton {
            flat: false
            width: 110
            onTapped: emojiPage.open = false
            Text {
                anchors.centerIn: parent
                text: "ABC"
                color: PlasmaKeyboard.BreezeConstants.keyTextColor
                font.family: PlasmaKeyboard.BreezeConstants.fontFamily
                font.pixelSize: 21
            }
        }
        Repeater {
            model: tabs.count
            delegate: PageButton {
                required property int index
                width: (tabs.width - 220 - tabs.spacing * (tabs.count + 1)) / tabs.count
                selected: emojiPage.category === index - 1
                enabled: index > 0 || emojiPage.showsRecent
                opacity: enabled ? 1 : 0.4
                onTapped: emojiPage.show(index - 1)
                LineDrawing {
                    visible: index === 0
                    shapes: '<circle cx="16" cy="16" r="12"/><path d="M16 9v7l5 3"/>'
                }
                Text {
                    anchors.centerIn: parent
                    visible: index > 0
                    text: index > 0 ? emojiPage.categories[index - 1][0] : ""
                    font.family: "Noto Color Emoji"
                    font.pixelSize: 25
                }
            }
        }
        PageButton {
            id: erase
            flat: false
            width: 110
            onHeldChanged: if (held) listener.backspace()
            LineDrawing { shapes: '<path d="M11.5 7H26a3 3 0 0 1 3 3v12a3 3 0 0 1-3 3H11.5L3 16zM15 12l8 8M23 12l-8 8"/>' }
            Timer {
                running: erase.held
                repeat: true
                interval: 500
                onRunningChanged: interval = 500
                onTriggered: { interval = 60; listener.backspace() }
            }
        }
    }
}
