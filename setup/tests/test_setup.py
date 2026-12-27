# SPDX-License-Identifier: GPL-3.0-only
"""Tests of legion-touch-setup with stand-ins for the commands that would change the desktop.

    python -m unittest discover -s setup/tests
"""
from pathlib import Path
import subprocess
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
SETUP = HERE.parent / "legion-touch-setup"
LAYOUT = "plasma-org.kde.plasma.desktop-appletsrc"
WIDGET = "[Containments][1][Applets][2]\nplugin=org.kde.plasma.folder\n"  # a folder on the desktop, which must stay
OLD_LAYOUT = f"[Containments][1]\nplugin=org.kde.plasma.folder\n\n{WIDGET}"
# Plasma's shell adds the top bar when it runs the layout script
STAND_INS = {
    "kreadconfig6": """[[ $* == *Enabled ]] && echo "$EFFECTS" && exit
        [[ $* == *TouchBorder* ]] && echo "$EDGES" || echo old.desktop""",
    "systemctl": '[[ $* == *is-active* ]] && exit ${NO_INPUTPLUMBER:-0}; exit 0',
    "kwriteconfig6": 'echo "${*: -2}" >> "$XDG_CONFIG_HOME/kwinrc"',
    "sleep": "",
    "id": 'echo "${IN_GROUPS-wheel me}"',
    "cp": '[ -n "$NO_SPACE" ] && [[ $1 == *appletsrc ]] && exit 1; exec /usr/bin/cp "$@"',
    "legion-touch-prediction": "",
    "busctl": f"""[[ $* == *evaluateScript* && -n $NO_SHELL ]] && exit 1
        [[ $* == *desktops* ]] && echo 's "1"' && exit
        [[ $* == *evaluateScript* ]] && echo plugin=local.legion.homebutton >> "$XDG_CONFIG_HOME/{LAYOUT}"; exit 0""",
}


