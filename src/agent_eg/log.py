import logging

from agent_eg import config


def get_logger(name="agent"):
    logger = logging.getLogger(name)
    logger.setLevel(getattr(logging, config.LOG_LEVEL))

    # 终端：只看 INFO 及以上（别刷屏）
    console = logging.StreamHandler()
    console.setLevel(logging.WARNING)

    # 文件：全都要，事后排查用
    file_handler = logging.FileHandler(config.LOG_FILE, encoding="utf-8")
    file_handler.setLevel(logging.DEBUG)

    fmt = logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s")
    console.setFormatter(fmt)
    file_handler.setFormatter(fmt)

    if not logger.handlers:
        logger.addHandler(console)
        logger.addHandler(file_handler)

    return logger
