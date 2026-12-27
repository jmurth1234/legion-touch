// SPDX-FileCopyrightText: 2026 Jessica Murthick
// SPDX-License-Identifier: GPL-2.0-only OR GPL-3.0-only
import QtQuick
import org.kde.plasma.keyboard
import org.kde.plasma.keyboard.lib as PlasmaKeyboard

// A line drawing, given as SVG shapes on a 32 by 32 grid, in the colour of the text
Image {
    property string shapes
    anchors.centerIn: parent
    width: 27
    height: width
    sourceSize: Qt.size(96, 96)
    source: "data:image/svg+xml;utf8," + encodeURIComponent('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32" fill="none" stroke="'
            + PlasmaKeyboard.BreezeConstants.keyTextColor + '" stroke-width="2.3" stroke-linecap="round" stroke-linejoin="round">' + shapes + '</svg>')
}
