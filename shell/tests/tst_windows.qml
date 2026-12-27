// SPDX-License-Identifier: GPL-2.0-or-later
// Runs the KWin scripts of the desktop and the controller service against made-up windows that behave like KWin's.
import QtQuick
import QtTest

TestCase {
    name: "Windows"

    readonly property int barHeight: 36
    readonly property int keyboardTop: 450
    readonly property var screen: ({name: "eDP-1"})
    property var settle
    property var workspace
    property var app
    property var keyboard
    property var reported
    property var shortcuts

    function signal() {
        const handlers = [];
        const emit = (...values) => handlers.slice().forEach(handler => handler(...values));
        // Plain assignment would keep what every function in QML has
        Object.defineProperty(emit, "connect", {value: handler => { handlers.push(handler); }});
        Object.defineProperty(emit, "disconnect", {value: handler => { handlers.splice(handlers.indexOf(handler), 1); }});
        return emit;
    }

    function rect(y, height) {
        return {x: 0, y: y, width: 1280, height: height};
    }

    function compareSize(y, height) {
        compare(JSON.stringify(app.frameGeometry), JSON.stringify(rect(y, height)));
    }

    function makeWindow(properties) {
        let geometry = rect(100, 600), full = false, sizeBefore;
        const w = Object.assign({
            normalWindow: true, resourceClass: "app", caption: "App", desktopFileName: "org.example.app", output: screen,
            maximizable: true, minimizable: true, minimized: false, onAllDesktops: true, noBorder: false, maximizeMode: 0, minSize: {width: 0, height: 0}, deleted: false,
            frameGeometryChanged: signal(), fullScreenChanged: signal(), hiddenChanged: signal(), outputChanged: signal(), closed: signal(),
            setMaximize() { this.maximizeMode = 3; this.frameGeometry = rect(barHeight, 800 - barHeight); }
        }, properties);
        Object.defineProperty(w, "frameGeometry", {
            get: () => geometry,
            set: value => { geometry = value; w.frameGeometryChanged(); }
        });
        // KWin keeps the size from before full screen, and gives it back
        Object.defineProperty(w, "fullScreen", {
            get: () => full,
            set: value => {
                if (value) sizeBefore = geometry;
                full = value;
                w.frameGeometry = value ? rect(0, 800) : sizeBefore;
                w.fullScreenChanged();
            }
        });
        return w;
    }

    /// Runs a KWin script with stand-ins for what KWin gives it.
    function run(path, given) {
        const source = new XMLHttpRequest();
        source.open("GET", Qt.resolvedUrl(path), false);
        source.send();
        verify(source.responseText.length > 0);
        new Function(...Object.keys(given), source.responseText)(...Object.values(given));
    }

    function showKeyboard(shown) {
        keyboard.hidden = !shown;
        keyboard.hiddenChanged();
    }

    function settled() {
        settle.active = false;
        settle.timeout();
    }

    function init() {
        app = makeWindow({});
        keyboard = makeWindow({normalWindow: false, inputMethod: true, hidden: true});
        keyboard.frameGeometry = rect(keyboardTop, 800 - keyboardTop);
        settle = {active: false, timeout: signal(), start() { this.active = true; }};
        workspace = {
            activeWindow: app, screens: [screen], currentDesktop: "one", stackingOrder: [app], windowList: () => [app, keyboard], clientArea: () => rect(barHeight, 800 - barHeight),
            windowAdded: signal(), windowRemoved: signal(), windowActivated: signal()
        };
        reported = [];
        shortcuts = {};
        run("../legion-windows/contents/code/main.js", {
            workspace: workspace, KWin: {MaximizeArea: 0, ElectricBottom: 0}, QTimer: function() { return settle; },
            registerShortcut: (name, title, keys, action) => { shortcuts[name] = action; }, registerTouchScreenEdge: () => {}, callDBus: (...call) => { reported.push(call[4]); }
        });
        compareSize(barHeight, 800 - barHeight);
    }

    function test_makesRoomForTheKeyboard() {
        showKeyboard(true);
        compareSize(barHeight, keyboardTop - barHeight);
        showKeyboard(false);
        compareSize(barHeight, keyboardTop - barHeight); // it may only blink
        settled();
        compareSize(barHeight, 800 - barHeight);
    }

    function test_fullScreenWhileTheKeyboardHides() {
        showKeyboard(true);
        showKeyboard(false);
        app.fullScreen = true;
        settled();
        compareSize(0, 800);
        app.fullScreen = false;
        compareSize(barHeight, 800 - barHeight);
    }

    function test_fullScreenWithTheKeyboard() {
        showKeyboard(true);
        app.fullScreen = true;
        showKeyboard(false);
        settled();
        showKeyboard(true);
        app.fullScreen = false;
        compareSize(barHeight, keyboardTop - barHeight);
        showKeyboard(false);
        settled();
        compareSize(barHeight, 800 - barHeight);
    }

    function test_appsButton_data() {
        return [
            {tag: "built-in screen", screens: ["eDP-1"], away: ["eDP-1"]},
            {tag: "both screens", screens: ["eDP-1", "HDMI-A-1"], away: ["eDP-1"]},
            {tag: "docked", screens: ["HDMI-A-1", "DP-1"], away: ["HDMI-A-1", "DP-1"]}
        ];
    }

    function test_appsButton(data) {
        workspace.screens = data.screens.map(name => ({name: name}));
        const windows = workspace.screens.map(output => makeWindow({output: output}));
        workspace.stackingOrder = windows;
        workspace.windowList = () => windows;
        const away = () => windows.filter(w => w.minimized).map(w => w.output.name).join();
        shortcuts["legion-show-home"]();
        compare(away(), data.away.join());
        shortcuts["legion-show-home"]();
        compare(away(), "");
    }

    function test_popOutVideo() {
        const video = makeWindow({caption: "Picture-in-Picture"});
        workspace.windowAdded(video);
        compare(video.maximizeMode, 0);
        verify(!video.noBorder);
    }

    function test_opensInFullScreen() {
        const film = makeWindow({});
        film.fullScreen = true;
        workspace.windowAdded(film);
        verify(!film.noBorder);
        film.fullScreen = false;
        compare(film.maximizeMode, 3);
        verify(film.noBorder);
    }

    function test_toAnotherScreen_data() {
        return [{tag: "keyboard stays", follows: false}, {tag: "keyboard follows", follows: true}];
    }

    function test_toAnotherScreen(data) {
        const other = {name: "HDMI-A-1"};
        app.maximizeMode = 0;
        showKeyboard(true);
        app.output = other;
        if (data.follows)
            keyboard.output = other;
        app.frameGeometry = {x: 1400, y: 100, width: 900, height: 400};
        app.outputChanged();
        showKeyboard(false);
        settled();
        compare(app.frameGeometry.x, 1400);
        compare(app.frameGeometry.height, 400);
    }

    function test_controllerScript() {
        const windows = [];
        run("../../controller/report-window.js", {
            workspace: workspace, callDBus: (...call) => { windows.push(call.slice(4).join(" ")); }
        });
        const show = w => { workspace.activeWindow = w; workspace.windowActivated(w); };
        const game = makeWindow({pid: 7, resourceClass: "game", desktopFileName: "org.game"});
        const panel = makeWindow({pid: 8, resourceClass: "panel", desktopFileName: "", normalWindow: false});
        show(makeWindow({pid: 9, transientFor: game}));
        show(panel);
        panel.fullScreen = true;
        show(panel);
        show(null);
        compare(windows.slice(1), ["7 game org.game", "0  ", "8 panel ", "0  "]);
    }

    function test_reportsOnlyApps() {
        workspace.activeWindow = makeWindow({normalWindow: false, desktopWindow: true});
        workspace.windowActivated(workspace.activeWindow);
        workspace.activeWindow = null;
        workspace.windowActivated(null);
        compare(reported, ["org.example.app", "", ""]);
    }

    function test_borderOnAnotherScreen() {
        verify(app.noBorder);
        app.output = {name: "HDMI-A-1"};
        app.outputChanged();
        verify(!app.noBorder);
    }
}