class Setup(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.config = self.folder / "config"
        self.saved = self.folder / "state/legion-touch/before"
        self.calls = self.folder / "calls"
        programs = self.folder / "bin"
        for path in (self.config, programs):
            path.mkdir()
        for name, does in STAND_INS.items():
            program = programs / name
            program.write_text(f'#!/bin/bash\necho "{name} $*" >> "{self.calls}"\n{does}\n')
            program.chmod(0o755)
        (self.folder / "layout.js").write_text("// layout")
        script = SETUP.read_text()
        for path in ("/usr/share/legion-touch/layout.js", "/sys/class/dmi/id/product_name",
                     "/usr/share/steamos-manager/devices/legion-go-series.toml"):
            script = script.replace(path, str(self.folder / Path(path).name))
        self.model = self.folder / "product_name"
        self.model.write_text("83E1\n")
        (programs / "setup").write_text(script)
        self.environment = {
            "PATH": f"{programs}:/usr/bin:/bin", "HOME": str(self.folder), "XDG_CONFIG_HOME": str(self.config),
            "XDG_STATE_HOME": str(self.folder / "state"), "XDG_DATA_HOME": str(self.folder / "data"),
        }
        self.script = programs / "setup"
        (self.config / LAYOUT).write_text(OLD_LAYOUT)
        (self.config / "kwinrc").write_text("[Old]\n")

    def run_setup(self, *arguments, answers="", **environment):
        self.calls.write_text("")
        result = subprocess.run(["bash", self.script, *arguments], input=answers, text=True, capture_output=True, check=False,
                                env={**self.environment, **environment})
        return result.returncode, self.calls.read_text()

    def layout(self):
        return (self.config / LAYOUT).read_text()

    def test_on_and_off(self):
        self.assertEqual(self.run_setup("-y")[0], 0)
        self.assertIn("plugin=local.legion.home\n", self.layout())
        self.assertIn(WIDGET, self.layout())
        self.assertIn("plugin=local.legion.homebutton\n", self.layout())
        self.assertEqual((self.saved / LAYOUT).read_text(), OLD_LAYOUT)
        code, calls = self.run_setup("--undo", "-y")
        self.assertEqual(code, 0)
        calls = calls.splitlines()
        started = calls.index("kwriteconfig6 --file kwinrc --group Wayland --key InputMethod old.desktop")
        self.assertIn("ConfigChanged", calls[started + 1])
        self.assertEqual(self.layout(), OLD_LAYOUT)
        self.assertFalse(self.saved.exists())
        kept, = self.saved.parent.glob("undone-*/kwinrc")
        self.assertIn("InputMethod /usr/share/applications/legion-touch-keyboard.desktop\n", kept.read_text())

    def test_settings_that_are_links(self):
        dotfiles = self.folder / "dotfiles"
        dotfiles.mkdir()
        for name in (LAYOUT, "kwinrc"):
            (self.config / name).rename(dotfiles / name)
            (self.config / name).symlink_to(f"../dotfiles/{name}")
        self.run_setup("-y")
        self.assertIn("plugin=local.legion.home\n", (dotfiles / LAYOUT).read_text())
        self.run_setup("--undo", "-y")
        for name, before in ((LAYOUT, OLD_LAYOUT), ("kwinrc", "[Old]\n")):
            self.assertTrue((self.config / name).is_symlink())
            self.assertTrue((dotfiles / name).read_text().startswith(before))
            self.assertNotIn("legion", (dotfiles / name).read_text())
        kept, = self.saved.parent.glob(f"undone-*/{LAYOUT}")
        self.assertIn("plugin=local.legion.home\n", kept.read_text())

    def test_effects_that_are_off(self):
        self.assertIn("loadEffect s overview", self.run_setup("-y")[1].replace("unloadEffect", ""))
        self.assertNotIn("loadEffect s overview", self.run_setup("-y", EFFECTS="false")[1].replace("unloadEffect", ""))

    def test_only_the_bottom_edge_is_cleared(self):
        written = "kwriteconfig6 --file kwinrc --group Effect-overview --key TouchBorderActivate"
        for edges, expected in (("4", "9"), ("2,4", "2"), ("4,6", "6"), ("2,4,6", "2,6"), ("6", None), ("", None)):
            with self.subTest(edges=edges):
                calls = self.run_setup("-y", EDGES=edges)[1].splitlines()
                self.assertEqual([call for call in calls if call.startswith(written)], [f"{written} {expected}"] if expected else [])

    def test_edges_stay_without_the_dock(self):
        calls = self.run_setup(answers="n\n", EDGES="4")[1]
        self.assertNotIn("TouchBorder", calls)
        self.assertNotIn("TouchEdges", calls)

    def test_second_run_keeps_layout_and_saved_settings(self):
        self.run_setup("-y")
        code, calls = self.run_setup("-y")
        self.assertEqual(code, 0)
        self.assertNotIn("evaluateScript", calls)
        self.assertEqual((self.saved / LAYOUT).read_text(), OLD_LAYOUT)

    def test_shell_that_does_not_start(self):
        code, calls = self.run_setup("-y", NO_SHELL="1")
        self.assertNotEqual(code, 0)
        self.assertIn("systemctl --user start plasma-plasmashell.service", calls)
        self.assertEqual(self.run_setup("-y")[0], 0)
        self.assertIn("plugin=local.legion.homebutton\n", self.layout())

    def test_disk_that_is_full(self):
        code, calls = self.run_setup("-y", NO_SPACE="1")
        self.assertNotEqual(code, 0)
        self.assertFalse(self.saved.exists())
        self.assertIn("systemctl --user start plasma-plasmashell.service", calls)
        self.assertEqual(self.run_setup("-y")[0], 0)
        self.assertEqual((self.saved / LAYOUT).read_text(), OLD_LAYOUT)

    def test_controller(self):
        enable = "systemctl --user enable --now legion-touch-controller.service"
        self.assertNotIn(enable, self.run_setup("-y")[1])  # without steamos-manager
        (self.folder / "legion-go-series.toml").write_text("")
        self.assertIn(enable, self.run_setup("-y")[1])
        self.assertNotIn(enable, self.run_setup("-y", NO_INPUTPLUMBER="3")[1])
        self.assertNotIn(enable, self.run_setup("-y", IN_GROUPS="me wheels")[1])
        self.assertIn(enable, self.run_setup("-y", IN_GROUPS="me inputplumber")[1])
        self.model.write_text("83L3\n")  # a Legion Go S
        self.assertNotIn(enable, self.run_setup("-y")[1])

    def test_nobody_answers(self):
        self.assertEqual(self.run_setup()[0], 0)
        self.assertEqual(self.layout(), OLD_LAYOUT)

    def test_answers(self):
        self.run_setup(answers="n\n")
        self.assertEqual(self.layout(), OLD_LAYOUT)
        self.run_setup(answers="\n")
        self.assertIn("plugin=local.legion.homebutton\n", self.layout())

    def test_replaced_panels_are_kept(self):
        self.run_setup(answers="n\n")
        (self.config / LAYOUT).write_text(OLD_LAYOUT + "\n[Mine]\n")
        self.run_setup(answers="y\n")
        copies = [path.read_text() for path in self.saved.parent.glob(f"replaced-*/{LAYOUT}")]
        self.assertEqual(copies, [OLD_LAYOUT + "\n[Mine]\n"])

    def test_nothing_to_undo(self):
        self.assertEqual(self.run_setup("--undo", "-y")[0], 1)
        self.assertEqual(self.layout(), OLD_LAYOUT)

    def test_unknown_option(self):
        code, calls = self.run_setup("--help")
        self.assertEqual((code, calls), (2, ""))


if __name__ == "__main__":
    unittest.main()
