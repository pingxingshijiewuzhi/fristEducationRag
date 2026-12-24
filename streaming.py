"""Advance blocking token generators outside the ASGI event loop."""
import anyio
from starlette.concurrency import iterate_in_threadpool, run_in_threadpool


async def stream_in_threadpool(iterator):
    try:
        async for item in iterate_in_threadpool(iterator):
            yield item
    finally:
        close = getattr(iterator, 'close', None)
        if close is not None:
            with anyio.CancelScope(shield=True):
                await run_in_threadpool(close)
