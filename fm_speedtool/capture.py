"""Capture de la fenetre du jeu : version Windows (capture_win) ou Linux X11 (capture_x11).
Les deux offrent la meme chose : WindowCapture (grab, set_source, reset, hwnd, covered),
list_windows, list_windows_info (choix de la fenetre PS2) et preview (son apercu)."""

import sys

if sys.platform == "win32":
    from capture_win import (WindowCapture, list_devices_info, list_windows, list_windows_info,  # noqa: F401
                             preview)
else:
    from capture_x11 import WindowCapture, list_windows, list_windows_info, preview  # noqa: F401
