"""配置检查：在项目根目录运行 python -m mysql_qa.test。"""
from base import Config, logger


def main():
    config = Config()
    logger.info(config.LOG_FILE)
    logger.info(config.MYSQL_HOST)


if __name__ == "__main__":
    main()
