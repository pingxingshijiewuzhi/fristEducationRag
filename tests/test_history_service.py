"""Cache concurrency and failure regression tests using in-memory doubles."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import json
from pathlib import Path
import threading
import time
import unittest
from mysql_qa.history.service import HistoryService, CacheUnavailable


class MemoryStore:
    def __init__(self):
        self.rows, self.reads, self.writes = {}, 0, 0
        self.lock = threading.Lock()
        self.delay = 0
        self.fail_write = False

    def read_recent(self, session):
        with self.lock:
            self.reads += 1
            rows = deepcopy(self.rows.get(session, []))
        if self.delay:
            time.sleep(self.delay)
        return rows

    def append_and_trim(self, session, question, answer):
        with self.lock:
            if self.fail_write:
                raise RuntimeError('simulated database failure')
            self.writes += 1
            self.rows[session] = (self.rows.get(session, []) +
                [{'question': question, 'answer': answer}])[-5:]

    def clear(self, session):
        with self.lock:
            self.writes += 1
            self.rows.pop(session, None)


class MemoryCache:
    """Atomic in-memory simulation of the Redis adapter's operations."""
    def __init__(self):
        self.data, self.generations, self.leases = {}, {}, {}
        self.lock = threading.RLock()
        self.down = False

    def check(self):
        if self.down:
            raise CacheUnavailable('simulated Redis outage')

    def get(self, session):
        with self.lock:
            self.check()
            payload, expiry = self.data.get(session, (None, 0))
            return deepcopy(payload) if time.monotonic() < expiry else None

    def generation(self, session):
        with self.lock:
            self.check()
            return self.generations.get(session, 0)

    def acquire(self, session, token, lease_seconds):
        with self.lock:
            self.check()
            if self.leases.get(session, ('', 0))[1] > time.monotonic():
                return False
            self.leases[session] = (token, time.monotonic() + lease_seconds)
            return True

    def publish(self, session, generation, token, rows, ttl):
        with self.lock:
            self.check()
            owner, expiry = self.leases.get(session, ('', 0))
            if owner != token or expiry <= time.monotonic():
                return False
            if self.generations.get(session, 0) != generation:
                return False
            self.data[session] = (deepcopy(rows), time.monotonic() + ttl)
            return True

    def release(self, session, token):
        with self.lock:
            self.check()
            if self.leases.get(session, ('', 0))[0] == token:
                self.leases.pop(session, None)

    def invalidate(self, session):
        with self.lock:
            self.check()
            self.generations[session] = self.generations.get(session, 0) + 1
            self.data.pop(session, None)


class Tests(unittest.TestCase):
    def setUp(self):
        self.db, self.cache = MemoryStore(), MemoryCache()
        self.service = HistoryService(self.db, self.cache)

    def test_empty_history_is_cached(self):
        for _ in range(20):
            self.assertEqual(self.service.get('empty'), [])
        self.assertEqual(self.db.reads, 1)

    def test_trim_isolation_and_clear(self):
        for i in range(9):
            self.service.append('a', str(i), str(i))
        self.service.append('b', 'other', 'answer')
        self.assertEqual([r['question'] for r in self.service.get('a')], ['4', '5', '6', '7', '8'])
        self.service.clear('a')
        self.assertEqual(self.service.get('a'), [])
        self.assertEqual(len(self.service.get('b')), 1)

    def test_cold_concurrent_reads_are_coalesced(self):
        self.db.delay = 0.02
        with ThreadPoolExecutor(max_workers=20) as pool:
            results = list(pool.map(lambda _: self.service.get('same'), range(100)))
        self.assertEqual(results, [[]] * 100)
        self.assertEqual(self.db.reads, 1)

    def test_late_fill_after_clear_is_rejected(self):
        self.service.append('s', 'old', 'answer')
        self.cache.acquire('s', 'old-reader', 30)
        generation = self.cache.generation('s')
        snapshot = self.db.read_recent('s')
        self.service.clear('s')
        self.assertFalse(self.cache.publish('s', generation, 'old-reader', snapshot, 30))
        self.cache.release('s', 'old-reader')
        self.assertEqual(self.service.get('s'), [])

    def test_expired_owner_cannot_publish_or_release_new_owner(self):
        self.cache.acquire('s', 'expired', -1)
        self.cache.acquire('s', 'current', 30)
        self.assertFalse(self.cache.publish('s', 0, 'expired', [], 30))
        self.cache.release('s', 'expired')
        self.assertTrue(self.cache.publish('s', 0, 'current', [], 30))

    def test_db_failure_does_not_invalidate(self):
        self.service.get('s')
        self.db.fail_write = True
        with self.assertRaises(RuntimeError):
            self.service.append('s', 'q', 'a')
        self.assertEqual(self.cache.get('s'), [])
        self.assertEqual(self.db.writes, 0)

    def test_redis_failure_keeps_one_committed_write(self):
        self.cache.down = True
        self.assertFalse(self.service.append('s', 'q', 'a'))
        self.assertEqual(self.db.writes, 1)
        self.assertEqual(self.service.get('s'), [{'question': 'q', 'answer': 'a'}])

    def test_expiry_returns_to_database(self):
        service = HistoryService(self.db, self.cache, ttl=0.01)
        service.get('s')
        time.sleep(0.02)
        service.get('s')
        self.assertEqual(self.db.reads, 2)

    def test_stale_cache_after_invalidation_failure_is_bounded_by_ttl(self):
        service = HistoryService(self.db, self.cache, ttl=0.01)
        service.get('s')
        self.cache.down = True
        service.append('s', 'q', 'a')
        self.cache.down = False
        self.assertEqual(service.get('s'), [])  # explicitly demonstrate consistency limit
        time.sleep(0.02)
        self.assertEqual(service.get('s'), [{'question': 'q', 'answer': 'a'}])

