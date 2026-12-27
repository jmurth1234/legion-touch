"""Serialize Steam URL calls so a late completion cannot replace a newer choice."""
import os
import subprocess
from pathlib import Path
from time import monotonic
from gi.repository import GLib


class Pin:
    def __init__(self):
        self.path = Path(os.environ['XDG_RUNTIME_DIR']) / 'legion-controller-pin'
        self.process = None
        self.wanted = self.sent = 0
        self.last = self.retry = 0
        self.pid = None
        self.retries = 0

    def sync(self, steam, aid):
        if self.pid != steam.pid:
            self.pid = steam.pid
            self.sent = 0
            if self.pid and self.path.exists():
                try:
                    pid, value = self.path.read_text().split()
                    if int(pid) == self.pid:
                        self.sent = int(value)
                except (ValueError, OSError):
                    pass
        if self.wanted != aid:
            self.retries = 0
            self.retry = 0
        self.wanted = aid
        if not steam.pid or self.process:
            return
        now = monotonic()
        if self.sent == aid:
            # A newly created game window can undo Steam's initial selection.
            if not (aid and steam.app == b'413080' and now - self.last >= 4 and self.retries < 2):
                return
            self.retries += 1
        if now < self.retry:
            return
        self.start()

    def start(self):
        self.last = monotonic()
        self.inflight = self.wanted
        self.target_pid = self.pid
        if self.inflight:
            self.path.write_text(f'{self.pid} {self.inflight}\n')
        self.process = subprocess.Popen(['/usr/bin/timeout', '6', '/usr/bin/steam',
            f'steam://forceinputappid/{self.inflight}'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        GLib.timeout_add(80, self.poll)

    def poll(self):
        result = self.process.poll()
        if result is None:
            return True
        self.process = None
        if self.pid == self.target_pid:
            if result == 0:
                self.sent = self.inflight
                print(f'Steam Input selection: {self.sent or "automatic"}')
                if not self.sent:
                    self.path.unlink(missing_ok=True)
            else:
                print(f'Steam URL returned {result}, retrying later.')
                self.retry = monotonic() + 8
                if self.inflight:
                    self.sent = -1
            if self.wanted != self.inflight:
                self.start()
        return False

    def close(self):
        if self.process:
            self.process.wait(timeout=8)
        if self.pid and self.path.exists() and Path(f'/proc/{self.pid}/comm').exists():
            result = subprocess.run(['/usr/bin/timeout', '6', '/usr/bin/steam',
                'steam://forceinputappid/0'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            if not result.returncode:
                self.path.unlink(missing_ok=True)
