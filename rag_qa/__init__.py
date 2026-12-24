from importlib import import_module

# RAGSystem 由入口显式选择版本，避免新旧实现共用一个可切换的别名。
_EXPORTS = {'VectorStore': '.core.vector_store'}
__all__ = list(_EXPORTS)


def __getattr__(name):
    if name not in _EXPORTS:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    value = getattr(import_module(_EXPORTS[name], __name__), name)
    globals()[name] = value
    return value
