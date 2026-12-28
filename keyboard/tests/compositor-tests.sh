#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-only
# Types on the real keyboard in a small compositor made for tests, and checks what arrives in the text field.
# It extends plasma-keyboard's own test, and needs weston, qt6-wayland, the legion-touch package installed, and its build folder:
#   makepkg -si && keyboard/tests/compositor-tests.sh
set -euo pipefail
repo=$(cd "$(dirname "$0")/../.." && pwd)
source=$repo/src/plasma-keyboard
build=$repo/src/compositor-tests
lib=/usr/lib/legion-touch
patch=$repo/keyboard/tests/compositor-tests.patch
[ -d "$source" ] || { echo "$source is missing. Build the package in $repo first, with: BUILDDIR= makepkg -sfi" >&2; exit 1; }

# It may be there from the last run
git -C "$source" apply --reverse --check "$patch" 2>/dev/null || git -C "$source" apply "$patch"
cmake -S "$source" -B "$build" -DCMAKE_BUILD_TYPE=Release -DBUILD_TESTING=ON -DCMAKE_INSTALL_PREFIX=/usr -Wno-dev >/dev/null
cmake --build "$build" --parallel

files=$(mktemp -d)
trap 'rm -rf "$files"' EXIT
export PATH=$repo/keyboard/tests:$PATH # for the stand-in llama-server

run() { # with this language; plasma-keyboard's own tests use the Italian layout, and those of the additions the English one
    local dir=$files/$1 weston status=0
    mkdir -p "$dir"/{run,input,share/applications}; chmod 700 "$dir/run"
    printf '[Desktop Entry]\nType=Application\nName=Terminal\nExec=true\nCategories=System;TerminalEmulator;\n' \
        >"$dir/share/applications/test-terminal.desktop"
    export XDG_DATA_HOME=$dir/share
    export XDG_RUNTIME_DIR=$dir/run PLASMA_KEYBOARD_TEST_LOCALE=$1
    export LEGION_KEYBOARD_DATA=$dir/data LEGION_KEYBOARD_SYSFS=$dir/input LEGION_KEYBOARD_SHARED=$repo/keyboard
    export PLASMA_KEYBOARD_BINARY=$lib/libexec/plasma-keyboard # not the launcher, which could choose the other one
    export QML_IMPORT_PATH=$lib/qml LEGION_KEYBOARD_LAYOUTS=$lib/layouts
    weston --backend=headless --socket=tests >"$dir/weston.log" 2>&1 &
    weston=$!
    for _ in {1..50}; do [ -S "$XDG_RUNTIME_DIR/tests" ] && break; sleep 0.1; done
    WAYLAND_DISPLAY=tests QT_QPA_PLATFORM=wayland \
        timeout 180 dbus-run-session "$build/bin/mockinputmethodcompositor" >"$dir/log" 2>&1 || status=$?
    kill "$weston"
    grep -aE '^(PASS|FAIL|XFAIL|Totals|   (Actual|Expected))' "$dir/log" || tail -20 "$dir/log"
    return $status
}

run it_IT & italian=$!
run en_GB & english=$!
status=0
wait $italian || status=1
wait $english || status=1
exit $status
