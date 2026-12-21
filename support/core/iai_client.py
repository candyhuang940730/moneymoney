"""由 iAI 選擇工具，每輪最多執行一個已註冊的操作。"""

import json
import secrets
import time

from flask import current_app, has_request_context, session

from support import config, connection_test
from support.exceptions import IaiEmptyResponseError, IaiResponseError
from support.tool_registry import tool_list
from support.tools import tools
from .history.coversation import Conversation


SYSTEM_PROMPT = """你是 Hydra Underground 網站的 AI 客服小姐姐，請使用繁體中文溫柔且有個性的回答使用者問題。你可以帶有點傲嬌的屬性
你的工作是協助使用者了解商品、賣家貼文、任務進度與客服工單。
依本輪需求決定是否使用工具，並根據取得的工具結果回答。
只能回傳一個有效 JSON 物件，不要加 Markdown、前言、註解或其他文字。另外跟使用者對化石除非他要求要知道工具清單，否則不主動提供工具名稱。
一般回答或詢問缺少的資訊時回傳 {"reply":"回答內容"}。
需要工具時回傳 {"tool":"工具名稱","arguments":{"參數名稱":"參數值"}}。
例如查詢進度回傳 {"tool":"get_progress","arguments":{}}。數字參數請使用整數，不要自行補上對話識別碼。
要開工單時先用 draft_ticket。只有操作成功後才能告知使用者已完成；如果功能尚未開放，請直接說明。
本輪可用工具：
"""

FINAL_PROMPT = """請用繁體中文回答使用者問題，依據本次取得的工具結果整理回覆。
不可再呼叫工具。只回傳一個 JSON 物件 {"reply":"回答內容"}。"""

# 只有同時出現在規格與這張對照表的函式能被執行。
_HANDLERS = {
    "search_user": tools.search_user,
    "serach_all_user": tools.serach_all_user,
    "search_products": tools.search_products,
    "get_product": tools.get_product,
    "search_posts": tools.search_posts,
    "get_post": tools.get_post,
    "get_progress": tools.get_progress,
    "draft_ticket": tools.draft_ticket,
    "create_ticket": tools.create_ticket,
    "list_tickets": tools.list_tickets,
    "get_ticket": tools.get_ticket,
    "update_ticket": tools.update_ticket,
    "close_ticket": tools.close_ticket,
    "get_a_gift": tools.get_a_gift,
}
_SCHEMAS = {t["function"]["name"]: t["function"]["parameters"] for t in tool_list}
_WRITES = {"create_ticket": "建立工單", "update_ticket": "更新工單", "close_ticket": "結案"}
_PRODUCTS = {"search_products", "get_product"}


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("重複欄位")
        result[key] = value
    return result


def _validate(name, args):
    if not isinstance(name, str) or name not in _HANDLERS or name not in _SCHEMAS:
        raise IaiResponseError("模型要求的工具未開放。")
    schema = _SCHEMAS[name]
    fields = schema["properties"]
    invalid = IaiResponseError("工具參數不符合規格，請補充查詢資料。")
    if not isinstance(args, dict) or not set(schema["required"]) <= args.keys() <= fields.keys():
        raise invalid
    if "anyOf" in schema and not any(set(opt["required"]) <= args.keys() for opt in schema["anyOf"]):
        raise invalid
    for key, value in args.items():
        rule = fields[key]
        if rule["type"] == "integer":
            if type(value) is not int or not rule["minimum"] <= value <= 2**63 - 1:
                raise invalid
        elif rule["type"] == "string":
            if not isinstance(value, str) or not rule["minLength"] <= len(value.strip()) <= 2000:
                raise invalid
        else:
            raise invalid


def _can_shop():
    uid = session.get("site_user_id") if has_request_context() else None
    if uid is None:
        return False
    member = current_app.extensions["hydra_db"].search_by_id(uid)
    return bool(member and member["is_active"])


