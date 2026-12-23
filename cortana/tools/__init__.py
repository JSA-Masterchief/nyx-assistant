"""All of Cortana's tools. Importing this package registers them.

Tools reach shared state (memory, settings, the notifier) through CTX, which
the app fills in at startup and the tests fill with fakes.
"""
from __future__ import annotations

from typing import Callable


class Context:
    memory = None              # cortana.memory.Memory
    config = None              # cortana.config.Config
    notify: Callable[[str], None] = staticmethod(lambda text: None)


CTX = Context()

from . import catalog  # noqa: E402,F401  (registers the tools)

__all__ = ["CTX", "Context", "catalog"]
