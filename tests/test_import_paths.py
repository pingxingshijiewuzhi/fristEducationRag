"""Verify imports from another cwd without touching real credentials or services."""
import ast
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class ImportPathTests(unittest.TestCase):
    def test_all_python_sources_parse(self):
        for directory in ("base", "mysql_qa", "rag_qa", "tests"):
            for source in (ROOT / directory).rglob("*.py"):
                ast.parse(source.read_text(encoding="utf-8"), filename=str(source))
        for source in ROOT.glob("*.py"):
            ast.parse(source.read_text(encoding="utf-8"), filename=str(source))

    def test_imports_and_resources_from_another_directory(self):
        with tempfile.TemporaryDirectory() as temp:
            workspace = Path(temp) / "project"
            workspace.mkdir()
            for directory in ("base", "mysql_qa", "rag_qa"):
                shutil.copytree(ROOT / directory, workspace / directory,
                                ignore=lambda path, names: [n for n in names
                                    if not (Path(path) / n).is_dir() and not n.endswith(".py")
                                    or n in {"__pycache__", "models", "data", "bert_query_classifier"}])
            for source in ROOT.glob("*.py"):
                shutil.copy2(source, workspace / source.name)
            (workspace / "static").mkdir()
            (workspace / "static" / "index.html").write_text("test", encoding="utf-8")
            (workspace / "config.ini").write_text(
                "[llm]\ndashscope_api_key=test-only\n"
                "[deepseek]\napi_key=test-only\n"
                "[app]\ncustomer_service_phone=000\n", encoding="utf-8")
            env = os.environ.copy()
            # Make the package discoverable, as running from the project root does.
            env["PYTHONPATH"] = str(workspace)
            code = r"""
import importlib
import sys
from pathlib import Path
from unittest.mock import patch
# pkg_resources itself adds its vendor directory; exclude that third-party effect.
import pkg_resources
before = list(sys.path)
from project_paths import PROJECT_ROOT, MODEL_DIR, CORE_DIR, DATA_DIR
from base import Config, logger
from base.logger import logger as canonical_logger
assert logger is canonical_logger
config = Config()
assert Path(config.LOG_FILE) == PROJECT_ROOT / 'logs' / 'app.log'
assert config.VALID_SOURCES == ['ai', 'java', 'test', 'ops', 'bigdata']
assert Config('config.ini').MYSQL_DATABASE == config.MYSQL_DATABASE
from mysql_qa import MySQLClient, RedisClient, BM25Search
from mysql_qa.db.MySQLClient import MySQLClient as canonical_mysql
from rag_qa import VectorStore
from rag_qa.core.vector_store import VectorStore as canonical_vector
assert MySQLClient is canonical_mysql
assert VectorStore is canonical_vector
for name in ('mysql_qa.main', 'mysql_qa.test', 'mysql_qa.retrieval.bm25_search_new',
             'rag_qa.rag_main', 'rag_qa.core.rag_system', 'rag_qa.core.prompts_new',
             'rag_qa.edu_document_loaders', 'rag_qa.edu_text_spliter',
             'new_main', 'old_main'):
    importlib.import_module(name)
# Both entry points must coexist without switching a package-level alias.
import new_main
import old_main
from rag_qa.core.rag_system import RAGSystem as OldRAGSystem
from rag_qa.core.rag_system_new import RAGSystem as NewRAGSystem
from unittest.mock import Mock
assert old_main.RAGSystem is OldRAGSystem
assert new_main.RAGSystem is NewRAGSystem
assert old_main.RAGSystem is not new_main.RAGSystem
import rag_qa.rag_main as rag_main
assert rag_main.RAGSystem is OldRAGSystem
import rag_qa
assert 'RAGSystem' not in rag_qa.__all__
# Exercise the real query/answer methods, replacing only models and external services.
for entry, rag_class, expected in (
    (old_main, OldRAGSystem, 'answer'),
    (new_main, NewRAGSystem, [('a', False), ('b', False), ('', True)]),
):
    rag = rag_class.__new__(rag_class)
    rag.query_classifier = Mock()
    rag.query_classifier.predict_category.return_value = '通用知识'
    rag.rag_prompt = Mock()
    rag.llm = Mock(return_value='answer' if entry is old_main else iter(['a', 'b']))
    system = entry.IntegratedQASystem.__new__(entry.IntegratedQASystem)
    system.logger = Mock()
    system.bm25_search = Mock()
    system.bm25_search.search.return_value = (None, True)
    system.rag_system = rag
    if entry is new_main:
        system.get_session_history = Mock(return_value=[{'question': 'previous', 'answer': 'reply'}])
        system.update_session_history = Mock()
        result = list(system.query('hello', session_id='test-session'))
        system.update_session_history.assert_called_once_with('test-session', 'hello', 'ab')
        assert 'previous' in rag.rag_prompt.format.call_args.kwargs['history']
    else:
        result = system.query('hello')
    assert result == expected, (entry.__name__, result)
from rag_qa.core.query_classifier import QueryClassifier
assert QueryClassifier.__init__.__defaults__[0] == CORE_DIR / 'bert_query_classifier'
assert QueryClassifier.train_model.__defaults__[0] == DATA_DIR / 'model' / 'model_generic_2000.json'
# FAQ answers must remain text through MySQL, legacy Redis caches and history writes.
import json
import numpy as np
from pymysql.converters import escape_item
from mysql_qa.retrieval.bm25_search_new import BM25Search as AlternativeBM25
question = 'ubuntu 中如何安装Selenium'
answer_text = 'FAQ answer\nsecond line'
for search_class in (BM25Search, AlternativeBM25):
    for cached_value in (None, answer_text, {'answer': answer_text}):
        mysql = MySQLClient.__new__(MySQLClient)
        mysql.cursor = Mock()
        mysql.connection = Mock()
        mysql.cursor.fetchone.return_value = {'answer': answer_text}
        def execute(sql, args):
            # Use the real PyMySQL conversion that rejects dict parameters.
            for value in args if isinstance(args, tuple) else (args,):
                escape_item(value, 'utf8mb4')
        mysql.cursor.execute.side_effect = execute
        from contextlib import contextmanager
        @contextmanager
        def transaction():
            try:
                yield mysql.cursor
                mysql.connection.commit()
            except BaseException:
                mysql.connection.rollback()
                raise
        mysql.transaction = transaction
        redis_client = RedisClient.__new__(RedisClient)
        redis_client.logger = Mock()
        redis_client.client = Mock()
        redis_client.client.get.return_value = json.dumps(cached_value) if cached_value is not None else None
        search = search_class.__new__(search_class)
        search.mysql_client = mysql
        search.redis_client = redis_client
        search.bm25 = Mock()
        search.bm25.get_scores.return_value = np.array([10.0, 0.0])
        search.original_questions = [question, 'other']
        system = new_main.IntegratedQASystem.__new__(new_main.IntegratedQASystem)
        system.logger = Mock()
        system.mysql_client = mysql
        system.bm25_search = search
        from mysql_qa.history.repository import MySQLHistoryRepository
        system.history_repository = MySQLHistoryRepository(mysql)
        system.history_service = Mock()
        system.history_service.get.return_value = []
        system.history_service.append.side_effect = system.history_repository.append_and_trim
        assert list(system.query(question, session_id='faq-session')) == [(answer_text, True)]
        insert_calls = [c for c in mysql.cursor.execute.call_args_list if 'INSERT INTO `conversations`' in c.args[0]]
        assert insert_calls[0].args[1] == ('faq-session', question, answer_text)
        assert mysql.connection.commit.call_count == (2 if cached_value is None else 1)
        mysql.connection.rollback.assert_not_called()
        if cached_value is None:
            assert json.loads(redis_client.client.set.call_args.args[1]) == answer_text
        else:
            mysql.cursor.fetchone.assert_not_called()
    for missing_row in (None, {'answer': None}, {'answer': ''}):
        redis_client.client.get.return_value = None
        mysql.cursor.fetchone.return_value = missing_row
        redis_client.client.set.reset_mock()
        assert search.search(question) == (None, True)
        redis_client.client.set.assert_not_called()
# Patch only external-service initialization; import the real Web/API entry points.
with patch('new_main.IntegratedQASystem') as qa:
    import app
    import api
    assert qa.call_count == 2
    assert Path(app.STATIC_DIR) == PROJECT_ROOT / 'static'
# HTTP history calls must run off-loop; FAQ also persists history.
import asyncio
import threading
import time
import httpx
from mysql_qa.history.service import HistoryBusy
async def check_http():
    owner = threading.get_ident()
    workers = []
    def history(session):
        workers.append(threading.get_ident())
        time.sleep(0.03)
        return []
    app.qa_system.get_session_history.side_effect = history
    app.qa_system.clear_session_history.return_value = True
    app.qa_system.bm25_search.search.return_value = ('faq text', False)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app.app), base_url='http://test') as client:
        response = await client.get('/api/history/session')
        assert response.status_code == 200 and response.json()['history'] == []
        assert workers and owner not in workers
        response = await client.post('/api/query', json={'query': 'question', 'session_id': 'session'})
        assert response.status_code == 200
        app.qa_system.update_session_history.assert_called_once_with('session', 'question', 'faq text')
        response = await client.delete('/api/history/session')
        assert response.status_code == 200
        app.qa_system.get_session_history.side_effect = HistoryBusy('busy')
        response = await client.get('/api/history/session')
        assert response.status_code == 503
asyncio.run(check_http())
assert sys.path == before, 'Project imports changed sys.path'
assert not any(name in sys.modules for name in ('config', 'vector_store', 'query_classifier', 'document_processor'))
print('Package imports and cwd-independent resources passed.')
"""
            result = subprocess.run([sys.executable, "-B", "-c", code], cwd=temp,
                                    env=env, capture_output=True, text=True,
                                    errors="replace", timeout=120)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            result = subprocess.run([sys.executable, "-B", "-m", "mysql_qa.test"],
                                    cwd=temp, env=env, capture_output=True,
                                    text=True, errors="replace", timeout=30)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertFalse((Path(temp) / "logs").exists())
            self.assertTrue((workspace / "logs" / "app.log").is_file())


if __name__ == "__main__":
    unittest.main()
