import logging

from staffai.core.config import settings


LOG_FORMAT = "%(asctime)s | %(levelname)s | %(name)s | %(message)s"
LOG_DATE_FORMAT = "%Y-%m-%d %H:%M:%S"


def setup_logging(log_level: str | None = None) -> logging.Logger:
    level_name = (log_level or settings.LOG_LEVEL).upper()
    level = getattr(logging, level_name, None)

    if not isinstance(level, int):
        raise ValueError(f"Invalid log level: {level_name}")

    logging.basicConfig(
        level=level,
        format=LOG_FORMAT,
        datefmt=LOG_DATE_FORMAT,
        force=True,
    )
    return logging.getLogger()


def configure_logging(log_level: str | None = None) -> logging.Logger:
    return setup_logging(log_level)


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(name)