"""Opt-in real MySQL/Redis checks; only UUID-named test tables/keys are written.
Run with RUN_HISTORY_INTEGRATION=1. Credentials are read without printing them.
"""
import configparser
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
from types import SimpleNamespace
import threading
import time
import unittest
import uuid
import redis
from mysql_qa.db.MySQLClient import MySQLClient
from mysql_qa.history.repository import MySQLHistoryRepository
from mysql_qa.history.service import HistoryService, RedisHistoryCache


@unittest.skipUnless(os.getenv('RUN_HISTORY_INTEGRATION') == '1', 'opt-in real services')
class HistoryIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        config = configparser.ConfigParser()
        config.read(Path(__file__).resolve().parents[1] / 'config.ini', encoding='utf-8')
        settings = SimpleNamespace(
            MYSQL_USER=config.get('mysql', 'user'), MYSQL_PASSWORD=config.get('mysql', 'password'),
            MYSQL_HOST=config.get('mysql', 'host'), MYSQL_PORT=config.getint('mysql', 'port', fallback=3306),
            MYSQL_DATABASE=config.get('mysql', 'database'), MYSQL_POOL_SIZE=8,
            MYSQL_POOL_TIMEOUT=2, MYSQL_CONNECT_TIMEOUT=3, MYSQL_IO_TIMEOUT=5)
        cls.mysql = MySQLClient(settings)
        cls.addClassCleanup(cls.mysql.close)
        cls.redis = redis.Redis(host=config.get('redis', 'host'),
            port=config.getint('redis', 'port', fallback=6379),
            password=config.get('redis', 'password', fallback=None),
            db=config.getint('redis', 'db', fallback=0), decode_responses=True,
            socket_timeout=2, socket_connect_timeout=2)
        cls.addClassCleanup(cls.redis.close)
        cls.redis.ping()
        cls.identifier = uuid.uuid4().hex
        cls.repo = MySQLHistoryRepository(cls.mysql, 'test_history_' + cls.identifier,
                                         'test_sessions_' + cls.identifier)
        cls.cache = RedisHistoryCache(cls.redis, prefix='test:history:' + cls.identifier)
        cls.sessions = []
        cls.addClassCleanup(cls.cleanup_isolated_resources)
        cls.repo.initialize()

    @classmethod
    def cleanup_isolated_resources(cls):
        for session in cls.sessions:
            cls.redis.delete(*cls.cache.keys(session))
        with cls.mysql.transaction() as cursor:
            for name in (cls.repo.conversations, cls.repo.sessions):
                assert name.endswith(cls.identifier) and name.startswith('test_')
                cursor.execute(f'DROP TABLE IF EXISTS `{name}`')

    def session(self):
        session = str(uuid.uuid4())
        self.sessions.append(session)
        return session

    def test_concurrent_writes_trim_and_clear(self):
        session = self.session()
        services = [HistoryService(self.repo, self.cache) for _ in range(2)]
        with ThreadPoolExecutor(max_workers=8) as pool:
            list(pool.map(lambda i: services[i % 2].append(session, str(i), 'answer'), range(24)))
        rows = services[0].get(session)
        self.assertEqual(len(rows), 5)
        self.assertEqual(rows, self.repo.read_recent(session))
        services[1].clear(session)
        self.assertEqual(services[0].get(session), [])

    def test_cross_worker_cold_reads_and_warm_cache(self):
        session = self.session()
        calls, lock = [], threading.Lock()
        repository = self.repo
        class CountingStore:
            def read_recent(self, session):
                with lock:
                    calls.append(1)
                time.sleep(0.03)
                return repository.read_recent(session)
        services = [HistoryService(CountingStore(), self.cache) for _ in range(2)]
        with ThreadPoolExecutor(max_workers=8) as pool:
            result = list(pool.map(lambda i: services[i % 2].get(session), range(40)))
        self.assertEqual(result, [[]] * 40)
        self.assertEqual(len(calls), 1)
        for _ in range(100):
            self.assertEqual(services[0].get(session), [])
        self.assertEqual(len(calls), 1)

    def test_lua_generation_and_lease_fencing(self):
        session = self.session()
        self.assertTrue(self.cache.acquire(session, 'old-reader', 10))
        generation = self.cache.generation(session)
        self.cache.invalidate(session)
        self.assertFalse(self.cache.publish(session, generation, 'old-reader', [], 10))
        self.cache.release(session, 'old-reader')
        self.assertTrue(self.cache.acquire(session, 'new-reader', 10))
        self.cache.release(session, 'old-reader')
        self.assertTrue(self.cache.publish(session, self.cache.generation(session), 'new-reader', [], 0.05))
        self.assertEqual(self.cache.get(session), [])
        time.sleep(0.07)
        self.assertIsNone(self.cache.get(session))

    def test_transaction_rollback(self):
        session = self.session()
        with self.assertRaisesRegex(RuntimeError, 'intentional'):
            with self.mysql.transaction() as cursor:
                cursor.execute(f"""INSERT INTO `{self.repo.conversations}`
                    (session_id, question, answer, timestamp) VALUES (%s,%s,%s,NOW())""",
                    (session, 'q', 'a'))
                raise RuntimeError('intentional rollback')
        self.assertEqual(self.repo.read_recent(session), [])
