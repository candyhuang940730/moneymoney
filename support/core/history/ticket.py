"""客服對話與工單的擁有人由伺服器決定，確認動作不接受新的欄位。"""

import hashlib
from pathlib import Path
import secrets
import time

from flask import current_app, session

from .coversation import Conversation


def current_owner():
    user_id = session.get("site_user_id")
    if user_id is not None:
        user = current_app.extensions["hydra_db"].search_by_id(user_id)
        if user and user["is_active"]:
            return f"user:{user['id']}"
    if "support_guest" not in session:
        session["support_guest"] = secrets.token_urlsafe(24)
    return "guest:" + session["support_guest"]


class Ticket:
    def __init__(self, conversation_id):
        self.owner = current_owner()
        # 前端 UUID 只是分頁識別。即使兩人傳入相同 UUID 也不能共用紀錄。
        self.cid = hashlib.sha256(f"{self.owner}:{conversation_id}".encode()).hexdigest()
        self.history = Conversation()
        self.db = self.history.connection()
        self.db.executescript(Path(__file__).with_name("ticket_schema.sql").read_text(encoding="utf-8"))
        with self.db:
            created = self.db.execute(
                "INSERT OR IGNORE INTO conversations(conversation_id) VALUES (?)", (self.cid,)
            )
            if created.rowcount:
                self.db.execute("INSERT INTO support_owners VALUES (?, ?)", (self.cid, self.owner))
            elif not self.db.execute(
                "SELECT 1 FROM support_owners WHERE conversation_id=? AND owner=?",
                (self.cid, self.owner),
            ).fetchone():
                raise ValueError("無法使用這段對話，請開啟新對話。")

    def list_tickets(self):
        return self.db.execute(
            """SELECT ticket_id, subject, status FROM tickets JOIN support_owners USING(conversation_id)
               WHERE owner=? ORDER BY ticket_id DESC LIMIT 10""", (self.owner,)
        ).fetchall()

    def get_ticket(self, ticket_id):
        return self.db.execute(
            """SELECT ticket_id, subject, description, status FROM tickets
               JOIN support_owners USING(conversation_id) WHERE owner=? AND ticket_id=?""",
            (self.owner, ticket_id),
        ).fetchone()

    def draft_ticket(self, action, description="", ticket_id=None):
        if action not in {"create_ticket", "update_ticket", "close_ticket"}:
            raise ValueError("不支援這項工單操作。")
        if action != "create_ticket":
            row = self.get_ticket(ticket_id)
            if not row:
                raise ValueError("沒有找到可存取的工單。")
            if row["status"] == "已結案":
                raise ValueError("這張工單已結案。")
            if action == "close_ticket":
                description = row["description"]
        if not description.strip() or len(description) > 1800:
            raise ValueError("請提供 1 至 1800 個字元的問題說明。")
        subject = " ".join(description.split())[:48] if action == "create_ticket" else row["subject"]
        token = secrets.token_urlsafe(24)
        with self.db:
            self.db.execute("DELETE FROM ticket_drafts WHERE expires_at <= ?", (int(time.time()),))
            self.db.execute(
                """INSERT OR REPLACE INTO ticket_drafts
                   (conversation_id, token, action, ticket_id, subject, description, expires_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (self.cid, token, action, ticket_id, subject, description, int(time.time()) + 600),
            )
        return {"token": token, "action": action, "ticket_id": ticket_id,
                "subject": subject, "description": description}

    def confirm(self, token, cancel=False):
        # 取得寫入鎖後才取草稿，避免重複按鈕建立兩張工單。
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            draft = self.db.execute(
                """SELECT * FROM ticket_drafts
                   WHERE conversation_id=? AND token=? AND expires_at>?""",
                (self.cid, token, int(time.time())),
            ).fetchone()
            if not draft:
                raise ValueError("草稿已失效或已處理，請查看我的工單。")
            self.db.execute("DELETE FROM ticket_drafts WHERE token=?", (token,))
            if cancel:
                return "已取消草稿，工單沒有變更。"
            action = draft["action"]
            if action == "create_ticket":
                cursor = self.db.execute(
                    "INSERT INTO tickets(conversation_id, subject, description) VALUES (?, ?, ?)",
                    (self.cid, draft["subject"], draft["description"]),
                )
                return f"已建立工單 #{cursor.lastrowid}，目前為待處理。"

            number = draft["ticket_id"]
            row = self.get_ticket(number)
            if not row or row["status"] == "已結案":
                raise ValueError("找不到可更新的工單。")
            if action == "close_ticket":
                self.db.execute(
                    "UPDATE tickets SET status='已結案', updated_at=CURRENT_TIMESTAMP WHERE ticket_id=?",
                    (number,),
                )
                return f"工單 #{number} 已結案，紀錄已保留。"
            self.db.execute(
                "UPDATE tickets SET description=?, updated_at=CURRENT_TIMESTAMP WHERE ticket_id=?",
                (draft["description"], number),
            )
            return f"已更新工單 #{number} 的問題說明。"