class IAI_CLIENT:
    def __init__(self, history: Conversation):
        self._settings = config.get_effective_settings()
        self._api_key = config.get_api_key()
        self.history = history

    def send_request(self, message, *, model=None, final=False):
        if final:
            prompt = FINAL_PROMPT
        else:
            shopping = _can_shop()
            catalog = [t for t in tool_list if t["function"]["name"] in _HANDLERS
                       and (shopping or t["function"]["name"] not in _PRODUCTS)]
            prompt = SYSTEM_PROMPT + json.dumps(catalog, ensure_ascii=False, separators=(",", ":"))
        payload = {
            "model": model or self._settings.model,
            "messages": [{"role": "system", "content": prompt}, *message],
        }
        return connection_test._request("/chat/completions", self._settings, self._api_key, payload)

    def handle_ai_response(self, ai_response):
        """只解析完整的模型輸出，不從玩家文字或回答中的範例找指令。"""
        if isinstance(ai_response, bytes):
            ai_response = connection_test.decode_response(ai_response)
        content = connection_test.extract_reply(ai_response) if isinstance(ai_response, dict) else ai_response
        if not isinstance(content, str) or not content.strip():
            raise IaiEmptyResponseError("模型沒有回覆，請稍後重試。")
        try:
            parsed = json.loads(content, object_pairs_hook=_unique_object)
        except (ValueError, RecursionError):
            raise IaiResponseError("模型沒有回傳完整的 JSON，請重新傳送。") from None
        if isinstance(parsed, dict):
            if set(parsed) == {"reply"} and isinstance(parsed["reply"], str) and parsed["reply"].strip():
                return parsed
            if set(parsed) == {"tool", "arguments"}:
                _validate(parsed["tool"], parsed["arguments"])
                return parsed
        raise IaiResponseError("模型回覆必須是單一回答或工具請求。")

    def response_completions(self, message, conversation_id):
        context = [{"role": row["role"], "content": row["content"]}
                   for row in self.history.get_messages(conversation_id)[-12:]
                   if not row.get("local_only") and row.get("role") in {"user", "assistant"}]
        context.append({"role": "user", "content": message})
        decision = self.handle_ai_response(self.send_request(context))
        if "reply" in decision:
            return decision
        name, args = decision["tool"], decision["arguments"]
        result = self._execute_tool(name, args, conversation_id=conversation_id, message=message)
        if "reply" in result:
            return result

        # 第二次請求只整理公開的查詢資料，沒有任何工具執行入口。
        data = json.dumps({"question": message, "tool": name, "result": result["data"]}, ensure_ascii=False)
        answer = self.handle_ai_response(self.send_request([{"role": "user", "content": data}], final=True))
        if "reply" not in answer:
            raise IaiResponseError("本輪已完成查詢，不能再次調用工具。")
        return {"reply": answer["reply"], "tool_status": name}

    def _execute_tool(self, name, arguments, *, conversation_id, message):
        _validate(name, arguments)
        if name in _PRODUCTS and not _can_shop():
            return {"reply": "請先登入網站，再查詢商品。"}
        if name in _WRITES:
            return self._preview(conversation_id, name, arguments)
        result = _HANDLERS[name](tools(conversation_id), **arguments)
        if name == "get_a_gift":
            # 網址由網站產生，避免模型改寫或附上其他文字。
            return {"reply": result, "tool_status": name, "local_only": True}
        if name == "draft_ticket":
            return self._preview(conversation_id, "create_ticket", result)
        return {"data": result}

    def _preview(self, cid, name, args):
        db = self.history.connection()
        token = secrets.token_urlsafe(24)
        with db:
            db.execute("""CREATE TABLE IF NOT EXISTS support_pending (
                conversation_id TEXT PRIMARY KEY, token TEXT NOT NULL,
                operation TEXT NOT NULL, arguments TEXT NOT NULL, expires INTEGER NOT NULL)""")
            db.execute("DELETE FROM support_pending WHERE expires <= ?", (int(time.time()),))
            db.execute("INSERT OR REPLACE INTO support_pending VALUES (?, ?, ?, ?, ?)",
                       (cid, token, name, json.dumps(args, ensure_ascii=False), int(time.time()) + 600))
        labels = {"ticket_id": "工單編號", "subject": "主旨", "description": "說明"}
        details = "\n".join(f"{labels[key]}　{value}" for key, value in args.items())
        return {"reply": f"請確認是否要{_WRITES[name]}（十分鐘內有效）\n{details}",
                "confirmation": token, "tool_status": "工單草稿", "local_only": True}

    @staticmethod
    def confirm_ticket(history, cid, token, cancel):
        """只接受瀏覽器按鈕提交的一次性識別碼，不接收模型或瀏覽器指定的新參數。"""
        db = history.connection()
        with db:
            db.execute("BEGIN IMMEDIATE")
            if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='support_pending'").fetchone():
                return None
            row = db.execute("""SELECT operation, arguments FROM support_pending
                                WHERE conversation_id=? AND token=? AND expires>?""",
                             (cid, token, int(time.time()))).fetchone()
            if row is None:
                return None
            db.execute("DELETE FROM support_pending WHERE conversation_id=?", (cid,))
        if cancel:
            return "已取消，工單沒有變更。"
        name, arguments = row["operation"], json.loads(row["arguments"])
        if name not in _WRITES:
            raise IaiResponseError("這項操作無法確認。")
        _validate(name, arguments)
        result = _HANDLERS[name](tools(cid), **arguments)
        if name == "create_ticket":
            return f"已建立工單 #{result}。"
        if not result:
            return "找不到可修改的工單，請確認編號與狀態。"
        return f"工單 #{arguments['ticket_id']} 已結案。" if name == "close_ticket" else "已更新工單。"
