# A touch desktop for the Legion Go on Plasma: keyboard, dock, app grid, window rules and controller switching.
# Maintainer: Jessica Murthick <https://github.com/jmurth1234>
# SPDX-License-Identifier: GPL-3.0-only
# Build and install from this folder with: makepkg -si
# It takes its own files from $startdir and not from source=(), as it is part of the repository that it builds.
# Plasma's own keyboard stays installed, and takes over if an update needs this rebuilt.
pkgname=legion-touch
pkgver=0.1
_plasma=6.8.4
pkgrel=4
pkgdesc="Touch desktop for the Legion Go on Plasma"
arch=(x86_64)
url="https://github.com/jmurth1234/legion-touch"
license=(GPL-3.0-only GPL-2.0-or-later LGPL-2.1-only CC-BY-SA-3.0 CC-BY-SA-4.0 LicenseRef-SCOWL Unicode-3.0)
depends=(plasma-keyboard plasma-workspace plasma-desktop kwin qt6-virtualkeyboard kirigami-addons kcmutils curl libnotify
         python-dbus python-gobject python-psutil python-yaml)
makedepends=(git cmake extra-cmake-modules wayland-protocols)
optdepends=('llama-cpp: word prediction'
            'inputplumber: switch the controller between mouse and gamepad'
            'steamos-manager: switch the controller between mouse and gamepad, from the CachyOS repositories')
source=("plasma-keyboard::git+https://invent.kde.org/plasma/plasma-keyboard.git#tag=v$_plasma")
sha256sums=(1637d1347167fe19bd892ec006f898a7cd97b3d896c37df297a6075b4767b4ad) # after a change to _plasma: updpkgsums
options=(!debug)
install=legion-touch.install

prepare() {
    local installed
    installed=$(cat /usr/lib/qt6/qml/org/kde/plasma/keyboard/lib/kde-qmlmodule.version)
    [ "$installed" = "$_plasma" ] || {
        echo "Plasma's keyboard is $installed, and this builds $_plasma. See 'After a Plasma or Qt update' in the README." >&2
        return 1
    }
    # makepkg keeps this copy between builds, with the files the patch added
    git -C plasma-keyboard clean -fdq
    git -C plasma-keyboard apply "$startdir/keyboard/plasma-keyboard.patch"
    cp "$startdir/keyboard/src/"* plasma-keyboard/src/
    cp "$startdir/keyboard/qml/"* plasma-keyboard/src/qml/
}

build() {
    cmake -S plasma-keyboard -B keyboard -DCMAKE_BUILD_TYPE=Release -DBUILD_TESTING=OFF -DCMAKE_INSTALL_PREFIX=/usr -Wno-dev
    cmake --build keyboard --target plasma-keyboard
    cmake -S "$startdir/settings" -B settings -DCMAKE_BUILD_TYPE=Release -DBUILD_TESTING=OFF -DCMAKE_INSTALL_PREFIX=/usr -Wno-dev
    cmake --build settings
}

check() {
    cmake -S "$startdir/keyboard/tests" -B tests -DCMAKE_BUILD_TYPE=Release
    cmake --build tests
    ctest --test-dir tests --output-on-failure
    python -B -m unittest discover -s "$startdir/controller/tests"
    python -B -m unittest discover -s "$startdir/setup/tests"
    python -B -m unittest discover -s "$startdir/keyboard/tests"
    QT_QPA_PLATFORM=offscreen QML_XHR_ALLOW_FILE_READ=1 /usr/lib/qt6/bin/qmltestrunner -input "$startdir/shell/tests"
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

    install -Dm644 -t "$share/legion-touch/keyboard" "$k/"{words,misspellings,fixes,emoji}.txt
    install -Dm755 -t "$pkgdir/usr/bin" "$k/legion-touch-prediction" "$startdir/setup/legion-touch-setup"
    install -Dm644 "$startdir/setup/layout.js" "$share/legion-touch/layout.js"
    install -Dm644 -t "$share/applications" "$k/legion-touch-keyboard.desktop"
    install -Dm644 "$k/login-screen.conf" "$pkgdir/usr/lib/systemd/user/plasma-login-kwin_wayland.service.d/legion-touch.conf"
    DESTDIR=$pkgdir cmake --install settings

    install -Dm644 -t "$share/licenses/legion-touch" "$startdir/LICENSE" "$k/"{words,emoji}-copyright.txt

    install -d "$share/plasma/plasmoids" "$share/kwin/scripts"
    cp -R --no-preserve=ownership "$startdir/shell/local.legion."* "$share/plasma/plasmoids/"
    cp -R --no-preserve=ownership "$startdir/shell/legion-windows" "$share/kwin/scripts/"
    chmod -R u=rwX,go=rX "$share/plasma/plasmoids" "$share/kwin/scripts" # a checkout can be private to its owner

    install -Dm644 -t "$lib/controller" "$startdir/controller/"*.{py,js,yaml}
    install -Dm644 -t "$pkgdir/usr/lib/systemd/user" "$startdir/controller/legion-touch-controller.service"

    f=$(find "$pkgdir" ! -type l \( ! -perm -o=r -o -type d ! -perm -o=x \))
    [ -z "$f" ] || { echo "Not readable by everyone: $f" >&2; return 1; }
}
