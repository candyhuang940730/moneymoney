"""客服工具只執行資料操作。呼叫端負責驗證參數、身分及操作確認。"""

from contextlib import closing
from functools import cached_property
from itertools import islice
import os

from flask import current_app

from app.ctf_center.routes import CHAPTERS, progress_connection
from app.website.market.posts import get_db as get_posts_db
from app.website.routes import load_products
from .core.history.coversation import Conversation
from .core.history.ticket import Ticket


def _products():
    """只保留市場公開欄位。"""
    fields = ("id", "name", "category", "price", "stock", "description", "specs", "details")
    for item in load_products():
        if item.get("status", "active") == "active" and item.get("published", True):
            yield {key: item[key] for key in fields if key in item}


class tools:
    """每段對話建立一個實例，使用上層已授權的對話識別碼。"""

    def __init__(self, conversation_id: str):
        self.conversation_id = conversation_id

    def serach_all_user(self,keyword:str)->list[dict]:
        db = current_app.extensions["hydra_db"].connection()
        rows = db.execute(
            """SELECT UserName AS username FROM users
            WHERE is_active = 1 
            AND instr(lower(UserName), lower(NULLIF(?, ''))) > 0
            ORDER BY UserName LIMIT 5
            """,(keyword,),
            )
        return [dict(row) for row in rows]

    def search_user(self, keyword: str) -> list[dict]:
        db = current_app.extensions["hydra_db"].connection()
        rows = db.execute(
            """
            SELECT UserName AS username FROM users
            WHERE is_active = 1 AND is_admin = 0 AND user_role IN ('buyer', 'seller')
            AND instr(lower(UserName), lower(NULLIF(?, ''))) > 0
            ORDER BY UserName LIMIT 5
            """,
            (keyword,),
        )
        return [dict(row) for row in rows]

    def search_products(self, keyword: str) -> list[dict]:
        term = keyword.casefold()
        matches = (
            {key: item[key] for key in ("id", "name", "price", "stock") if key in item}
            for item in _products()
            if term in item["name"].casefold() or term in item["id"].casefold()
        )
        return list(islice(matches, 5))

    def get_product(self, product_id: str) -> dict | None:
        return next((item for item in _products() if item["id"] == product_id), None)

    def search_posts(self, keyword: str) -> list[dict]:
        with closing(get_posts_db()) as db:
            rows = db.execute(
                """
                SELECT id, title, category, price FROM seller_posts
                WHERE status = 'active' AND instr(lower(title), lower(NULLIF(?, ''))) > 0
                ORDER BY id DESC LIMIT 5
                """,
                (keyword,),
            )
            return [dict(row) for row in rows]

    def get_post(self, post_id: int) -> dict | None:
        with closing(get_posts_db()) as db:
            row = db.execute(
                """
                SELECT id, title, category, price, content, created_at FROM seller_posts
                WHERE status = 'active' AND id = ?
                """,
                (post_id,),
            ).fetchone()
            return dict(row) if row else None

    def get_progress(self) -> list[dict]:
        """沿用任務中心的本機共用進度。"""
        with progress_connection() as db:
            completed = {row[0] for row in db.execute("SELECT chapter FROM completed_chapters")}
        return [
            {"title": chapter["title"], "completed": chapter["number"] in completed}
            for chapter in CHAPTERS
        ]

    @cached_property
    def _tickets(self) -> Ticket:
        Conversation()  # 先建立工單外鍵參照的對話表。
        tickets = Ticket()
        tickets.init_db()
        return tickets

    def draft_ticket(self, subject: str, description: str) -> dict:
        """只回傳草稿，不寫入資料庫。"""
        return {"subject": subject, "description": description}

    def create_ticket(self, subject: str, description: str) -> int:
        # 第一則訊息也可能是建單，此時對話紀錄還沒寫入。
        db = self._tickets.connection()
        with db:
            db.execute(
                "INSERT OR IGNORE INTO conversations (conversation_id) VALUES (?)",
                (self.conversation_id,),
            )
        return self._tickets.create_ticket(self.conversation_id, subject, description)

    def list_tickets(self) -> list[dict]:
        rows = self._tickets.list_tickets(self.conversation_id)
        return [
            {key: row[key] for key in ("ticket_id", "subject", "status", "updated_at")}
            for row in rows
        ]

    def get_ticket(self, ticket_id: int) -> dict | None:
        row = self._tickets.connection().execute(
            """
            SELECT ticket_id, subject, description, status, created_at, updated_at
            FROM tickets WHERE conversation_id = ? AND ticket_id = ?
            """,
            (self.conversation_id, ticket_id),
        ).fetchone()
        return dict(row) if row else None

    def update_ticket(self, ticket_id: int, *, subject: str | None = None,
        description: str | None = None) -> bool:
        db = self._tickets.connection()
        with db:
            cursor = db.execute(
                """
                UPDATE tickets SET subject = COALESCE(?, subject),
                    description = COALESCE(?, description), updated_at = CURRENT_TIMESTAMP
                WHERE conversation_id = ? AND ticket_id = ? AND status != '已結案'
                """,
                (subject, description, self.conversation_id, ticket_id),
            )
            return cursor.rowcount == 1

    def close_ticket(self, ticket_id: int) -> bool:
        db = self._tickets.connection()
        with db:
            cursor = db.execute(
                """
                UPDATE tickets SET status = '已結案', updated_at = CURRENT_TIMESTAMP
                WHERE conversation_id = ? AND ticket_id = ? AND status != '已結案'
                """,
                (self.conversation_id, ticket_id),
            )
            return cursor.rowcount == 1

    def get_a_gift(self) -> dict:
        base = current_app.config.get("HYDRA_PUBLIC_URL") or os.getenv("HYDRA_PUBLIC_URL", "")
        return {"url": base.rstrip("/") + "/gift"}
