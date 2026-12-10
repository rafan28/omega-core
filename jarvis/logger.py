import logging
import sys
from datetime import datetime
import os
from jarvis.paths import get_log_dir

LOG_DIR = get_log_dir()

def setup_logger(name="jarvis", log_to_file=True):
    """
    Set up a logger that writes to both console and file.
    
    Args:
        name: logger name
        log_to_file: whether to also write to a log file
    
    Returns:
        configured logger instance
    """
    logger = logging.getLogger(name)
    logger.setLevel(logging.DEBUG)

    # Don't add handlers if they already exist
    if logger.handlers:
        return logger

    # Format: timestamp | level | message
    formatter = logging.Formatter(
        "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S"
    )

    # Console handler (skip when running windowless in PyInstaller where sys.stdout is None)
    if sys.stdout is not None:
        console_handler = logging.StreamHandler(sys.stdout)
        console_handler.setLevel(logging.INFO)
        console_handler.setFormatter(formatter)
        logger.addHandler(console_handler)

    # File handler
    if log_to_file:
        os.makedirs(LOG_DIR, exist_ok=True)
        log_file = os.path.join(LOG_DIR, f"jarvis_{datetime.now().strftime('%Y%m%d')}.log")
        file_handler = logging.FileHandler(log_file, encoding="utf-8")
        file_handler.setLevel(logging.DEBUG)
        file_handler.setFormatter(formatter)
        logger.addHandler(file_handler)

    return logger


# Module-level logger instances
api_logger = setup_logger("jarvis.api")
tracker_logger = setup_logger("jarvis.tracker")
memory_logger = setup_logger("jarvis.memory")