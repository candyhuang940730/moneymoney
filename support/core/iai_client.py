from collections.abc import Callable
from support import config
from support.exceptions import IaiHttpError
import http.client
import support.connection_test
import json
from urllib.parse import urlsplit
from .history.coversation import Conversation
from .history.ticket import Ticket


class IAI_CLIENT:
    def __init__(self,history:Conversation):
        self._settings = config.get_effective_settings()
        self._api_key = config.get_api_key()
        self.history = history
        pass
    def response_completions(self,message,conversation_id):
        history_message = self.history.get_messages(conversation_id)
        history_message.append({"role":"user" , "content":message})
        return self.send_request(message=history_message)

    def send_request(self, message, *, model: str | None = None):
        url = urlsplit(self._settings.base_url)
        tool_list = []
        SYSTEM_PROMPT = (
            "你是 Hydra Underground 網站的 AI 客服，請使用繁體中文回答使用者問題。"
            "你的工作是協助使用者了解商品、賣家貼文、任務進度與客服工單。"
            "需要查詢實際資料或執行操作時，只根據本次取得的工具結果回答。"
            f"你可以使用的工具如下:{tool_list}，"
            "如果功能尚未開放，請直接說明；只有操作成功後才能告知使用者已完成。"
        )
        header = {
            "Authorization":f"Bearer {self._api_key}",
            "Content-Type": "application/json"
        }
        payload = {
            "model": self._settings.model if model is None else model,
            "messages": [{"role": "system", "content": SYSTEM_PROMPT}]+message
            }
        request_path = f"{url.path}/chat/completions"
        #############發送請求給iai
        payload = json.dumps(payload)
        connection = http.client.HTTPSConnection(url.hostname,timeout=self._settings.timeout_seconds)
        connection.request("POST",request_path,headers=header,body=payload)
        response = connection.getresponse()
        response_msg = response.read()
        ##############
        status = response.status
        if not 200 <= status < 300:
            try:
                error_code = json.loads(response_msg)["error"]["code"]
            except (ValueError, KeyError, TypeError, RecursionError):
                error_code = None
            raise IaiHttpError(status, error_code)
        return response_msg

    
    def handle_ai_response(self,ai_response):
        pass
    def _execute_tool(self):
        pass