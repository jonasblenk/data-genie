from __future__ import annotations

import logging
import sys


def configure_worker_logging(*, level_name: str = "INFO") -> None:
    level = getattr(logging, level_name.upper(), logging.INFO)
    worker_logger = logging.getLogger("data_genie")
    worker_logger.setLevel(level)
    worker_logger.propagate = False

    handler_name = "data_genie_worker_console"
    console_handler = next(
        (handler for handler in worker_logger.handlers if handler.get_name() == handler_name),
        None,
    )
    if console_handler is None:
        console_handler = logging.StreamHandler(sys.stdout)
        console_handler.set_name(handler_name)
        console_handler.setFormatter(
            logging.Formatter("%(levelname)s %(name)s %(message)s")
        )
        worker_logger.addHandler(console_handler)

    console_handler.setLevel(level)
