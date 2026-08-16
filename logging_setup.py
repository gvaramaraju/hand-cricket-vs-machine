"""Shared logging: every run writes to both the terminal and a timestamped
file under logs/, so a session (especially a credit-spending --x2 run) can
be reviewed afterward instead of relying on what scrolled past live.

Both main.py and reactor_client.py log through the same logger name
("hand_cricket"), so background-thread output from the X2 bridge lands in
the same file as the main loop's output, in one interleaved timeline.
"""

import logging
import os
from datetime import datetime

LOG_DIR = os.path.join(os.path.dirname(__file__), "logs")


def setup_logging() -> tuple[logging.Logger, str]:
    os.makedirs(LOG_DIR, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    log_path = os.path.join(LOG_DIR, f"session_{stamp}.log")

    logger = logging.getLogger("hand_cricket")
    logger.setLevel(logging.DEBUG)
    logger.handlers.clear()  # safe to call more than once (e.g. re-import in a test)

    fmt = logging.Formatter(
        "%(asctime)s %(levelname)-7s [%(threadName)s] %(message)s", datefmt="%H:%M:%S"
    )

    file_handler = logging.FileHandler(log_path, mode="w", encoding="utf-8")
    file_handler.setLevel(logging.DEBUG)
    file_handler.setFormatter(fmt)
    logger.addHandler(file_handler)

    console_handler = logging.StreamHandler()
    console_handler.setLevel(logging.DEBUG)
    console_handler.setFormatter(fmt)
    logger.addHandler(console_handler)

    return logger, log_path
