"""
日志配置模块
"""
import logging
import sys
from pathlib import Path

from config import LOGS_DIR


def setup_logger(name: str = "starrail") -> logging.Logger:
    logger = logging.getLogger(name)
    logger.setLevel(logging.DEBUG)

    fmt = logging.Formatter(
        "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    # 文件日志
    fh = logging.FileHandler(
        LOGS_DIR / f"{name}.log", encoding="utf-8", mode="a"
    )
    fh.setLevel(logging.DEBUG)
    fh.setFormatter(fmt)

    # 控制台日志（Windows UTF-8 兼容）
    ch = logging.StreamHandler(sys.stdout)
    ch.setLevel(logging.INFO)
    ch.setFormatter(fmt)
    try:
        ch.stream.reconfigure(encoding="utf-8")
    except (AttributeError, OSError):
        pass

    logger.addHandler(fh)
    logger.addHandler(ch)

    return logger
