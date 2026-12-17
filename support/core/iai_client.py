from collections.abc import Callable
from support import config
from support.exceptions import IaiHttpError
import http.client
import json
from urllib.parse import urlsplit


class IAI_CLIENT:
    def __init__(self):
        self._settings = config.get_effective_settings()
        self._api_key = config.get_api_key()
        
        pass
    def response_completions(self,message,conversation_id):
        return self.send_request(message=message)

    def send_request(self, message, *, model: str | None = None):
        url = urlsplit(self._settings.base_url)
        header = {
            "Authorization":f"Bearer {self._api_key}",
            "Content-Type": "application/json"
        }
        payload = {
            "model": self._settings.model if model is None else model,
            "messages": [
                {"role": "user", 
                "content": message
                }
            ]
        }
        request_path = f"{url.path}/chat/completions"
        payload = json.dumps(payload)
        connection = http.client.HTTPSConnection(url.hostname,timeout=self._settings.timeout_seconds)
        connection.request("POST",request_path,headers=header,body=payload)
        response = connection.getresponse()
        response_msg = response.read()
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