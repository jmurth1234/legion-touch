"""Track the binding Steam actually activates for the built-in Legion controller."""

from datetime import datetime
import os
from pathlib import Path
import re

import psutil


STEAM_PID = Path.home() / ".steam/steam.pid"
CONTROLLER_LOG = Path.home() / ".steam/steam/logs/controller.txt"
OPENED = re.compile(rb"device opened for index (\d+)\.")
ACTIVATED = re.compile(rb"Queueing activation for controller: (\d+) app: (\d+)")


class SteamContext:
    def __init__(self):
        self.pid = self.inode = None
        self.offset = 0
        self.index = self.app = None
        self.legion_product = False

    def mode(self):
        try:
            pid = int(STEAM_PID.read_text())
            if Path(f"/proc/{pid}/comm").read_bytes().strip() != b"steam":
                pid = None
        except (OSError, ValueError):
            pid = None
        if pid is None:
            self.pid = None
            return "desktop"

        try:
            if self.pid != pid:
                start = psutil.Process(pid).create_time()
                self.since = datetime.fromtimestamp(start).strftime("%Y-%m-%d %H:%M:%S").encode()
                self.pid = pid
                self.inode = self.index = self.app = None
                self.legion_product = False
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
        except (OSError, psutil.Error):
            return "gamepad"
        return "steam-desktop" if self.app == b"413080" else "gamepad"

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
