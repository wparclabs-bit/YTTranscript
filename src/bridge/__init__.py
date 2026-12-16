"""Modular UiBridge domains (M2.1). Each module defines one mixin class
composed onto UiBridge in src/ui_bridge.py; PyWebView reflection sees the
composed class, so the JS API surface is unchanged.
"""

from bridge.ai_bridge import AiBridge
from bridge.core import CoreBridge
from bridge.jobs_bridge import JobsBridge
from bridge.library_bridge import LibraryBridge
from bridge.media_bridge import MediaBridge
from bridge.recorder_bridge import RecorderBridge
from bridge.settings_bridge import SettingsBridge
from bridge.watchlist_bridge import WatchlistBridge

__all__ = [
    "AiBridge", "CoreBridge", "JobsBridge", "LibraryBridge", "MediaBridge",
    "RecorderBridge", "SettingsBridge", "WatchlistBridge",
]
