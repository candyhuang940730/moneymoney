"""提供給設定頁與客服核心的錯誤，訊息可直接顯示給使用者。"""


class IaiError(Exception):
    code = "iai_error"
    status = 502


class IaiConfigError(IaiError):
    code = "invalid_config"
    status = 400


class IaiConnectionError(IaiError):
    code = "connection_error"


class IaiTimeoutError(IaiConnectionError):
    code = "timeout"
    status = 504


class IaiResponseError(IaiError):
    code = "invalid_response"


class IaiEmptyResponseError(IaiResponseError):
    code = "empty_response"


class IaiHttpError(IaiError):
    def __init__(self, status_code, error_code=None):
        self.status_code = status_code
        if error_code in ("insufficient_quota", "quota_exceeded") or status_code == 402:
            self.code, message = "quota", "iAI 額度不足，請確認剩餘點數。"
        elif error_code in ("model_not_found", "invalid_model"):
            self.code, message = "model", "找不到指定模型，請重新載入模型清單。"
        elif status_code == 401:
            self.code, message = "invalid_key", "金鑰驗證失敗，請確認 iAI API Key。"
        elif status_code == 403:
            self.code, message = "forbidden", "iAI 拒絕存取，請確認服務及模型權限。"
        elif status_code == 429:
            self.code, message = "rate_limit", "已達 iAI 使用限制，請稍後再試或檢查額度。"
        elif status_code >= 500:
            self.code, message = "unavailable", "iAI 服務暫時無法使用，請稍後再試。"
        else:
            self.code = "http_error"
            message = f"iAI 請求失敗（HTTP {status_code}），請檢查模型及服務設定。"
        super().__init__(message)
