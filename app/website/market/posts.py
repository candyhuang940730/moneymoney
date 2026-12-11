"""HYDRA Underground 賣家貼文與本機 IDOR 教學關卡。

圖片上傳已停用：商品視覺由前端依「category」產生科技圖示。
為了相容既有資料，資料表的 image_filename 欄位暫時保留，不再讀寫圖片檔案。
正式商品管理採用登入 Session 與貼文擁有者檢查；IDOR 教學資料維持獨立。
"""

import os
import sqlite3
from contextlib import closing
from functools import wraps
from pathlib import Path

from flask import (
    Blueprint,
    abort,
    current_app,
    g,
    redirect,
    render_template,
    request,
    url_for,
)

posts_bp = Blueprint("posts", __name__, url_prefix="/site/posts")

CATEGORIES = ["電子產品", "服飾配件", "生活用品", "遊戲娛樂", "收藏商品", "其他"]
STATUSES = {"active": "上架中", "inactive": "已下架", "draft": "草稿"}


def seller_required(view):
    """限制賣家管理路由；身分資料僅從伺服器登入 Session 取得。"""
    @wraps(view)
    def wrapped(*args, **kwargs):
        # 評論模組已有共用的 Session 使用者查詢函式；延遲匯入避免循環參照。
        from app.website.market.reviews import current_site_user

        user = current_site_user()
        if user is None:
            return redirect(url_for("website.index"))
        if not (bool(user["is_admin"]) or user["user_role"] == "seller"):
            abort(403, description="只有賣家或管理員可以操作賣家功能")
        g.current_seller = user
        return view(*args, **kwargs)
    return wrapped


def require_post_owner(post):
    """正常貼文必須由作者本人（或管理員）管理。"""
    user = g.current_seller
    if post is None or (
        not bool(user["is_admin"]) and post["author"] != user["UserName"]
    ):
        abort(404)


# =================================
# SQLite 資料庫
# =================================


def get_db():
    folder = Path(current_app.instance_path)
    folder.mkdir(parents=True, exist_ok=True)

    db_path = folder / "seller_posts.sqlite3"
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")

    # 保留舊的 image_filename 欄位，避免破壞已建立的資料庫與文章。
    # 新增、編輯貼文時不再存取圖片，也不會使用圖片路由。
    conn.execute("""
        CREATE TABLE IF NOT EXISTS seller_posts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            content TEXT NOT NULL,
            author TEXT NOT NULL,
            image_filename TEXT,
            price INTEGER NOT NULL DEFAULT 0,
            category TEXT NOT NULL DEFAULT '其他',
            status TEXT NOT NULL DEFAULT 'active',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
    """)

    columns = {row["name"] for row in conn.execute("PRAGMA table_info(seller_posts)")}

    # 舊資料表相容處理
    if "image_filename" not in columns:
        conn.execute("ALTER TABLE seller_posts ADD COLUMN image_filename TEXT")

    if "price" not in columns:
        conn.execute("""
            ALTER TABLE seller_posts
            ADD COLUMN price INTEGER NOT NULL DEFAULT 0
        """)

    if "category" not in columns:
        conn.execute("""
            ALTER TABLE seller_posts
            ADD COLUMN category TEXT NOT NULL DEFAULT '其他'
        """)

    if "status" not in columns:
        conn.execute("""
            ALTER TABLE seller_posts
            ADD COLUMN status TEXT NOT NULL DEFAULT 'active'
        """)

    conn.commit()
    return conn


# =================================
# 商品資料驗證
# =================================


def get_product_fields():
    price_text = request.form.get("price", "").strip()
    category = request.form.get("category", "").strip()
    status = request.form.get("status", "active").strip()

    try:
        price = int(price_text)
    except (ValueError, TypeError):
        abort(400, description="請輸入正確的整數價格")

    if price < 0 or price > 100000000:
        abort(400, description="商品價格超出允許範圍")

    if category not in CATEGORIES:
        abort(400, description="請選擇有效的商品分類")

    if status not in STATUSES:
        abort(400, description="無效的商品狀態")

    return price, category, status


