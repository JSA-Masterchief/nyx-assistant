"""All of her tools. Importing this package registers them.

Tools reach shared state (memory, settings, the notifier) through CTX, which
the app fills in at startup and the tests fill with fakes.
"""
from __future__ import annotations

from typing import Callable


class Context:
    memory = None              # nyx.memory.Memory
    config = None              # nyx.config.Config
    notify: Callable[[str], None] = staticmethod(lambda text: None)
    return_focus = None        # () -> None: back to the window the person was using
    user_window = None         # () -> hwnd of that window
    last_opened = ""           # title of what she opened last ("switch to that tab")
    last_opened_kind = ""


CTX = Context()

from . import catalog  # noqa: E402,F401  (registers the tools)

__all__ = ["CTX", "Context", "catalog"]
