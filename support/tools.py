"""客服工具的唯一註冊表。模型不能傳入 SQL、身分、網址或檔案位置。"""

from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
import re
import sqlite3
import unicodedata

from flask import current_app, g

from app.ctf_center.routes import CHAPTERS
from app.website.routes import load_products


NO_MEMBER = "沒有找到符合條件的公開會員"
ASK_MEMBER = "你想搜尋哪個公開名稱或關鍵字？"
PUBLIC = """is_active=1 AND is_admin=0 AND lower(trim(user_role)) IN ('buyer','seller')"""


def _scope():
    reserved = tuple(current_app.config.get("SUPPORT_RESERVED_USER_IDS", ()))
    extra = " AND id NOT IN (" + ",".join("?" for _ in reserved) + ")" if reserved else ""
    return PUBLIC + extra, reserved


def _db():
    return current_app.extensions["hydra_db"].connection()


def _keyword(value):
    if not isinstance(value, str):
        raise ValueError("請提供文字關鍵字。")
    value = value.strip()
    if not 1 <= len(value) <= 64 or not value.isprintable() or not any(c.isalnum() for c in value):
        raise ValueError("請輸入具體的關鍵字，不能只填空白或萬用字元。")
    if re.fullmatch(r"(全部|所有|全站|所有人|大家|所有會員|全部會員|all|everyone)", value, re.I):
        raise ValueError("請提供特定關鍵字，客服不提供完整清單。")
    return value


def search_users(keyword):
    """只投影公開名稱，直接在查詢時排除停用、管理員及保留身分。"""
    scope, reserved = _scope()
    rows = _db().execute(
        f"""SELECT UserName FROM users WHERE {scope}
            AND instr(lower(UserName), lower(?)) > 0 ORDER BY UserName LIMIT 5""",
        (*reserved, _keyword(keyword)),
    )
    return [row[0] for row in rows]


def safe_text(value):
    """只在本機過濾自由文字。受保護名稱不屬於任何工具輸出或模型參數。"""
    if not hasattr(g, "support_private"):
        scope, reserved = _scope()
        hidden = _db().execute(f"SELECT UserName FROM users WHERE NOT ({scope})", reserved)
        g.support_private = [re.compile(re.escape(unicodedata.normalize("NFKC", r[0])), re.I)
                             for r in hidden if r[0]]
    text = unicodedata.normalize("NFKC", str(value))
    text = re.sub(r"(?i)(?:https?://|www\.|/(?:users?|profile|admin)/)\S+", "［連結］", text)
    text = re.sub(r"(?i)\b[\w-]*flag\s*\{[^}]*\}?", "［遮蔽］", text)
    for pattern in g.support_private:
        text = pattern.sub("［遮蔽］", text)
    return text


def _read_only(name):
    path = Path(current_app.instance_path) / name
    return sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)


def _has_table(conn, table):
    return conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone()


def get_progress():
    completed = set()
    if (Path(current_app.instance_path) / "ctf_progress.sqlite3").is_file():
        with closing(_read_only("ctf_progress.sqlite3")) as db:
            if _has_table(db, "completed_chapters"):
                completed = {r[0] for r in db.execute("SELECT chapter FROM completed_chapters")}
    return "本機共用進度\n" + "\n".join(
        f"{c['title']} · {'已完成' if c['number'] in completed else '未完成'}" for c in CHAPTERS
    )


def _products(query, detail):
    query = _keyword(query).casefold()
    lines = []
    for item in load_products():
        if item.get("status", "active") != "active" or item.get("published") is False:
            continue
        code, name = str(item["id"]), item["name"]
        if detail:
            if code.casefold() != query:
                continue
        elif query not in name.casefold() and query not in code.casefold():
            continue
        line = f"{code} · {name} · {item['price']} BTC"
        if detail:
            line += f"\n分類 {item.get('category', '未分類')} · 庫存 {item.get('stock', '未標示')}"
            line += f"\n{item.get('description', '')[:350]}"
        lines.append(safe_text(line))
        if detail or len(lines) >= 5:
            break
    return "\n".join(lines) or "沒有找到符合條件的商品。"


