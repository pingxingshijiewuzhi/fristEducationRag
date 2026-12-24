import unittest
from unittest.mock import Mock
from sqlalchemy import create_engine
from sqlalchemy.pool import QueuePool
from mysql_qa.db.MySQLClient import MySQLClient, DatabaseBusy


class PoolTests(unittest.TestCase):
    def test_commit_rollback_and_release(self):
        client = MySQLClient.__new__(MySQLClient)
        client.engine = Mock()
        connection = client.engine.raw_connection.return_value
        cursor = connection.cursor.return_value
        with client.transaction() as actual:
            self.assertIs(actual, cursor)
        connection.commit.assert_called_once()
        cursor.close.assert_called_once()
        connection.close.assert_called_once()
        connection.reset_mock()
        with self.assertRaises(ValueError):
            with client.transaction():
                raise ValueError('failure')
        connection.rollback.assert_called_once()
        connection.close.assert_called_once()

    def test_bounded_pool_and_independent_cursors(self):
        client = MySQLClient.__new__(MySQLClient)
        pool = QueuePool(lambda: Mock(), pool_size=2, max_overflow=0, timeout=0.02)
        client.engine = Mock()
        client.engine.raw_connection.side_effect = pool.connect
        client.engine.dispose.side_effect = pool.dispose
        try:
            with client.transaction() as first, client.transaction() as second:
                self.assertIsNot(first, second)
                with self.assertRaises(DatabaseBusy):
                    with client.transaction():
                        self.fail('pool exceeded configured capacity')
            with client.transaction() as cursor:
                cursor.execute('SELECT 1')
                cursor.execute.assert_called_with('SELECT 1')
        finally:
            client.close()
