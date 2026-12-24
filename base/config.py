# base/config.py
# 导入配置解析库
import configparser
from ast import literal_eval
from project_paths import CONFIG_FILE, project_path

config_file_path = CONFIG_FILE

class Config:
    # 初始化配置，加载 config.ini 文件
    def __init__(self, config_file=config_file_path):
        # 创建配置解析器
        self.config = configparser.ConfigParser()
        # 读取配置文件
        config_file = project_path(config_file)
        if not config_file.is_file():
            raise FileNotFoundError(f'配置文件不存在: {config_file}，请参考 README 创建 config.ini')
        self.config.read(config_file, encoding='utf-8')

        # MySQL 配置
        # MySQL 主机地址
        self.MYSQL_HOST = self.config.get('mysql', 'host', fallback='localhost')
        # MySQL 用户名
        self.MYSQL_USER = self.config.get('mysql', 'user', fallback='root')
        # MySQL 密码
        self.MYSQL_PASSWORD = self.config.get('mysql', 'password', fallback='mysql')
        # MySQL 数据库名
        self.MYSQL_DATABASE = self.config.get('mysql', 'database', fallback='subjects_kg')

        self.MYSQL_PORT = self.config.getint('mysql', 'port', fallback=3306)
        self.MYSQL_POOL_SIZE = self.config.getint('mysql', 'pool_size', fallback=8)
        self.MYSQL_POOL_TIMEOUT = self.config.getfloat('mysql', 'pool_timeout', fallback=2)
        self.MYSQL_CONNECT_TIMEOUT = self.config.getint('mysql', 'connect_timeout', fallback=3)
        self.MYSQL_IO_TIMEOUT = self.config.getint('mysql', 'io_timeout', fallback=5)
        self.HISTORY_CACHE_TTL = self.config.getint('history', 'cache_ttl', fallback=30)
        self.HISTORY_WAIT_SECONDS = self.config.getfloat('history', 'wait_seconds', fallback=2)
        self.HISTORY_LOCK_SECONDS = self.config.getint('history', 'lock_seconds', fallback=30)
        if min(self.MYSQL_POOL_SIZE, self.MYSQL_POOL_TIMEOUT, self.MYSQL_CONNECT_TIMEOUT,
               self.MYSQL_IO_TIMEOUT, self.HISTORY_CACHE_TTL,
               self.HISTORY_WAIT_SECONDS, self.HISTORY_LOCK_SECONDS) <= 0:
            raise ValueError('连接池、超时和历史缓存配置必须大于 0')

        # Redis 配置
        # Redis 主机地址
        self.REDIS_HOST = self.config.get('redis', 'host', fallback='localhost')
        # Redis 端口
        self.REDIS_PORT = self.config.getint('redis', 'port', fallback=6379)
        # Redis 密码
        self.REDIS_PASSWORD = self.config.get('redis', 'password', fallback='1234')
        # Redis 数据库编号
        self.REDIS_DB = self.config.getint('redis', 'db', fallback=0)
        self.REDIS_SOCKET_TIMEOUT = self.config.getfloat('redis', 'socket_timeout', fallback=1)
        self.REDIS_MAX_CONNECTIONS = self.config.getint('redis', 'max_connections', fallback=32)
        if min(self.REDIS_SOCKET_TIMEOUT, self.REDIS_MAX_CONNECTIONS) <= 0:
            raise ValueError('Redis 超时和连接上限必须大于 0')
        # 日志文件路径
        self.LOG_FILE = str(project_path(self.config.get('logger', 'log_file', fallback='logs/app.log')))

        # Milvus 配置
        # Milvus 主机地址
        self.MILVUS_HOST = self.config.get('milvus', 'host', fallback='localhost')
        # Milvus 端口
        self.MILVUS_PORT = self.config.get('milvus', 'port', fallback='19530')
        # Milvus 数据库名
        self.MILVUS_DATABASE_NAME = self.config.get('milvus', 'database_name', fallback='itcast')
        # Milvus 集合名
        self.MILVUS_COLLECTION_NAME = self.config.get('milvus', 'collection_name', fallback='edurag_final')

        # LLM 配置
        # LLM 模型名
        self.LLM_MODEL = self.config.get('llm', 'model', fallback='qwen-plus')
        # DashScope API 密钥
        self.DASHSCOPE_API_KEY = self.config.get('llm', 'dashscope_api_key')
        # DashScope API 地址
        self.DASHSCOPE_BASE_URL = self.config.get('llm', 'dashscope_base_url',
                                                  fallback='https://dashscope.aliyuncs.com/compatible-mode/v1')

        self.DEEPSEEK_API_KEY = self.config.get('deepseek', 'api_key')
        self.DEEPSEEK_BASE_URL = self.config.get('deepseek', 'base_url', fallback='https://api.deepseek.com')
        self.DEEPSEEK_MODEL = self.config.get('deepseek', 'model', fallback='deepseek-chat')

        # 检索参数
        # 父块大小
        self.PARENT_CHUNK_SIZE = self.config.getint('retrieval', 'parent_chunk_size', fallback=1200)
        # 子块大小
        self.CHILD_CHUNK_SIZE = self.config.getint('retrieval', 'child_chunk_size', fallback=300)
        # 块重叠大小
        self.CHUNK_OVERLAP = self.config.getint('retrieval', 'chunk_overlap', fallback=50)
        # 检索返回数量
        self.RETRIEVAL_K = self.config.getint('retrieval', 'retrieval_k', fallback=5)
        # 最终候选数量
        self.CANDIDATE_M = self.config.getint('retrieval', 'candidate_m', fallback=2)

        # 应用配置
        self.CUSTOMER_SERVICE_PHONE = self.config.get('app', 'customer_service_phone')
        self.VALID_SOURCES = literal_eval(
            self.config.get('app', 'valid_sources', fallback='["ai", "java", "test", "ops", "bigdata"]'))


