# A touch desktop for the Legion Go on Plasma: keyboard, dock, app grid, window rules and controller switching.
# Build and install from this folder with: makepkg -si
# Plasma's own keyboard stays installed, and takes over if an update needs this rebuilt.
pkgname=legion-touch
pkgver=0.1
_plasma=6.8.4
pkgrel=3
pkgdesc="Touch desktop for the Legion Go on Plasma"
arch=(x86_64)
url="https://github.com/jmurth1234/legion-touch"
license=(GPL-3.0-only)
depends=(plasma-keyboard plasma-workspace kwin qt6-virtualkeyboard kirigami-addons kcmutils curl
         python-dbus python-gobject python-psutil python-yaml python-xlib)
makedepends=(git cmake extra-cmake-modules wayland-protocols)
optdepends=('llama-cpp: word prediction'
            'inputplumber: switch the controller between mouse and gamepad'
            'steamos-manager: switch the controller between mouse and gamepad')
source=("plasma-keyboard::git+https://invent.kde.org/plasma/plasma-keyboard.git#tag=v$_plasma")
sha256sums=(SKIP)
options=(!debug)

prepare() {
    # makepkg keeps this copy between builds, with the files the patch added
    git -C plasma-keyboard clean -fdq
    git -C plasma-keyboard apply "$startdir/keyboard/plasma-keyboard.patch"
}

build() {
    cmake -S plasma-keyboard -B keyboard -DCMAKE_BUILD_TYPE=Release -DBUILD_TESTING=OFF -DCMAKE_INSTALL_PREFIX=/usr -Wno-dev
    cmake --build keyboard --target plasma-keyboard
    cmake -S "$startdir/settings" -B settings -DCMAKE_BUILD_TYPE=Release -DBUILD_TESTING=OFF -DCMAKE_INSTALL_PREFIX=/usr -Wno-dev
    cmake --build settings
}

# Links everything in a folder except the named files
_link_except() {
    local from=$1 to=$2 f; shift 2
    install -d "$to"
    for f in "$from"/*; do [[ " $* " == *" ${f##*/} "* ]] || ln -s "$f" "$to/"; done
}

package() {
    local k=$startdir/keyboard lib=$pkgdir/usr/lib/legion-touch share=$pkgdir/usr/share
    local vk=/usr/lib/qt6/qml/QtQuick/VirtualKeyboard layouts=/usr/share/plasma/keyboard/layouts f
    local mine=$lib/qml/QtQuick/VirtualKeyboard
    install -Dm755 keyboard/bin/plasma-keyboard "$lib/libexec/plasma-keyboard"
    install -Dm755 "$k/plasma-keyboard" "$lib/bin/plasma-keyboard"
    "$lib/bin/plasma-keyboard" --versions > "$lib/built-for"

    # Qt's keyboard module with only the changed file replaced, and our style beside Plasma's
    _link_except $vk/Components "$mine/Components" Keyboard.qml qmldir
    grep -v '^prefer ' "$vk/Components/qmldir" > "$mine/Components/qmldir"
    patch -s -o "$mine/Components/Keyboard.qml" "$vk/Components/Keyboard.qml" "$k/Keyboard.qml.patch"
    chmod 644 "$mine/Components/Keyboard.qml" # patch leaves it readable by its owner only
    install -Dm644 -t "$mine/Styles/LegionTouch" "$k/style.qml"
    _link_except $layouts "$lib/layouts" fallback
    _link_except $layouts/fallback "$lib/layouts/fallback" main.qml symbols.qml
    install -m644 "$k/layouts/"*.qml "$lib/layouts/fallback/"

    install -Dm644 -t "$share/legion-touch/keyboard" "$k/"{words,fixes,emoji}.txt
    install -Dm755 -t "$pkgdir/usr/bin" "$k/legion-touch-prediction" "$startdir/setup/legion-touch-setup"
    install -Dm644 "$startdir/setup/layout.js" "$share/legion-touch/layout.js"
    install -Dm644 -t "$share/applications" "$k/legion-touch-keyboard.desktop"
    install -Dm644 "$k/login-screen.conf" "$pkgdir/usr/lib/systemd/user/plasma-login-kwin_wayland.service.d/legion-touch.conf"
    DESTDIR=$pkgdir cmake --install settings

    install -Dm644 -t "$share/licenses/legion-touch" "$startdir/LICENSE" "$k/words-copyright.txt"

    install -d "$share/plasma/plasmoids" "$share/kwin/scripts"
    cp -r --no-preserve=ownership "$startdir/shell/local.legion."* "$share/plasma/plasmoids/"
    cp -r --no-preserve=ownership "$startdir/shell/legion-windows" "$share/kwin/scripts/"

    install -Dm644 -t "$lib/controller" "$startdir/controller/"*.{py,js,yaml}
    install -Dm644 -t "$pkgdir/usr/lib/systemd/user" "$startdir/controller/legion-touch-controller.service"

    f=$(find "$pkgdir" ! -type l \( ! -perm -o=r -o -type d ! -perm -o=x \))
    [ -z "$f" ] || { echo "Not readable by everyone: $f" >&2; return 1; }
}