# =================================
# 公開貼文列表：只顯示上架商品
# =================================


@posts_bp.route("/")
def post_list():
    with closing(get_db()) as conn:
        rows = conn.execute("""
            SELECT *
            FROM seller_posts
            WHERE status = 'active'
            ORDER BY id DESC
        """).fetchall()

    return render_template(
        "website/posts/list.html",
        posts=[dict(row) for row in rows],
    )


# =================================
# 新增貼文：不再上傳圖片
# =================================


@posts_bp.route("/create", methods=["GET", "POST"])
@seller_required
def create_post():
    if request.method == "POST":
        title = request.form.get("title", "").strip()
        content = request.form.get("content", "").strip()

        if not title or not content:
            abort(400, description="標題和內容不可空白")

        if len(title) > 100:
            abort(400, description="標題不可超過100字")

        price, category, status = get_product_fields()

        # 直接使用已登入的賣家帳號，避免使用者自行指定文章作者。
        author = g.current_seller["UserName"]

        with closing(get_db()) as conn:
            conn.execute(
                """
                INSERT INTO seller_posts
                    (title, content, author, price, category, status)
                VALUES (?, ?, ?, ?, ?, ?)
            """,
                (title, content, author, price, category, status),
            )
            conn.commit()

        return redirect(url_for("posts.post_list"))

    return render_template(
        "website/posts/create.html",
        categories=CATEGORIES,
        statuses=STATUSES,
    )


# =================================
# 公開貼文詳情：只允許查看上架商品
# =================================


@posts_bp.route("/<int:post_id>")
def post_detail(post_id):
    with closing(get_db()) as conn:
        row = conn.execute(
            """
            SELECT *
            FROM seller_posts
            WHERE id = ? AND status = 'active'
        """,
            (post_id,),
        ).fetchone()

    if row is None:
        abort(404)

    return render_template(
        "website/posts/detail.html",
        post=dict(row),
        is_seller_preview=False,
    )


# =================================
# 編輯貼文：僅更新文字、價格、分類與狀態
# =================================


@posts_bp.route("/<int:post_id>/edit", methods=["GET", "POST"])
@seller_required
def edit_post(post_id):
    with closing(get_db()) as conn:
        row = conn.execute(
            """
            SELECT *
            FROM seller_posts
            WHERE id = ?
        """,
            (post_id,),
        ).fetchone()

    require_post_owner(row)

    post = dict(row)

    if request.method == "POST":
        title = request.form.get("title", "").strip()
        content = request.form.get("content", "").strip()

        if not title or not content:
            abort(400, description="標題和內容不可空白")

        if len(title) > 100:
            abort(400, description="標題不可超過100字")

        price, category, status = get_product_fields()

        with closing(get_db()) as conn:
            values = (title, content, price, category, status, post_id)
            if g.current_seller["is_admin"]:
                result = conn.execute(
                    """UPDATE seller_posts
                       SET title = ?, content = ?, price = ?, category = ?, status = ?
                       WHERE id = ?""",
                    values,
                )
            else:
                result = conn.execute(
                    """UPDATE seller_posts
                       SET title = ?, content = ?, price = ?, category = ?, status = ?
                       WHERE id = ? AND author = ?""",
                    (*values, g.current_seller["UserName"]),
                )
            if result.rowcount != 1:
                abort(404)
            conn.commit()

        return redirect(url_for("posts.seller_preview", post_id=post_id))

    return render_template(
        "website/posts/edit.html",
        post=post,
        categories=CATEGORIES,
        statuses=STATUSES,
    )


# =================================
# 刪除貼文：不再操作圖片檔案
# =================================


@posts_bp.route("/<int:post_id>/delete", methods=["POST"])
@seller_required
def delete_post(post_id):
    with closing(get_db()) as conn:
        row = conn.execute(
            "SELECT id, author FROM seller_posts WHERE id = ?",
            (post_id,),
        ).fetchone()
        require_post_owner(row)

        if g.current_seller["is_admin"]:
            result = conn.execute(
                "DELETE FROM seller_posts WHERE id = ?", (post_id,)
            )
        else:
            result = conn.execute(
                "DELETE FROM seller_posts WHERE id = ? AND author = ?",
                (post_id, g.current_seller["UserName"]),
            )
        if result.rowcount != 1:
            abort(404)
        conn.commit()

    return redirect(url_for("posts.post_list"))


