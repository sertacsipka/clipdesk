from __future__ import annotations

import sys

from .base import Hotkey, LiveTypingHook, Platform, hotkey_label, parse_hotkey


def get_platform() -> Platform:
    if sys.platform == "darwin":
        from .macos import MacPlatform
        return MacPlatform()
    if sys.platform == "win32":
        from .windows import WindowsPlatform
        return WindowsPlatform()
    return Platform()


__all__ = ["Hotkey", "LiveTypingHook", "Platform", "get_platform", "hotkey_label", "parse_hotkey"]
