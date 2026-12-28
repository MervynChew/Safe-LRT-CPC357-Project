"""Spoken announcements through the text-to-speech voice of the operating system (works offline)."""

import logging
import os
import subprocess
import sys

log = logging.getLogger("safelrt.audio")

# The text travels in an environment variable, so quotes in a message cannot break the command.
_WINDOWS_SPEAK = (
    "Add-Type -AssemblyName System.Speech;"
    "(New-Object System.Speech.Synthesis.SpeechSynthesizer).Speak($env:SAFELRT_SAY)"
)


class Speaker:
    """Speaks in a separate process, so the video loop never waits for the audio."""

    def __init__(self):
        self._proc = None

    @staticmethod
    def _command(text: str) -> list:
        if sys.platform == "win32":
            return ["powershell", "-NoProfile", "-NonInteractive", "-Command", _WINDOWS_SPEAK]
        return ["say" if sys.platform == "darwin" else "espeak", text]

    def say(self, text: str) -> None:
        self.stop()                      # a newer announcement replaces one still being spoken
        try:
            self._proc = subprocess.Popen(
                self._command(text), env={**os.environ, "SAFELRT_SAY": text},
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except OSError as e:             # no audio must never stop the monitoring
            log.warning("cannot play announcement: %s", e)

    def stop(self) -> None:
        if self._proc is not None and self._proc.poll() is None:
            self._proc.terminate()
        self._proc = None
