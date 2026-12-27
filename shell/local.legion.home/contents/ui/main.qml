// SPDX-License-Identifier: GPL-2.0-or-later
import QtQuick
import org.kde.plasma.plasmoid

ContainmentItem {
    id: root

    AppGrid {
        // Stay clear of the top bar, and of the dock if it is always shown
        readonly property rect area: Plasmoid.availableScreenRect
        x: area.x
        y: area.y
        width: area.width > 0 ? area.width : root.width
        height: area.height > 0 ? area.height : root.height
    }
}
