"""讀取共用預設與每份本機部署的客服設定。"""

import json
from contextlib import suppress
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path
from threading import Lock

from ._dpapi import protect_key, unprotect_key
from .exceptions import IaiConfigError

BASE_URL = "https://www.iai.nkust.edu.tw/aihub/v1"
DEFAULTS_PATH = Path(__file__).with_name("defaults.json")
CONFIG_PATH = DEFAULTS_PATH.parent.parent / "instance" / "support" / "config.json"
_write_lock = Lock()


@dataclass(frozen=True)
class Settings:
    model: str
    timeout_seconds: int

    @property
    def base_url(self) -> str:
        return BASE_URL

    def __post_init__(self):
        if (not isinstance(self.model, str) or not 1 <= len(self.model) <= 128
                or not self.model.isprintable() or self.model != self.model.strip()):
            raise IaiConfigError("請填寫有效的模型名稱，長度上限為 128 個字元。")
        if type(self.timeout_seconds) is not int or not 1 <= self.timeout_seconds <= 300:
            raise IaiConfigError("逾時秒數必須是 1 到 300 的整數。")


def _read_json(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        if path == CONFIG_PATH:
            return {}
        raise IaiConfigError("找不到 defaults.json，請確認客服預設設定。") from None
    except (OSError, ValueError, RecursionError):
        raise IaiConfigError(f"讀取 {path.name} 失敗，請確認讀取權限和 JSON 格式。") from None
    if not isinstance(data, dict):
        raise IaiConfigError(f"{path.name} 的內容應為 JSON 物件。")
    return data


def _load() -> tuple[Settings, str]:
    defaults = _read_json(DEFAULTS_PATH)
    local = _read_json(CONFIG_PATH)
    if set(defaults) != {"model", "timeout_seconds"} or local.keys() - {
        "model", "timeout_seconds", "api_key"
    }:
        raise IaiConfigError("設定檔欄位不正確，請檢查 defaults.json 與 config.json。")
    settings = Settings(
        local.get("model", defaults["model"]),
        local.get("timeout_seconds", defaults["timeout_seconds"]),
    )
    encrypted = local.get("api_key", "")
    if not isinstance(encrypted, str):
        raise IaiConfigError("config.json 的金鑰欄位格式錯誤。")
    return settings, encrypted


def get_effective_settings() -> Settings:
    return _load()[0]


def validate_key(key: str) -> str:
    if not isinstance(key, str) or not key:
        raise IaiConfigError("請先輸入 iAI API Key。")
    if len(key) > 4096 or not key.isascii() or not key.isprintable() or any(c.isspace() for c in key):
        raise IaiConfigError("請確認金鑰格式，移除空白和換行。")
    return key


def get_api_key() -> str:
    encrypted = _load()[1]
    if not encrypted:
        raise IaiConfigError("請先設定 iAI API Key。")
    return validate_key(unprotect_key(encrypted))


def public_settings() -> dict:
    settings, encrypted = _load()
    return {
        "model": settings.model,
        "timeout_seconds": settings.timeout_seconds,
        "has_api_key": bool(encrypted),
    }


def _write(settings: Settings, encrypted: str):
    data = {"model": settings.model, "timeout_seconds": settings.timeout_seconds}
    if encrypted:
        data["api_key"] = encrypted
    temporary = None
    try:
        CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=CONFIG_PATH.parent, delete=False
        ) as output:
            temporary = Path(output.name)
            json.dump(data, output, ensure_ascii=False, indent=2)
            output.flush()
            os.fsync(output.fileno())
        os.replace(temporary, CONFIG_PATH)
    except OSError:
        if temporary is not None:
            with suppress(OSError):
                temporary.unlink(missing_ok=True)
        raise IaiConfigError("無法儲存設定，請確認本機設定目錄的寫入權限。") from None


def save_settings(settings: Settings, api_key: str = ""):
    with _write_lock:
        local = _read_json(CONFIG_PATH)
        if api_key == "":
            encrypted = local.get("api_key")
            if not isinstance(encrypted, str) or not encrypted:
                raise IaiConfigError("首次儲存時請輸入 iAI API Key。")
            validate_key(unprotect_key(encrypted))
        else:
            encrypted = protect_key(validate_key(api_key))
        _write(settings, encrypted)


def clear_api_key():
    with _write_lock:
        settings, _ = _load()
        _write(settings, "")
