# Legion Touch

A touch desktop for the Lenovo Legion Go on regular KDE Plasma. Only the gamepad in games needs Steam.

![The desktop: a grid of apps, with search above it and a top bar](desktop.jpg)

![A text editor with the keyboard below it, and suggestions above the keys](keyboard.png)

These are from a Plasma session on a virtual screen with the size of the Legion Go S (1920 × 1200), not from the device.

- **Keyboard**: an iPad-like layout with autocorrect, forgiving key hitboxes, word suggestions, emoji, and undo, redo and paste. Pull a key down for its symbol. Terminals get their own row with esc, tab, ctrl, alt and arrows. It stays out of the way while a real keyboard is plugged in. Some mice and wireless receivers count as a keyboard too, and a setting turns this off.
- **Desktop**: a grid of apps with search and categories, a top bar, and a dock that appears when you swipe up from the bottom.
- **Windows**: apps open full screen and make room for the keyboard. The Apps button puts the windows on the built-in screen away, or those on all screens if that one is off, and brings them back.
- **Controller**: a mouse on the desktop and a gamepad in games. Only on the first Legion Go (83E1), not on the Go S or Go 2. Games must be started from Steam. See [Controller](#controller).
- **Login and lock screens**: the same keyboard, made shorter so the password box stays visible. The login screen must be Plasma Login Manager, as SDDM starts its own keyboard.

It is early, and has only been used on one device: a Legion Go (83E1) with CachyOS, Plasma 6.8.4 and Qt 6.12.1. The layout is British English, and correction works in English only.

## Install

On Arch or CachyOS with Plasma 6.8.4, as your normal user:

```bash
git clone https://github.com/jmurth1234/legion-touch.git
cd legion-touch
makepkg -si
legion-touch-setup
```

`makepkg` builds, tests and installs the package. This also puts the keyboard on the login screen of Plasma Login Manager. `legion-touch-setup` turns the desktop on for you. It asks before it replaces your panels, and saves your current settings first. With the new panels, a swipe up from the bottom shows the dock instead of the window overviews or actions that you had there. If you gave the bottom edge to another effect or script, such as Cube, take it off yourself in System Settings. With `-y` it asks nothing, and if `llama-cpp` is installed it downloads the prediction model that suits the device (at most 378 MB).

Keyboard settings are in System Settings, under Keyboard > Touch Keyboard.

Two parts need more packages. Install them first, or run `legion-touch-setup` again after you install them. That also repeats its window and keyboard settings, but keeps your panels while the Apps button is in the top bar. If it is not, setup offers to replace them again, and first copies them to `~/.local/state/legion-touch/replaced-<date>`:

- Word prediction needs `llama-cpp`. Without it, suggestions come from the dictionary only.
- Controller switching needs `inputplumber` and `steamos-manager`. The second is in the CachyOS repositories, but not in Arch's. Start InputPlumber with `sudo systemctl enable --now inputplumber`. Your user must be in the group `wheel` or `inputplumber`, or setup tells you how to join.

## Typing

Correction and suggestions work in English only. Most search and name boxes are corrected too, because apps do not reliably say which ones should not be. A space, Return, or punctuation other than a hyphen or slash corrects the word. Backspace undoes that right after a space or punctuation, but not after Return. A word that the keyboard does not know can turn into a similar one. If you undo that twice, the keyboard learns your word.

The layout is British English. The word list puts British spelling first ("realise" before "realize"). It accepts American spelling such as "color", but does not suggest most of it. Some, such as "sulfur" and "analog", are in the British dictionary too, so the keyboard suggests them.

It accepts swear words and slurs, but does not suggest them or correct to them. You can change this in the settings: block all, block slurs only, or block nothing. The lists are in [slurs.txt](keyboard/slurs.txt) and [swear-words.txt](keyboard/swear-words.txt), and the dictionary marks a few more swear words.

## Controller

If a game loses the gamepad while the device sleeps, the service reconnects it a few seconds after waking. The game can pause for that. This has been tested with small test programs, but not yet with a real game.

On the desktop, the right stick moves the pointer, RT is left click, LT is right click, A is Enter, B is Esc, X is Tab, Y is Meta, LB and RB are Page Up and Page Down, and the D-pad is the arrow keys.

The gamepad is presented as SteamOS does it, which only Steam can read, so games must be started from Steam. Add other games to Steam first. While Steam is not running, the controller stays a mouse. While it is running, other Windows programs count as games too, such as installers and store launchers. So do native apps that call themselves games, except board, card, logic and strategy games. Use it with one Plasma session at a time: after Switch User, the controller can stay in the wrong mode.

## Remove

```bash
legion-touch-setup --undo
sudo pacman -R legion-touch
```

Keep this order, and then log out and in. Without the first command, Plasma would look for a keyboard and widgets that are gone. If that happened, install the package again and start over.

The first command puts back the panel and window settings from before the setup, so it also takes back changes that you made to them since. It keeps the current ones in `~/.local/state/legion-touch/undone-<date>`. Your learned words, prediction models and old settings stay. To delete those too:

```bash
rm -r ~/.local/share/legion-keyboard ~/.config/legion-keyboardrc ~/.local/state/legion-touch
```

## After a Plasma or Qt update

The keyboard is built for one version of Plasma and Qt. If they change, or it fails to start, Plasma's own keyboard takes over, so you are not left without one. To get this one back, build it again in the `legion-touch` folder:

```bash
git pull
makepkg -Csfi
```

Then log out and in, because KWin keeps the standard keyboard until then.

For a new Plasma release, `_plasma` in `PKGBUILD` must match your version. If this repository does not have that version yet, change it yourself and run `updpkgsums` from the `pacman-contrib` package. Before the next `git pull`, undo that with `git checkout PKGBUILD`. The patches may then need changes too.

## Privacy

What you type is not sent anywhere. If you insist on your own spelling of a word twice, for example when you undo its correction, the keyboard saves that word on the device in `~/.local/share/legion-keyboard/learned.txt`. You can see and delete these words in the settings. Word prediction runs on the device with [llama.cpp](https://github.com/ggml-org/llama.cpp). It stops while a game is running. To notice a game, the keyboard looks at the names and command lines of all your running programs before it starts the model, and every 3 seconds while the model runs. It does not store them or send them anywhere.

In password fields the keyboard does not suggest, correct, learn or keep anything, and gives nothing to the model. It must know that a field is a password for this, and not every app says so. X11 apps, such as Steam, say nothing about their fields. The keyboard then does not show, correct or learn what you type, but it can still move a tap between two keys to the likelier letter. If you make a password visible, the field stays private until you leave it or the app resets it.

The models are not included. `legion-touch-prediction` or the settings page downloads the one you choose from Hugging Face, and `legion-touch-setup -y` chooses for you.

The controller service reads two logs that Steam keeps on your device. `gameprocess_log.txt` says which game a window belongs to, and `controller.txt` says which controller layout Steam uses. To recognise games, it also reads the command line and environment of the program in front and of those that started it, and uses only the program names and Steam's app ID from them. If the normal Steam package is not running, it can also look through the names of your running programs for Steam. It looks for them where the normal Steam package puts them. Steam from Flatpak is not supported: only windows that name their game are recognised, Steam does not get their controller layout, and it can act on the controls on the desktop too.

## What's where

- `keyboard/`: the touch typing code in `src/` and `qml/`, patches that connect it to KDE's [plasma-keyboard](https://invent.kde.org/plasma/plasma-keyboard) and add larger hit areas and pull-down symbols to Qt Virtual Keyboard, the layouts, the style, the word list and the script that downloads prediction models
- `settings/`: the System Settings page
- `shell/`: the Plasma widgets and the KWin script
- `controller/`: switches the controller between mouse and gamepad through InputPlumber
- `setup/`: the setup command and panel layout

## Tests

`makepkg` runs the unit tests, and tests the KWin scripts with made-up windows. A second set starts the real keyboard in a small test compositor, taps on it, and checks the text that arrives. It needs `weston`, `qt6-wayland`, the installed package and the `src` folder that `makepkg` leaves here, so do not use `makepkg -c` or `BUILDDIR`. It uses a stand-in for the prediction model:

```bash
keyboard/tests/compositor-tests.sh
```

## Licence

GPL-3.0-only, see [LICENSE](LICENSE), except for files that name another licence at the top. The Plasma widgets, KWin script and settings page are GPL-2.0-or-later.

The keyboard is based on work by the KDE community and The Qt Company. `words.txt` combines the SCOWL dictionaries with word counts from [wordfreq](https://github.com/rspeer/wordfreq), which are CC BY-SA 4.0. `misspellings.txt` comes from [codespell](https://github.com/codespell-project/codespell), and is CC BY-SA 3.0. The notices are in [words-copyright.txt](keyboard/words-copyright.txt), and `make-words.py` makes both files again. `emoji.txt` lists the emoji of Unicode's `emoji-test.txt` 17.0, without skin tones, see [emoji-copyright.txt](keyboard/emoji-copyright.txt). `desktop.jpg` shows the Plasma wallpaper [Hanabi](https://invent.kde.org/plasma/breeze/-/tree/v6.8.4/wallpapers/Next) by Krystian Zajdel, and is under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/).

Not affiliated with Lenovo, KDE or Apple.
