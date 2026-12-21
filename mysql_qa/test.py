import sys
import os
print(sys.path)
'''
['D:\\blackHorse\\ragLearn\\day261214\\integrated_qa_system\\mysql_qa', 
'D:\\blackHorse\\ragLearn', 
'D:\\software\\PyCharm 2023.2.5\\plugins\\python\\helpers\\pycharm_display', 
'C:\\ProgramData\\miniconda3\\envs\\rag_env\\python312.zip',
 'C:\\ProgramData\\miniconda3\\envs\\rag_env\\DLLs', 
 'C:\\ProgramData\\miniconda3\\envs\\rag_env\\Lib', 
 'C:\\ProgramData\\miniconda3\\envs\\rag_env', 
 'C:\\ProgramData\\miniconda3\\envs\\rag_env\\Lib\\site-packages', 
 'D:\\software\\PyCharm 2023.2.5\\plugins\\python\\helpers\\pycharm_matplotlib_backend']

'''
dirname = os.path.dirname(__file__)
print(dirname)
# 添加当前路径
sys.path.append(dirname)
# 添加当前路径的父路径
qa_system_path = os.path.dirname(dirname)
sys.path.append(qa_system_path)
# 添加当前路径的父路径的父亲目录
day261214_path = os.path.dirname(qa_system_path)
sys.path.append(day261214_path)
print(day261214_path)
print(sys.path)

base_path = os.path.join(qa_system_path, 'base')
sys.path.append(base_path)

from base import logger, Config

print(sys.path)
logger.info(Config().LOG_FILE)
mysql_host = Config().MYSQL_HOST
logger.info(mysql_host)