# =================================
# Seller Dashboard：搜尋、篩選、排序、分頁
# =================================


@posts_bp.route("/dashboard")
@seller_required
def seller_dashboard():
    seller = g.current_seller["UserName"]
    is_admin = bool(g.current_seller["is_admin"])

    keyword = request.args.get("q", "").strip()[:100]
    selected_status = request.args.get("status", "all")
    selected_sort = request.args.get("sort", "newest")

    if selected_status not in {"all", "active", "inactive", "draft"}:
        selected_status = "all"

    sort_options = {
        "newest": "id DESC",
        "oldest": "id ASC",
        "price_high": "price DESC, id DESC",
        "price_low": "price ASC, id DESC",
    }

    if selected_sort not in sort_options:
        selected_sort = "newest"

    per_page = 5
    try:
        page = int(request.args.get("page", "1"))
    except ValueError:
        page = 1

    page = max(page, 1)

    with closing(get_db()) as conn:
        if is_admin:
            count_rows = conn.execute(
                "SELECT status, COUNT(*) AS total FROM seller_posts GROUP BY status"
            ).fetchall()
        else:
            count_rows = conn.execute(
                """SELECT status, COUNT(*) AS total
                   FROM seller_posts WHERE author = ? GROUP BY status""",
                (seller,),
            ).fetchall()

        counts = {"all": 0, "active": 0, "inactive": 0, "draft": 0}

        for row in count_rows:
            if row["status"] in counts:
                counts[row["status"]] = row["total"]
                counts["all"] += row["total"]

        conditions = [] if is_admin else ["author = ?"]
        parameters = [] if is_admin else [seller]

        if selected_status != "all":
            conditions.append("status = ?")
            parameters.append(selected_status)

        if keyword:
            conditions.append("(title LIKE ? OR content LIKE ?)")
            pattern = f"%{keyword}%"
            parameters.extend([pattern, pattern])

        where_clause = " AND ".join(conditions) if conditions else "1 = 1"

        total = conn.execute(
            f"""
            SELECT COUNT(*)
            FROM seller_posts
            WHERE {where_clause}
        """,
            parameters,
        ).fetchone()[0]

        total_pages = max(1, (total + per_page - 1) // per_page)
        page = min(page, total_pages)
        offset = (page - 1) * per_page

        sql = f"""
            SELECT *
            FROM seller_posts
            WHERE {where_clause}
            ORDER BY {sort_options[selected_sort]}
            LIMIT ? OFFSET ?
        """
        rows = conn.execute(sql, [*parameters, per_page, offset]).fetchall()

    return render_template(
        "website/posts/dashboard.html",
        posts=[dict(row) for row in rows],
        counts=counts,
        seller=seller,
        is_admin=is_admin,
        keyword=keyword,
        selected_status=selected_status,
        selected_sort=selected_sort,
        page=page,
        total_pages=total_pages,
        total=total,
    )


# =================================
# 賣家商品預覽（本機測試）
# =================================


@posts_bp.route("/dashboard/preview/<int:post_id>")
@seller_required
def seller_preview(post_id):
    with closing(get_db()) as conn:
        row = conn.execute(
            "SELECT * FROM seller_posts WHERE id = ?",
            (post_id,),
        ).fetchone()
    require_post_owner(row)

    return render_template(
        "website/posts/detail.html",
        post=dict(row),
        is_seller_preview=True,
    )


# =================================
# 快速上架 / 下架（本機測試）
# =================================


@posts_bp.route("/<int:post_id>/toggle-status", methods=["POST"])
@seller_required
def toggle_post_status(post_id):
    with closing(get_db()) as conn:
        row = conn.execute(
            "SELECT status, author FROM seller_posts WHERE id = ?",
            (post_id,),
        ).fetchone()
        require_post_owner(row)
        if row["status"] == "draft":
            abort(400, description="請先編輯草稿")

        new_status = "inactive" if row["status"] == "active" else "active"
        if g.current_seller["is_admin"]:
            result = conn.execute(
                "UPDATE seller_posts SET status = ? WHERE id = ?",
                (new_status, post_id),
            )
        else:
            result = conn.execute(
                "UPDATE seller_posts SET status = ? WHERE id = ? AND author = ?",
                (new_status, post_id, g.current_seller["UserName"]),
            )
        if result.rowcount != 1:
            abort(404)
        conn.commit()

    return redirect(url_for("posts.seller_dashboard"))


# ==========================================
# HYDRA CTF - IDOR 私人貼文挑戰
# 僅供本機教學測試；故意保留測試用 IDOR
# ==========================================


def setup_idor_posts(conn):
    # 獨立 CTF 資料表，不影響正常商品貼文。
    conn.execute("""
        CREATE TABLE IF NOT EXISTS seller_ctf_idor_posts (
            id INTEGER PRIMARY KEY,
            author TEXT NOT NULL,
            title TEXT NOT NULL,
            content TEXT NOT NULL,
            status TEXT NOT NULL
        )
    """)

    demo_posts = [
        (1, "seller01", "進貨紀錄", "這是我的私人進貨紀錄。", "draft"),
        (2, "seller01", "未公開的交易情報", "這篇貼文還沒有公開。", "draft"),
        (3, "seller02", "機密交易情報", "這是其他賣家的機密資料。", "draft"),
    ]

    conn.executemany(
        """
        INSERT OR IGNORE INTO seller_ctf_idor_posts
            (id, author, title, content, status)
        VALUES (?, ?, ?, ?, ?)
    """,
        demo_posts,
    )

    flag = os.environ.get("SELLER_IDOR_FLAG")
    if not flag:
        abort(503, description="尚未設定 IDOR Flag")

    # 將 Flag 放在 seller02 的私人草稿。
    conn.execute(
        """
        UPDATE seller_ctf_idor_posts
        SET content = ?
        WHERE id = 3 AND author = 'seller02'
    """,
        ("這是 seller02 的私人機密情報。\n" "其他賣家禁止查看。\n\n" f"FLAG: {flag}",),
    )
    conn.commit()


@posts_bp.route("/ctf/idor")
@posts_bp.route("/ctf/idor/<int:post_id>")
def seller_idor_challenge(post_id=None):
    # 只允許明確啟用的本機測試環境。
    if (
        os.environ.get("ENABLE_IDOR_LAB") != "1"
        or request.remote_addr not in ("127.0.0.1", "::1")
        or request.host not in ("127.0.0.1:5000", "localhost:5000")
    ):
        abort(404)

    # 暫時模擬登入者 seller01。
    current_seller = "seller01"

    with closing(get_db()) as conn:
        setup_idor_posts(conn)

        # 正常列表只顯示自己的貼文。
        own_posts = conn.execute(
            """
            SELECT *
            FROM seller_ctf_idor_posts
            WHERE author = ?
            ORDER BY id
        """,
            (current_seller,),
        ).fetchall()

        post = None
        if post_id is not None:
            # CTF 刻意留下 IDOR：僅檢查貼文 ID，未驗證 author。
            row = conn.execute(
                """
                SELECT *
                FROM seller_ctf_idor_posts
                WHERE id = ?
            """,
                (post_id,),
            ).fetchone()

            if row is None:
                abort(404)
            post = dict(row)

    return render_template(
        "website/posts/ctf_idor.html",
        posts=[dict(row) for row in own_posts],
        post=post,
        current_seller=current_seller,
    )


# 匯入評論與買家留言模組，讓路由註冊到既有 posts_bp。
# 必須放在檔案最末端、所有 posts_bp 路由之後。
from app.website.market import reviews  # noqa: E402,F401
from app.website.market import comments  # noqa: E402,F401
