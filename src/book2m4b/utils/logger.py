"""Configuración de logging para Book2M4B."""

import logging


def get_logger(name: str = "book2m4b", level: int = logging.INFO) -> logging.Logger:
    """Obtiene un logger configurado sin duplicar handlers."""
    logger = logging.getLogger(name)
    if not logger.handlers:
        handler = logging.StreamHandler()
        formatter = logging.Formatter(
            fmt="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
            datefmt="%H:%M:%S",
        )
        handler.setFormatter(formatter)
        logger.addHandler(handler)
    logger.setLevel(level)
    return logger
