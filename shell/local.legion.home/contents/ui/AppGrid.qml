import QtQuick
import QtQuick.Controls as QQC2
import org.kde.kirigami as Kirigami
import org.kde.kitemmodels as KItemModels
import org.kde.plasma.components as PC3
import org.kde.plasma.private.kicker as Kicker

// First page: every app. Swipe left for the library: one card per category.
Item {
    id: grid

    readonly property bool searching: search.text.trim().length > 0
    property alias currentPage: pages.currentIndex
    property alias searchText: search.text
    readonly property int pageCount: pages.count
    property alias appsModel: apps
    property var allApps: null
    property var categories: [] // [{title, apps}]
    property string openTitle: "" // category opened from the library
    readonly property var openCategory: categories.find(c => c.title === openTitle) ?? null

    Kirigami.Theme.inherit: false
    Kirigami.Theme.colorSet: Kirigami.Theme.Complementary

    Kicker.RootModel {
        id: apps
        autoPopulate: false
        flat: true
        sorted: true
        showSeparators: false
        showTopLevelItems: false
        showAllApps: true
        showAllAppsCategorized: false
        showRecentApps: false
        showRecentDocs: false
        showPowerSession: false
        Component.onCompleted: {
            // Shared with Plasma's own launchers; this name only keeps the order
            favoritesModel.initForClient("local.legion.home.favorites");
            refresh();
        }
        onRefreshed: grid.rebuild()
    }

    function rebuild() {
        const found = [];
        for (let row = 1; row < apps.count; row++) {
            const model = apps.modelForRow(row);
            // Separators come through as rows without a model
            if (model && model.count > 0)
                found.push({title: apps.data(apps.index(row, 0), Qt.DisplayRole), apps: model});
        }
        allApps = apps.modelForRow(0);
        categories = found;
    }

    // --- Favourites, then most used apps, each app once ---
    property var topApps: [] // [{name, icon, id, model, row}]
    property int topColumns: 8

    component Entries: Instantiator {
        delegate: QtObject {
            required property int index
            required property var model
            onIndexChanged: gather.restart()
        }
        onObjectAdded: gather.restart()
        onObjectRemoved: gather.restart()
    }
    Entries { id: favourites; model: apps.favoritesModel }
    Entries { id: mostUsed; model: usage }
    Kicker.RecentUsageModel {
        id: usage
        ordering: Kicker.RecentUsageModel.Popular
        shownItems: Kicker.RecentUsageModel.OnlyApps
    }
    // At login the usage data can arrive after the grid
    Timer {
        property int tries: 0
        running: usage.count === 0 && tries < 10
        repeat: true
        interval: 2000
        onTriggered: { tries++; usage.refresh(); }
    }
    Connections {
        target: apps.favoritesModel
        function onFavoritesChanged() { gather.restart(); }
    }
    onTopColumnsChanged: gather.restart()
    Timer {
        id: gather
        interval: 100
        onTriggered: {
            const seen = new Set(), found = [];
            const add = (entries, limit) => {
                for (let i = 0; i < entries.count && found.length < limit; i++) {
                    const entry = entries.objectAt(i)?.model;
                    if (!entry?.display) continue;
                    // The same app can have several ids, such as preferred://browser
                    const id = String(entry.favoriteId ?? "").replace(/^applications:/, "");
                    if (seen.has(entry.display) || (id && seen.has(id))) continue;
                    seen.add(entry.display);
                    seen.add(id);
                    found.push({name: entry.display, icon: entry.decoration, id: entry.favoriteId, model: entries.model, row: i});
                }
            };
            add(favourites, Infinity);
            // Most used apps fill up the last row
            add(mostUsed, Math.max(1, Math.ceil(found.length / grid.topColumns)) * grid.topColumns);
            grid.topApps = found;
        }
    }

    PC3.Menu {
        id: favouriteMenu
        property string appId
        property bool favourite
        function open(id, item) {
            if (!id || !apps.favoritesModel) return;
            appId = id;
            favourite = apps.favoritesModel.isFavorite(id);
            popup(item, item.width / 2, item.height / 2);
        }
        PC3.MenuItem {
            icon.name: favouriteMenu.favourite ? "bookmark-remove" : "bookmark-new"
            text: favouriteMenu.favourite ? i18n("Remove from Favourites") : i18n("Add to Favourites")
            onClicked: favouriteMenu.favourite ? apps.favoritesModel.removeFavorite(favouriteMenu.appId)
                                               : apps.favoritesModel.addFavorite(favouriteMenu.appId)
        }
    }

    KItemModels.KSortFilterProxyModel {
        id: matches
        sourceModel: grid.allApps
        filterRoleName: "display"
        filterCaseSensitivity: Qt.CaseInsensitive
        filterString: search.text.trim()
    }

    // Keeps app names readable on any wallpaper
    Rectangle {
        anchors.fill: parent
        color: "black"
        opacity: 0.35
    }

    PC3.TextField {
        id: search
        anchors { top: parent.top; horizontalCenter: parent.horizontalCenter; topMargin: Kirigami.Units.gridUnit }
        width: Math.min(parent.width * 0.6, Kirigami.Units.gridUnit * 28)
        height: Kirigami.Units.gridUnit * 2.4
        placeholderText: i18n("Search apps")
        inputMethodHints: Qt.ImhNoPredictiveText | Qt.ImhNoAutoUppercase
        clearButtonShown: true
        Keys.onEscapePressed: clear()
        onAccepted: if (grid.searching && matches.count > 0) results.launch(0)
    }

    component AppPage: GridView {
        id: view
        property var launch: row => {
            const source = model === matches ? matches.mapToSource(matches.index(row, 0)).row : row;
            const apps = model === matches ? matches.sourceModel : model;
            apps.trigger(source, "", null);
            search.clear();
            grid.openTitle = "";
        }
        readonly property int columns: Math.max(3, Math.floor((width - leftMargin * 2) / (Kirigami.Units.gridUnit * 7.5)))
        leftMargin: Kirigami.Units.gridUnit * 2
        rightMargin: leftMargin
        cellWidth: Math.floor((width - leftMargin * 2) / columns)
        cellHeight: Kirigami.Units.gridUnit * 7
        clip: true
        boundsBehavior: Flickable.DragOverBounds
        QQC2.ScrollBar.vertical: PC3.ScrollBar {}
        delegate: AppButton {
            required property int index
            required property var model
            width: view.cellWidth
            height: view.cellHeight
            text: model.display ?? ""
            source: model.decoration
            onClicked: view.launch(index)
            onPressAndHold: favouriteMenu.open(model.favoriteId, this)
        }
    }

    component AppButton: PC3.AbstractButton {
        id: app
        property var source
        Accessible.name: text
        contentItem: Item {
            scale: app.down ? 0.92 : 1
            Behavior on scale { NumberAnimation { duration: Kirigami.Units.shortDuration } }
            Kirigami.Icon {
                id: icon
                anchors { top: parent.top; topMargin: Kirigami.Units.largeSpacing; horizontalCenter: parent.horizontalCenter }
                width: Kirigami.Units.gridUnit * 3.6
                height: width
                source: app.source
            }
            PC3.Label {
                anchors { top: icon.bottom; left: parent.left; right: parent.right; topMargin: Kirigami.Units.smallSpacing }
                text: app.text
                color: "white"
                horizontalAlignment: Text.AlignHCenter
                elide: Text.ElideRight
                maximumLineCount: 2
                wrapMode: Text.Wrap
            }
        }
        background: Rectangle {
            radius: Kirigami.Units.cornerRadius
            color: "white"
            opacity: app.down ? 0.18 : app.hovered ? 0.1 : 0
        }
    }

    ListView {
        id: pages
        anchors { top: search.bottom; bottom: dots.top; left: parent.left; right: parent.right; topMargin: Kirigami.Units.largeSpacing }
        visible: !grid.searching && !grid.openCategory
        clip: true
        orientation: ListView.Horizontal
        snapMode: ListView.SnapOneItem
        highlightRangeMode: ListView.StrictlyEnforceRange
        highlightMoveDuration: Kirigami.Units.longDuration
        flickDeceleration: 15000 // taps are ignored until a swipe settles, so settle fast
        boundsBehavior: Flickable.DragOverBounds
        cacheBuffer: width * 2
        model: [allAppsPage, libraryPage]
        delegate: Loader {
            required property var modelData
            width: ListView.view.width
            height: ListView.view.height
            sourceComponent: modelData
        }
    }

    Component {
        id: allAppsPage
        AppPage {
            id: all
            model: grid.allApps
            onColumnsChanged: grid.topColumns = columns
            Component.onCompleted: grid.topColumns = columns
            header: Item {
                width: all.cellWidth * all.columns
                height: grid.topApps.length > 0 ? top.height + Kirigami.Units.gridUnit * 1.5 : 0
                // It fills in after the apps below and would otherwise stay above the view
                onHeightChanged: Qt.callLater(all.positionViewAtBeginning)
                Rectangle {
                    anchors.fill: top
                    radius: Kirigami.Units.gridUnit
                    color: Qt.rgba(1, 1, 1, 0.14)
                    visible: grid.topApps.length > 0
                }
                Grid {
                    id: top
                    columns: all.columns
                    Repeater {
                        model: grid.topApps
                        AppButton {
                            required property var modelData
                            width: all.cellWidth
                            height: all.cellHeight
                            text: modelData.name
                            source: modelData.icon
                            onClicked: modelData.model.trigger(modelData.row, "", null)
                            onPressAndHold: favouriteMenu.open(modelData.id, this)
                        }
                    }
                }
            }
        }
    }

    Component {
        id: libraryPage
        GridView {
            id: library
            readonly property int columns: Math.max(2, Math.floor((width - leftMargin * 2) / (Kirigami.Units.gridUnit * 13)))
            leftMargin: Kirigami.Units.gridUnit * 2
            rightMargin: leftMargin
            cellWidth: Math.floor((width - leftMargin * 2) / columns)
            cellHeight: Kirigami.Units.gridUnit * 15
            clip: true
            boundsBehavior: Flickable.DragOverBounds
            QQC2.ScrollBar.vertical: PC3.ScrollBar {}
            model: grid.categories
            delegate: CategoryCard {
                width: library.cellWidth
                height: library.cellHeight
            }
        }
    }

    // Three big icons open their app; the rest of the card opens the category.
    component CategoryCard: Item {
        id: card
        required property var modelData
        readonly property var model: modelData.apps
        function info(row, role) { return model.data(model.index(row, 0), role); }
        Accessible.role: Accessible.Button
        Accessible.name: modelData.title
        Accessible.onPressAction: grid.openTitle = modelData.title
        MouseArea {
            anchors.fill: parent
            onClicked: grid.openTitle = card.modelData.title
        }
        Rectangle {
            id: box
            anchors { top: parent.top; horizontalCenter: parent.horizontalCenter }
            width: Math.min(parent.width, parent.height) - Kirigami.Units.gridUnit * 2.5
            height: width
            radius: Kirigami.Units.gridUnit
            color: Qt.rgba(1, 1, 1, 0.14)
            Grid {
                id: cells
                readonly property real cell: (width - spacing) / 2
                // With exactly four apps the last one gets a big icon too
                readonly property int big: card.model.count <= 4 ? card.model.count : 3
                anchors { fill: parent; margins: Kirigami.Units.gridUnit * 0.8 }
                columns: 2
                spacing: Kirigami.Units.gridUnit * 0.8
                Repeater {
                    model: cells.big
                    Kirigami.Icon {
                        required property int index
                        width: cells.cell
                        height: width
                        scale: tap.pressed ? 0.92 : 1
                        source: card.info(index, Qt.DecorationRole)
                        Accessible.role: Accessible.Button
                        Accessible.name: card.info(index, Qt.DisplayRole)
                        MouseArea {
                            id: tap
                            anchors.fill: parent
                            onClicked: card.model.trigger(index, "", null)
                        }
                    }
                }
                Grid {
                    visible: card.model.count > 4
                    columns: 2
                    spacing: Kirigami.Units.smallSpacing
                    Repeater {
                        model: Math.min(4, card.model.count - cells.big)
                        Kirigami.Icon {
                            required property int index
                            width: (cells.cell - Kirigami.Units.smallSpacing) / 2
                            height: width
                            source: card.info(index + cells.big, Qt.DecorationRole)
                        }
                    }
                }
            }
        }
        PC3.Label {
            anchors { top: box.bottom; topMargin: Kirigami.Units.smallSpacing; horizontalCenter: parent.horizontalCenter }
            text: card.modelData.title
            color: "white"
        }
    }

    Item {
        anchors.fill: pages
        visible: grid.openCategory !== null && !grid.searching
        PC3.ToolButton {
            id: back
            anchors { left: parent.left; leftMargin: Kirigami.Units.gridUnit * 2 }
            height: Kirigami.Units.gridUnit * 2.5
            icon.name: "go-previous-symbolic"
            text: grid.openTitle
            font.pixelSize: Kirigami.Units.gridUnit * 1.3
            font.bold: true
            onClicked: grid.openTitle = ""
        }
        AppPage {
            anchors { top: back.bottom; bottom: parent.bottom; left: parent.left; right: parent.right; topMargin: Kirigami.Units.smallSpacing }
            model: grid.openCategory?.apps ?? null
        }
    }

    AppPage {
        id: results
        anchors.fill: pages
        visible: grid.searching
        model: matches
    }

    PC3.Label {
        anchors.centerIn: results
        visible: grid.searching && matches.count === 0
        text: i18n("No apps found")
    }

    Row {
        id: dots
        anchors { bottom: parent.bottom; horizontalCenter: parent.horizontalCenter; bottomMargin: Kirigami.Units.largeSpacing }
        height: Kirigami.Units.gridUnit * 1.5
        visible: !grid.searching && !grid.openCategory
        Repeater {
            model: pages.count
            Item {
                required property int index
                width: Kirigami.Units.gridUnit * 1.4
                height: parent.height
                Rectangle {
                    anchors.centerIn: parent
                    width: Kirigami.Units.gridUnit * 0.45
                    height: width
                    radius: width / 2
                    color: "white"
                    opacity: index === pages.currentIndex ? 1 : 0.4
                }
                TapHandler { onTapped: pages.currentIndex = index }
            }
        }
    }
}
