// Needs kwinrc [Windows] OverlayVirtualKeyboardOnWindows=true, so that KWin
// does not resize windows itself and fight the positions set here.
const builtin = output => /^(eDP|LVDS|DSI)/.test(output.name);

// --- Maximize app windows on the built-in screen; leave other screens alone ---
function isApp(w) {
    return w.normalWindow && !w.transient && !w.skipTaskbar && w.resourceClass !== "xwaylandvideobridge";
}

function arrange(w) {
    if (!isApp(w) || w.fullScreen) return;
    if (!builtin(w.output)) {
        w.noBorder = false;
        return;
    }
    if (!w.maximizable) return;
    w.noBorder = true;
    w.setMaximize(true, true);
}

function watch(w) {
    if (!isApp(w)) return;
    arrange(w);
    w.outputChanged.connect(() => arrange(w));
}

// --- Keep the focused window above the keyboard, clipping its top if needed ---
let keyboard = null;
let moved = null; // {w, before, target}

function restore() {
    if (!moved) return;
    const {w, before} = moved;
    moved = null;
    w.frameGeometryChanged.disconnect(resized);
    if (w.deleted || w.fullScreen) return;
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
    const height = moved.w.frameGeometry.height;
    if (height > moved.target.height + 1 && height < moved.before.height - 1) moved.floor = height;
    fit();
}

function fit() {
    const w = workspace.activeWindow;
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
        moved = {w: w, before: before, floor: 0};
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
workspace.windowRemoved.connect(w => { if (moved && moved.w === w) moved = null; });
workspace.windowActivated.connect(fit);

// --- Swipe up from anywhere along the bottom edge to show the dock ---
// The dock's own edge is one pixel high and only as wide as the dock, too small for a finger.
// Scripts can't show it, so press a shortcut that the dock's keyboard widget listens for.
registerShortcut("legion-show-dock", "Show Dock", "", () => {});
registerTouchScreenEdge(KWin.ElectricBottom, () =>
    callDBus("org.kde.kglobalaccel", "/component/kwin", "org.kde.kglobalaccel.Component", "invokeShortcut", "legion-show-dock"));

// --- App grid button: put the windows on the built-in screen away, or bring them back ---
let putAway = [];
registerShortcut("legion-show-home", "Show App Grid", "", () => {
    const open = workspace.stackingOrder.filter(w => w.normalWindow && !w.minimized && w.minimizable
        && builtin(w.output) && (w.onAllDesktops || w.desktops.includes(workspace.currentDesktop)));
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
    if (w && w.normalWindow)
        callDBus("local.legion.Keyboard", "/Keyboard", "local.legion.Keyboard", "setApp", String(w.desktopFileName || w.resourceClass));
}
workspace.windowActivated.connect(reportApp);
workspace.windowAdded.connect(w => { if (w.inputMethod) reportApp(); }); // the keyboard has restarted
reportApp();
