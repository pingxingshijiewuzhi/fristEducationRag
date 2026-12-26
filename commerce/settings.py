import configparser
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONFIG = configparser.ConfigParser(interpolation=None)
CONFIG.read(ROOT / 'config.ini', encoding='utf-8')

def setting(section, key, default=''):
    return os.getenv(f'SHOP_{section}_{key}'.upper(), CONFIG.get(section, key, fallback=default))

COLLECTION = setting('commerce', 'collection', 'shopping_knowledge_v1')
MODEL_PATH = setting('commerce', 'embedding_path', str(ROOT / 'rag_qa/models/bge-m3'))
