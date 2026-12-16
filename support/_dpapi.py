"""以目前 Windows 使用者的 DPAPI 保護本機設定檔內的金鑰。"""

import base64
import ctypes
import sys
from ctypes import wintypes

from .exceptions import IaiConfigError

PREFIX = "dpapi:v1:"
CRYPTPROTECT_UI_FORBIDDEN = 1


class _Blob(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("data", ctypes.c_void_p)]


def _transform(data: bytes, *, protect: bool) -> bytes:
    if sys.platform != "win32":
        raise IaiConfigError("金鑰保存需要 Windows，請在本機 Windows 帳戶下執行。")
    crypt = ctypes.WinDLL("crypt32")
    convert = crypt.CryptProtectData if protect else crypt.CryptUnprotectData
    # 第二個參數是選用的資料描述，兩個方向皆傳入 NULL。
    convert.argtypes = [
        ctypes.POINTER(_Blob), ctypes.c_void_p, ctypes.POINTER(_Blob),
        ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(_Blob),
    ]
    convert.restype = wintypes.BOOL
    free = ctypes.WinDLL("kernel32").LocalFree
    free.argtypes = [ctypes.c_void_p]
    free.restype = ctypes.c_void_p

    buffer = ctypes.create_string_buffer(data)
    source = _Blob(len(data), ctypes.addressof(buffer))
    output = _Blob()
    try:
        if not convert(
            ctypes.byref(source), None, None, None, None,
            CRYPTPROTECT_UI_FORBIDDEN, ctypes.byref(output),
        ):
            if protect:
                raise IaiConfigError("Windows 無法加密金鑰，請確認目前的使用者帳戶。")
            raise IaiConfigError("無法解密已存的金鑰，請用原 Windows 帳戶或重新輸入金鑰。")
        return ctypes.string_at(output.data, output.size)
    finally:
        ctypes.memset(source.data, 0, source.size)
        if output.data:
            ctypes.memset(output.data, 0, output.size)
            free(output.data)


def protect_key(key: str) -> str:
    protected = _transform(key.encode("ascii"), protect=True)
    return PREFIX + base64.b64encode(protected).decode("ascii")


def unprotect_key(value: str) -> str:
    if not value.startswith(PREFIX):
        raise IaiConfigError("已存的金鑰格式錯誤，請重新輸入金鑰。")
    try:
        data = base64.b64decode(value[len(PREFIX):], validate=True)
        return _transform(data, protect=False).decode("ascii")
    except ValueError:
        raise IaiConfigError("已存的金鑰資料損毀，請重新輸入金鑰。") from None
