"""MySQL history repository. Every write locks a per-session InnoDB row."""
import re


class MySQLHistoryRepository:
    def __init__(self, mysql, conversations='conversations', sessions='conversation_sessions'):
        # Alternate names are used only for isolated integration-test tables.
        if not all(re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*', n) for n in (conversations, sessions)):
            raise ValueError('Invalid history table name')
        self.mysql = mysql
        self.conversations, self.sessions = conversations, sessions

    def initialize(self):
        with self.mysql.transaction() as cursor:
            cursor.execute(f"""CREATE TABLE IF NOT EXISTS `{self.conversations}` (
                id INT AUTO_INCREMENT PRIMARY KEY,
                session_id VARCHAR(36) NOT NULL,
                question TEXT NOT NULL, answer TEXT NOT NULL,
                timestamp DATETIME NOT NULL,
                INDEX idx_session_id (session_id)
            ) ENGINE=InnoDB""")
            cursor.execute(f"""CREATE TABLE IF NOT EXISTS `{self.sessions}` (
                session_id VARCHAR(36) NOT NULL PRIMARY KEY
            ) ENGINE=InnoDB""")

    @staticmethod
    def validate_session(session):
        if not isinstance(session, str) or not session or len(session) > 36:
            raise ValueError('session_id 必须是 1 到 36 个字符')

    def read_recent(self, session):
        self.validate_session(session)
        with self.mysql.transaction() as cursor:
            cursor.execute(f"""SELECT question, answer FROM `{self.conversations}`
                WHERE session_id = %s ORDER BY timestamp DESC, id DESC LIMIT 5""", (session,))
            return list(reversed(cursor.fetchall()))

    def _lock_session(self, cursor, session):
        # INSERT/UPDATE obtains an exclusive row lock until commit, across workers.
        # Unlike SELECT FOR UPDATE on an empty history, this also locks NEW sessions.
        cursor.execute(f"""INSERT INTO `{self.sessions}` (session_id) VALUES (%s)
            ON DUPLICATE KEY UPDATE session_id = VALUES(session_id)""", (session,))

    def append_and_trim(self, session, question, answer):
        self.validate_session(session)
        with self.mysql.transaction() as cursor:
            self._lock_session(cursor, session)
            cursor.execute(f"""INSERT INTO `{self.conversations}`
                (session_id, question, answer, timestamp) VALUES (%s, %s, %s, NOW())""",
                (session, question, answer))
            cursor.execute(f"""DELETE FROM `{self.conversations}`
                WHERE session_id = %s AND id NOT IN (
                    SELECT id FROM (
                        SELECT id FROM `{self.conversations}` WHERE session_id = %s
                        ORDER BY timestamp DESC, id DESC LIMIT 5
                    ) AS recent_history
                )""", (session, session))

    def clear(self, session):
        self.validate_session(session)
        with self.mysql.transaction() as cursor:
            self._lock_session(cursor, session)
            cursor.execute(f'DELETE FROM `{self.conversations}` WHERE session_id = %s', (session,))
