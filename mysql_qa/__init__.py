from importlib import import_module

_EXPORTS = {'MySQLClient': '.db.MySQLClient', 'RedisClient': '.cache.RedisClient', 'BM25Search': '.retrieval.bm25_search'}
__all__ = list(_EXPORTS)


def __getattr__(name):
    if name not in _EXPORTS:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    value = getattr(import_module(_EXPORTS[name], __name__), name)
    globals()[name] = value
    return value
