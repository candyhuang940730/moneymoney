"""HYDRA 賣家貼文評論與賣家回覆（真實商品資料，不屬於 CTF IDOR）。

由 app.website.market.posts 在檔案最末端匯入，使用同一個 posts_bp。
"""

import secrets
import sqlite3
from contextlib import closing
from pathlib import Path

from flask import (
    abort,
    current_app,
    flash,
    redirect,
    render_template,
    request,
    session,
    url_for,
)

from app.website.market.posts import get_db, posts_bp


def current_site_user():
    """以真正登入 Session 識別身分；不信任表單的 username/role。"""
    user_id = session.get("site_user_id")
    if not isinstance(user_id, int):
        return None

    user_db = Path(current_app.instance_path) / "hydra_db.sqlite3"
    if not user_db.is_file():
        return None

    with closing(sqlite3.connect(user_db)) as conn:
        conn.row_factory = sqlite3.Row
        user = conn.execute(
            """SELECT id, UserName, user_role, is_admin, is_active
               FROM users WHERE id = ?""",
            (user_id,),
        ).fetchone()

    return dict(user) if user and user["is_active"] else None


def prepare_reviews(conn):
    # 評論與 CTF 的 seller_ctf_idor_posts 完全分離。
    conn.execute("""
        CREATE TABLE IF NOT EXISTS seller_post_reviews (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            post_id INTEGER NOT NULL,
            buyer_id INTEGER NOT NULL,
            buyer_name TEXT NOT NULL,
            rating INTEGER NOT NULL CHECK (rating BETWEEN 1 AND 5),
            content TEXT NOT NULL,
            seller_reply TEXT,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            replied_at TEXT,
            UNIQUE (post_id, buyer_id),
            FOREIGN KEY (post_id) REFERENCES seller_posts(id) ON DELETE CASCADE
        )
    """)
    conn.commit()


def form_csrf_token():
    token = session.get("seller_review_csrf")
    if not token:
        token = secrets.token_urlsafe(32)
        session["seller_review_csrf"] = token
    return token


def verify_review_csrf():
    expected = session.get("seller_review_csrf", "")
    submitted = request.form.get("review_csrf", "")
    if not expected or not secrets.compare_digest(expected, submitted):
        abort(400, description="評論表單驗證失敗，請重新整理後再試")


def seller_can_reply(user, post):
    if not user:
        return False
    return bool(user["is_admin"]) or (
        user["user_role"] == "seller" and user["UserName"] == post["author"]
    )


@posts_bp.context_processor
def inject_review_context():
    if request.endpoint not in {"posts.post_detail", "posts.seller_preview"}:
        return {}
    post_id = (request.view_args or {}).get("post_id")
    if post_id is None:
        return {}

    with closing(get_db()) as conn:
        prepare_reviews(conn)
        post = conn.execute(
            "SELECT id, author FROM seller_posts WHERE id = ?", (post_id,)
        ).fetchone()
        if post is None:
            return {}
        reviews = [
            dict(r)
            for r in conn.execute(
                """SELECT id, buyer_name, rating, content, seller_reply,
                      created_at, replied_at
               FROM seller_post_reviews
               WHERE post_id = ? ORDER BY id DESC LIMIT 100""",
                (post_id,),
            ).fetchall()
        ]
        stats = conn.execute(
            """SELECT COUNT(*) AS total, AVG(rating) AS average
               FROM seller_post_reviews WHERE post_id = ?""",
            (post_id,),
        ).fetchone()
        user = current_site_user()
        already_reviewed = bool(
            user
            and conn.execute(
                """SELECT 1 FROM seller_post_reviews
               WHERE post_id = ? AND buyer_id = ?""",
                (post_id, user["id"]),
            ).fetchone()
        )

    return {
        "review_items": reviews,
        "review_count": stats["total"],
        "review_average": stats["average"] or 0,
        "review_user": user,
        "review_already_posted": already_reviewed,
        "review_can_reply": seller_can_reply(user, post),
        "review_csrf_token": form_csrf_token(),
    }


@posts_bp.post("/<int:post_id>/reviews")
def create_review(post_id):
    user = current_site_user()
    if user is None:
        return redirect(url_for("website.index"))
    if user["user_role"] != "buyer":
        abort(403, description="只有買家可以發表評價")

    verify_review_csrf()
    content = request.form.get("content", "").strip()
    try:
        rating = int(request.form.get("rating", ""))
    except (TypeError, ValueError):
        abort(400, description="請選擇 1～5 星")
    if not (1 <= rating <= 5):
        abort(400, description="請選擇 1～5 星")
    if not (1 <= len(content) <= 500):
        abort(400, description="評論長度須介於 1～500 字")

    with closing(get_db()) as conn:
        prepare_reviews(conn)
        post = conn.execute(
            "SELECT status FROM seller_posts WHERE id = ?", (post_id,)
        ).fetchone()
        if post is None or post["status"] != "active":
            abort(404)
        try:
            conn.execute(
                """INSERT INTO seller_post_reviews
                   (post_id, buyer_id, buyer_name, rating, content)
                   VALUES (?, ?, ?, ?, ?)""",
                (post_id, user["id"], user["UserName"], rating, content),
            )
            conn.commit()
        except sqlite3.IntegrityError:
            flash("你已經評論過這件商品，每位買家限一則評論。", "review_error")
        else:
            flash("評論已成功發布。", "review_success")

    return redirect(url_for("posts.post_detail", post_id=post_id) + "#buyer-reviews")


@posts_bp.post("/<int:post_id>/reviews/<int:review_id>/reply")
def reply_review(post_id, review_id):
    user = current_site_user()
    if user is None:
        return redirect(url_for("website.index"))
    verify_review_csrf()

    reply = request.form.get("reply", "").strip()
    if not (1 <= len(reply) <= 500):
        abort(400, description="回覆長度須介於 1～500 字")

    with closing(get_db()) as conn:
        prepare_reviews(conn)
        post = conn.execute(
            "SELECT author FROM seller_posts WHERE id = ?", (post_id,)
        ).fetchone()
        if post is None:
            abort(404)
        if not seller_can_reply(user, post):
            abort(403, description="只有貼文賣家或管理員可以回覆")
        cursor = conn.execute(
            """UPDATE seller_post_reviews
               SET seller_reply = ?, replied_at = CURRENT_TIMESTAMP
               WHERE id = ? AND post_id = ?""",
            (reply, review_id, post_id),
        )
        if cursor.rowcount != 1:
            abort(404)
        conn.commit()

    flash("回覆已儲存。", "review_success")
    return redirect(url_for("posts.seller_preview", post_id=post_id) + "#buyer-reviews")
