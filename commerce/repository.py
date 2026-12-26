"""商品事实和 FAQ 的唯一结构化来源；每次请求独立连接。"""
import json
import re
from contextlib import contextmanager
import pymysql
from .settings import setting

def normalize(text):
    return re.sub(r'[\W_]+', '', text).lower()

class Repository:
    @contextmanager
    def connection(self):
        conn = pymysql.connect(host=setting('mysql','host','localhost'),
            port=int(setting('mysql','port','3306')), user=setting('mysql','user','root'),
            password=setting('mysql','password'), database=setting('mysql','database'),
            charset='utf8mb4', cursorclass=pymysql.cursors.DictCursor,
            connect_timeout=5, read_timeout=10, write_timeout=10)
        try:
            yield conn
            conn.commit()
        except BaseException:
            conn.rollback()
            raise
        finally:
            conn.close()

    def initialize(self, products, faqs):
        with self.connection() as conn, conn.cursor() as cur:
            cur.execute('''CREATE TABLE IF NOT EXISTS shop_products (
                sku VARCHAR(64) PRIMARY KEY, name VARCHAR(100) NOT NULL,
                price DECIMAL(10,2) NOT NULL, stock INT NOT NULL,
                payload JSON NOT NULL, updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                ON UPDATE CURRENT_TIMESTAMP) CHARACTER SET utf8mb4''')
            cur.execute('''CREATE TABLE IF NOT EXISTS shop_faq (
                id VARCHAR(64) PRIMARY KEY, payload JSON NOT NULL,
                active BOOLEAN NOT NULL DEFAULT TRUE) CHARACTER SET utf8mb4''')
            for p in products:
                cur.execute('''INSERT INTO shop_products(sku,name,price,stock,payload)
                    VALUES (%s,%s,%s,%s,%s) ON DUPLICATE KEY UPDATE
                    name=VALUES(name),price=VALUES(price),stock=VALUES(stock),payload=VALUES(payload)''',
                    (p['sku'],p['name'],p['price'],p['stock'],json.dumps(p,ensure_ascii=False)))
            for f in faqs:
                cur.execute('INSERT INTO shop_faq(id,payload) VALUES (%s,%s) ON DUPLICATE KEY UPDATE payload=VALUES(payload)',
                            (f['id'],json.dumps(f,ensure_ascii=False)))

    def products(self):
        with self.connection() as conn, conn.cursor() as cur:
            cur.execute('SELECT * FROM shop_products ORDER BY sku')
            result = []
            for row in cur.fetchall():
                p = json.loads(row['payload'])
                p.update(price=float(row['price']),stock=row['stock'],updated_at=str(row['updated_at']))
                result.append(p)
            return result

    def faq(self, query):
        # 保守的审核同义问命中，避免 BM25 softmax 将低相关问题误判为高置信答案。
        with self.connection() as conn, conn.cursor() as cur:
            cur.execute('SELECT payload FROM shop_faq WHERE active=TRUE')
            for row in cur.fetchall():
                f = json.loads(row['payload'])
                if normalize(query) in {normalize(q) for q in [f['question'], *f['aliases']]}:
                    return f
        return None
