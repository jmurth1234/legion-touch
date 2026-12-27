// SPDX-License-Identifier: GPL-3.0-only
// Tells the controller service which window is in front. Loaded by focus.py.
function report() {
    let w = workspace.activeWindow;
    while (w && w.transientFor) w = w.transientFor;
    if (w && !w.normalWindow && !w.fullScreen) w = null; // the desktop, a panel or a popup
    callDBus("local.Legion.Controller", "/local/Legion/Controller", "local.Legion.Controller", "Focus",
             w ? w.pid : 0, w ? String(w.resourceClass) : "", w ? String(w.desktopFileName) : "");
}
workspace.windowActivated.connect(report);
report();
