# SPDX-License-Identifier: GPL-3.0-only
"""Follows which layout Steam has active for the built-in controller, from Steam's own log.

Steam has no interface that tells this. It decides the profile only until KWin reports a window, or if the script for
that does not load. After that, it only tells pin.py that Steam went back to its desktop layout.
"""

from datetime import datetime
import os
from pathlib import Path
import re

import psutil

STEAM_PID = Path.home() / ".steam/steam.pid"
CONTROLLER_LOG = Path.home() / ".steam/steam/logs/controller.txt"
STEAM_DESKTOP = b"413080"  # Steam's own number for its desktop layout
OPENED = re.compile(rb"device opened for index (\d+)\.")
ACTIVATED = re.compile(rb"Queueing activation for controller: (\d+) app: (\d+)")


def steam_pid():
    try:
        pid = int(STEAM_PID.read_text())
        return pid if Path(f"/proc/{pid}/comm").read_bytes().strip() == b"steam" else None
    except (OSError, ValueError):
        return None


class SteamContext:
    def __init__(self):
        self.pid = self.inode = None
        self.offset = 0
        self.index = self.app = None
        self.legion_product = False
        self.failed = False

    def mode(self):
        """Returns "desktop" without Steam, "steam-desktop" if Steam uses its desktop layout, and "gamepad" otherwise."""
        pid = steam_pid()
        if pid is None:
            self.pid = None
            return "desktop"
        try:
            if self.pid != pid:
                self.start(pid)
            self.read()
            self.failed = False
        except (OSError, psutil.Error) as error:
            if not self.failed:
                print(f"Could not read which controller layout Steam uses: {error}")
            self.failed = True
            return "gamepad"
        return "steam-desktop" if self.app == STEAM_DESKTOP else "gamepad"

    def start(self, pid):
        """Another Steam has started, so what the log says before that no longer counts."""
        started = psutil.Process(pid).create_time()
        self.since = datetime.fromtimestamp(started).strftime("%Y-%m-%d %H:%M:%S").encode()
        self.pid = pid
        self.inode = self.index = self.app = None
        self.legion_product = False

    def read(self):
        """Reads the lines that are new in the log."""
        with CONTROLLER_LOG.open("rb") as log:
            stat = os.fstat(log.fileno())
            if self.inode != stat.st_ino or self.offset > stat.st_size:
                self.inode = stat.st_ino
                self.offset = 0
                self.app = None
            log.seek(self.offset)
            for line in log:
                if not line.endswith(b"\n"):
                    break
                self.offset += len(line)
                if line.startswith(b"[") and line[1:20] >= self.since:
                    self.consume(line)

    def consume(self, line):
        if b"] Client version:" in line:
            self.index = self.app = None
            self.legion_product = False
        elif b"Local Device Found" in line:
            self.legion_product = False
        elif b"Product:" in line:
            self.legion_product = line.split(b"Product:", 1)[1].strip() == b"Legion Go Controller"
        elif match := OPENED.search(line):
            if self.legion_product:
                self.index = match[1]
                self.app = None
            elif self.index == match[1]:
                self.index = self.app = None
            self.legion_product = False
        elif match := ACTIVATED.search(line):
            if match[1] == self.index:
                self.app = match[2]
