"""高科 iAI 的連線測試與客服回覆解析。"""

import http.client
import json
from urllib.parse import urlsplit

from .config import BASE_URL, Settings, validate_key
from .exceptions import (
    IaiConnectionError,
    IaiEmptyResponseError,
    IaiHttpError,
    IaiResponseError,
    IaiTimeoutError,
)

_ENDPOINT = urlsplit(BASE_URL)
_MAX_RESPONSE = 2 * 1024 * 1024


def _request(path: str, settings: Settings, key: str, payload=None) -> dict:
    connection = http.client.HTTPSConnection(_ENDPOINT.hostname, timeout=settings.timeout_seconds)
    headers = {"Authorization": "Bearer " + validate_key(key), "Accept": "application/json"}
    body = None
    if payload is not None:
        body = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    try:
        connection.request("GET" if body is None else "POST", _ENDPOINT.path + path, body, headers)
        response = connection.getresponse()
        raw = response.read(_MAX_RESPONSE + 1)
        status = response.status
    except TimeoutError:
        raise IaiTimeoutError("iAI 回應逾時，請稍後再試或調高逾時秒數。") from None
    except (OSError, http.client.HTTPException):
        raise IaiConnectionError("無法連線至 iAI，請確認網路和服務狀態。") from None
    finally:
        connection.close()

    if not 200 <= status < 300:
        try:
            error_code = json.loads(raw)["error"]["code"]
        except (ValueError, KeyError, TypeError, RecursionError):
            error_code = None
        raise IaiHttpError(status, error_code)
    return decode_response(raw)


def decode_response(raw: bytes) -> dict:
    """檢查聊天及設定頁收到的 iAI 回應，解析為 JSON 物件。"""
    if raw is None:
        raise IaiEmptyResponseError("iAI 回應內容為空，請稍後再試。")
    if not isinstance(raw, bytes):
        raise IaiResponseError("iAI 回覆格式異常。")
    if len(raw) > _MAX_RESPONSE:
        raise IaiResponseError("iAI 回覆超過 2 MiB，請稍後再試。")
    if not raw.strip():
        raise IaiEmptyResponseError("iAI 回應內容為空，請稍後再試。")
    try:
        result = json.loads(raw.decode("utf-8"))
    except (ValueError, RecursionError):
        raise IaiResponseError("iAI 回傳的 JSON 格式異常。") from None
    if not isinstance(result, dict):
        raise IaiResponseError("iAI 回覆格式異常。")
    return result


def list_models(settings: Settings, key: str) -> list[str]:
    models = _request("/models", settings, key).get("data")
    if not isinstance(models, list):
        raise IaiResponseError("iAI 模型清單格式異常。")
    if not models:
        raise IaiEmptyResponseError("此金鑰目前沒有可用模型。")
    names = []
    for model in models:
        name = model.get("id") if isinstance(model, dict) else None
        if not isinstance(name, str) or not name.strip() or len(name) > 128:
            raise IaiResponseError("iAI 回傳了無效的模型名稱。")
        names.append(name)
    return list(dict.fromkeys(names))


def check_connection(settings: Settings, key: str):
    # 測試只要求簡短文字。客服核心有提供工具時，須另外判斷 tool_calls。
    result = _request("/chat/completions", settings, key, {
        "model": settings.model,
        "messages": [{"role": "user", "content": "連線測試，請只回覆「收到」。"}],
    })
    extract_reply(result)


def extract_reply(result: dict) -> str:
    """取得第一則文字回覆，缺少文字時提供可顯示的錯誤訊息。"""
    choices = result.get("choices")
    if choices == []:
        raise IaiEmptyResponseError("模型沒有回覆，請稍後再試。")
    if not isinstance(choices, list) or not isinstance(choices[0], dict):
        raise IaiResponseError("iAI 回覆缺少有效的選項。")
    message = choices[0].get("message")
    if not isinstance(message, dict) or "content" not in message:
        raise IaiResponseError("iAI 回覆缺少訊息內容。")
    content = message["content"]
    if content is None or (isinstance(content, str) and not content.strip()):
        raise IaiEmptyResponseError("模型沒有回傳文字，請稍後再試或更換模型。")
    if not isinstance(content, str):
        raise IaiResponseError("iAI 回覆的文字格式異常。")
    return content
