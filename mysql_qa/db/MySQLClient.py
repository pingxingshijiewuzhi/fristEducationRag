# db/mysql_client.py
# 导入 MySQL 连接库
import os.path
import sys

import pymysql
# 导入pandas
import pandas as pd


# 添加环境变量
dirname = os.path.dirname(__file__)
if dirname not in sys.path:
    print(f'MySQLClient初始目录{dirname}')
    sys.path.append(dirname)
dirname_father= os.path.dirname(dirname)
if dirname_father not in sys.path:
    print(f'MySQLClient父目录{dirname_father}')
    sys.path.append(dirname_father)
path_dirname = os.path.dirname(dirname_father)
if path_dirname not in sys.path:
    print(f'MySQLClient祖父目录{path_dirname}')
    sys.path.append(path_dirname)

# 导入配置和日志
from base import Config,logger

class MySQLClient:
    def __init__(self):
        logger.info('MySQLClient 初始化开始...')
        config = Config()
        try:
            # 使用配置信息连接数据库 (没有端口,用默认端口)
            self.connection = pymysql.connect(host=config.MYSQL_HOST,
                            user=config.MYSQL_USER,
                            password=config.MYSQL_PASSWORD,
                            database=config.MYSQL_DATABASE,
                            charset='utf8mb4',
                            # 设为DictCursor后，每行返回的是dict（字典）对象，不是tuple（元组）
                            cursorclass=pymysql.cursors.DictCursor)
            # 注释自动提交，看看回滚是否生效
            # self.connection.autocommit(True)
            # 创建mysql cursor对象
            self.cursor = self.connection.cursor()
        except Exception as e:
            logger.error('MySQLClient 初始化失败，请检查配置信息：' + str(e))
            raise
        logger.info('MySQLClient 初始化完成...')

    # 定义一个创建表的方法
    def create_table(self):
        logger.info('创建表开始...')
        sql = """
            create table jpkbSelfTest
            (
                id           int auto_increment primary key,
                subject_name varchar(20),
                question     varchar(1000),
                answer       varchar(1000)
            )
        """
        self.cursor.execute(sql)
        self.connection.commit()
        logger.info('创建表完成...')

    # 定义一个插入数据的方法
    """
    插入数据方法
    :param csv_path: csv文件路径
    :return:
    """
    # 定义一个插入数据的方法，从csv文件中读取数据并插入到mysql中
    def insert_data(self, csv_path):
        logger.info('插入数据开始...')
        df = pd.read_csv(csv_path)

        # 2. SQL插入语句
        sql = 'insert into jpkbSelfTest(subject_name, question, answer) values (%s,%s,%s)'
        try:
            # 3. 遍历数据,并插入
            for i, row in df.iterrows():
                # print(i)
                # print(row['学科名称'])
                # print(row['问题'])
                # print(row['答案'])
                self.cursor.execute(sql, args=(row['学科名称'], row['问题'], row['答案']))
            logger.info('插入数据中测试回滚...')
            # 抛出异常
            # raise Exception('测试回滚')

            # 执行提交插入
            self.connection.commit()
        except Exception as e:
            logger.error('插入数据失败：' + str(e))
            self.connection.rollback()
            raise

        # df.to_sql('jpkb', self.connection, if_exists='append', index=False)
        logger.info('插入数据完成...')

    # 定义一个查询所有高频问题的方法,方便放入redis中,方便后续查询
    def fetch_questions(self):
        logger.info('查询所有高频问题开始...')
        # 获取所有问题
        sql = 'select question from jpkbSelfTest;'
        try:
            self.cursor.execute(sql)
            questions = self.cursor.fetchall()
            logger.info('查询所有高频问题完成...')
            return questions
        except Exception as e:
            logger.error(f'查询所有高频问题失败,异常日志为:{e}')
            return []

    # 基于给定的高频问题,查询答案
    def fetch_answer(self, question):
        logger.info('基于给定的高频问题,查询答案开始...')
        # 获取指定问题的答案
        sql = 'select answer from jpkbSelfTest where question = %s'
        try:
            self.cursor.execute(sql, question)  # 查询结果只有一条数据
            answer = self.cursor.fetchone()
            logger.info('基于给定的高频问题,查询答案完成...')
            return answer
        except Exception as e:
            logger.error(f'基于给定的高频问题,查询失败,异常日志为:{e}')
            return None

    # 关闭连接
    def close(self):
        try:
            logger.info('关闭连接开始...')
            self.cursor.close()
            self.connection.close()
            logger.info('关闭连接结束...')
        except Exception as e:
            logger.error(f'关闭异常:{e}')


if __name__ == '__main__':
    mysql_client = MySQLClient()
    # mysql_client.create_table()

    # mysql_client.insert_data('../data/JP学科知识问答.csv')

    result = mysql_client.fetch_questions()
    print(result)

