# utils/preprocess.py
# 导入分词库
import jieba
# 导入日志
import os
import sys

# 添加环境变量
dirname = os.path.dirname(__file__)
if dirname not in sys.path:
    print(f'preprocess初始目录{dirname}')
    sys.path.append(dirname)
dirname_father= os.path.dirname(dirname)
if dirname_father not in sys.path:
    print(f'preprocess父目录{dirname_father}')
    sys.path.append(dirname_father)
path_dirname = os.path.dirname(dirname_father)
if path_dirname not in sys.path:
    print(f'preprocess祖父目录{path_dirname}')
    sys.path.append(path_dirname)

from base import logger

def preprocess_text(text):
    # 预处理文本
    logger.info("开始预处理文本")
    try:
        # 分词并转换为小写
        return jieba.lcut(text.lower())
    except AttributeError as e:
        # 记录预处理失败
        logger.error(f"文本预处理失败: {e}")
        # 返回空列表
        return []


if __name__ == '__main__':
    text = preprocess_text('黑马程序员')
    print(text)