import os, sys

dirname = os.path.dirname(__file__)
if dirname not in sys.path:
    print(f'mysql_qa初始目录{dirname}')
    sys.path.append(dirname)
dirname_father= os.path.dirname(dirname)
if dirname_father not in sys.path:
    print(f'mysql_qa父目录{dirname_father}')
    sys.path.append(dirname_father)

from db.MySQLClient import MySQLClient
from cache.RedisClient import RedisClient
from retrieval.bm25_search import BM25Search

