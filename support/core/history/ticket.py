import sqlite3
from contextlib import closing
from pathlib import Path
from support.config import CONFIG_PATH
from flask import g

class Ticket:
    def __init__(self):
        self.db_path = CONFIG_PATH.with_name("support.sqlite3")
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.schema_path = Path(__file__).with_name("ticket_schema.sql")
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

    def create_ticket(self, conversation_id, subject, description):
        conn = self.connection()
        with conn:
            cursor = conn.execute(
                "INSERT INTO tickets (conversation_id, subject, description) VALUES (?, ?, ?)",
                (conversation_id, subject, description),
            )
        return cursor.lastrowid

    def search_ticket(self, ticket_id):
        return self.connection().execute(
            "SELECT * FROM tickets WHERE ticket_id = ?", (ticket_id,)
        ).fetchone()

    def list_tickets(self, conversation_id):
        return self.connection().execute(
            "SELECT * FROM tickets WHERE conversation_id = ? ORDER BY ticket_id DESC",
            (conversation_id,),
        ).fetchall()

    def get_status(self, ticket_id):
        ticket = self.search_ticket(ticket_id)
        return None if ticket is None else ticket["status"]

    def update_ticket(
        self, ticket_id, *, subject=None, description=None, status=None, conversation_id=None
    ):
        """更新有提供的欄位；未提供欄位或找不到工單時回傳 False。"""
        if all(value is None for value in (subject, description, status, conversation_id)):
            return False
        conn = self.connection()
        with conn:
            cursor = conn.execute(
                """
                UPDATE tickets
                SET subject = COALESCE(?, subject),
                    description = COALESCE(?, description),
                    status = COALESCE(?, status),
                    conversation_id = COALESCE(?, conversation_id),
                    updated_at = CURRENT_TIMESTAMP
                WHERE ticket_id = ?
                """,
                (subject, description, status, conversation_id, ticket_id),
            )
        return cursor.rowcount == 1

    def update_status(self, ticket_id, new_status):
        return self.update_ticket(ticket_id, status=new_status)

    def delete_ticket(self, ticket_id):
        conn = self.connection()
        with conn:
            cursor = conn.execute("DELETE FROM tickets WHERE ticket_id = ?", (ticket_id,))
        return cursor.rowcount == 1
