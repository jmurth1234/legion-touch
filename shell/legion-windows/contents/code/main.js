// SPDX-License-Identifier: GPL-2.0-or-later
// Needs kwinrc [Windows] OverlayVirtualKeyboardOnWindows=true, so that KWin
// does not resize windows itself and fight the positions set here.
const builtin = output => /^(eDP|LVDS|DSI)/.test(output.name);

// --- Maximize app windows on the built-in screen, and give them their border back on another one ---
const borderless = new Set(); // windows whose border was removed here

// Browsers show these as ordinary windows, with only the title to tell. Other languages have other titles.
function isPopOutVideo(w) {
    return /^picture[- ]in[- ]picture$/i.test(w.caption);
}

function isApp(w) {
    return w.normalWindow && !w.transient && !w.skipTaskbar && w.resourceClass !== "xwaylandvideobridge" && !isPopOutVideo(w);
}

function arrange(w) {
    if (!isApp(w) || w.fullScreen) return;
    if (!builtin(w.output)) {
        if (borderless.delete(w)) w.noBorder = false;
        return;
    }
    if (!w.maximizable) return;
    if (!w.noBorder) borderless.add(w);
    w.noBorder = true;
    w.setMaximize(true, true);
}

function watch(w) {
    if (!isApp(w)) return;
    if (w.fullScreen) {
        afterFullScreen(w, () => arrange(w));
    } else {
        arrange(w);
    }
    w.outputChanged.connect(() => arrange(w));
}

// --- Keep the focused window above the keyboard, clipping its top if needed ---
let keyboard = null;
let moved = null; // {w, output, before, target, floor}

function forget() {
    moved.w.frameGeometryChanged.disconnect(resized);
    moved = null;
}

function restore() {
    if (!moved) return;
    const {w, before} = moved;
    forget();
    if (w.deleted) return;
    if (!w.fullScreen) {
        fullSize(w, before);
        return;
    }
    // KWin will give it back the size that it had above the keyboard
    afterFullScreen(w, () => fullSize(w, before));
}

function afterFullScreen(w, action) {
    const left = () => {
        if (w.fullScreen) return;
        w.fullScreenChanged.disconnect(left);
        action();
        fit();
    };
    w.fullScreenChanged.connect(left);
}

function fullSize(w, before) {
    w.frameGeometry = w.maximizeMode === 3 ? workspace.clientArea(KWin.MaximizeArea, w) : before;
}

// The keyboard can blink when an app briefly drops its text field; don't resize the window for that.
const settle = new QTimer();
settle.interval = 250;
settle.singleShot = true;
settle.timeout.connect(() => {
    if (!keyboard || keyboard.hidden) restore();
});

// Some apps stop shrinking before the minimum size they announce; go by what they really do.
function resized() {
    if (moved.w.output !== moved.output) return fit();
    const height = moved.w.frameGeometry.height;
    if (height > moved.target.height + 1 && height < moved.before.height - 1) moved.floor = height;
    fit();
}

function fit() {
    const w = workspace.activeWindow;
    if (moved && moved.w.output !== moved.output) forget(); // its old place is on another screen now
    if (!keyboard || keyboard.hidden) {
        if (moved && !settle.active) {
            settle.start();
            // KWin has just asked the window to go back to full size, so ask again for this one
            if (!moved.w.fullScreen) moved.w.frameGeometry = moved.target;
        }
        return;
    }
    if (moved && moved.w !== w) restore();
    if (!w || w.fullScreen || w.desktopWindow || w.dock || w.specialWindow || w.output !== keyboard.output) return;
    const g = w.frameGeometry, top = keyboard.frameGeometry.y;
    const before = moved ? moved.before : {x: g.x, y: g.y, width: g.width, height: g.height};
    if (before.y + before.height <= top) return;
    const area = workspace.clientArea(KWin.MaximizeArea, w);
    // Shrink to the free space; a window that can't go that small slides up under the top bar.
    const height = Math.min(before.height, Math.max(top - area.y, w.minSize.height, moved ? moved.floor : 0));
    const y = top - height;
    if (!moved) {
        moved = {w: w, output: w.output, before: before, floor: 0};
        // A Wayland window drops a move sent along with a resize, so check again once it has resized.
        w.frameGeometryChanged.connect(resized);
    }
    moved.target = {x: g.x, y: y, width: g.width, height: height};
    if (Math.abs(g.y - y) > 1 || Math.abs(g.height - height) > 1)
        w.frameGeometry = moved.target;
}

function adopt(w) {
    if (!w.inputMethod) return;
    keyboard = w;
    w.hiddenChanged.connect(fit);
    w.frameGeometryChanged.connect(fit);
    w.closed.connect(() => {
        if (keyboard === w) keyboard = null;
        fit();
    });
    fit();
}

workspace.windowList().forEach(w => { watch(w); adopt(w); });
workspace.windowAdded.connect(w => { watch(w); adopt(w); });
workspace.windowRemoved.connect(w => {
    borderless.delete(w);
    if (moved && moved.w === w) moved = null;
});
workspace.windowActivated.connect(fit);

// --- Swipe up from anywhere along the bottom edge to show the dock ---
// The dock's own edge is one pixel high and only as wide as the dock, too small for a finger.
// Scripts can't show it, so press a shortcut that the dock's keyboard widget listens for.
registerShortcut("legion-show-dock", "Show Dock", "", () => {});
registerTouchScreenEdge(KWin.ElectricBottom, () =>
    callDBus("org.kde.kglobalaccel", "/component/kwin", "org.kde.kglobalaccel.Component", "invokeShortcut", "legion-show-dock"));

// --- App grid button: put the windows on the built-in screen away, or bring them back ---
// If that screen is off, as in a dock, it does so on all the others.
let putAway = [];
registerShortcut("legion-show-home", "Show App Grid", "", () => {
    const all = !workspace.screens.some(builtin);
    const open = workspace.stackingOrder.filter(w => w.normalWindow && !w.minimized && w.minimizable
        && (all || builtin(w.output)) && (w.onAllDesktops || w.desktops.includes(workspace.currentDesktop)));
    if (open.length > 0) {
        putAway = open;
        open.forEach(w => { w.minimized = true; });
    } else {
        const back = putAway.filter(w => w && !w.deleted && workspace.windowList().includes(w));
        putAway = [];
        back.forEach(w => { w.minimized = false; });
        if (back.length > 0) workspace.activeWindow = back[back.length - 1];
    }
});

// --- Tell the on-screen keyboard which app is in front, so that terminals get their own keys ---
function reportApp() {
    const w = workspace.activeWindow;
    const app = w && w.normalWindow ? String(w.desktopFileName || w.resourceClass) : ""; // none for the desktop and panels
    callDBus("local.legion.Keyboard", "/Keyboard", "local.legion.Keyboard", "setApp", app);
}
workspace.windowActivated.connect(reportApp);
workspace.windowAdded.connect(w => { if (w.inputMethod) reportApp(); }); // the keyboard has restarted
reportApp();
