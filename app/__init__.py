
"""HYDRA Underground Flask 應用程式"""

import os
from pathlib import Path

from flask import Flask, render_template

# 組員的會員登入與資料庫
from app.website.database import Database
from app.website.routes import create_website_blueprint

# CTF 任務中心
from app.ctf_center.routes import ctf_center_bp

# 你的賣家貼文系統
from app.website.market.posts import posts_bp

from support.app import create_support_blueprint, handle_chat
from app.gift import gift_bp


def create_app() -> Flask:
    app = Flask(__name__)

    # Flask Session 使用的密鑰
    app.config["SECRET_KEY"] = os.environ["HYDRA_SECRET_KEY"]

    # 初始化會員資料庫
    db = Database(
        db_path=Path(app.instance_path) / "hydra_db.sqlite3",
        schema_path=Path(app.root_path) / "website" / "schema.sql",
    )

    db.initialize_db()

    # 提供給其他模組使用會員資料庫
    app.extensions["hydra_db"] = db

    # 請求結束時關閉資料庫連線
    app.teardown_appcontext(db.close_connection)

    # 組員的登入系統
    app.register_blueprint(
        create_website_blueprint(db)
    )

    # CTF 任務中心
    app.register_blueprint(ctf_center_bp)

    # 你的賣家貼文系統
    app.register_blueprint(posts_bp)

    # AI 客服與主站共用同一個 Flask 應用程式。
    app.register_blueprint(create_support_blueprint(chat_handler=handle_chat))

    # 彩蛋需要讓同網路的手機讀取，不套用客服金鑰頁的本機限制。
    app.register_blueprint(gift_bp)

    @app.get("/")
    def portal():
        return render_template("portal.html")

    return app
