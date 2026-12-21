# retrieval/bm25_search.py
# 导入 BM25 算法
import os.path
import sys

from rank_bm25 import BM25Okapi
# 导入数值计算库
import numpy as np

# 添加环境变量
dirname = os.path.dirname(__file__)
if dirname not in sys.path:
    print(f'bm25_search初始目录{dirname}')
    sys.path.append(dirname)
dirname_father= os.path.dirname(dirname)
if dirname_father not in sys.path:
    print(f'bm25_search父目录{dirname_father}')
    sys.path.append(dirname_father)
path_dirname = os.path.dirname(dirname_father)
if path_dirname not in sys.path:
    print(f'bm25_search祖父目录{path_dirname}')
    sys.path.append(path_dirname)

# 导入日志
from base import logger
# 导入文本预处理
from utils.preprocess import preprocess_text

class BM25Search:
    def __init__(self, redis_client, mysql_client):
        # 初始化日志

        # 初始化 Redis 客户端
        self.redis_client = redis_client
        # 初始化 MySQL 客户端
        self.mysql_client = mysql_client
        # 初始化 BM25 模型
        self.bm25 = None
        # 初始化问题列表
        self.original_tokenizers = None
        # 初始化原始问题
        self.original_questions = None
        # 加载数据
        self._load_data()

    def _load_data(self):
        # 加载数据(把原始问答和拆分后的问答放到redis,方便后面取出来使用)
        original_key = "qa_original_questions"
        tokenized_key = "qa_tokenized_questions"

        # 加载原始问题,方便下面搜索时候使用
        # 这里放入原始问题和分词问题就是防止多次查询数据库
        # 1. ** 同一个实例内部 **：`self.original_questions`、`self.original_tokenizers`已经保存在内存属性里，后续
        # `search()`直接用，不会重复取值。
        # 2. ** 跨实例 / 跨进程 / 重启 **：每次`BM25Search(...)`实例化都会执行`_load_data()`。
        # 如果没有Redis这两个key，每次实例化都会：
        # - 查一次MySQL`fetch_questions()`
        # - 对所有问题做一次`jieba.lcut()`
        #
        # 有了这两个Rediskey，只有第一次（缓存为空）会查MySQL + 分词；之后新实例化直接从Redis取列表，省掉查库和分词开销。


        # 从 Redis 获取原始问题
        self.original_questions = self.redis_client.get_data(original_key)
        # 从 Redis 获取分词问题
        self.original_tokenizers = self.redis_client.get_data(tokenized_key)

        # 如果 Redis 中没有数据，从 MySQL 加载
        if not self.original_questions or not self.original_tokenizers:
                # 从 MySQL 获取问题
                sqlQuestionsAnswer = self.mysql_client.fetch_questions()

                # 记录无问题 -> 警告
                if not sqlQuestionsAnswer:
                    logger.warning("No questions found in MySQL")
                    return None
                else:
                    logger.info("Questions loaded from MySQL")
                # 对每一行问题分词
                self.original_tokenizers = [preprocess_text(i['question']) for i in sqlQuestionsAnswer]
                # 原始问题,不分词
                self.original_questions = [i['question'] for i in sqlQuestionsAnswer]
                # 存储原始问题到 Redis
                self.redis_client.set_data(original_key, self.original_questions)
                # 存储分词问题到 Redis
                self.redis_client.set_data(tokenized_key, self.original_tokenizers)

                # 可有可无优化点
                # 可以考虑存储答案到 Redis(因为fetch_questions查数据库只返回问题，没返回答案,可以写一个方法同时返回所有问题和答案,直接存入 Redis)
                # self.redis_client.set_data(f"answer:{query}", answer)

        # 初始化 BM25 模型:BM25Okapi
        self.bm25 = BM25Okapi(self.original_tokenizers)
        # 记录 BM25 初始化成功
        logger.info('关键词检索,初始化成功!')


    def _softmax(self, scores):
        # 计算 Softmax 分数
        exp_scores = np.exp(scores - np.max(scores))
        # 返回归一化分数
        return exp_scores / exp_scores.sum()

    def search(self, query, threshold=0.85):
        # 搜索查询 ->判断
        if not query:
            # 记录无效查询
            logger.warning("Invalid query")
            # 返回 None
            return None, True

        # 检查 Redis 缓存:
        cached_answer = self.redis_client.get_answer(query)
        # 返回缓存答案
        if cached_answer:
            logger.info(f'redis检索到答案,数据如下:{cached_answer}')
            return cached_answer,False

        # 查询-> 分词
        query_tokens = preprocess_text(query)
        # 计算 BM25 分数
        bm25_scores = self.bm25.get_scores(query_tokens)
        # 计算 Softmax 分数
        softmax_scores = self._softmax(bm25_scores)
        # 获取最高分索引
        max_index = np.argmax(softmax_scores)
        # 获取最高分
        max_score = softmax_scores[max_index]

        # 检查是否超过阈值(如果问的问题和高频问答一点不搭边,全是无意义的，自然不会超过阈值)
        if max_score > threshold:
            # 获取原始问题
            original_question = self.original_questions[max_index]
            # 获取答案:mysql
            answer = self.mysql_client.fetch_answer(original_question)

            # 从sql查出来的都,不是高频的都是加了answer
            # 缓存答案 key: answer:{query}
            self.redis_client.set_data(f"answer:{query}", answer)
            # 记录搜索成功
            logger.info(f'搜索成功,答案如下:{answer}')
            return answer, False
        else:
            # 记录无可靠答案
            logger.warning("No reliable answer found")
            # 返回 None
            return None, True




if __name__ == "__main__":
    # 导入redis和mysql客户端
    from cache.RedisClient import RedisClient
    from db.MySQLClient import MySQLClient
    redis_client = RedisClient()
    mysql_client = MySQLClient()
    bm25_search = BM25Search(redis_client, mysql_client)
    # result = bm25_search.search('关联子查询的执行顺序是什么321321')
    # result = bm25_search.search('用上下文管理器实现函数运行时间的计算?')
    result = bm25_search.search('我想吃饭')
    print(result)
