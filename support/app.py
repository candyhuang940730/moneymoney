"""由主站註冊的本機 AI 客服與設定頁。"""

import http.client
import re
import sqlite3
from time import monotonic

from flask import Blueprint, abort, g, jsonify, render_template, request
from werkzeug.exceptions import HTTPException
from werkzeug.sansio.utils import host_is_trusted
from .core.history.ticket import Ticket
from . import config, connection_test
from .exceptions import (
    IaiConfigError,
    IaiConnectionError,
    IaiEmptyResponseError,
    IaiError,
    IaiResponseError,
    IaiTimeoutError,
)


def handle_chat(message, conversation_id):
    from .core.iai_client import IAI_CLIENT
    tickets = Ticket(conversation_id)
    result = IAI_CLIENT(tickets).response_completions(message)
    tickets.history.insert_new_message(
        tickets.cid, message, result["reply"], local=not result.get("model_reply", False)
    )
    return result


def demo_reply(message: str) -> dict:
    """提供離線介面預覽，無須讀取金鑰或執行網站操作。"""
    if "商品" in message or "庫存" in message:
        return {
            "reply": "你可以在商品市場查看價格與庫存。這裡是示範回覆，實際商品資料請以市場頁面為準。",
            "tool_status": "模擬商品查詢",
        }
    if "任務" in message or "進度" in message:
        return {
            "reply": "打開任務中心，章節旁的「已完成」代表你已通關。頁面上方也會顯示完成的章節數。",
            "tool_status": "模擬任務進度查詢",
        }
    if "設定" in message or "金鑰" in message:
        return {"reply": "點右上角的「客服設定」，輸入 iAI API Key 並儲存。你也可以在設定頁測試模型連線。"}
    return {"reply": "我收到你的訊息了。目前是模擬模式，你可以試著問「怎麼查詢商品？」或「在哪裡看任務進度？」。"}


