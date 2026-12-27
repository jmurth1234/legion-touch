// Run once by legion-touch-setup: a top bar, and a dock that hides.
panels().forEach(p => p.remove());

const bar = new Panel;
bar.location = "top";
bar.height = 40;
["local.legion.homebutton", "org.kde.plasma.panelspacer", "org.kde.plasma.systemtray", "org.kde.plasma.digitalclock"].forEach(w => bar.addWidget(w));

const dock = new Panel;
dock.location = "bottom";
dock.height = 64;
dock.lengthMode = "fit";
dock.floating = true;
dock.hiding = "autohide";
["org.kde.plasma.icontasks", "local.legion.keyboard"].forEach(w => dock.addWidget(w));
const home = dock.addWidget("org.kde.plasma.minimizeall");
home.currentConfigGroup = ["General"];
home.writeConfig("icon", "go-home-symbolic");