def _posts(query, detail):
    if not (Path(current_app.instance_path) / "seller_posts.sqlite3").is_file():
        return "沒有找到符合條件的公開貼文。"
    with closing(_read_only("seller_posts.sqlite3")) as db:
        if not _has_table(db, "seller_posts"):
            return "沒有找到符合條件的公開貼文。"
        if detail:
            rows = db.execute(
                """SELECT id, title, category, price, substr(content, 1, 500)
                   FROM seller_posts WHERE status='active' AND id=?""", (query,)
            )
        else:
            rows = db.execute(
                """SELECT id, title, category, price, '' FROM seller_posts
                   WHERE status='active' AND instr(lower(title), lower(?))>0
                   ORDER BY id DESC LIMIT 5""", (_keyword(query),)
            )
        lines = [safe_text(f"#{n} · {title} · {cat} · {price} BTC\n{body}").strip()
                 for n, title, cat, price, body in rows]
    return "\n".join(lines) or "沒有找到符合條件的公開貼文。"


@dataclass(frozen=True)
class Tool:
    label: str
    parameter: str
    scope: str
    channel: str = "public"


TOOLS = {
    "search_users": Tool("搜尋公開會員", "keyword", "限當輪玩家提供的原詞，最多五個名稱", "local"),
    "search_products": Tool("搜尋商品", "keyword", "登入後可見的商品名稱及價格"),
    "get_product": Tool("商品詳情", "product_id", "登入後可見的商品資料"),
    "search_posts": Tool("搜尋貼文", "keyword", "已上架的標題，不含作者"),
    "get_post": Tool("貼文詳情", "post_id", "已上架的貼文，不含作者和留言"),
    "get_progress": Tool("查詢進度", "", "本機共用章名與完成狀態"),
    "draft_ticket": Tool("擬定工單", "description", "僅整理本人提供的問題，不送出", "local"),
    "list_tickets": Tool("我的工單", "", "僅本人最近十張", "local"),
    "get_ticket": Tool("查看工單", "ticket_id", "僅本人", "local"),
    "create_ticket": Tool("建立工單", "token", "玩家按鈕確認後送出", "confirm"),
    "update_ticket": Tool("更新工單", "token", "本人確認後修改問題說明", "confirm"),
    "close_ticket": Tool("結束工單", "token", "本人確認後結案並保留", "confirm"),
}


def available(tickets):
    return {key: spec for key, spec in TOOLS.items()
            if tickets.owner.startswith("user:") or key not in {"search_products", "get_product"}}


def catalog(tools):
    return "\n".join(
        f"- {name}({spec.parameter}) {spec.label}，{spec.scope}"
        + ("，僅限網站介面執行" if spec.channel != "public" else "")
        for name, spec in tools.items()
    ) or "目前沒有可用工具"


def _ticket_line(row):
    return f"#{row['ticket_id']} · {row['status']} · {row['subject']}"


def execute(tickets, name, args):
    spec = available(tickets).get(name)
    if name in {"search_products", "get_product"} and not spec:
        raise ValueError("請先登入網站，再查詢商品與價格。")
    if not spec or spec.channel == "confirm" or not isinstance(args, dict):
        raise ValueError("這項操作無法由模型直接執行。")
    if set(args) != ({spec.parameter} if spec.parameter else set()):
        raise ValueError("查詢參數不符合工具規格。")
    value = args.get(spec.parameter)
    if spec.parameter in {"post_id", "ticket_id"}:
        if type(value) is not int or not 1 <= value <= 2**63 - 1:
            raise ValueError("請提供有效的編號。")
    if name == "search_users":
        names = search_users(value)
        return "公開會員\n" + "\n".join(names) if names else NO_MEMBER
    if name in {"search_products", "get_product"}:
        return _products(value, name == "get_product")
    if name in {"search_posts", "get_post"}:
        return _posts(value, name == "get_post")
    if name == "get_progress":
        return get_progress()
    if name == "list_tickets":
        rows = tickets.list_tickets()
        return "\n".join(_ticket_line(row) for row in rows) or "目前沒有工單。"
    if name == "get_ticket":
        row = tickets.get_ticket(value)
        return _ticket_line(row) + "\n" + row["description"] if row else "沒有找到可存取的工單。"
    if name == "draft_ticket" and isinstance(value, str):
        return tickets.draft_ticket("create_ticket", value)
    raise ValueError("查詢參數不符合工具規格。")