def create_support_blueprint(chat_handler=None) -> Blueprint:
    """傳入客服函式，以 message 和 conversation_id 兩個關鍵字參數接收訊息。"""
    bp = Blueprint(
        "support", __name__, template_folder="templates",
        static_folder="static", static_url_path="/support/static",
    )

    @bp.teardown_request
    def close_history(error):
        db = g.pop("history_conn", None)
        if db is not None:
            db.close()

    @bp.errorhandler(sqlite3.Error)
    def storage_error(error):
        return jsonify(success=False, message="暫時無法讀取網站資料，請稍後重試。"), 503

    @bp.before_request
    def local_only():
        request.max_content_length = 16 * 1024
        if request.remote_addr not in {"127.0.0.1", "::1"} or not host_is_trusted(
            request.host, ("127.0.0.1", "localhost", "[::1]")
        ):
            abort(403)
        if request.method == "POST":
            if (request.headers.get("Origin") != request.host_url.rstrip("/")
                    or not request.is_json):
                abort(403)

    @bp.after_request
    def protect_settings(response):
        response.headers["Cache-Control"] = "no-store"
        response.headers["Referrer-Policy"] = "no-referrer"
        parent = "'none'"
        if request.endpoint == "support.chat_widget" and response.status_code == 200:
            parent = "'self'"
        response.headers["Content-Security-Policy"] = (
            f"default-src 'self'; object-src 'none'; frame-ancestors {parent}; "
            "base-uri 'none'; form-action 'none'"
        )
        return response

    @bp.errorhandler(OSError)
    def local_error(error):
        return jsonify(message="本機作業失敗，請檢查 Windows 帳戶及檔案權限。"), 500

    @bp.errorhandler(IaiError)
    def iai_error(error):
        return jsonify(success=False, code=error.code, message=str(error)), error.status

    @bp.errorhandler(HTTPException)
    def request_error(error):
        messages = {
            400: "請確認送出的資料格式。",
            403: "請從本機客服頁面操作。",
            413: "送出的資料過長，請縮短內容。",
            500: "本機客服服務發生錯誤，請稍後再試。",
        }
        return jsonify(message=messages.get(error.code, "無法完成這項請求。")), error.code

    @bp.get("/chat")
    def chat():
        return render_template("chat.html", demo=chat_handler is None)

    @bp.get("/chat/widget")
    def chat_widget():
        return render_template("chat.html", demo=chat_handler is None, embedded=True)

    @bp.post("/api/chat")
    def send_message():
        data = request.get_json()
        if not isinstance(data, dict):
            abort(400)
        message = data.get("message")
        conversation_id = data.get("conversation_id")
        if not isinstance(message, str) or not message.strip() or len(message) > 2000:
            return jsonify(success=False, message="請輸入 1 至 2000 個字元。"), 400
        if not isinstance(conversation_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", conversation_id):
            return jsonify(success=False, message="對話識別碼無效，請重新開始對話。"), 400

        message = message.strip()
        if chat_handler is None:
            result = demo_reply(message)
        else:
            try:
                result = chat_handler(message=message, conversation_id=conversation_id)
            except TimeoutError:
                raise IaiTimeoutError("AI 客服回應逾時，請稍後重試。") from None
            except (OSError, http.client.HTTPException):
                raise IaiConnectionError("無法連線至客服服務，請稍後重試。") from None

        if result is None:
            raise IaiEmptyResponseError("客服沒有回覆，請重新傳送。")
        if not isinstance(result, dict):
            raise IaiResponseError("客服回覆格式異常。")
        if result.get("success") is False:
            raise IaiResponseError("客服未能完成請求，請稍後重試。")
        reply = result.get("reply")
        if reply is None or (isinstance(reply, str) and not reply.strip()):
            raise IaiEmptyResponseError("客服沒有回覆，請重新傳送。")
        if not isinstance(reply, str):
            raise IaiResponseError("客服回覆格式異常。")

        response = dict(success=True, reply=reply, conversation_id=conversation_id)
        status = result.get("tool_status")
        if isinstance(status, str) and status.strip():
            response["tool_status"] = status
        if result.get("draft"):
            response["draft"] = result["draft"]
        return jsonify(response)

    @bp.post("/api/chat/confirm")
    def confirm_ticket():
        data = request.get_json()
        if not isinstance(data, dict) or set(data) != {"conversation_id", "token", "cancel"}:
            abort(400)
        cid, token = data["conversation_id"], data["token"]
        if not isinstance(cid, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", cid):
            abort(400)
        if not isinstance(token, str) or not re.fullmatch(r"[A-Za-z0-9_-]{32}", token):
            abort(400)
        if type(data["cancel"]) is not bool or chat_handler is None:
            abort(400)
        try:
            reply = Ticket(cid).confirm(token, data["cancel"])
        except ValueError as exc:
            return jsonify(success=False, message=str(exc)), 409
        return jsonify(success=True, conversation_id=cid, reply=reply)

    @bp.get("/settings")
    def settings():
        return render_template("settings.html")

    @bp.get("/api/settings")
    def load_settings():
        return jsonify(config.public_settings())

    @bp.post("/api/settings/clear-key")
    def clear_key():
        config.clear_api_key()
        return jsonify(config.public_settings())

    @bp.post("/api/settings/<action>")
    def update_settings(action):
        if action not in {"save", "models", "test"}:
            abort(404)
        data = request.get_json()
        if not isinstance(data, dict):
            abort(400)
        key = data.get("api_key", "")
        if not isinstance(key, str):
            raise IaiConfigError("金鑰必須為文字。")
        model = data.get("model")
        if action == "models":
            model = config.get_effective_settings().model
        options = config.Settings(model, data.get("timeout_seconds"))
        if action == "save":
            config.save_settings(options, key)
            return jsonify(config.public_settings())

        key = key or config.get_api_key()
        if action == "models":
            return jsonify(models=connection_test.list_models(options, key))
        started = monotonic()
        connection_test.check_connection(options, key)
        return jsonify(elapsed_ms=round((monotonic() - started) * 1000))

    return bp
