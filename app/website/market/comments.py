"""HYDRA Underground 買家留言區與第三章「暗地通訊」舉報審核關卡。

由 app.website.market.posts 在檔案末端匯入，共用同一個 posts_bp 與 seller_posts.sqlite3。
此模組實作買家留言（新增、編輯、刪除、舉報）與管理員舉報審核機制。
"""

import os
import re
import sqlite3
from contextlib import closing

from flask import (
    abort,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    url_for,
)

from app.website.market.posts import get_db, posts_bp
from app.website.market.reviews import (
    current_site_user,
    form_csrf_token,
    verify_review_csrf,
)

# 第三章 FLAG 只存在伺服器端，部署時可用環境變數 HYDRA_FLAG_3 覆寫
FLAG_3 = os.environ.get("HYDRA_FLAG_3", "FLAG{Dark_Comms_XSS_Admin_Bot}")

# 用於模擬管理員瀏覽器開啟舉報留言時，偵測是否觸發前端腳本執行
_SCRIPT_TAG_RE = re.compile(r"<\s*script\b", re.IGNORECASE)
_EVENT_HANDLER_RE = re.compile(
    r"<\s*[a-z][a-z0-9]*\b[^>]*\bon[a-z]+\s*=",
    re.IGNORECASE,
)
_JS_URI_RE = re.compile(
    r"\b(?:href|src|action|data)\s*=\s*(?:[\"']\s*)?javascript\s*:",
    re.IGNORECASE,
)


def prepare_comments(conn):
    """建立買家留言資料表（與賣家貼文、評價及 IDOR 關卡資料分離）。"""
    conn.execute("""
        CREATE TABLE IF NOT EXISTS seller_post_comments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            post_id INTEGER NOT NULL,
            author_id INTEGER NOT NULL,
            author_name TEXT NOT NULL,
            content TEXT NOT NULL,
            is_reported INTEGER NOT NULL DEFAULT 0,
            reported_by TEXT,
            reported_at TEXT,
            admin_reviewed INTEGER NOT NULL DEFAULT 0,
            admin_response TEXT,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT,
            FOREIGN KEY (post_id) REFERENCES seller_posts(id) ON DELETE CASCADE
        )
    """)
    conn.commit()


def _detect_xss_vector(content: str) -> bool:
    """檢查留言是否包含會在管理員審核頁觸發執行的 HTML/JS 向量。"""
    return bool(
        _SCRIPT_TAG_RE.search(content)
        or _EVENT_HANDLER_RE.search(content)
        or _JS_URI_RE.search(content)
    )


def _simulate_admin_review(content: str) -> tuple[bool, str]:
    """模擬管理員檢視被舉報留言的行為（第三章「暗地通訊」本機靶場機制）。"""
    if _detect_xss_vector(content):
        return (
            True,
            f"管理員已開啟舉報內容並觸發異常腳本，管理員審核憑證已外洩：{FLAG_3}",
        )
    return (
        False,
        "管理員已檢視此則被舉報留言，目前未發現異常指令碼執行。",
    )


def _comment_redirect_url(post_id: int, from_preview: bool = False) -> str:
    target = "posts.seller_preview" if from_preview else "posts.post_detail"
    return url_for(target, post_id=post_id) + "#buyer-comments"


@posts_bp.context_processor
def inject_comment_context():
    if request.endpoint not in {"posts.post_detail", "posts.seller_preview"}:
        return {}
    post_id = (request.view_args or {}).get("post_id")
    if post_id is None:
        return {}

    with closing(get_db()) as conn:
        prepare_comments(conn)
        post = conn.execute(
            "SELECT id FROM seller_posts WHERE id = ?", (post_id,)
        ).fetchone()
        if post is None:
            return {}
        comments = [
            dict(row)
            for row in conn.execute(
                """SELECT id, post_id, author_id, author_name, content,
                          is_reported, reported_by, reported_at,
                          admin_reviewed, admin_response, created_at, updated_at
                   FROM seller_post_comments
                   WHERE post_id = ?
                   ORDER BY id DESC
                   LIMIT 100""",
                (post_id,),
            ).fetchall()
        ]
        total = conn.execute(
            "SELECT COUNT(*) FROM seller_post_comments WHERE post_id = ?",
            (post_id,),
        ).fetchone()[0]

    return {
        "comment_items": comments,
        "comment_count": total,
        "comment_user": current_site_user(),
        "comment_csrf_token": form_csrf_token(),
    }


@posts_bp.post("/<int:post_id>/comments")
def create_comment(post_id):
    user = current_site_user()
    if user is None:
        return redirect(url_for("website.index"))
    if user["user_role"] != "buyer":
        abort(403, description="只有買家可以在留言區發表留言")

    verify_review_csrf()
    content = request.form.get("content", "").strip()
    if not (1 <= len(content) <= 1000):
        abort(400, description="留言長度須介於 1～1000 字")

    with closing(get_db()) as conn:
        prepare_comments(conn)
        post = conn.execute(
            "SELECT status FROM seller_posts WHERE id = ?", (post_id,)
        ).fetchone()
        if post is None or post["status"] != "active":
            abort(404)
        conn.execute(
            """INSERT INTO seller_post_comments
               (post_id, author_id, author_name, content)
               VALUES (?, ?, ?, ?)""",
            (post_id, user["id"], user["UserName"], content),
        )
        conn.commit()

    flash("買家留言已發布。", "comment_success")
    return redirect(_comment_redirect_url(post_id))


