"""Redis read-through history cache with commit-before-invalidate writes.

Store contract: read_recent(session) returns chronological last-five rows;
append_and_trim/clear return ONLY after database COMMIT and raise on failure.
Production store must use pooled, per-operation connections and serialize writes
for each session (e.g. transactionally lock a session row). No shared cursor.
Cache is eventually consistent: a crash after commit/before invalidation can leave
an old entry until TTL expires. This is not a distributed transaction. Cache keys must not be modified by other writers.
"""
import json
import logging
import threading
import time
import uuid


class CacheUnavailable(Exception):
    pass


class HistoryBusy(Exception):
    pass


class RedisHistoryCache:
    """Actual Redis adapter. Supply a dedicated redis.Redis client with timeouts.

    Data: JSON, including [] for empty history, with a fixed TTL.
    Generation: persistent until coordinated session retirement; do not expire
    independently while requests can still publish snapshots for this session.
    All keys share a Redis Cluster hash tag; invalidation and publication are atomic.
    """
    INVALIDATE = """
    redis.call('SET', KEYS[1], ARGV[1])
    redis.call('DEL', KEYS[2])
    return 1
    """
    PUBLISH = """
    if redis.call('GET', KEYS[3]) ~= ARGV[2] then return 0 end
    local current = redis.call('GET', KEYS[1])
    if current ~= ARGV[1] then return 0 end
    redis.call('SET', KEYS[2], ARGV[3], 'PX', ARGV[4])
    return 1
    """
    RELEASE = """
    if redis.call('GET', KEYS[1]) == ARGV[1] then
      return redis.call('DEL', KEYS[1])
    end
    return 0
    """

    def __init__(self, client, prefix='history:v1'):
        from redis.exceptions import RedisError
        self.client = client
        self.prefix = prefix
        self.redis_error = RedisError

    def _call(self, fn, *args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except self.redis_error as exc:
            raise CacheUnavailable(str(exc)) from exc

    def keys(self, session):
        # Hash the opaque session identifier so braces cannot change the cluster hash tag.
        import hashlib
        tag = hashlib.sha256(session.encode('utf-8')).hexdigest()
        prefix = self.prefix + ':{' + tag + '}'
        return prefix + ':generation', prefix + ':data', prefix + ':fill-lock'

    def get(self, session):
        raw = self._call(self.client.get, self.keys(session)[1])
        if raw is None:
            return None
        try:
            rows = json.loads(raw)
            if not isinstance(rows, list) or any(
                not isinstance(row, dict) or not all(isinstance(row.get(k), str)
                for k in ('question', 'answer')) for row in rows
            ):
                raise ValueError('invalid history payload')
            return rows[-5:]
        except (ValueError, TypeError) as exc:
            raise CacheUnavailable('Invalid history cache') from exc

    def generation(self, session):
        key = self.keys(session)[0]
        self._call(self.client.set, key, uuid.uuid4().hex, nx=True)
        value = self._call(self.client.get, key)
        if value is None:
            raise CacheUnavailable('History generation was evicted')
        return value.decode() if isinstance(value, bytes) else value

    def acquire(self, session, token, lease_seconds):
        return bool(self._call(self.client.set, self.keys(session)[2], token,
                               nx=True, px=int(lease_seconds * 1000)))

    def publish(self, session, generation, token, rows, ttl):
        return bool(self._call(self.client.eval, self.PUBLISH, 3,
                    *self.keys(session), generation, token,
                    json.dumps(rows, ensure_ascii=False), int(ttl * 1000)))

    def release(self, session, token):
        self._call(self.client.eval, self.RELEASE, 1, self.keys(session)[2], token)

    def invalidate(self, session):
        self._call(self.client.eval, self.INVALIDATE, 2, *self.keys(session)[:2], uuid.uuid4().hex)


class HistoryService:
    def __init__(self, store, cache, ttl=30, wait_seconds=2,
                 lease_seconds=30, max_db_operations=8):
        if min(ttl, wait_seconds, lease_seconds, max_db_operations) <= 0:
            raise ValueError('History cache limits must be positive')
        self.store, self.cache = store, cache
        self.ttl, self.wait_seconds = ttl, wait_seconds
        self.lease_seconds = lease_seconds
        self.db_slots = threading.BoundedSemaphore(max_db_operations)

    def _database(self, operation, *args):
        if not self.db_slots.acquire(timeout=self.wait_seconds):
            raise HistoryBusy('Database capacity reached; retry later')
        try:
            return operation(*args)
        finally:
            self.db_slots.release()

    def get(self, session):
        if not session:
            return []
        deadline = time.monotonic() + self.wait_seconds
        while True:
            token = uuid.uuid4().hex
            acquired = False
            try:
                rows = self.cache.get(session)
                if rows is not None:  # [] is a hit too
                    return rows
                acquired = self.cache.acquire(session, token, self.lease_seconds)
                if acquired:
                    rows = self.cache.get(session)  # another worker may have filled it
                    if rows is not None:
                        return rows
                    generation = self.cache.generation(session)
                    rows = self._database(self.store.read_recent, session)
                    # Only publish if no writer invalidated the cache during this read,
                    # and this worker still owns its lease.
                    if self.cache.publish(session, generation, token, rows, self.ttl):
                        return rows
                    # A concurrent write or expired lease: retry instead of publishing old data.
            except CacheUnavailable:
                return self._database(self.store.read_recent, session)
            finally:
                if acquired:
                    try:
                        self.cache.release(session, token)
                    except CacheUnavailable:
                        pass  # lease expires; never undo a successful database operation
            if time.monotonic() >= deadline:
                raise HistoryBusy('History changed or cache fill is busy; retry later')
            time.sleep(0.005)

    def _committed_change(self, operation, session, *args):
        self._database(operation, session, *args)  # failure stops here, no invalidation
        try:
            self.cache.invalidate(session)
            return True  # persisted and cache invalidated
        except CacheUnavailable:
            logging.getLogger('EduRAG').warning(
                '历史已提交，但缓存失效失败；旧缓存将在 TTL 到期后重新加载'
            )
            return False  # persisted; must NOT retry the write based on this result

    def append(self, session, question, answer):
        if not session or not isinstance(question, str) or not isinstance(answer, str):
            raise ValueError('Session and text question/answer required')
        return self._committed_change(self.store.append_and_trim, session, question, answer)

    def clear(self, session):
        if not session:
            raise ValueError('Session required')
        return self._committed_change(self.store.clear, session)
