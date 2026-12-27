# Legion Touch

A touch desktop for the Lenovo Legion Go on regular KDE Plasma, without needing Steam.

![The keyboard, with suggestions above the keys](keyboard.png)

- **Keyboard**: an iPad-like layout with autocorrect, forgiving key hitboxes, word suggestions, emoji, and undo, redo and paste. Pull a key down for its symbol. Terminals get their own row with esc, tab, ctrl, alt and arrows. It stays out of the way while a real keyboard is plugged in.
- **Desktop**: a grid of apps with search and categories, a top bar, and a dock that appears when you swipe up from the bottom.
- **Windows**: apps open full screen and make room for the keyboard.
- **Controller**: a mouse on the desktop and a gamepad in games.
- **Login and lock screens**: the same keyboard, made shorter so the password box stays visible.

It is early, and has only been tested on one device: a Legion Go (83E1) with CachyOS, Plasma 6.8.4 and Qt 6.12.1. The word list and layout are British English.

## Install

On Arch or CachyOS, as your normal user:

```bash
git clone https://github.com/jmurth1234/legion-touch.git
cd legion-touch
makepkg -si
legion-touch-setup
```

`makepkg` builds and installs the package, which also puts the keyboard on Plasma's login screen. `legion-touch-setup` turns the desktop on for you. It asks before it replaces your panels, and saves your current settings first.

Keyboard settings are in System Settings, under Keyboard > Touch Keyboard.

Optional:

- `llama-cpp` for word prediction. Without it, suggestions come from the dictionary only.
- `inputplumber` and `steamos-manager` for controller switching.

## Remove

```bash
legion-touch-setup --undo
sudo pacman -R legion-touch
```

The first command puts back the panels and settings you had before.

## After a Plasma or Qt update

The keyboard is built for one version of Plasma and Qt. If they change, or it fails to start, Plasma's own keyboard takes over, so you are not left without one. Run `makepkg -si` again to get this one back.

After a new Plasma release, `_plasma` in `PKGBUILD` needs to match your version, and the patches may need updating.

## Privacy

Word prediction runs on the device with [llama.cpp](https://github.com/ggml-org/llama.cpp), and what you type is not sent anywhere. Passwords are never suggested, learned or given to the model. Prediction stops while a game is running.

The models are not included. `legion-touch-prediction` or the settings page downloads the one you choose from Hugging Face.

## What's where

- `keyboard/`: patches to KDE's [plasma-keyboard](https://invent.kde.org/plasma/plasma-keyboard) and to Qt Virtual Keyboard, the layouts, style, word list and prediction models
- `settings/`: the System Settings page
- `shell/`: the Plasma widgets and the KWin script
- `controller/`: switches the controller between mouse and gamepad through InputPlumber
- `setup/`: the setup command and panel layout

## Licence

GPL-3.0-only, see [LICENSE](LICENSE). Some files are also available under the terms in their own headers. The keyboard is based on work by the KDE community and The Qt Company. `words.txt` is made from the SCOWL British English dictionary, whose notices are in [words-copyright.txt](keyboard/words-copyright.txt).

Not affiliated with Lenovo, KDE or Apple.