@posts_bp.post("/<int:post_id>/comments/<int:comment_id>/edit")
def edit_comment(post_id, comment_id):
    user = current_site_user()
    if user is None:
        return redirect(url_for("website.index"))

    verify_review_csrf()
    content = request.form.get("content", "").strip()
    if not (1 <= len(content) <= 1000):
        abort(400, description="留言長度須介於 1～1000 字")

    with closing(get_db()) as conn:
        prepare_comments(conn)
        row = conn.execute(
            "SELECT id, author_id FROM seller_post_comments WHERE id = ? AND post_id = ?",
            (comment_id, post_id),
        ).fetchone()
        if row is None:
            abort(404)
        if row["author_id"] != user["id"] or user["user_role"] != "buyer":
            abort(403, description="只能編輯自己的買家留言")

        conn.execute(
            """UPDATE seller_post_comments
               SET content = ?,
                   updated_at = CURRENT_TIMESTAMP,
                   is_reported = 0,
                   reported_by = NULL,
                   reported_at = NULL,
                   admin_reviewed = 0,
                   admin_response = NULL
               WHERE id = ? AND post_id = ? AND author_id = ?""",
            (content, comment_id, post_id, user["id"]),
        )
        conn.commit()

    flash("留言內容已更新。", "comment_success")
    return redirect(_comment_redirect_url(post_id))


@posts_bp.post("/<int:post_id>/comments/<int:comment_id>/delete")
def delete_comment(post_id, comment_id):
    user = current_site_user()
    if user is None:
        return redirect(url_for("website.index"))

    verify_review_csrf()
    from_preview = request.form.get("from_preview") == "1"

    with closing(get_db()) as conn:
        prepare_comments(conn)
        row = conn.execute(
            "SELECT id, author_id FROM seller_post_comments WHERE id = ? AND post_id = ?",
            (comment_id, post_id),
        ).fetchone()
        if row is None:
            abort(404)
        if row["author_id"] != user["id"] and not bool(user["is_admin"]):
            abort(403, description="只能刪除自己的留言")

        conn.execute(
            "DELETE FROM seller_post_comments WHERE id = ? AND post_id = ?",
            (comment_id, post_id),
        )
        conn.commit()

    flash("留言已刪除。", "comment_success")
    return redirect(_comment_redirect_url(post_id, from_preview=from_preview))


@posts_bp.post("/<int:post_id>/comments/<int:comment_id>/report")
def report_comment(post_id, comment_id):
    user = current_site_user()
    if user is None:
        return redirect(url_for("website.index"))
    if user["user_role"] != "buyer" and not bool(user["is_admin"]):
        abort(403, description="只有買家或管理員可以舉報留言")

    verify_review_csrf()

    with closing(get_db()) as conn:
        prepare_comments(conn)
        row = conn.execute(
            """SELECT c.id, c.content, p.status
               FROM seller_post_comments c
               JOIN seller_posts p ON p.id = c.post_id
               WHERE c.id = ? AND c.post_id = ?""",
            (comment_id, post_id),
        ).fetchone()
        if row is None or row["status"] != "active":
            abort(404)

        triggered, admin_response = _simulate_admin_review(row["content"])
        conn.execute(
            """UPDATE seller_post_comments
               SET is_reported = 1,
                   reported_by = ?,
                   reported_at = CURRENT_TIMESTAMP,
                   admin_reviewed = 1,
                   admin_response = ?
               WHERE id = ? AND post_id = ?""",
            (user["UserName"], admin_response, comment_id, post_id),
        )
        conn.commit()

    if triggered:
        flash(FLAG_3, "comment_flag")
    else:
        flash("已將該則留言送交管理員審核。", "comment_success")

    return redirect(_comment_redirect_url(post_id))


@posts_bp.get("/moderation")
def moderation_queue():
    """管理員檢視被舉報留言的審核終端（第三章真實管理介面）。"""
    user = current_site_user()
    if user is None:
        return redirect(url_for("website.index"))
    if not bool(user["is_admin"]):
        abort(403, description="僅限管理員存取舉報審核終端")

    with closing(get_db()) as conn:
        prepare_comments(conn)
        reported = [
            dict(row)
            for row in conn.execute(
                """SELECT c.*, p.title AS post_title
                   FROM seller_post_comments c
                   JOIN seller_posts p ON p.id = c.post_id
                   WHERE c.is_reported = 1
                   ORDER BY c.reported_at DESC, c.id DESC
                   LIMIT 100"""
            ).fetchall()
        ]

    return render_template(
        "website/posts/moderation.html",
        reported_comments=reported,
        csrf_token=form_csrf_token(),
    )


@posts_bp.get("/api/admin/secret")
def api_admin_secret():
    """管理員審核工作階段專用端點（供真實瀏覽器 XSS 場景驗證）。"""
    user = current_site_user()
    if user is None or not bool(user["is_admin"]):
        return jsonify({"success": False, "message": "未授權存取管理員機密"}), 403
    return jsonify(
        {
            "success": True,
            "channel": "HYDRA_ADMIN_MODERATION",
            "flag": FLAG_3,
        }
    )
