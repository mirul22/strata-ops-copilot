"""Runs one command in its own process and dies at a chosen moment, without any
cleanup, the way a killed process does. Used by test_crash.py."""

import os
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from agent import actions, audit, graph, tools
from agent.__main__ import main

DIED = 9


def dies_after(module: Any, name: str) -> None:
    real: Callable[..., object] = getattr(module, name)

    def wrapper(*args: Any, **kwargs: Any) -> None:
        real(*args, **kwargs)
        os._exit(DIED)

    setattr(module, name, wrapper)


def dies_before(module: Any, name: str) -> None:
    setattr(module, name, lambda *args, **kwargs: os._exit(DIED))


def hangs_before(module: Any, name: str) -> None:
    def wrapper(*args: Any, **kwargs: Any) -> None:
        print("waiting", flush=True)
        time.sleep(60)

    setattr(module, name, wrapper)


MOMENTS: dict[str, Callable[[], None]] = {
    "never": lambda: None,
    "while waiting": lambda: hangs_before(graph, "interrupt"),
    "after drafting": lambda: dies_before(graph, "save_pending"),
    "after saving the action": lambda: dies_after(graph, "save_pending"),
    "after the approval": lambda: dies_before(graph, "apply"),
    "inside the ticket transaction": lambda: dies_after(tools, "insert_ticket"),
    "inside the approval transaction": lambda: dies_after(audit, "log"),
    "after the ticket": lambda: dies_after(actions, "create_ticket"),
}

if __name__ == "__main__":
    moment, out_dir, *command = sys.argv[1:]
    MOMENTS[moment]()
    main(command, Path(out_dir))
