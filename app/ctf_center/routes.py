import secrets
import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path

from flask import Blueprint, abort, current_app, redirect, render_template, request, session, url_for

from app.flag_settings import get_chapter_flags

ctf_center_bp = Blueprint("ctf_center", __name__, url_prefix="/ctf")

CHAPTERS = (
    {"number": "00", "title": "序章・意外的禮物", "summary": "到登入頁和 AI 客服聊聊，看看它為訪客準備了什麼。找到 FLAG 後，回來這裡提交。"},
    {"number": "01", "title": "初來乍到", "summary": "建立買家身分，調查入口與身分驗證"},
    {"number": "02", "title": "資本累積", "summary": "交易、市場與帳戶之間的線索"},
    {"number": "03", "title": "私人情報", "summary": "從賣家情報區的歷史交易紀錄中，調查存取控制與越權線索"},
    {"number": "04", "title": "暗地通訊", "summary": "留言、舉報與管理操作"},
    {"number": "05", "title": "伺服器滲透", "summary": "上傳內容與內部服務"},
)


@contextmanager
def progress_connection():
    path = Path(current_app.instance_path) / "ctf_progress.sqlite3"
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path)) as connection, connection:
        connection.execute(
            "CREATE TABLE IF NOT EXISTS completed_chapters (chapter TEXT PRIMARY KEY NOT NULL)"
        )
        yield connection


def render_chapters(error_chapter=None, flag_error=None):
    with progress_connection() as connection:
        rows = connection.execute("SELECT chapter FROM completed_chapters")
        # 只統計現行章節，保留舊版的進度紀錄。
        completed = {chapter for (chapter,) in rows} & {ch["number"] for ch in CHAPTERS}

    csrf_token = session.get("ctf_flag_csrf")
    if csrf_token is None:
        csrf_token = secrets.token_urlsafe(32)
        session["ctf_flag_csrf"] = csrf_token

    available = {chapter for chapter, flag in get_chapter_flags().items() if flag}
    return render_template(
        "ctf_center/index.html",
        chapters=CHAPTERS,
        current_chapter=next((ch for ch in CHAPTERS if ch["number"] not in completed), None),
        completed=completed,
        available=available,
        csrf_token=csrf_token,
        error_chapter=error_chapter,
        flag_error=flag_error,
    )


@ctf_center_bp.get("/")
def index():
    return render_chapters()


@ctf_center_bp.post("/chapters/<chapter>/flag")
def submit_flag(chapter):
    expected = get_chapter_flags().get(chapter)
    if not expected:
        abort(404)

    csrf_token = session.get("ctf_flag_csrf", "")
    submitted_csrf = request.form.get("csrf_token", "")
    if not csrf_token or not secrets.compare_digest(csrf_token.encode(), submitted_csrf.encode()):
        return render_chapters(chapter, "表單驗證失敗，請重新整理後再試。"), 400

    submitted = request.form.get("flag", "").strip()
    if not secrets.compare_digest(submitted.encode(), expected.encode()):
        return render_chapters(chapter, "FLAG 錯誤，請確認是否為本章的 FLAG。"), 422

    with progress_connection() as connection:
        connection.execute(
            "INSERT INTO completed_chapters (chapter) VALUES (?) ON CONFLICT(chapter) DO NOTHING",
            (chapter,),
        )

    return redirect(url_for("ctf_center.index", _anchor=f"chapter-{chapter}"), code=303)

