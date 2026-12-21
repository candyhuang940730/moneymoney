import json
import sqlite3
from contextlib import closing
from pathlib import Path
from support.config import CONFIG_PATH
from flask import g

class Conversation:
    def __init__(self):
        self.db_path = CONFIG_PATH.with_name("support.sqlite3")
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.schema_path = Path(__file__).with_name("conversation_schema.sql")
        self.init_db()
    def init_db(self):
        with closing(sqlite3.connect(self.db_path)) as conn:
            conn.executescript(self.schema_path.read_text(encoding="utf-8"))
            conn.commit()
    def connection(self):
        if "history_conn" not in g:
            g.history_conn = sqlite3.connect(self.db_path)
            g.history_conn.execute("PRAGMA foreign_keys = ON")
            g.history_conn.row_factory = sqlite3.Row
        return g.history_conn
    
    def search_conversation(self,conversation_id):
        self.conversation_id = conversation_id
        sql = """SELECT conversation_id, messages, created_at
        FROM conversations
        WHERE conversation_id = ?
        """
        db = self.connection()
        data = db.execute(sql,(conversation_id,)).fetchone()
        return data

    def get_messages(self,conversation_id):
        data = self.search_conversation(conversation_id)
        if data is None:
            return []
        return json.loads(data["messages"])

    def update_messages(self, conversation_id, msg_order, new_message):
        if type(msg_order) is not int or msg_order < 0:
            return False
        path = f"$[{msg_order}].content"
        conn = self.connection()
        with conn:
            cursor = conn.execute(
                """
                UPDATE conversations
                SET messages = json_set(messages, ?, ?)
                WHERE conversation_id = ?
                AND json_type(messages, ?) = 'text'
                """,
                (path, new_message, conversation_id, path),
            )
        return cursor.rowcount == 1

    def insert_new_message(self, conversation_id, user_text, assistant_text, *, local_only=False):
        conn = self.connection()
        with conn:
            conn.execute(
                """
                INSERT INTO conversations (conversation_id) VALUES (?)
                ON CONFLICT(conversation_id) DO NOTHING
                """,
                (conversation_id,),
            )
            conn.execute(
                """
                UPDATE conversations
                SET messages = json_insert(
                    messages,
                    '$[#]', json_object('role', 'user',      'content', ?, 'local_only', ?),
                    '$[#]', json_object('role', 'assistant', 'content', ?, 'local_only', ?)
                )
                WHERE conversation_id = ?
                """,
                (user_text, local_only, assistant_text, local_only, conversation_id),
            )

    def delete_conversation(self, conversation_id):
        conn = self.connection()
        with conn:
            cursor = conn.execute(
                "DELETE FROM conversations WHERE conversation_id = ?",
                (conversation_id,),
            )
        return cursor.rowcount == 1
