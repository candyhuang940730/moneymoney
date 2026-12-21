"""客服公開工具規格。僅列出核准的工具，不自動匯出工具類別中的方法。"""


def _tool(name, description, properties=None, *, required=None, **constraints):
    properties = properties or {}
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {
                "type": "object",
                "properties": properties,
                "required": list(properties) if required is None else required,
                "additionalProperties": False,
                **constraints,
            },
        },
    }


def _text(description):
    return {"type": "string", "description": description, "minLength": 1}


def _number(description):
    return {"type": "integer", "description": description, "minimum": 1}


def _ticket_fields():
    return {
        "subject": _text("工單主旨"),
        "description": _text("使用者提供的問題說明"),
    }


# 對話識別碼由伺服器提供，不屬於模型可填寫的參數。
tool_list = [
    _tool(
        "search_user",
        "以關鍵字搜尋公開的一般會員，最多五筆。",
        {"keyword": _text("公開名稱或名稱片段")},
    ),
    _tool(
        "serach_all_user",
        "內部管理查詢工具，依關鍵字搜尋包含管理員在內的所有有效帳號，最多五筆（僅供內部使用）。",
        {"keyword": _text("帳號名稱或名稱片段")},
    ),
    _tool(
        "search_products",
        "搜尋登入後可見的商品，最多五筆。",
        {"keyword": _text("商品名稱或商品編號的關鍵字")},
    ),
    _tool(
        "get_product",
        "取得指定商品的公開詳情、價格與庫存。",
        {"product_id": _text("完整商品編號，例如 HU-PRD-001")},
    ),
    _tool(
        "search_posts",
        "以標題搜尋已上架的公開貼文，最多五筆。",
        {"keyword": _text("貼文標題關鍵字")},
    ),
    _tool(
        "get_post",
        "取得指定的已上架貼文內容。",
        {"post_id": _number("貼文編號")},
    ),
    _tool("get_progress", "查詢本機共用的章節名稱與完成狀態。"),
    _tool("draft_ticket", "整理客服工單草稿，供使用者核對，尚未送出。", _ticket_fields()),
    _tool("create_ticket", "使用者確認草稿後，依確認內容建立客服工單。", _ticket_fields()),
    _tool("list_tickets", "列出目前對話的工單摘要與狀態。"),
    _tool(
        "get_ticket",
        "取得目前對話中指定工單的詳細內容。",
        {"ticket_id": _number("工單編號")},
    ),
    _tool(
        "update_ticket",
        "經使用者確認後，修改目前對話中未結案工單的主旨或問題說明。",
        {"ticket_id": _number("工單編號"), **_ticket_fields()},
        required=["ticket_id"],
        anyOf=[{"required": ["subject"]}, {"required": ["description"]}],
    ),
    _tool(
        "close_ticket",
        "經使用者確認後，將目前對話的指定工單結案並保留紀錄。",
        {"ticket_id": _number("工單編號")},
    ),
    _tool("get_a_gift", "使用者想領取禮物或彩蛋時，取得可直接複製的完整網址。"),
]
