"""``sound`` — beep on the host computer. Works on Windows (winsound), macOS
(afplay) and Linux (paplay/aplay); falls back to the terminal bell and never raises."""

import logging
import os
import shutil
import subprocess
import sys

from .base import Action, register

log = logging.getLogger(__name__)

LINUX_SOUNDS = [
    "/usr/share/sounds/freedesktop/stereo/alarm-clock-elapsed.oga",
    "/usr/share/sounds/freedesktop/stereo/bell.oga",
    "/usr/share/sounds/alsa/Front_Center.wav",
]


def beep(frequency: int = 1000, duration_ms: int = 400) -> str:
    """Play a beep; returns the method used (for tests/logging)."""
    try:
        if sys.platform.startswith("win"):
            import winsound

            winsound.Beep(int(frequency), int(duration_ms))
            return "winsound"
        if sys.platform == "darwin" and shutil.which("afplay"):
            subprocess.Popen(["afplay", "/System/Library/Sounds/Ping.aiff"],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return "afplay"
        for player in ("paplay", "aplay"):
            if shutil.which(player):
                for snd in LINUX_SOUNDS:
                    if os.path.exists(snd) and (player == "paplay" or snd.endswith(".wav")):
                        subprocess.Popen([player, snd], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                        return player
    except Exception as exc:  # no audio device etc. — must not crash
        log.debug("beep failed: %s", exc)
    try:
        sys.stdout.write("\a")
        sys.stdout.flush()
    except Exception:
        pass
    return "bell"


@register
class SoundAction(Action):
    name = "sound"

    def run(self, event, params):
        cfg = self.ctx.get_config().sound
        method = beep(int(params.get("frequency", cfg.frequency)), int(params.get("duration_ms", cfg.duration_ms)))
        return {"method": method}
