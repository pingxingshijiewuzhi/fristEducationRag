import asyncio
import threading
import time
import unittest
from contextlib import aclosing
from streaming import stream_in_threadpool


class StreamingTests(unittest.IsolatedAsyncioTestCase):
    async def test_blocking_generator_does_not_block_loop_and_closes(self):
        loop_thread = threading.get_ident()
        worker_threads = []
        closed = []
        def generate():
            try:
                worker_threads.append(threading.get_ident())
                time.sleep(0.06)
                yield 'first'
                yield 'second'
            finally:
                closed.append(True)
        ticks = []
        async def ticker():
            for _ in range(4):
                await asyncio.sleep(0.01)
                ticks.append(True)
        ticker_task = asyncio.create_task(ticker())
        async with aclosing(stream_in_threadpool(generate())) as stream:
            self.assertEqual(await anext(stream), 'first')
            self.assertGreaterEqual(len(ticks), 2)
        await ticker_task
        self.assertEqual(closed, [True])
        self.assertNotIn(loop_thread, worker_threads)
