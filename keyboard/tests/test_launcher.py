# SPDX-License-Identifier: GPL-3.0-only
"""Tests of the plasma-keyboard launcher, with stand-ins for both keyboards.

    python -m unittest discover -s keyboard/tests
"""
from pathlib import Path
import subprocess
import tempfile
import unittest

LAUNCHER = Path(__file__).resolve().parent.parent / "plasma-keyboard"


class Launcher(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.plasma = self.root / "plasma"
        self.launcher = self.root / "bin/plasma-keyboard"
        self.touch = self.root / "libexec/plasma-keyboard"
        self.program(self.plasma, "echo plasma $*")
        self.program(self.touch, "echo touch $*")
        self.program(self.launcher, LAUNCHER.read_text().replace("/usr/bin/plasma-keyboard", str(self.plasma)))
        (self.root / "built-for").write_text(self.run_launcher("--versions")[1])

    def program(self, path, text):
        path.parent.mkdir(exist_ok=True)
        path.write_text(text if text.startswith("#!") else f"#!/bin/bash\n{text}\n")
        path.chmod(0o755)

    def run_launcher(self, *arguments):
        result = subprocess.run([self.launcher, *arguments], text=True, capture_output=True, check=False,
                                env={"PATH": "/usr/bin:/bin", "XDG_RUNTIME_DIR": str(self.root)})
        return result.returncode, result.stdout

    def test_same_versions(self):
        self.assertEqual(self.run_launcher("--option"), (0, "touch --option\n"))

    def test_other_versions(self):
        (self.root / "built-for").write_text("libQt6Gui.so.6.0.0 1.0\n")
        self.assertEqual(self.run_launcher("--option"), (0, "plasma --option\n"))

    def test_keyboard_that_does_not_start(self):
        self.program(self.touch, "exit 1")
        code, output = self.run_launcher()
        self.assertLess(code, 0)  # a crash, after which KWin starts it again
        self.assertEqual(output, "")
        self.assertEqual(self.run_launcher(), (0, "plasma\n"))

    def test_new_install_gets_a_new_chance(self):
        self.program(self.touch, "exit 1")
        self.run_launcher()
        self.program(self.touch, "echo touch")
        (self.root / "legion-touch-failed").write_text("1\n")  # the time of another install
        self.assertEqual(self.run_launcher(), (0, "touch\n"))


if __name__ == "__main__":
    unittest.main()
