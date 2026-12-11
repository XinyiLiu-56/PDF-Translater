"""Local WebUI model settings. Windows DPAPI binds the saved key to the user."""

import base64
import ctypes
import json
import os
from ctypes import wintypes
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import urlsplit

from .config import ApiConfig


class _Blob(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("data", ctypes.POINTER(ctypes.c_ubyte))]


def _dpapi(value: bytes, *, decrypt: bool = False) -> bytes:
    if os.name != "nt":
        raise ValueError("保存密钥需要 Windows。可填写密钥后直接运行一次。")
    crypt = ctypes.WinDLL("crypt32", use_last_error=True)
    free = ctypes.WinDLL("kernel32").LocalFree
    free.argtypes = [ctypes.c_void_p]
    free.restype = ctypes.c_void_p
    operation = crypt.CryptUnprotectData if decrypt else crypt.CryptProtectData
    operation.argtypes = [ctypes.POINTER(_Blob), ctypes.c_void_p, ctypes.c_void_p,
                          ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(_Blob)]
    operation.restype = wintypes.BOOL
    buffer = (ctypes.c_ubyte * len(value)).from_buffer_copy(value)
    input_blob = _Blob(len(buffer), buffer)
    output_blob = _Blob()
    if not operation(ctypes.byref(input_blob), None, None, None, None, 1, ctypes.byref(output_blob)):
        raise ValueError("Windows 无法处理此密钥。请重新填写 API Key。")
    try:
        return ctypes.string_at(output_blob.data, output_blob.size)
    finally:
        free(output_blob.data)


def profile_path() -> Path:
    local = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    return local / "PDF-Translater" / "custom-model.json"


def _profile(path: Path) -> dict[str, str]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return {key: str(data[key]) for key in ("base_url", "model", "protected_key")}
    except FileNotFoundError:
        return {}
    except (OSError, KeyError, ValueError, TypeError):
        raise ValueError("无法读取本机自定义模型配置。请清除后重新保存。") from None


def saved_fields(path: Path) -> tuple[str, str]:
    data = _profile(path)
    return data.get("base_url", ""), data.get("model", "")


def resolve_api(path: Path, base_url: str, model: str, key: str) -> ApiConfig:
    base_url, model, key = base_url.strip().rstrip("/"), model.strip(), key.strip()
    if not base_url or not model:
        raise ValueError("请填写自定义模型的 Base URL 和模型名称。")
    try:
        url = urlsplit(base_url)
        if (
            url.scheme not in {"https", "http"} or not url.hostname or "@" in url.netloc
            or "%" in url.netloc or any(ch.isspace() or ord(ch) < 32 for ch in base_url)
            or any(ch in base_url for ch in "\\?#") or url.path.endswith("/chat/completions")
        ):
            raise ValueError
        _ = url.port
    except ValueError:
        raise ValueError("请填写 OpenAI 兼容 API 的根地址，例如 https://example.com/v1。") from None
    local = url.hostname in {"127.0.0.1", "localhost", "::1"}
    if url.scheme == "http" and not local:
        raise ValueError("远程服务必须使用 HTTPS。本机回环地址可以使用 HTTP。")
    if not key:
        saved = _profile(path)
        if saved.get("base_url") == base_url and saved["protected_key"]:
            try:
                key = _dpapi(base64.b64decode(saved["protected_key"], validate=True), decrypt=True).decode()
            except (ValueError, UnicodeError):
                raise ValueError("无法读取已保存的密钥。请重新填写 API Key。") from None
        elif not local:
            raise ValueError("请填写此地址的 API Key。")
    return ApiConfig(base_url, key or "local", model, direct_only=True)


def save_profile(path: Path, api: ApiConfig) -> None:
    record = {
        "base_url": api.base_url,
        "model": api.model,
        "protected_key": base64.b64encode(_dpapi(api.api_key.encode())).decode("ascii"),
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as out:
        staging = Path(out.name)
        try:
            json.dump(record, out, ensure_ascii=False)
            out.close()
            staging.replace(path)
        finally:
            out.close()
            staging.unlink(missing_ok=True)
