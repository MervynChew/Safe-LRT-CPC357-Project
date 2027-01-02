# Play the voice announcement with the built-in voice of the laptop

import logging
import os
import subprocess
import sys

log = logging.getLogger("safelrt.audio")

# Pass the text by environment variable so that the quotes in the message will not break the command
_WINDOWS_SPEAK = (
    "Add-Type -AssemblyName System.Speech;"
    "(New-Object System.Speech.Synthesis.SpeechSynthesizer).Speak($env:SAFELRT_SAY)"
)


# The voice runs separately so that the video will not get stuck
class Speaker:
    def __init__(self):
        self._proc = None

    @staticmethod
    def _command(text: str) -> list:
        if sys.platform == "win32":
            return ["powershell", "-NoProfile", "-NonInteractive", "-Command", _WINDOWS_SPEAK]
        return ["say" if sys.platform == "darwin" else "espeak", text]

    def say(self, text: str) -> None:
        self.stop()  # stop the old announcement first
        try:
            self._proc = subprocess.Popen(
                self._command(text), env={**os.environ, "SAFELRT_SAY": text},
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except OSError as e:  # the program still continues even if there is no sound
            log.warning("cannot play announcement: %s", e)

    def stop(self) -> None:
        if self._proc is not None and self._proc.poll() is None:
            self._proc.terminate()
        self._proc = None
