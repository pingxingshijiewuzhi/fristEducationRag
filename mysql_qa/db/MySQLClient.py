"""Thread-safe access via bounded SQLAlchemy QueuePool and per-operation cursors."""
from contextlib import contextmanager
import pymysql
from sqlalchemy import create_engine
from sqlalchemy.engine import URL
from sqlalchemy.exc import TimeoutError as PoolTimeout
import logging

logger = logging.getLogger("EduRAG")
from project_paths import PROJECT_ROOT


class DatabaseBusy(RuntimeError):
    pass


class MySQLClient:
    def __init__(self, config=None):
        if config is None:
            from base.config import Config
            config = Config()
        self.engine = create_engine(
            URL.create('mysql+pymysql', username=config.MYSQL_USER,
                       password=config.MYSQL_PASSWORD, host=config.MYSQL_HOST,
                       port=config.MYSQL_PORT, database=config.MYSQL_DATABASE),
            pool_size=config.MYSQL_POOL_SIZE, max_overflow=0,
            pool_timeout=config.MYSQL_POOL_TIMEOUT,
            pool_recycle=1800, pool_pre_ping=True,
            connect_args={'charset': 'utf8mb4',
                          'connect_timeout': config.MYSQL_CONNECT_TIMEOUT,
                          'read_timeout': config.MYSQL_IO_TIMEOUT,
                          'write_timeout': config.MYSQL_IO_TIMEOUT},
        )

    @contextmanager
    def transaction(self):
        """One connection and cursor per operation, including read transactions."""
        try:
            connection = self.engine.raw_connection()
        except PoolTimeout as exc:
            raise DatabaseBusy('MySQL 连接池繁忙，请稍后重试') from exc
        cursor = None
        try:
            cursor = connection.cursor(pymysql.cursors.DictCursor)
            yield cursor
            connection.commit()
        except BaseException:
            connection.rollback()
            raise
        finally:
            try:
                if cursor is not None:
                    cursor.close()
            finally:
                connection.close()  # returns connection to pool, not a shared cursor

    def create_table(self):
        with self.transaction() as cursor:
            cursor.execute("""CREATE TABLE jpkbSelfTest (
                id INT AUTO_INCREMENT PRIMARY KEY,
                subject_name VARCHAR(20), question VARCHAR(1000), answer VARCHAR(1000)
            ) ENGINE=InnoDB""")

    def insert_data(self, csv_path):
        import pandas as pd
        data = pd.read_csv(csv_path)
        with self.transaction() as cursor:
            cursor.executemany(
                'INSERT INTO jpkbSelfTest(subject_name, question, answer) VALUES (%s,%s,%s)',
                [(row['学科名称'], row['问题'], row['答案']) for _, row in data.iterrows()],
            )

    def fetch_questions(self):
        try:
            with self.transaction() as cursor:
                cursor.execute('SELECT question FROM jpkbSelfTest')
                return cursor.fetchall()
        except pymysql.MySQLError:
            logger.exception('查询高频问题失败')
            return []

    def fetch_answer(self, question):
        try:
            with self.transaction() as cursor:
                cursor.execute('SELECT answer FROM jpkbSelfTest WHERE question = %s', (question,))
                row = cursor.fetchone()
            answer = row.get('answer') if row else None
            return answer if isinstance(answer, str) else None
        except pymysql.MySQLError:
            logger.exception('查询高频答案失败')
            return None

    def close(self):
        self.engine.dispose()


if __name__ == '__main__':
    client = MySQLClient()
    try:
        print(client.fetch_questions())
    finally:
        client.close()
